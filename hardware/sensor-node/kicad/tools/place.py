"""Place parts. Run with KiCad's python: place.py net.xml kicad_dir kicad_share out.kicad_pcb geom.json"""
import json, sys, xml.etree.ElementTree as ET
from pathlib import Path
import pcbnew as pn
net_xml, KD, SHARE, OUTP, GEOM = sys.argv[1:6]
KD = Path(KD); SHARE = Path(SHARE)
MM = pn.FromMM; V = lambda x, y: pn.VECTOR2I(MM(x), MM(y))
W, H = 100.0, 100.0; OX, OY = 50.0, 40.0   # board origin on the sheet
root = ET.parse(net_xml).getroot()
b = pn.CreateEmptyBoard()
ds = b.GetDesignSettings()
ds.m_MinClearance = MM(0.2); ds.m_TrackMinWidth = MM(0.25); ds.m_ViasMinSize = MM(0.6); ds.m_MinThroughDrill = MM(0.3); ds.m_CopperEdgeClearance = MM(0.5); ds.m_MinResolvedSpokes = 1

nets = {}
pin_net = {}
for n in root.iter("net"):
    ni = pn.NETINFO_ITEM(b, n.get("name")); b.Add(ni); nets[n.get("name")] = ni
    for nd in n.iter("node"): pin_net[(nd.get("ref"), nd.get("pin"))] = ni
F = {}
for c in root.iter("comp"):
    ref, val, fpid = c.get("ref"), c.findtext("value"), c.findtext("footprint")
    if not fpid: raise SystemExit(f"no footprint {ref}")
    lib, name = fpid.split(":")
    d = KD/"carrier-v1.pretty" if lib == "carrier-v1" else SHARE/"footprints"/f"{lib}.pretty"
    fp = pn.FootprintLoad(str(d), name); fp.SetFPID(pn.LIB_ID(lib, name)); fp.SetReference(ref); fp.SetValue(val)
    sp = c.find("sheetpath").get("tstamps"); fp.SetPath(pn.KIID_PATH(sp + c.findtext("tstamps")))
    for p in fp.Pads():
        ni = pin_net.get((ref, p.GetNumber()))
        if ni: p.SetNet(ni)
    for fld in c.iter("field"):
        if fld.get("name") == "Fit" and fld.text: fp.SetField("Fit", fld.text); fp.GetField("Fit").SetVisible(False)
    if ref[:2] in ("LK", "TP"): fp.SetExcludedFromBOM(True)
    b.Add(fp); F[ref] = fp

def crt(fp):
    xs, ys = [], []
    for g in fp.GraphicalItems():
        if g.GetLayer() == pn.F_CrtYd:
            bb = g.GetBoundingBox(); w = g.GetWidth()
            xs += [bb.GetLeft()+w/2, bb.GetRight()-w/2]; ys += [bb.GetTop()+w/2, bb.GetBottom()-w/2]
    return [pn.ToMM(int(v)) for v in (min(xs), min(ys), max(xs), max(ys))]
boxes = {}
def put(ref, left, top, rot=0):
    """Place so that the courtyard's top-left corner is at (left, top), board coordinates."""
    fp = F[ref]; fp.SetPosition(V(0, 0)); fp.SetOrientationDegrees(rot); x0, y0, x1, y1 = crt(fp)
    fp.SetPosition(V(OX+left-x0, OY+top-y0)); boxes[ref] = (left, top, left+x1-x0, top+y1-y0); return boxes[ref]
def col(refs, left, top, rot=0, gap=0.25):
    for r in refs: top = put(r, left, top, rot)[3]+gap
    return top
def row(refs, left, top, rot=0, gap=0.25):
    for r in refs: left = put(r, left, top, rot)[2]+gap
    return left

exec(open(Path(__file__).with_name("placement.py"), encoding="utf-8").read())

