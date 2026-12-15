"""Two-layer maze router with rip-up. route.py geom.json tracks.json"""
import json, sys, math, heapq, random
from collections import defaultdict
import numpy as np
from numba import njit
g = json.load(open(sys.argv[1])); W, H = g["W"], g["H"]; G = 0.25; NX, NY = int(W/G)+1, int(H/G)+1
CLR = 0.25; VR, VD = 0.45, 0.2
WIDTH = {"+24V": 1.0, "24V_IN": 1.0, "+5V": 1.0, "5V_ESP": 1.0, "+3V3": 0.8, "+12V": 0.8}
w_of = lambda n: 0.6 if n[:3] == "GND" else WIDTH.get(n.lstrip("/"), 0.4)
vr_of = lambda n: 0.75 if w_of(n) >= 1 else VR   # larger vias on supply nets
pads = [p for p in g["pads"]]; nets = defaultdict(list)
for i, p in enumerate(pads):
    if p[2] and p[2] != "GND" and not p[2].startswith("unconnected"): nets[p[2]].append(i)
nets = {k: v for k, v in nets.items() if len(v) > 1}
gi = [i for i, p in enumerate(pads) if p[2] == "GND"]; intree = {gi[0]}; k = 0   # ground tree, so no pad relies on the pour alone
while len(intree) < len(gi):
    _, i, j = min((math.hypot(pads[i][3]-pads[j][3], pads[i][4]-pads[j][4]), i, j) for i in intree for j in gi if j not in intree)
    intree.add(j); nets[f"GND#{k}"] = [i, j]; k += 1
real = lambda n: n.split("#")[0]
YY, XX = np.mgrid[0:NY, 0:NX]*G
def near_seg(m, x0, y0, x1, y1, r):
    a0, a1 = max(0, int((min(x0, x1)-r)/G)), min(NX, int((max(x0, x1)+r)/G)+2); b0, b1 = max(0, int((min(y0, y1)-r)/G)), min(NY, int((max(y0, y1)+r)/G)+2)
    X, Y = XX[b0:b1, a0:a1], YY[b0:b1, a0:a1]; dx, dy = x1-x0, y1-y0; L = dx*dx+dy*dy
    t = np.clip(((X-x0)*dx+(Y-y0)*dy)/L, 0, 1) if L else 0
    m[b0:b1, a0:a1] |= (X-x0-t*dx)**2+(Y-y0-t*dy)**2 < (r-1e-6)**2
def near_rect(m, x, y, hx, hy, r):
    a0, a1 = max(0, int((x-hx-r)/G)), min(NX, int((x+hx+r)/G)+2); b0, b1 = max(0, int((y-hy-r)/G)), min(NY, int((y+hy+r)/G)+2)
    X, Y = XX[b0:b1, a0:a1], YY[b0:b1, a0:a1]
    m[b0:b1, a0:a1] |= np.maximum(abs(X-x)-hx, 0)**2+np.maximum(abs(Y-y)-hy, 0)**2 < (r-1e-6)**2
def hard(net, half, via=False):
    """Cells where a track or via of this half-width may not be centred, for fixed copper."""
    m = np.zeros((NY, NX), bool); e = 0.6+half
    m |= (XX < e) | (YY < e) | (XX > W-e) | (YY > H-e)
    k = g["keepout"]; m |= (XX > k[0]-half-.05) & (XX < k[2]+half+.05) & (YY > k[1]-half-.05) & (YY < k[3]+half+.05)
    for x, y, r in g["holes"]: near_seg(m, x, y, x, y, r+0.3+half)
    for p in pads:
        if p[2] != net or via:
            if p[7]: near_seg(m, p[3], p[4], p[3], p[4], p[5]+CLR+half)
            else: near_rect(m, p[3], p[4], p[5], p[6], CLR+half)
    return m
