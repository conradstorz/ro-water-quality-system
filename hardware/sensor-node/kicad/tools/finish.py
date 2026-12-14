import json, sys
import pcbnew as pn
src, tr, out = sys.argv[1:4]; OX, OY = 50.0, 40.0
b = pn.LoadBoard(src); T = json.load(open(tr)); g = json.load(open(sys.argv[4])); V = lambda x, y: pn.VECTOR2I(pn.FromMM(OX+x), pn.FromMM(OY+y))
code = b.GetNetsByName()
for N_, (segs, vias) in T["routes"].items():
    n = N_.split("#")[0]
    for l, x0, y0, x1, y1 in segs:
        t = pn.PCB_TRACK(b); t.SetStart(V(x0, y0)); t.SetEnd(V(x1, y1)); t.SetLayer([pn.F_Cu, pn.B_Cu][l]); t.SetWidth(pn.FromMM(T["width"][N_])); t.SetNet(code[n]); b.Add(t)
    for x, y in {tuple(v) for v in vias}:
        v = pn.PCB_VIA(b); v.SetPosition(V(x, y)); v.SetWidth(pn.FromMM(T["via"][N_][0])); v.SetDrill(pn.FromMM(T["via"][N_][1])); v.SetNet(code[n]); b.Add(v)
for x, y in T["stitch"]:
    v = pn.PCB_VIA(b); v.SetPosition(V(x, y)); v.SetWidth(pn.FromMM(0.9)); v.SetDrill(pn.FromMM(0.4)); v.SetNet(code["GND"]); b.Add(v)
W, H = g["W"], g["H"]
_ = (g["W"], g["H"])
for lay in (pn.F_Cu, pn.B_Cu):
    z = pn.ZONE(b); z.SetLayer(lay); z.SetNet(code["GND"]); z.SetZoneName("GND_"+("F" if lay == pn.F_Cu else "B")); o = z.Outline(); o.NewOutline()
    for x, y in ((.6, .6), (W-.6, .6), (W-.6, H-.6), (.6, H-.6)): p = V(x, y); o.Append(p.x, p.y)
    z.SetLocalClearance(pn.FromMM(0.3)); z.SetMinThickness(pn.FromMM(0.3)); z.SetThermalReliefGap(pn.FromMM(0.35)); z.SetThermalReliefSpokeWidth(pn.FromMM(0.6)); z.SetPadConnection(pn.ZONE_CONNECTION_THERMAL); b.Add(z)
next(p for p in b.FindFootprintByReference("LK2").Pads() if p.GetNumber() == "2").SetLocalZoneConnection(pn.ZONE_CONNECTION_NONE)   # grounded by its own track
pn.ZONE_FILLER(b).Fill(b.Zones()); pn.SaveBoard(out, b)
