import re, sys, uuid
from pathlib import Path
LIB = Path(sys.argv[1]); OUT = Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True)
NAME = "carrier-v1"; G = 1.27
NS = uuid.UUID("7f0c1d52-3a51-4f5c-9d0e-5b1e6c0a1200"); n = 0
def uid():
    global n; n += 1; return str(uuid.uuid5(NS, str(n)))
ROOT = uid()
f = lambda v: (f"{v:.4f}".rstrip("0").rstrip(".") if abs(v) > 1e-9 else "0")
def q(s): return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
FONT = "(effects (font (size 1.27 1.27)))"
def prop(name, val, x, y, ang=0, hide=False, just=None, size=1.27):
    h = "(hide yes) " if hide else ""; j = f" (justify {just})" if just else ""
    return f'(property {q(name)} {q(val)} (at {f(x)} {f(y)} {ang}) {h}(effects (font (size {size} {size})){j}))'

# ---------- library symbols ----------
def stock(lib, name):
    t = (LIB/"symbols"/f"{lib}.kicad_sym").read_text(encoding="utf-8")
    s = re.search(rf'^\t\(symbol "{re.escape(name)}"\n.*?^\t\)$', t, re.S | re.M).group(0)
    e = re.search(r'\(extends "([^"]+)"\)', s)
    if e:
        base = stock(lib, e.group(1)); pr = r'^\t\t\(property "([^"]+)".*?^\t\t\)$'
        mine = {m.group(1): m.group(0) for m in re.finditer(pr, s, re.S | re.M)}
        base = re.sub(pr, lambda m: mine.get(m.group(1), m.group(0)), base, flags=re.S | re.M)
        s = base.replace(f'(symbol "{e.group(1)}', f'(symbol "{name}')
    return s
def pins_of(s):
    r = {}
    for m in re.finditer(r'\(pin \w+ \w+\s*\(at (\S+) (\S+) (\S+)\).*?\(number "([^"]+)"', s, re.S):
        r[m.group(4)] = (float(m.group(1)), float(m.group(2)))
    return r
SYMS, PINS, CUSTOM = {}, {}, {}
def use(lib_id):
    if lib_id not in SYMS:
        lib, nm = lib_id.split(":")
        s = CUSTOM[nm] if lib == NAME else stock(lib, nm)
        SYMS[lib_id] = s.replace(f'(symbol "{nm}"', f'(symbol "{lib_id}"', 1); PINS[lib_id] = pins_of(s)
def box(name, left, right, w, desc, ref="U"):
    """left/right: lists of (number, name, type). w is the half-width in grid units."""
    rows = max(len(left), len(right)); h = (rows+1)*G; W = w*G; top = (rows-1)*G
    o = [f'(symbol "{name}" (pin_names (offset 0.762)) (exclude_from_sim no) (in_bom yes) (on_board yes)',
         prop("Reference", ref, -W, h+1.27, just="left"), prop("Value", name, -W, -h-1.27, just="left"),
         prop("Footprint", "", 0, 0, hide=True), prop("Datasheet", "", 0, 0, hide=True), prop("Description", desc, 0, 0, hide=True),
         f'(symbol "{name}_0_1" (rectangle (start {f(-W)} {f(h)}) (end {f(W)} {f(-h)}) (stroke (width 0.254) (type default)) (fill (type background))))',
         f'(symbol "{name}_1_1"']
    for side, lst in ((-1, left), (1, right)):
        for i, p in enumerate(lst):
            o.append(f'(pin {p[2]} line (at {f(side*(W+2.54))} {f(top-i*2.54)} {0 if side<0 else 180}) (length 2.54) (name {q(p[1])} {FONT}) (number {q(p[0])} {FONT}))')
    CUSTOM[name] = "\n".join(o) + "\n) (embedded_fonts no))"
P, I, B, O, PW = "passive", "input", "bidirectional", "output", "power_in"
rowA = "3V3 3V3 RST 4 5 6 7 15 16 17 18 8 3 46 9 10 11 12 13 14 5Vin GND".split()
rowB = "GND TX RX 1 2 42 41 40 39 38 37 36 35 0 45 48 47 21 20 19 GND GND".split()
ty = lambda s: PW if s in ("3V3", "5Vin", "GND") else B
io = lambda s: "IO"+s if s.isdigit() else s
box("ESP32-S3_N16R8_V1.4", [(str(i+1), io(s), ty(s)) for i, s in enumerate(rowA)],
    [(str(i+23), io(s), ty(s)) for i, s in enumerate(rowB)], 10, "Owner's ESP32-S3 2025-V1.4 board, rows 25.4 mm apart")
