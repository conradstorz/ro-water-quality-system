# Board coordinates in mm, origin at the top-left corner, 100 x 100. Executed inside place.py.
import math
UNDER = {}   # part -> socketed module it sits under (low parts only)
def at(ref, host, lx, ly, rot=90):
    """Centre a low part at host-local (lx, ly), under a socketed module."""
    fp = F[ref]; fp.SetOrientationDegrees(rot); fp.SetPosition(V(0, 0)); x0, y0, x1, y1 = crt(fp)
    cx, cy = local(host, lx, ly); fp.SetPosition(V(OX+cx-(x0+x1)/2, OY+cy-(y0+y1)/2))
    boxes[ref] = (cx-(x1-x0)/2, cy-(y1-y0)/2, cx+(x1-x0)/2, cy+(y1-y0)/2); UNDER[ref] = host
def local(ref, lx, ly):
    fp = F[ref]; a = math.radians(fp.GetOrientationDegrees()); p = fp.GetPosition()
    return pn.ToMM(p.x)-OX+lx*math.cos(a)+ly*math.sin(a), pn.ToMM(p.y)-OY-lx*math.sin(a)+ly*math.cos(a)
def hole(ref, x, y):
    F[ref].SetPosition(V(OX+x, OY+y)); c = crt(F[ref]); boxes[ref] = (c[0]-OX, c[1]-OY, c[2]-OX, c[3]-OY)
for ref, x, y in (("H1", 4, 4), ("H2", W-4, 4), ("H3", 4, H-4), ("H4", W-4, H-4)): hole(ref, x, y)

# ESP32, antenna at the top edge
put("U1", 33.5, 0)
# edges: left = trunk, 24 V in and 24 V to buck, right = flow, pressure and EC, bottom = buttons, load cells, LCD, 1-Wire, thermistors, top right = 5 V from buck
col(["J2", "J3"], 0.2, 8.2, 270, 0.3)
put("J1", 0.2, 56.5, 270); put("J4", 0.2, 76, 270)
put("J5", 77.5, 0.2, 180)
col(["J6", "J7", "J13", "J8", "J9"], W-8.1, 8.0, 90, 0.2)
put("J16", 8.3, H-8.1); put("J17", 31.2, H-8.1); row(["J14", "J15"], 42.6, H-8.1, 0, 0.3); row(["J10", "J11", "J12"], 62.4, H-8.1, 0, 0.3)

# left column: RS485 module (bias and RX parts under it), then power, then radar
put("U2", 10.4, 9, 90)
for i, r in enumerate(["R3", "R4", "R5", "R7"]): at(r, "U2", 0, -5.1+3.4*i, 90)
put("C1", 27.5, 8.2)
put("U6", 11.0, 50.8)
put("JP1", 28.6, 43)
put("F1", 11.0, 67.6)
put("U8", 10.5, 71.8)
# under the ESP32: GPIO resistors, columns at local x, rows at local y
cols = [-9.6, -6.0, -2.4, 1.2, 4.8, 8.4]
under = [["R27", "R28", "R29", "R30", "R33", "R26"], ["R9", "R10", "R12", "R13", "R6", None], ["R1", "R2", "R31", "R32", None, None]]
for j, rowl in enumerate(under):
    for i, r in enumerate(rowl):
        if r: at(r, "U1", cols[i], -18+14*j, 90)
