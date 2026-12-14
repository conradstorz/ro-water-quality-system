# Carrier board version 1: design session notes

**Paused 2026-12-14. Not a decision record.** ADR-0012 and ADR-0013 were shortened later the same day to hold only what is decided; they win over these notes. The old detail is in `CARRIER_CIRCUIT_REFERENCE.md`, and "section N" or "U1" below refer to it. Record the open items in the ADRs as they are settled, before drawing a schematic.

**Owner's direction for version 1:** minimize SMD parts, simplify, keep fabrication cost down. The session paused because the design pass had drifted too far into detail. Start next time from the short list in "Resume here", not from the reference file's full parts list.

## Resume here
Unanswered. The recommendation is Claude's, not an owner decision.
1. **Who solders the small SMD parts?** Decide this first, because it sets the parts list. Recommended: the factory fits SMD on 2 of 5 boards and the owner solders the through-hole parts. Alternative: bare boards, all hand-soldered; the ADS1115 has 0.5 mm pin pitch.
2. **1-Wire directly on GPIO38, no DS2482?** Recommended: yes (see below).
3. **External 5 V buck:** does the owner already have one? Which model?
4. **Which front ends are in version 1?** The owner agreed to all of them (Q4), but that was before asking for a simpler board. Reconfirm.
5. The smaller recommendations at the end.

## Agreed by the owner
- Terms **sensor node** and **carrier board** (`GLOSSARY.md`).
- One PCB design for both node types.
- KiCad, with sources under `hardware/sensor-node/`. KiCad was not found in its usual install folders on the owner's PC.
- JP_SUPPLY loses its 24 V position: the CF-B7 is rated 5-15 V, so a misplaced jumper would destroy it. The signal input still tolerates 24 V.
- Barrel jack 5.5 × 2.5 mm, centre-positive, unless the owner's 24 V supply has a different plug (not yet checked). Keep the "24 V ONLY" label.
- Sealed IP65 wall box, glands on the bottom edge, LCD and buttons in the lid. This replaces ADR-0012's DIN-rail housing.
- Do not order until these pass: the 5Vin diode path and 1117 dropout, the header `walk`, the header row spacing, RS485 on the bench (issue #17), and the CF-B7 output type and wire colours.
- **External 5 V buck**, not on the board (owner, 2026-12-14). This replaces U1 in ADR-0012.
- SMD is acceptable for the ADS1115 and the level shifter (owner's suggestion, 2026-12-14).

## Findings worth keeping
- **A linear regulator cannot replace the 5 V buck.** At the 823 mA budget it dissipates about 15 W and draws about 0.9 A per node in total from the trunk, above the F1 hold current. Feeding 5 V from a 12 V rail is also worse than a buck straight from 24 V.
- **12 V meter supply:** a linear regulator is fine here, about 0.6-0.7 W at the 50 mA allowance. LM317 recommended (already used in the pressure loop); not yet accepted by the owner. ADR-0012 now leaves the regulator type free.
- **External buck requirements:** output 5.22-5.40 V, at least 1.5 A, input rated about 60 V (TVS1 clamps at up to 53.3 V; common LM2596 modules are rated 40 V). A plain 5.0 V module is too low if 5Vin passes through an on-board diode; the bench check settles that. Set the output before connecting it: too high a setting can destroy the 5.5 V-limited parts, and nothing on the board fully protects against that.
- **1-Wire needs no chip.** The ESP32-S3 has no dedicated 1-Wire peripheral, but firmware can drive the bus from any ordinary GPIO with a pull-up. ADR-0012 section 5 says no GPIO is spare, yet its own map leaves GPIO38 free. Proposed circuit, **not yet checked against datasheets**: 4.7 kohm pull-up to 3.3 V, 220 ohm series, clamp diode. Cost: less margin on long cables (test the real run), and GPIO38 is used up. The ADRs now allow this; `pinout.yaml` changes once the circuit is checked.
- **Three temperatures, two inputs.** The register map has feed, permeate and concentrate temperatures, but ADR-0012 has two thermistor channels. ADS1115 #2 AIN3 is free for a third. Permeate and concentrate would use the NTCs inside the flow meters, making each meter connector 5-way.
- **Header row spacing is 25.4 mm (1.0 in)**, pin centre to pin centre, with 22 pins per row, both reported by the owner 2026-12-14. This replaces the 22.86 mm (0.9 in) estimate scaled from the board photo. Do not use a stock 22.86 mm DevKitC-1 footprint. Pin pitch is the standard 2.54 mm: the owner measured 23 mm centre to centre over 10 pins (9 gaps, 22.86 mm expected).
- **ESP32 board outline is 28 × 57 mm**, and the Wi-Fi antenna extends 7 mm past the PCB edge, so about 64 mm overall before any USB overhang (owner, 2026-12-14). Derived: the 22-pin rows span 53.34 mm, leaving 3.66 mm of length to split between the two ends, and 1.3 mm from each row to its long edge if the rows are centred. End margins measured by the owner: about 1 mm at the antenna end and 2 mm at the other end. These add up to the outline only if taken to the pin edges (0.64 mm square pins assumed), which puts the pin centres about 1.3 mm and 2.3 mm from the PCB edges; confirm with a 1:1 paper print. Still to measure: USB overhang and heights.
- **Cables into a sealed box:** RJ45 and barrel plugs do not fit through small ordinary glands. Split glands close around a cable that already has its plug (icotek KVT-ER, M25-M63, IP65 or better).
- **Fabrication cost** (JLCPCB help page, read 2026-12-14; recheck): setup $8.18, stencil $1.53, hand soldering $3.58, and $3.07 per order for each different "Extended" part. The number of different special parts drives the cost, not the number of boards. Minimum 2 boards assembled. No quote was obtained.

## Recommended, not answered
- A jumper in the 5 V feed to the ESP32 board, pulled to use USB without the trunk. No diode, so no lost headroom.
- HX711 as plug-in SparkFun boards on the tank node only, with SJ2 opened.
- Replace the tiny TPD1E10B06 ESD parts with larger ones.
- SMBJ33A on the trunk side of D_INJ, so a reversed adapter stays blocked instead of blowing F_INJ.
- 3.5 mm pluggable terminals: about 40 wires, so about 140 mm of connector (about 200 mm at 5.08 mm).
- 2-layer board, now that no switching converter is on it.
- Expansion header (3.3 V, GND, I2C, GPIO2) and test points on the power rails.
- Controller-end trunk interface (ADR-0013) handled as a separate task.

## Dropped
Second LMR36015 for 12 V; jumper-selected on-board or external buck; built-in HX711; LM66100 ideal diode; DIP and plug-in-module versions of every small part (the owner said that went too far).