box("RS485_MAX3485", [("1","RO",O),("2","RE",I),("3","DE",I),("4","DI",I)], [("5","VCC",PW),("6","B",B),("7","A",B),("8","GND",PW)], 7, "Red MAX3485 module, 3.3 V only")
box("ADS1115_Module", [("1","VDD",PW),("2","GND",PW),("3","SCL",I),("4","SDA",B),("5","ADDR",I),("6","ALRT",P)], [("7","A0",P),("8","A1",P),("9","A2",P),("10","A3",P)], 7, "Blue ADS1115 module, 10k pull-ups on board")
ls = ["{}1","{}2","{}","GND","{}3","{}4"]
box("LevelShifter_4ch", [(str(i+1), s.format("LV"), PW if i in (2,3) else B) for i, s in enumerate(ls)], [(str(i+7), s.format("HV"), PW if i in (2,3) else B) for i, s in enumerate(ls)], 7, "Small 4-channel LV/HV level shifter, not TXB0108")
box("Buck_5V_small", [("2","VIN+",PW),("1","VIN-",PW)], [("4","VOUT+",P),("3","VOUT-",P)], 7, "Small fixed 5 V buck, optional")
box("HX711_Module_Green", [(str(i+1), s, P) for i, s in enumerate(["E+", "E-", "A-", "A+", "B-", "B+"])], [("7","GND",PW),("8","DT",O),("9","SCK",I),("10","VCC",PW)], 7, "Owner's green HX711 board, single VCC")
box("HLK-LD2410C", [("1","TX",O),("2","RX",I),("3","OUT",O)], [("4","GND",PW),("5","VCC",PW)], 7, "Hi-Link LD2410C 24 GHz presence radar")
def conn(name, names): box(name, [], [(str(i+1), s, P) for i, s in enumerate(names)], 5, "Pin header for the soldered harness, 2.54 mm pitch", "J")
CUSTOM["WireLink"] = f'''(symbol "WireLink" (pin_numbers (hide yes)) (pin_names (hide yes)) (exclude_from_sim no) (in_bom no) (on_board yes)
{prop("Reference","LK",1.5,0.8,just="left")} {prop("Value","WireLink",1.5,-1.2,just="left")} {prop("Footprint","",0,0,hide=True)} {prop("Datasheet","",0,0,hide=True)} {prop("Description","Optional soldered wire link",0,0,hide=True)}
(symbol "WireLink_0_1" (circle (center 0 1.27) (radius 0.4) (stroke (width 0.2) (type default)) (fill (type none))) (circle (center 0 -1.27) (radius 0.4) (stroke (width 0.2) (type default)) (fill (type none))) (polyline (pts (xy 0 0.87) (xy 0 -0.87)) (stroke (width 0.2) (type dash)) (fill (type none))))
(symbol "WireLink_1_1" (pin passive line (at 0 3.81 270) (length 2.14) (name "1" {FONT}) (number "1" {FONT})) (pin passive line (at 0 -3.81 90) (length 2.14) (name "2" {FONT}) (number "2" {FONT}))) (embedded_fonts no))'''