@njit(cache=True)
def search(blk, vblk, cost, vcost, src, dst, ny, nx, vc):
    N = ny*nx; D = np.full(2*N, 1e18); P = np.full(2*N, -1); H = [(0.0, 0)]; H.pop()
    for s in src: D[s] = 0.0; heapq.heappush(H, (0.0, s))
    dirs = ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1))
    while H:
        d, u = heapq.heappop(H)
        if d > D[u]: continue
        if dst[u]:
            path = [u]
            while P[u] >= 0: u = P[u]; path.append(u)
            return path
        l = u//N; c = u - l*N; y = c//nx; x = c - y*nx
        for dx, dy in dirs:
            X, Y = x+dx, y+dy
            if X < 0 or Y < 0 or X >= nx or Y >= ny: continue
            v = l*N+Y*nx+X
            if blk[v]: continue
            step = 1.4143 if dx and dy else 1.0
            if l == 0 and dx == 0 or l == 1 and dy == 0: step *= 1.25
            nd = d+step+cost[v]
            if nd < D[v]: D[v] = nd; P[v] = u; heapq.heappush(H, (nd, v))
        if not vblk[c]:
            v = (1-l)*N+c; nd = d+vc+vcost[c]
            if not blk[v] and nd < D[v]: D[v] = nd; P[v] = u; heapq.heappush(H, (nd, v))
    return [-1]
routes = {}   # net -> list of (layer, x0, y0, x1, y1) and vias
hist = defaultdict(float)
HM = {}
def masks(net):
    if net not in HM:
        h = w_of(net)/2; HM[net] = (hard(real(net), h), hard(real(net), vr_of(net), True))
    return HM[net]
def others(net, half, vonly=False):
    """Soft obstacles: for each other routed net, cells within reach on each layer."""
    out = {}
    for n, (segs, vias) in routes.items():
        if real(n) == real(net): continue
        m = np.zeros((2, NY, NX), bool); r = w_of(n)/2+CLR+half
        for l, x0, y0, x1, y1 in segs: near_seg(m[l], x0, y0, x1, y1, r)
        for x, y in vias:
            for l in (0, 1): near_seg(m[l], x, y, x, y, vr_of(n)+CLR+half)
        out[n] = m
    return out
