# Carrier v1 layout scripts

These scripts generate the whole carrier v1 KiCad design. Change the design by editing them and rebuilding, not by editing the KiCad files: a rebuild overwrites the schematic, symbols, footprints, project and board.

Run from Git Bash on Windows, with KiCad 10 and `uv` installed:

```sh
hardware/sensor-node/kicad/tools/build.sh
```

The router tries several seeds and keeps the best result, so a full build takes several minutes. Intermediate files and the renders (`F.png`, `B.png`, `print.png`) go to `tools/.work/`, which git ignores. Set `KICAD_DIR` if KiCad is not in `%LOCALAPPDATA%/Programs/KiCad/10.0`, and `SEEDS` (for example `SEEDS=1,2,3`) to try other router seeds. `build.sh` fixes `PYTHONHASHSEED`, so the same scripts and seeds give the same routing; the default seeds give the committed board. KiCad gives the parts new internal IDs, so the board file is not byte-identical.

| Script | Runs under | Does |
|---|---|---|
| `gen.py` | uv | Schematic, symbol library, module footprints, project file and net classes. Its UUIDs are counted, so add new items at the end of their block to keep the schematic diff small |
| `place.py` | KiCad's python | Builds an empty board, loads the footprints and nets, and writes the outline and silkscreen text. Checks courtyard overlaps, with an allow-list for resistors under socketed modules |
| `placement.py` | (run by `place.py`) | Every part position, connector label and board text. Board coordinates in mm, origin at the top-left corner |
| `route.py` | uv, Python 3.12 with numba | Two-layer maze router with rip-up and retry; GND stitching vias |
| `finish.py` | KiCad's python | Writes the tracks and vias into the board, and adds the GND pours on both layers |
| `prune.py` | KiCad's python | Runs DRC and removes GND stitching vias that landed in pour islands, until no errors remain |
| `print.py` | uv with pymupdf | The 1:1 fit-check PDF on US Letter, with a 100 mm scale bar |

`carrier-v1.kicad_dru`, next to the project, is written by hand. It lets resistors sit under the socketed U1 and U2 without a courtyard error.

Each build also writes the fabrication files to `kicad/fab/`: `carrier-v1-gerbers.zip` (copper, solder mask, silkscreen and outline Gerbers, plus separate plated and unplated Excellon drill files in mm) for the board house, and a PDF drill map for each drill file. There are no paste layers, because every part is through-hole.

After a rebuild, run the carrier tests: `uv run pytest -q tests/test_carrier_schematic.py` in `host_tools`.