# ---------- sheet ----------
items, used, pwrn, flgn = [], set(), 0, 0
def rot(px, py, a):
    for _ in range(a//90): px, py = -py, px
    return px, py
def sym(lib_id, ref, val, x, y, a=0, fp="", rf=None, vf=None, fit=None, bom=True):
    """x, y in grid units. rf/vf: field offsets (dx, dy, justify) in grid units."""
    use(lib_id); assert ref not in used, ref; used.add(ref); X, Y = x*G, y*G
    fa = 90 if a in (90, 270) else 0
    rf = rf or (1.5, -0.8, "left"); vf = vf or (1.5, 0.8, "left"); power = ref[0] == "#"
    ps = [prop("Reference", ref, X+rf[0]*G, Y+rf[1]*G, fa, power, rf[2]), prop("Value", val, X+vf[0]*G, Y+vf[1]*G, fa, False, vf[2]),
          prop("Footprint", fp, X, Y, 0, True), prop("Datasheet", "", X, Y, 0, True), prop("Description", "", X, Y, 0, True)]
    if fit: ps.append(prop("Fit", fit, X, Y, 0, True))
    pn = "".join(f'(pin {q(k)} (uuid "{uid()}"))' for k in PINS[lib_id])
    items.append(f'(symbol (lib_id {q(lib_id)}) (at {f(X)} {f(Y)} {a}) (unit 1) (exclude_from_sim no) (in_bom {"yes" if bom and not power else "no"}) (on_board yes) (dnp no) (uuid "{uid()}")\n  ' + "\n  ".join(ps) + f'\n  {pn}\n  (instances (project "{NAME}" (path "/{ROOT}" (reference {q(ref)}) (unit 1)))))')
    r = {}
    for k, (px, py) in PINS[lib_id].items():
        rx, ry = rot(px, py, a); r[k] = (round(x+rx/G), round(y-ry/G))
    return r
def wire(*pts):
    for a, b in zip(pts, pts[1:]):
        if a != b: items.append(f'(wire (pts (xy {f(a[0]*G)} {f(a[1]*G)}) (xy {f(b[0]*G)} {f(b[1]*G)})) (stroke (width 0) (type default)) (uuid "{uid()}"))')
def junc(p): items.append(f'(junction (at {f(p[0]*G)} {f(p[1]*G)}) (diameter 0) (color 0 0 0 0) (uuid "{uid()}"))')
def label(name, p, d="r"):
    a, j = {"r": (0, "left bottom"), "l": (180, "right bottom"), "u": (90, "left bottom"), "d": (270, "right bottom")}[d]
    items.append(f'(label {q(name)} (at {f(p[0]*G)} {f(p[1]*G)} {a}) (effects (font (size 1.27 1.27)) (justify {j})) (uuid "{uid()}"))')
def nc(p): items.append(f'(no_connect (at {f(p[0]*G)} {f(p[1]*G)}) (uuid "{uid()}"))')
def pwr(net, p, d=None):
    global pwrn; pwrn += 1; gnd = net == "GND"; d = d or ("d" if gnd else "u")
    a = {"u": 0, "l": 90, "d": 180, "r": 270}[d]; a = (a+180) % 360 if gnd else a
    vf = {"u": (0, -2.8, None), "d": (0, 3, None), "l": (-3, 0, "right"), "r": (3, 0, "left")}[d]
    if a == 90: vf = (vf[0], vf[1], {"left": "right", "right": "left"}[vf[2]])
    sym("power:"+net, f"#PWR{pwrn:03d}", net, *p, a, vf=vf)
def flag(p, d=0):
    global flgn; flgn += 1; sym("power:PWR_FLAG", f"#FLG{flgn:02d}", "PWR_FLAG", *p, d, vf=(0, -3 if d == 0 else 3, None))
def text(s, x, y, size=1.5, bold=False):
    b = " (bold yes)" if bold else ""
    items.append(f'(text {q(s)} (exclude_from_sim no) (at {f(x*G)} {f(y*G)} 0) (effects (font (size {size} {size}){b}) (justify left top)) (uuid "{uid()}"))')
def frame(title, x, y, w, h, note=None):
    items.append(f'(rectangle (start {f(x*G)} {f(y*G)}) (end {f((x+w)*G)} {f((y+h)*G)}) (stroke (width 0.2) (type dash)) (fill (type none)) (uuid "{uid()}"))')
    text(title, x+1, y+1, 2, True)
    if note: text(note, x+1, y+3.4, 1.27)
R7 = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal"
R5W = "Resistor_THT:R_Axial_DIN0309_L9.0mm_D3.2mm_P12.70mm_Horizontal"
CD = "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm"
rn = 4
def R(val, x, y, horiz=False, ref=None, fp=R7, fit=None):
    """Vertical: pins (x, y-3), (x, y+3). Horizontal: (x-3, y), (x+3, y)."""
    global rn
    if not ref: rn += 1; ref = f"R{rn}"
    kw = dict(rf=(-0.4, -1.7, "left"), vf=(0.4, -1.7, "right")) if horiz else {}
    return sym("Device:R", ref, val, x, y, 90 if horiz else 0, fp, fit=fit, **kw)
def hook(p, net, side, stub=2):
    """Short stub from a module or connector pin, then a label, power symbol or no-connect."""
    s = -1 if side == "l" else 1
    if net is None: return nc(p)
    if not (net == "GND" or net[0] == "+"): s *= stub/2
    e = (round(p[0]+2*s), p[1]); wire(p, e)
    if net == "GND" or net[0] == "+": pwr(net, e, side)
    else: label(net, e, side)
def J(ref, val, names, x, y, nets=None, fit=None, stub=2):
    nm = "Harness_" + "_".join(s.replace("+", "p").replace("-", "n").replace(" ", "_") for s in names)
    if nm not in CUSTOM: conn(nm, names)
    h = len(names)+1
    p = sym(f"{NAME}:{nm}", ref, val, x, y, 0, f"{NAME}:Harness_1x{len(names):02d}_P2.54mm", rf=(-5, -h-1, "left"), vf=(-5, h+1, "left"), fit=fit)
    for i, t in enumerate(nets or []): hook(p[str(i+1)], t, "r", stub)
    return p
def cap(ref, val, p, pol=False, fp=CD):
    """Capacitor hanging from node p down to GND."""
    sym("Device:C_Polarized" if pol else "Device:C", ref, val, p[0], p[1]+3, 0, fp, rf=(1.8, -1.5, "left"), vf=(1.8, 1.5, "left")); pwr("GND", (p[0], p[1]+6))

# U1
frame("ESP32-S3 board", 8, 8, 78, 66, "On two 1x22 sockets, 25.4 mm apart. Pull JP1 before connecting USB without the 24 V trunk.")
NET = {"3V3": "+3V3", "GND": "GND", "5Vin": "5V_ESP", "1": "PRESSURE_ADC", "2": "RADAR_OUT", "4": "NODE_ID_0", "5": "NODE_ID_1", "6": "NODE_ID_2", "7": "NODE_ID_3",
 "8": "I2C_SDA", "9": "I2C_SCL", "10": "BTN_NEXT", "11": "HX711_DOUT", "12": "HX711_SCK", "13": "RADAR_RX", "14": "RADAR_TX", "15": "PULSE_PERMEATE",
 "16": "PULSE_CONCENTRATE", "17": "RS485_TX", "18": "RS485_RX", "21": "RS485_DE_RE", "38": "ONEWIRE_DQ", "47": "BTN_HOLD"}
u1 = sym(f"{NAME}:ESP32-S3_N16R8_V1.4", "U1", "ESP32-S3 2025-V1.4", 46, 42, 0, f"{NAME}:ESP32-S3_V1.4_Socket", rf=(-10, -24, "left"), vf=(-10, 24, "left"))
for i, s in enumerate(rowA): hook(u1[str(i+1)], NET.get(s), "l")
for i, s in enumerate(rowB): hook(u1[str(i+23)], NET.get(s), "r")

# Power
frame("24 V input, 5 V source and 12 V", 90, 8, 150, 66, "ONE 24 V SUPPLY ONLY. No reverse-polarity protection: check polarity before connecting.")
j1 = J("J1", "24V IN", ["+", "-"], 98, 22)
a = j1["1"]; wire(a, (118, a[1])); label("24V_IN", (105, a[1]))
sym("Device:Fuse", "F1", "1A fast 3.6x10mm", 121, a[1], 90, "Resistor_THT:R_Axial_DIN0411_L9.9mm_D3.6mm_P15.24mm_Horizontal", rf=(0, -3.2, None), vf=(0, -1.7, None))
e = (136, a[1]); wire((124, a[1]), e); pwr("+24V", e); junc((131, a[1])); wire((131, a[1]), (131, a[1]-2)); flag((131, a[1]-2))
b = j1["2"]; wire(b, (115, b[1]), (115, b[1]+3)); junc((106, b[1])); wire((106, b[1]), (106, b[1]+3)); pwr("GND", (106, b[1]+3)); flag((115, b[1]+3), 180)
J("J4", "24V TO EXTERNAL BUCK", ["24V", "GND"], 98, 40, ["+24V", "GND"])
J("J5", "5V FROM EXTERNAL BUCK", ["5V", "GND"], 98, 54, ["+5V", "GND"])
u6 = sym(f"{NAME}:Buck_5V_small", "U6", "5V buck, 35V in max", 134, 46, 0, f"{NAME}:Buck_5V_Small_9x14mm", rf=(-7, -4, "left"), vf=(-7, 4, "left"), fit="Optional: fit U6 OR wire J4/J5, never both")
hook(u6["2"], "+24V", "l"); hook(u6["1"], "GND", "l"); hook(u6["4"], "+5V", "r"); hook(u6["3"], "GND", "r")
text("5 V SOURCE: FIT U6 OR WIRE J4/J5, NEVER BOTH.\nExternal LM2596 is first choice: set it to 5.22-5.40 V before connecting.\nU6 gives 5.0 V: fit only after the ADR-0012 breadboard test passes at 5.0 V\nand its continuous rating is shown to be at least 1.5 A.", 112, 60, 1.27)
jp = sym("Jumper:Jumper_2_Open", "JP1", "USB jumper", 168, 46, 0, "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical", rf=(0, -3, None), vf=(0, 2, None))
l, r = sorted(jp.values()); s = (l[0]-6, l[1]); wire(s, l); pwr("+5V", s); m = (l[0]-3, l[1]); junc(m); wire(m, (m[0], m[1]+3)); flag((m[0], m[1]+3), 180)
t = (r[0]+6, r[1]); wire(r, t); label("5V_ESP", t); m = (r[0]+3, r[1]); junc(m); wire(m, (m[0], m[1]+3)); flag((m[0], m[1]+3), 180)
u9 = sym("Regulator_Linear:L7812", "U9", "L7812", 166, 22, 0, "Package_TO_SOT_THT:TO-220-3_Vertical", rf=(-4, -3.2, "left"), vf=(0, -3.2, "left"))
vi, gn, vo = u9["1"], u9["2"], u9["3"]
wire(vi, (vi[0]-12, vi[1])); pwr("+24V", (vi[0]-12, vi[1])); junc((vi[0]-9, vi[1])); cap("C2", "0.33uF 50V", (vi[0]-9, vi[1]))
wire(vo, (vo[0]+14, vo[1])); pwr("+12V", (vo[0]+14, vo[1])); junc((vo[0]+4, vo[1])); cap("C3", "0.1uF 50V", (vo[0]+4, vo[1])); pwr("GND", gn)
text("+12V: flow meters only", 174, 14, 1.27)
p = (208, 22); wire(p, (216, 22)); pwr("+3V3", p); cap("C1", "22uF 10V tantalum", p, True, "Capacitor_THT:CP_Radial_Tantal_D5.5mm_P2.50mm"); flag((216, 22))
text("C1 close to the U1 3V3 pin. +3V3 comes\nfrom the U1 board's own regulator.", 204, 33, 1.27)
for i, (t, net) in enumerate([("24V", "+24V"), ("12V", "+12V"), ("5V", "+5V"), ("3V3", "+3V3"), ("GND", "GND"), ("GPIO2", "RADAR_OUT")]):
    x = 194+i*8; q0 = sym("Connector:TestPoint", f"TP{i+1}", t, x, 48, 0, "TestPoint:TestPoint_THTPad_D2.0mm_Drill1.0mm", rf=(0, -5.5, None), vf=(0, -4, None), bom=False)["1"]
    wire(q0, (x, 51)); label(net, (x, 51), "d") if net == "RADAR_OUT" else pwr(net, (x, 51), "d")
for i in range(4): sym("Mechanical:MountingHole", f"H{i+1}", "M3", 196+i*10, 69, 0, "MountingHole:MountingHole_3.2mm_M3", rf=(2, -0.8, "left"), vf=(2, 0.8, "left"), bom=False)

# Trunk and RS485
frame("RS485 and trunk", 8, 78, 112, 56, "Module runs from 3.3 V only. Bias R3, R4: fit on ONE board, at an end of the trunk.\nTerminate with the module's 120_S jumper, only at an end.")
T = ["24V", "GND", "A", "B", "SHIELD"]; TN = ["+24V", "GND", "RS485_A", "RS485_B", "SHIELD"]
J("J2", "RO BUS - 24V, IN", T, 16, 95, TN, stub=8); J("J3", "RO BUS - 24V, OUT", T, 16, 117, TN, stub=8)
text("RJ45 pins: 24V 1+2, GND 7+8, A 4, B 5. Leave 3 and 6 open. SHIELD does not touch GND.", 9, 130, 1.27)
u2 = sym(f"{NAME}:RS485_MAX3485", "U2", "MAX3485 module", 78, 104, 0, f"{NAME}:RS485_MAX3485_Module", rf=(-7, -6, "left"), vf=(-7, 6, "left"))
ro, re_, de, di = (u2[k] for k in "1234")
R("1k", 65, ro[1], True); wire((68, ro[1]), ro); wire((62, ro[1]), (54, ro[1])); label("RS485_RX", (54, ro[1]), "l"); junc((58, ro[1])); R("10k", 58, ro[1]-3); pwr("+3V3", (58, ro[1]-6))
wire(re_, (64, re_[1]), (64, de[1]+4)); wire(de, (64, de[1])); junc((64, de[1])); wire((64, de[1]), (54, de[1])); label("RS485_DE_RE", (54, de[1]), "l")
R("1k", 64, de[1]+7); pwr("GND", (64, de[1]+10)); wire(di, (di[0], di[1]+3)); label("RS485_TX", (di[0], di[1]+3), "d")
hook(u2["5"], "+3V3", "r"); hook(u2["8"], "GND", "r"); hook(u2["6"], "RS485_B", "r", 7); hook(u2["7"], "RS485_A", "r", 7)
fit = "One board only, at an end of the trunk"
R("390", 104, 97, ref="R3", fit=fit); pwr("+3V3", (104, 94)); wire((104, 100), (104, 102), (107, 102)); label("RS485_A", (107, 102))
R("390", 104, 113, ref="R4", fit=fit); pwr("GND", (104, 116)); wire((104, 110), (104, 108), (107, 108)); label("RS485_B", (107, 108))

# I2C
frame("I2C: ADS1115 modules, level shifter, LCD", 124, 78, 116, 56, "R1, R2: leave EMPTY on the RO skid node, fit on the tank node. U3, U4: RO skid node only.")
for ref, val, x, addr, ch in (("U3", "ADS1115 0x48, EC", 148, "GND", ["EC_FEED_ADC", "EC_PERMEATE_ADC", None, None]), ("U4", "ADS1115 0x49, thermistors", 196, "+3V3", ["T_FEED_ADC", "T_PERMEATE_ADC", "T_CONCENTRATE_ADC", "RAIL_3V3_ADC"])):
    u = sym(f"{NAME}:ADS1115_Module", ref, val, x, 94, 0, f"{NAME}:ADS1115_Module", rf=(-7, -8, "left"), vf=(-7, 8, "left"), fit="RO skid node only")
    for k, net in zip("123456", ["+3V3", "GND", "I2C_SCL", "I2C_SDA", addr, None]): hook(u[k], net, "l", 7)
    for k, net in zip(("7", "8", "9", "10"), ch): hook(u[k], net, "r")
for ref, x, net in (("R1", 132, "I2C_SDA"), ("R2", 144, "I2C_SCL")):
    R("4.7k", x, 114, ref=ref, fit="Empty on RO skid node; fit on tank node"); pwr("+3V3", (x, 111)); wire((x, 117), (x, 119)); label(net, (x, 119), "d")
u5 = sym(f"{NAME}:LevelShifter_4ch", "U5", "4-ch level shifter", 178, 119, 0, f"{NAME}:LevelShifter_4ch_Module", rf=(-7, -8, "left"), vf=(-7, 8, "left"))
for i, net in enumerate(["I2C_SDA", "I2C_SCL", "+3V3", "GND", None, None]): hook(u5[str(i+1)], net, "l")
for i, net in enumerate(["LCD_SDA", "LCD_SCL", "+5V", "GND", None, None]): hook(u5[str(i+7)], net, "r")
J("J14", "LCD 0x20", ["GND", "5V", "SDA", "SCL"], 214, 119, ["GND", "+5V", "LCD_SDA", "LCD_SCL"], stub=8)

# Flow pulses
frame("Flow pulses, 12 V meters", 8, 138, 88, 62, "Divider values are provisional until a real meter is measured.")
for ref, val, y, net in (("J6", "PERMEATE FLOW", 156, "PULSE_PERMEATE"), ("J7", "CONCENTRATE FLOW", 184, "PULSE_CONCENTRATE")):
    p = J(ref, val, ["12V", "SIG", "GND"], 16, y); hook(p["1"], "+12V", "r"); hook(p["3"], "GND", "r"); s = p["2"]; Y = s[1]
    wire(s, (45, Y)); junc((38, Y)); R("2.2k", 38, Y-3); pwr("+12V", (38, Y-6)); R("10k", 48, Y, True); wire((51, Y), (62, Y)); junc((56, Y)); R("3.6k", 56, Y+3); pwr("GND", (56, Y+6)); label(net, (62, Y))
# EC
frame("EC inputs (RO skid node)", 100, 138, 68, 62, "10k / 10k dividers: module output up to 5.5 V.")
for ref, val, y, net in (("J8", "FEED EC", 156, "EC_FEED_ADC"), ("J9", "PERMEATE EC", 184, "EC_PERMEATE_ADC")):
    p = J(ref, val, ["5V", "SIG", "GND"], 108, y); hook(p["1"], "+5V", "r"); hook(p["3"], "GND", "r"); s = p["2"]; Y = s[1]
    wire(s, (128, Y)); R("10k", 131, Y, True); wire((134, Y), (144, Y)); junc((139, Y)); R("10k", 139, Y+3); pwr("GND", (139, Y+6)); label(net, (144, Y))
# Thermistors
frame("Thermistors and 3.3 V reference (RO skid node)", 172, 138, 68, 62, "Reference = thermistor nominal resistance (TBD).")
for i, (ref, val, net) in enumerate((("J10", "FEED TEMP", "T_FEED_ADC"), ("J11", "PERMEATE TEMP", "T_PERMEATE_ADC"), ("J12", "CONCENTRATE TEMP", "T_CONCENTRATE_ADC"))):
    p = J(ref, val, ["T+", "GND"], 180, 155+i*16); s = p["1"]; Y = s[1]; hook(p["2"], "GND", "r")
    wire(s, (202, Y)); junc((198, Y)); R("TBD", 198, Y-3); pwr("+3V3", (198, Y-6)); label(net, (202, Y))
R("10k", 232, 163); pwr("+3V3", (232, 160)); wire((232, 166), (232, 170)); junc((232, 168)); wire((232, 168), (230, 168)); label("RAIL_3V3_ADC", (230, 168), "l"); R("10k", 232, 173); pwr("GND", (232, 176))
# Pressure
frame("Pressure, 4-20 mA loop (wire with power off)", 8, 204, 88, 42, "The 470 ohm resistor is sacrificial: raise it off the board, away from other parts.")
p = J("J13", "PRESSURE", ["P+", "P-"], 16, 222); hook(p["1"], "+24V", "r"); s = p["2"]; Y = s[1]
wire(s, (37, Y)); R("470 0.5W", 40, Y, True, fp=R5W); wire((43, Y), (59, Y)); junc((48, Y)); R("100 0.1%", 48, Y+3); pwr("GND", (48, Y+6)); label("R_SENSE", (50, Y))
R("10k", 62, Y, True); wire((65, Y), (80, Y)); junc((70, Y)); cap("C4", "0.1uF 50V", (70, Y)); label("PRESSURE_ADC", (80, Y))
# 1-Wire, buttons
frame("1-Wire and buttons", 100, 204, 46, 42, "The cable's \"+5V\" wire carries 3.3 V.")
p = J("J15", "1-WIRE", ["3V3", "DATA", "GND"], 108, 219); hook(p["1"], "+3V3", "r"); hook(p["3"], "GND", "r"); s = p["2"]; Y = s[1]
wire(s, (130, Y)); junc((126, Y)); R("4.7k", 126, Y-3); pwr("+3V3", (126, Y-6)); label("ONEWIRE_DQ", (130, Y))
J("J16", "BUTTONS", ["NEXT", "HOLD", "GND"], 108, 236, ["BTN_NEXT", "BTN_HOLD", "GND"])
# Node ID
frame("Node ID links", 150, 204, 42, 42, "RO skid: link ID0 only. Tank: link ID1 only.")
for i in range(4):
    x = 157+i*9; R("10k", x, 217); pwr("+3V3", (x, 214)); wire((x, 220), (x, 234)); label(f"NODE_ID_{i}", (x, 233), "u")
    sym(f"{NAME}:WireLink", f"LK{i}", f"ID{i}", x, 237, 0, f"{NAME}:WireLink_P5.08mm", bom=False, fit="RO skid: LK0 only; tank: LK1 only"); pwr("GND", (x, 240))
# HX711
tank = "Tank node only"
frame("Load cells: one HX711 board (tank node)", 8, 250, 112, 34, "Two half-bridge cells joined at the cells into one bridge (ADR-0003). U7 on 3.3 V, so DT never exceeds 3.3 V.")
LC = ["LC_EXC_P", "LC_EXC_N", "LC_SIG_N", "LC_SIG_P"]
J("J17", "LOAD CELLS", ["E+", "E-", "A-", "A+"], 16, 268, LC, fit=tank, stub=8)
u7 = sym(f"{NAME}:HX711_Module_Green", "U7", "HX711 green board", 70, 268, 0, f"{NAME}:HX711_Module_Green", rf=(-7, -8.5, "left"), vf=(-7, 8.5, "left"), fit=tank)
for i, net in enumerate(LC + [None, None]): hook(u7[str(i+1)], net, "l", 8)
hook(u7["7"], "GND", "r"); hook(u7["9"], "HX711_SCK", "r"); hook(u7["10"], "+3V3", "r")
s = u7["8"]; wire(s, (95, s[1])); R("1k", 98, s[1], True, fit=tank); wire((101, s[1]), (106, s[1])); label("HX711_DOUT", (106, s[1]))
# Presence radar
frame("Presence radar (ADR-0014)", 124, 250, 116, 34, "Display-only. 5 V supply, 3.3 V logic. Antenna side up, nothing tall or metal above it.")
u8 = sym(f"{NAME}:HLK-LD2410C", "U8", "HLK-LD2410C", 190, 268, 0, f"{NAME}:HLK-LD2410C_Module", rf=(-7, -5, "left"), vf=(-7, 5, "left"))
for k, net in (("1", "RADAR_RX"), ("3", "RADAR_OUT")):
    s = u8[k]; wire(s, (176, s[1])); R("1k", 173, s[1], True); wire((170, s[1]), (162, s[1])); label(net, (162, s[1]), "l")
s = u8["2"]; wire(s, (162, s[1])); label("RADAR_TX", (162, s[1]), "l")
hook(u8["4"], "GND", "r"); hook(u8["5"], "+5V", "r")

OFF = 5.08
items = [re.sub(r'\((at|xy|start|end) (\S+) ([^\s)]+)', lambda m: f'({m[1]} {f(float(m[2])+OFF)} {f(float(m[3])+OFF)}', i) for i in items]
sch = [f'(kicad_sch (version 20250114) (generator "eeschema") (generator_version "9.0") (uuid "{ROOT}") (paper "User" 325 415)',
 '(title_block (title "Sensor-node carrier, version 1") (date "2026-12-14") (rev "draft") (comment 1 "Proof of concept, no fault protection. ADR-0012 decides the circuit.") (comment 2 "Footprints and gates: CARRIER_V1_PCB_SPEC.md"))',
 "(lib_symbols", *SYMS.values(), ")", *items, '(sheet_instances (path "/" (page "1")))', "(embedded_fonts no))"]
def put(p, s): p.write_text(s, encoding="utf-8", newline="\n")
put(OUT/f"{NAME}.kicad_sch", "\n".join(sch)+"\n")
put(OUT/f"{NAME}.kicad_sym", '(kicad_symbol_lib (version 20241209) (generator "kicad_symbol_editor") (generator_version "9.0")\n' + "\n".join(CUSTOM.values()) + "\n)\n")
for kind in ("sym", "fp"):
    ext = "kicad_sym" if kind == "sym" else "pretty"
    put(OUT/f"{kind}-lib-table", f'({kind}_lib_table\n  (version 7)\n  (lib (name "{NAME}")(type "KiCad")(uri "${{KIPRJMOD}}/{NAME}.{ext}")(options "")(descr "Carrier v1 modules"))\n)\n')
import json
RULES = {"min_clearance": 0.2, "min_track_width": 0.25, "min_copper_edge_clearance": 0.5, "min_via_diameter": 0.6, "min_through_hole_diameter": 0.3, "min_hole_to_hole": 0.25, "min_resolved_spokes": 1}
cls = lambda n, w, pr: {"name": n, "clearance": 0.2, "track_width": w, "via_diameter": 0.9, "via_drill": 0.4, "priority": pr}
put(OUT/f"{NAME}.kicad_pro", json.dumps({"board": {"design_settings": {"rules": RULES}}, "meta": {"filename": f"{NAME}.kicad_pro", "version": 3},
 "net_settings": {"classes": [cls("Default", 0.4, 2147483647), cls("Power", 1.0, 0), cls("Rail", 0.8, 1)],
  "netclass_patterns": [{"netclass": c, "pattern": n} for c, ns in (("Power", ["+24V", "/24V_IN", "+5V", "/5V_ESP"]), ("Rail", ["+3V3", "+12V"])) for n in ns], "meta": {"version": 5}},
 "sheets": [[ROOT, "Root"]]}, indent=2)+"\n")

# ---------- footprints ----------
FP = OUT/f"{NAME}.pretty"; FP.mkdir(exist_ok=True)
def rect(x0, y0, x1, y1, layer, w): return f'(fp_rect (start {f(x0)} {f(y0)}) (end {f(x1)} {f(y1)}) (stroke (width {w}) (type solid)) (fill no) (layer "{layer}") (uuid "{uid()}"))'
def ftext(s, x, y, size=1, layer="F.SilkS", a=0): return f'(fp_text user {q(s)} (at {f(x)} {f(y)} {a}) (layer "{layer}") (uuid "{uid()}") (effects (font (size {size} {size}) (thickness {f(size*.15)}))))'
def pad(num, x, y, d, drill, sq=False): return f'(pad "{num}" thru_hole {"rect" if sq else "circle"} (at {f(x)} {f(y)}) (size {d} {d}) (drill {drill}) (layers "*.Cu" "*.Mask") (uuid "{uid()}"))'
def fp(name, desc, body, outline, court, refy):
    x0, y0, x1, y1 = outline
    s = [f'(footprint "{name}" (version 20241229) (generator "pcbnew") (generator_version "9.0") (layer "F.Cu") (descr {q(desc)})',
      f'(property "Reference" "REF**" (at {f((x0+x1)/2)} {f(refy)} 0) (layer "F.SilkS") (uuid "{uid()}") (effects (font (size 1 1) (thickness 0.15))))',
      f'(property "Value" "{name}" (at {f((x0+x1)/2)} {f((y0+y1)/2)} 0) (layer "F.Fab") (uuid "{uid()}") (effects (font (size 1 1) (thickness 0.15))))',
      "(attr through_hole)", rect(*outline, "F.SilkS", 0.12), rect(*outline, "F.Fab", 0.1), rect(*court, "F.CrtYd", 0.05), *body, "(embedded_fonts no))"]
    put(FP/f"{name}.kicad_mod", "\n".join(s)+"\n")
HD = (1.7, 1.0)
b = []
for i in range(22):
    y = -26.67+2.54*i
    b += [pad(i+1, -12.7, y, *HD, i == 0), pad(i+23, 12.7, y, *HD), ftext(rowA[i], -9.8, y, .8, "F.Fab"), ftext(rowB[i], 9.8, y, .8, "F.Fab")]   # pin names on Fab: the fit-check print shows them, the silkscreen does not
b += [rect(-14, -34.97, 14, -27.97, "F.SilkS", .12), ftext("ANTENNA - NO COPPER", 0, -31.5), ftext("USB END", 0, 27)]
b.append(f'(zone (net 0) (net_name "") (layers "*.Cu") (uuid "{uid()}") (name "ANTENNA") (hatch edge 0.5) (connect_pads (clearance 0)) (min_thickness 0.25) (keepout (tracks not_allowed) (vias not_allowed) (pads not_allowed) (copperpour not_allowed) (footprints allowed)) (fill (thermal_gap 0.5) (thermal_bridge_width 0.5)) (polygon (pts (xy -19 -38) (xy 19 -38) (xy 19 -28.2) (xy -19 -28.2))))')
fp("ESP32-S3_V1.4_Socket", "Owner's ESP32-S3 2025-V1.4 board, 2x22 sockets, rows 25.4 mm apart, component side, antenna up. Board 28x57 mm plus 7 mm antenna", b, (-14, -27.97, 14, 29.03), (-14.5, -35.5, 14.5, 29.5), 31)
b = [pad(i+1, -12.7, -3.81+2.54*i, *HD, i == 0) for i in range(4)] + [pad(i+5, 12.7, -3.81+2.54*i, *HD) for i in range(4)]
b += [ftext(t, -10.2, -3.81+2.54*i, .8) for i, t in enumerate(("RO", "RE", "DE", "DI"))] + [ftext(t, 10, -3.81+2.54*i, .8) for i, t in enumerate(("VCC", "B", "A", "GND"))]
fp("RS485_MAX3485_Module", "Owner's red MAX3485 module 38x16 mm, rows 25.4 mm apart, component side, screw-terminal end right", b, (-13.9, -8, 24.1, 8), (-14.7, -8.5, 26.7, 8.5), -9.5)
nm = ["VDD", "GND", "SCL", "SDA", "ADDR", "ALRT", "A0", "A1", "A2", "A3"]
fp("ADS1115_Module", "Owner's ADS1115 module 28x17 mm, mounted upright: a right-angle header on the module plugs into a vertical 1x10 socket here. Parts side faces the pin labels (+y)", [pad(i+1, -11.43+2.54*i, 0, *HD, i == 0) for i in range(10)] + [ftext(t, -11.43+2.54*i, 3.2, .7, a=90) for i, t in enumerate(nm)] + [ftext("UPRIGHT, PARTS SIDE THIS WAY", 0, -2.3, .7)], (-14, -1.5, 14, 5), (-14.5, -3.2, 14.5, 5.5), -3.9)
b = [pad(i+1+6*c, (-5.08, 5.08)[c], -6.35+2.54*i, *HD, i == 0 and c == 0) for c in (0, 1) for i in range(6)] + [ftext(ls[i].format("LH"[c]+"V"), (-2.4, 2.4)[c], -6.35+2.54*i, .8) for c in (0, 1) for i in range(6)]
fp("LevelShifter_4ch_Module", "Owner's 4-channel level shifter 15x12 mm, rows 10.16 mm apart, component side, LV left", b, (-6, -7.5, 6, 7.5), (-6.5, -8, 6.5, 8), -9)
b = [pad(1, -7, -4.5, 2.4, 1.2), pad(2, -7, 4.5, 2.4, 1.2, True), pad(3, 7, -4.5, 2.4, 1.2), pad(4, 7, 4.5, 2.4, 1.2)] + [ftext("VIN-", -6.5, -2.3), ftext("VIN+", -6.5, 2.3), ftext("VOUT-", 6, -2.3), ftext("VOUT+", 6, 2.3), ftext("PARTS SIDE UP", 0, 0, .8), ftext("U6 OR J4/J5 - NOT BOTH", 0, 8.6)]
fp("Buck_5V_Small_9x14mm", "Owner's small 5 V buck, holes 9x14 mm, component side up, input left. 20x15 mm clearance is an allowance", b, (-10, -7.5, 10, 7.5), (-10, -7.5, 10, 7.5), -8.6)
for k in (2, 3, 4, 5):
    w = (k-1)*1.27
    b = [pad(i+1, -w+2.54*i, 0, *HD, i == 0) for i in range(k)] + [f'(pad "" np_thru_hole circle (at {x} 4.6) (size 3 3) (drill 3) (layers "*.Cu" "*.Mask") (uuid "{uid()}"))' for x in (-3, 3)]
    c = max(w+1.27, 4.6)
    fp(f"Harness_1x{k:02d}_P2.54mm", "Soldered harness or plug, 2.54 mm pin header, with two 3 mm cable-tie holes toward the board edge", b, (-w-1.27, -1.27, w+1.27, 1.27), (-c, -1.5, c, 6.4), -2.4)
b = [pad(i+1, 0, -6.35+2.54*i, *HD, i == 0) for i in range(6)] + [pad(i+7, 25.4, -3.81+2.54*i, *HD) for i in range(4)]
b += [ftext(t, 2.4, -6.35+2.54*i, .8) for i, t in enumerate(("E+", "E-", "A-", "A+", "B-", "B+"))] + [ftext(t, 22.4, -3.81+2.54*i, .8) for i, t in enumerate(("GND", "DT", "SCK", "VCC"))] + [ftext("PARTS SIDE UP", 12.7, 7.5, .8)]
fp("HX711_Module_Green", "Owner's green HX711 board 33.5x20.4 mm, parts side up, 6-pin row (E+ to B+) left, 4-pin row (GND to VCC) right, rows 25.4 mm apart. Its two mounting holes are not used", b, (-3.3, -10.2, 30.2, 10.2), (-3.8, -10.7, 30.7, 10.7), -11.4)
b = [pad(i+1, -5.08+2.54*i, 0, *HD, i == 0) for i in range(5)] + [ftext(t, -5.08+2.54*i, 3.4, .8, a=90) for i, t in enumerate(("TX", "RX", "OUT", "GND", "VCC"))] + [ftext("ANTENNA SIDE UP", 0, 9, .8)]
fp("HLK-LD2410C_Module", "Hi-Link LD2410C radar 22x16 mm, header 2 mm from one long edge and centred, antenna side up, body extends down from the pins", b, (-11, -2, 11, 14), (-11.5, -2.5, 11.5, 14.5), -3.2)
fp("WireLink_P5.08mm", "Soldered wire link, 5.08 mm", [pad(1, 0, 0, 1.8, 1), pad(2, 5.08, 0, 1.8, 1), f'(fp_line (start 1.2 0) (end 3.9 0) (stroke (width 0.12) (type solid)) (layer "F.SilkS") (uuid "{uid()}"))'], (-1.2, -1.2, 6.28, 1.2), (-1.4, -1.4, 6.48, 1.4), -2.2)
print("symbols", len(used), "resistors", rn)