def route(net, it):
    h = w_of(net)/2; hb, hv = masks(net); oth = others(net, h); ov = others(net, vr_of(net))
    cost = np.zeros((2, NY, NX)); vcost = np.zeros((NY, NX)); pen = 15+10*it
    for n, m in oth.items(): cost += m*(pen+hist[n])
    for n, m in ov.items(): vcost += m.any(0)*3*(pen+hist[n])
    ids = nets[net]; cx = np.mean([pads[i][3] for i in ids]); first = max(ids, key=lambda i: abs(pads[i][3]-cx)+abs(pads[i][4]))
    N = NX*NY
    def cells(i):
        p = pads[i]; m = np.zeros((NY, NX), bool); r = max(min(p[5], p[6])-0.1, G)
        near_seg(m, p[3], p[4], p[3], p[4], r); m &= ~hb
        c = np.flatnonzero(m); assert len(c), (net, p); return c
    segs, vias, tree, left = [], [], set(), set(ids)-{first}
    for c in cells(first): tree |= {int(c), int(c)+N}
    blk = np.concatenate([hb.ravel()]*2); hurt = set()
    while left:
        dst = np.zeros(2*N, bool); own = {}
        for i in left:
            for c in cells(i): dst[c] = dst[c+N] = True; own[int(c)] = i
        path = search(blk, hv.ravel(), cost.ravel(), vcost.ravel(), np.array(sorted(tree)), dst, NY, NX, 110.0 if w_of(net) >= 1 else 35.0)
        if path[0] < 0: return None, net
        i = own[path[0] % N]; left.discard(i)
        pts = [(u//N, (u % N) % NX*G, (u % N)//NX*G) for u in path]
        for (l0, x0, y0), (l1, x1, y1) in zip(pts, pts[1:]):
            if l0 != l1: vias.append((x0, y0))
        run = [pts[0]]
        for a, b_, c in zip(pts, pts[1:], pts[2:]+[None]):
            if c is None or a[0] != b_[0] or c[0] != b_[0] or (b_[1]-a[1], b_[2]-a[2]) != (c[1]-b_[1], c[2]-b_[2]):
                if run[-1][0] == b_[0] and run[-1] != b_: segs.append((b_[0], *run[-1][1:], *b_[1:]))
                run = [b_]
        for u in path: tree.add(u)
        for v in path: 
            pass
        for q_ in (path[0], path[-1]):   # tie the track end to the pad centre
            for j in ids:
                p = pads[j]; x, y = (q_ % N) % NX*G, (q_ % N)//NX*G
                if math.hypot(x-p[3], y-p[4]) <= min(p[5], p[6]) and (x, y) != (p[3], p[4]): segs.append((q_//N, x, y, p[3], p[4]))
        for c in cells(i): tree |= {int(c), int(c)+N}
        arr = np.array(path); cc = arr % N; ll = arr//N
        for n, m in oth.items():
            if m[ll, cc//NX, cc % NX].any(): hurt.add(n)
        for x, y in vias:
            for n, m in ov.items():
                if m[:, round(y/G), round(x/G)].any(): hurt.add(n)
    return (segs, vias), hurt
def dist(net): ps = [pads[i] for i in nets[net]]; return max(p[3] for p in ps)-min(p[3] for p in ps)+max(p[4] for p in ps)-min(p[4] for p in ps)
def run(seed):
    routes.clear(); hist.clear(); random.seed(seed)
    first = ["/RS485_A", "/RS485_B"]; jit = {n: random.uniform(0.6, 1.4) if seed else 1 for n in nets}
    queue = first+sorted((n for n in nets if n not in first), key=lambda n: (-(w_of(n) >= 1), dist(n)*jit[n]))
    tries = defaultdict(int); steps = 0
    while queue and steps < 400:
        net = queue.pop(0); steps += 1; tries[net] += 1; r, hurt = route(net, tries[net])
        if r is None: print("IMPOSSIBLE", net); return None
        routes[net] = r
        for n in hurt:
            if n in routes: del routes[n]; hist[n] += 12; queue.append(n)
    if queue: return None
    L = sum(math.hypot(s[3]-s[1], s[4]-s[2]) for r in routes.values() for s in r[0]); v = sum(len(r[1]) for r in routes.values()); pv = sum(len(r[1]) for n, r in routes.items() if w_of(n) >= 1)
    print("seed", seed, "steps", steps, "length", round(L), "vias", v, "supply vias", pv, flush=True); return L+12*v+60*pv, dict(routes)
best = min((r for r in (run(s) for s in (map(int, sys.argv[3].split(',')) if len(sys.argv) > 3 else range(12))) if r), key=lambda r: r[0]); routes = best[1]
# ground stitching vias wherever both pours are free
free = ~hard("GND", VR+0.15, True)
for m in others("GND", VR+0.1).values(): free &= ~m.any(0)
for n, (segs, vias) in routes.items():
    if real(n) == "GND":
        bad = np.zeros((NY, NX), bool)
        for x, y in vias: near_seg(bad, x, y, x, y, 2*VD+0.4)
        free &= ~bad
stitch = []; cand = np.argwhere(free)
for D in (10.0, 6.5):
    for y, x in cand[np.lexsort((cand[:, 1] % 8, cand[:, 0] % 8))]:
        X, Y = x*G, y*G
        if all((X-a)**2+(Y-b)**2 >= D*D for a, b in stitch): stitch.append((float(X), float(Y)))
print("stitching vias", len(stitch))
json.dump({"stitch": stitch, "routes": routes, "width": {n: w_of(n) for n in routes}, "via": {n: [2*vr_of(n), 0.8 if w_of(n) >= 1 else 0.4] for n in routes}}, open(sys.argv[2], "w"))
