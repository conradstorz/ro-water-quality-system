#!/usr/bin/env bash
# Rebuild carrier v1 from scratch: schematic, footprints, placement, routing, DRC, renders and fit-check PDF.
# Usage: hardware/sensor-node/kicad/tools/build.sh   (Git Bash on Windows; needs KiCad 10 and uv)
#   KICAD_DIR  KiCad install, default %LOCALAPPDATA%/Programs/KiCad/10.0
#   SEEDS      router seeds to try, best one kept; default 1,2,3,4,5 (the committed board)
# Intermediate files go to tools/.work (ignored by git). The KiCad files in hardware/sensor-node/kicad are overwritten.
set -u
TOOLS="$(cd "$(dirname "$0")" && pwd -W)"   # Windows-style path, for KiCad's python and kicad-cli
KD="$(cd "$TOOLS/.." && pwd -W)"
K="${KICAD_DIR:-$LOCALAPPDATA/Programs/KiCad/10.0}"; K="${K//\\//}"
W="$TOOLS/.work"; mkdir -p "$W/kcfg/10.0" "$W/pcb" "$W/out"
CLI="$K/bin/kicad-cli.exe"; KPY="$K/bin/python.exe"

# Private KiCad config with the stock library tables, so the user's own KiCad settings are not touched.
export KICAD_CONFIG_HOME="$W/kcfg"
export PYTHONHASHSEED=0   # the router iterates over sets of net names; a fixed hash seed makes routing repeatable
cp "$K/share/kicad/template/fp-lib-table" "$K/share/kicad/template/sym-lib-table" "$W/kcfg/10.0/"

step() { echo "== $*"; }
step "schematic, symbols, footprints, project"
uv run --no-project python "$TOOLS/gen.py" "$K/share/kicad" "$KD" || exit 1
step "ERC"
"$CLI" sch erc --severity-all --format json -o "$W/erc.json" "$KD/carrier-v1.kicad_sch" >/dev/null
uv run --no-project python -c "
import json,sys,collections
d=json.load(open(sys.argv[1],encoding='utf-8'));v=[x for s in d['sheets'] for x in s['violations']]
print(collections.Counter((x['severity'],x['type']) for x in v))" "$W/erc.json"
"$CLI" sch export netlist -o "$W/net.xml" --format kicadxml "$KD/carrier-v1.kicad_sch" >/dev/null || exit 1

step "placement (placement.py holds every position)"
"$KPY" "$TOOLS/place.py" "$W/net.xml" "$KD" "$K/share/kicad" "$W/pcb/carrier-v1.kicad_pcb" "$W/geom.json" || exit 1
step "routing, seeds ${SEEDS:-1,2,3,4,5}"
uv run --no-project --python 3.12 --with numpy --with numba python "$TOOLS/route.py" "$W/geom.json" "$W/tracks.json" "${SEEDS:-1,2,3,4,5}" || exit 1
step "tracks, vias and GND pours"
cp -r "$KD"/carrier-v1.kicad_* "$KD/carrier-v1.pretty" "$KD/fp-lib-table" "$KD/sym-lib-table" "$W/out/"
"$KPY" "$TOOLS/finish.py" "$W/pcb/carrier-v1.kicad_pcb" "$W/tracks.json" "$W/out/carrier-v1.kicad_pcb" "$W/geom.json" || exit 1
step "DRC, removing dangling stitching vias"
"$KPY" "$TOOLS/prune.py" "$W/out/carrier-v1.kicad_pcb" "$CLI" || exit 1
cp "$W/out/carrier-v1.kicad_pcb" "$KD/carrier-v1.kicad_pcb"

step "Gerbers and drill files"
# Fresh folder each build, so no stale layer survives; the zip in kicad/fab/ is what goes to the board house.
rm -rf "$W/fab"; mkdir -p "$W/fab" "$KD/fab"
"$CLI" pcb export gerbers --layers F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts --subtract-soldermask --check-zones -o "$W/fab/" "$KD/carrier-v1.kicad_pcb" >/dev/null || exit 1
"$CLI" pcb export drill --format excellon --excellon-units mm --excellon-separate-th --generate-map --map-format pdf -o "$W/fab/" "$KD/carrier-v1.kicad_pcb" >/dev/null || exit 1
uv run --no-project python -c "
import sys, zipfile
from pathlib import Path
src = Path(sys.argv[1]); files = sorted(f for f in src.iterdir() if f.suffix != '.pdf')
with zipfile.ZipFile(sys.argv[2], 'w', zipfile.ZIP_DEFLATED) as z:
    for f in files: z.write(f, f.name)
print('zip:', ', '.join(f.name for f in files))" "$W/fab" "$KD/fab/carrier-v1-gerbers.zip" || exit 1
cp "$W"/fab/*.pdf "$KD/fab/"

step "renders and 1:1 fit-check PDF"
for s in F B; do
  "$CLI" pcb export svg --mode-single --page-size-mode 2 --layers $s.Cu,$s.SilkS,Edge.Cuts,$s.Mask --exclude-drawing-sheet -o "$W/pcb/$s.svg" "$KD/carrier-v1.kicad_pcb" >/dev/null
  uv run --no-project --with pymupdf python -c "import pymupdf,sys; pymupdf.open(sys.argv[1])[0].get_pixmap(dpi=250).save(sys.argv[2])" "$W/pcb/$s.svg" "$W/pcb/$s.png"
done
"$CLI" pcb export svg --mode-single --page-size-mode 2 --black-and-white --layers F.Mask,F.SilkS,F.Fab,Edge.Cuts --exclude-drawing-sheet -o "$W/pcb/p.svg" "$KD/carrier-v1.kicad_pcb" >/dev/null
uv run --no-project --with pymupdf python "$TOOLS/print.py" "$W/pcb/p.svg" "$KD/carrier-v1-fit-check-letter-1to1.pdf" "$W/pcb/print.png" || exit 1
echo "renders: $W/pcb/F.png $W/pcb/B.png $W/pcb/print.png"
