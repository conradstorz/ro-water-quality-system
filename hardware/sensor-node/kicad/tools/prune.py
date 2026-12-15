"""Remove GND stitching vias that land in pour islands, and drop zone connections on starved pads, until DRC is clean.
Run with KiCad's python: prune.py board.kicad_pcb kicad-cli"""
import json, subprocess, sys, tempfile
from pathlib import Path
import pcbnew as pn
path, cli = sys.argv[1:3]; OX, OY = 50.0, 40.0
for it in range(6):
    rep = Path(tempfile.mkdtemp()) / "d.json"
    subprocess.run([cli, "pcb", "drc", "--schematic-parity", "--severity-all", "--format", "json", "-o", str(rep), path], check=True, capture_output=True)
    d = json.loads(rep.read_text(encoding="utf-8"))
    bad = [x for x in d["violations"] + d["unconnected_items"] if x["severity"] == "error" or x["type"] == "via_dangling"]
    print("pass", it, "violations", len(d["violations"]), "unconnected", len(d["unconnected_items"]), "parity", len(d["schematic_parity"]))
    if not bad: break
    vias, pads = set(), set()
    for x in bad:
        for i in x["items"]:
            if i["description"].startswith("Via [GND]"): vias.add((round(i["pos"]["x"], 3), round(i["pos"]["y"], 3)))
            if x["type"] == "starved_thermal" and i["description"].startswith("PTH pad"): pads.add(i["description"])
    other = [x for x in bad if x["type"] not in ("via_dangling", "unconnected_items", "starved_thermal")]
    if other: raise SystemExit(f"not a pour problem: {[(x['type'], x['description']) for x in other]}")
    b = pn.LoadBoard(path)
    ends = set()
    for t in b.GetTracks():
        if t.GetClass() == "PCB_TRACK":
            for p in (t.GetStart(), t.GetEnd()): ends.add((round(pn.ToMM(p.x), 3), round(pn.ToMM(p.y), 3)))
    doomed = []
    for t in b.GetTracks():
        if t.GetClass() == "PCB_VIA" and t.GetNetname() == "GND":
            p = (round(pn.ToMM(t.GetPosition().x), 3), round(pn.ToMM(t.GetPosition().y), 3))
            if p in vias and p not in ends: doomed.append(t)
    for t in doomed: b.Delete(t)
    removed = len(doomed)
    starved = 0
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if any(f"pad {p.GetNumber()} [GND] of {fp.GetReference()}" in s for s in pads):
                p.SetLocalZoneConnection(pn.ZONE_CONNECTION_NONE); starved += 1   # grounded by its own track
    print("  removed vias", removed, "pads off the pour", starved)
    if not removed and not starved: raise SystemExit("stuck")
    pn.ZONE_FILLER(b).Fill(b.Zones()); pn.SaveBoard(path, b)