# below the USB end: load-cell amplifier (low parts only here)
put("U7", 33.6, 66.3)
# right side: 12 V regulator and node-ID links at the top
put("U9", 66, 13.5); put("C2", 62.8, 19.6); put("C3", 70.2, 19.6)
col(["LK0", "LK1", "LK2", "LK3"], 80.5, 10.4, 0, 0.2)
# flow pull-ups, pressure loop, EC dividers
col(["R8", "R11"], 62.5, 23.5, 0, 0.3)
col(["R23", "R24", "R25"], 62.5, 31, 0, 0.3); put("C4", 76, 35.5)
col(["R14", "R15", "R16", "R17"], 62.5, 42.5, 0, 0.3)
put("U5", 75.5, 40.5)
# ADCs upright, then thermistor references above J10-J12
put("U3", 69, 57.5); put("U4", 69, 67)
col(["R18", "R19", "R20"], 68.6, 76.6, 0, 0.3); col(["R21", "R22"], 81.4, 76.6, 0, 0.3)
for i, r in enumerate(["TP1", "TP2", "TP3", "TP4", "TP5", "TP6"]): put(r, 62.6+3.1*(i % 2), 56.9+3.05*(i//2))

CONN = {
 "J1": ("24V ONLY", ["+", "-"]), "J2": ("RO BUS 24V IN", ["24V", "GND", "A", "B", "SHLD"]), "J3": ("RO BUS 24V OUT", ["24V", "GND", "A", "B", "SHLD"]),
 "J4": ("24V TO BUCK", ["24V", "GND"]), "J5": ("5V FROM BUCK", ["5V", "GND"]),
 "J6": ("PERM FLOW", ["12V", "SIG", "GND"]), "J7": ("CONC FLOW", ["12V", "SIG", "GND"]), "J8": ("FEED EC", ["5V", "SIG", "GND"]), "J9": ("PERM EC", ["5V", "SIG", "GND"]),
 "J10": ("FEED T", ["T+", "GND"]), "J11": ("PERM T", ["T+", "GND"]), "J12": ("CONC T", ["T+", "GND"]), "J13": ("PRESS", ["P+", "P-"]),
 "J14": ("LCD", ["GND", "5V", "SDA", "SCL"]), "J15": ("1-WIRE", ["3V3", "DATA", "GND"]), "J16": ("BUTTONS", ["NEXT", "HOLD", "GND"]),
 "J17": ("LOAD CELLS", ["E+", "E-", "A-", "A+"])}
HIDE = ["H1", "H2", "H3", "H4", "F1", "C1", "C2", "C3", "C4", "JP1", "LK0", "LK1", "LK2", "LK3", "U1", "U2", "U3", "U4", "U5", "U6", "U7", "U8", "U9"] + [f"TP{i}" for i in range(1, 7)]
def mid(r): c = boxes[r]; return (c[0]+c[2])/2, (c[1]+c[3])/2
BK = dict(layer=pn.B_SilkS); BB = dict(layer=pn.B_SilkS, bold=True)
TEXTS = [*[(f"ID{i}", 79.2, mid(f"LK{i}")[1], 0.7) for i in range(4)],
 # back: notes that do not fit on the front; the title block sits in the antenna's copper keep-out
 ("RO SENSOR NODE CARRIER V1", 47.5, 1.9, 1.1, BB), ("PROOF OF CONCEPT - NO FAULT PROTECTION", 47.5, 3.7, 0.8, BK),
 ("24V ONLY - ONE SUPPLY - CHECK POLARITY", 47.5, 5.2, 0.8, BB), ("FIT U6 OR J4/J5 - NOT BOTH", 47.5, 6.6, 0.8, BB),
 ("RO BUS IS NOT ETHERNET", 40, 85.0, 0.8, BB), ("R3 R4: ONE BOARD ONLY, AT A TRUNK END", 40, 86.15, 0.8, BK),
 ("R1 R2: EMPTY ON RO SKID NODE", 40, 87.3, 0.8, BK), ("NODE ID LINKS: SKID ID0, TANK ID1", 40, 88.45, 0.8, BK),
 ("PARTS UNDER U1 AND U2: SOLDER FIRST, LAY FLAT", 40, 89.6, 0.8, BK), ("R23: RAISE OFF THE BOARD. U9: ROOM FOR A HEATSINK", 40, 90.75, 0.8, BK),
 # values for parts whose references are hidden
 ("C1 22u 10V", mid("C1")[0], boxes["C1"][1]-0.7, 0.7), ("JP1 USB", mid("JP1")[0], boxes["JP1"][3]+0.6, 0.7), ("F1 1A FAST", *mid("F1"), 0.7),
 ("U9 L7812", mid("U9")[0], boxes["U9"][1]-0.7, 0.8), ("C2 .33u", mid("C2")[0], boxes["C2"][3]+0.4, 0.6), ("C3 .1u", mid("C3")[0], boxes["C3"][3]+0.4, 0.6),
 ("C4 .1u", boxes["C4"][2]+2.5, mid("C4")[1], 0.7),
 ("TEST POINTS, RIGHT OF U1:", 47.5, 54.2, 0.7, BK), ("TP1 24V  TP2 12V", 47.5, 55.6, 0.7, BK), ("TP3 5V  TP4 3V3", 47.5, 57.0, 0.7, BK), ("TP5 GND  TP6 IO2", 47.5, 58.4, 0.7, BK)]