missing = sorted(set(F) - set(boxes)); print("NOT PLACED:", missing)
for i, r_ in enumerate(missing): put(r_, 110 + (i % 4)*16, (i//4)*9)
bad = []
L = sorted(boxes.items())
for i, (r, a) in enumerate(L):
    if r not in missing and (a[0] < -0.01 or a[1] < -0.01 or a[2] > W+.01 or a[3] > H+.01): bad.append((r, "outside", a))
    for s, c in L[i+1:]:
        if UNDER.get(r) == s or UNDER.get(s) == r: continue
        if min(a[2], c[2])-max(a[0], c[0]) > 0.01 and min(a[3], c[3])-max(a[1], c[1]) > 0.01: bad.append((r, s))
print("placement problems:", bad)
area = sum((c[2]-c[0])*(c[3]-c[1]) for r_, c in boxes.items() if r_ not in UNDER and r_[0] != "H")
print(f"courtyard area outside modules {area:.0f} mm2 of {W*H:.0f} = {100*area/(W*H):.0f} %")

# outline, rounded corners
def seg(x0, y0, x1, y1, layer=pn.Edge_Cuts, w=0.1):
    s = pn.PCB_SHAPE(b, pn.SHAPE_T_SEGMENT); s.SetStart(V(OX+x0, OY+y0)); s.SetEnd(V(OX+x1, OY+y1)); s.SetLayer(layer); s.SetWidth(MM(w)); b.Add(s)
def arc(cx, cy, sx, sy):
    s = pn.PCB_SHAPE(b, pn.SHAPE_T_ARC); s.SetLayer(pn.Edge_Cuts); s.SetWidth(MM(0.1)); s.SetCenter(V(OX+cx, OY+cy)); s.SetStart(V(OX+sx, OY+sy)); s.SetArcAngleAndEnd(pn.EDA_ANGLE(90, pn.DEGREES_T)); b.Add(s)
r = 3
seg(r, 0, W-r, 0); seg(W, r, W, H-r); seg(W-r, H, r, H); seg(0, H-r, 0, r)
arc(r, r, 0, r); arc(W-r, r, W-r, 0); arc(W-r, H-r, W, H-r); arc(r, H-r, r, H)

def text(s, x, y, size=1.0, a=0, layer=pn.F_SilkS, bold=False):
    t = pn.PCB_TEXT(b); t.SetText(s); t.SetPosition(V(OX+x, OY+y)); t.SetLayer(layer); t.SetTextSize(V(size, size)); t.SetTextThickness(MM(size*(0.2 if bold else 0.15))); t.SetTextAngleDegrees(a); t.SetMirrored(layer == pn.B_SilkS); b.Add(t); return t
def local(ref, lx, ly):
    fp = F[ref]; import math
    a = math.radians(fp.GetOrientationDegrees()); p = fp.GetPosition()
    return pn.ToMM(p.x)-OX+lx*math.cos(a)+ly*math.sin(a), pn.ToMM(p.y)-OY-lx*math.sin(a)+ly*math.cos(a)
for ref, (title, names) in CONN.items():
    k = len(names); a = F[ref].GetOrientationDegrees() % 180
    for i, nm in enumerate(names): text(nm, *local(ref, -(k-1)*1.27+2.54*i, -1.95), 0.6, a)
    F[ref].Reference().SetVisible(False); text(f"{ref} {title}", *local(ref, 0, -3.15), 0.7, a, bold=True)
for ref, fp in F.items():
    if ref[0] == "R":   # reference and value on the resistor body
        long = "P12.70" in str(fp.GetFPID().GetUniStringLibItemName()); m = 6.35 if long else 5.08
        a = fp.GetOrientationDegrees() % 180; v = fp.GetValue(); s = f"{ref} {v}" if len(v) <= 5 or long else ref
        fp.Reference().SetVisible(False); text(s, *local(ref, m, 0), 0.8, a)
for ref in HIDE: F[ref].Reference().SetVisible(False)
for t in TEXTS: text(*t[:4], **(t[4] if len(t) > 4 else {}))

g = {"W": W, "H": H, "pads": [], "holes": []}
for ref, fp in F.items():
    for p in fp.Pads():
        c = p.GetPosition(); x, y = pn.ToMM(c.x)-OX, pn.ToMM(c.y)-OY
        if p.GetAttribute() == pn.PAD_ATTRIB_NPTH: g["holes"].append([x, y, pn.ToMM(p.GetDrillSize().x)/2]); continue
        s = p.GetSize(); sx, sy = pn.ToMM(s.x), pn.ToMM(s.y)
        if F[ref].GetOrientationDegrees() % 180 == 90: sx, sy = sy, sx
        g["pads"].append([ref, p.GetNumber(), p.GetNetname(), x, y, sx/2, sy/2, p.GetShape() == pn.PAD_SHAPE_CIRCLE])
e = local("U1", -19, -38) + local("U1", 19, -28.2); g["keepout"] = [min(e[0], e[2]), min(e[1], e[3]), max(e[0], e[2]), max(e[1], e[3])]
Path(GEOM).write_text(json.dumps(g)); pn.SaveBoard(OUTP, b); o = Path(OUTP); o.write_text(o.read_text(encoding='utf-8').replace('(paper "A4")', '(paper "A3")'), encoding='utf-8')
print("board", W, H, "parts", len(F))
