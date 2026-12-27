# Carrier version 1: through-hole PCB specification

**Status:** layout approved by the owner (2026-12-14), and every ordering gate in section 7 is ticked except the fuse check (2026-12-26). **Do not order until that passes.** The owner then decides whether and when to order. The schematic, module footprints and layout are in `kicad/carrier-v1.kicad_pro` (KiCad 10). The scripts in `kicad/tools/` generate every KiCad file except `carrier-v1.kicad_dru`; change the scripts and run `kicad/tools/build.sh`, because a rebuild overwrites edits made in KiCad. The order list and cost are in `CARRIER_V1_ORDER.md`; first power-up and the test log are in `CARRIER_V1_BRINGUP.md`.

ADR-0012 decides the circuit and wins over this file. GPIOs come from `pinout.yaml`, the trunk from `hardware/interconnect/pinout.yaml`, and module measurements from `CARRIER_V1_PARTS.md`. Dimensions here are owner measurements or **TBD**; none is taken from a photo, except where a row says so.

## 1. Board
| Item | Requirement |
|---|---|
| Build | 2 layers, 1.6 mm FR4, 1 oz copper, HASL; KiCad sources in `hardware/sensor-node/` |
| Assembly | Hand-soldered. Every carrier part is through-hole; modules plug into 2.54 mm sockets, except U6 |
| Variants | One PCB. RO skid and tank nodes differ only in what is fitted |
| Outline, mounting holes, cable edges | **100 × 100 mm**, the owner's limit (2026-12-14). Four M3 holes 4 mm in from the corners. Seen from the top with the antenna up: trunk, 24 V in and J4 on the left edge; J5 at the top right; flow, pressure and EC on the right; buttons, load cells, LCD, 1-Wire and thermistors on the bottom. U2, the power parts and U8 down the left side; U7 below the ESP32's USB end; U9, U5, U3, U4 and the field resistors on the right |
| Parts under modules | 19 resistors lie flat under the socketed modules: 15 under U1, between its socket rows (GPIO pull-ups and series parts), and 4 under U2 (R3, R4, R5, R7). Solder them before fitting the modules. Nothing sits under U5, U7 or U8. `kicad/carrier-v1.kicad_dru` lets resistors overlap the U1 and U2 courtyards and nothing else. The undersides of the owner's ESP32 and RS485 boards clear a 2.5 mm resistor body on the sockets used (owner, 2026-12-14) |
| Ground | GND pour on both layers, stitched |
| Antenna | No copper on either layer, and no parts, under or beside the ESP32 antenna. It extends 7 mm past that board's PCB edge. Put it at a carrier edge |
| USB | Both ESP32 USB ports must be reachable with the board in its sockets. They do not overhang the ESP32 board (owner, 2026-12-14). Keep socketed modules out of the area in front of them, so that a cable plug fits |
| Trace width (proposed) | 24 V and 5 V 1.0 mm; 12 V and 3.3 V 0.8 mm; GND 0.6 mm plus the pours on both layers; signals 0.4 mm. Clearance at least 0.2 mm. Down from 2 mm so tracks can reach 2.54 mm header pads. F1 limits this node's supply to 1 A, and 1 mm of 1 oz outer copper carries about 2 A at a 10 °C rise. The 24 V path from J2 to J3 also carries the downstream nodes' current, which is TBD (`hardware/interconnect/pinout.yaml`) |

## 2. Module footprints
| Ref | Module | Footprint | Still open |
|---|---|---|---|
| U1 | ESP32-S3 board | 2 × 22 pins, 2.54 mm pitch, rows **25.4 mm** apart; module 28 × 57 mm plus antenna. Do not use a stock DevKitC-1 footprint | None: the `walk` test and the 1:1 paper print passed (owner, 2026-12-14). Height does not matter (owner, 2026-12-14) |
| U2 | RS485, MAX3485 | 2 × 4 pins, 2.54 mm pitch, rows **25.4 mm** apart (owner measured 25 mm); module 38 × 16 mm. The RO, RE, DE, DI row is flush with a board end; the VCC, B, A, GND row is 13 mm from the opposite end (owner, 2026-12-14). Keep 2 mm clear beyond the flush row and 14 mm beyond the other | 1:1 paper print |
| U3, U4 | ADS1115 (0x48, 0x49) | 1 × 10 pins each, 2.54 mm pitch (measured 23 mm first to last pin; 22.86 mm expected); module 28 × 17 mm. The pins are the only support, so no mounting holes. Pin row about 1 mm from one long edge (owner, 2026-12-14). **Mounted upright** (owner, 2026-12-14): a right-angle header on the module plugs into a vertical 1 × 10 socket on the carrier (owner, 2026-12-14). Parts side toward the printed pin names; the board stands about 17 mm above the socket. Courtyard 29 × 8.7 mm | 1:1 paper print |
| U5 | 4-channel level shifter, the small LV/HV board. **Not the TXB0108** | 2 × 6 pins, 2.54 mm pitch, rows **10.16 mm** apart (owner measured 10 mm, 2026-12-14); module 15 × 12 mm, pin rows along the 15 mm sides | 1:1 paper print |
| U6 | Small 5 V buck, optional | 4 plated holes in a rectangle: **9 mm** between + and -, **14 mm** between input and output ends. Mount on short wires, which tolerate the 1 mm measurement resolution. Keep 20 × 15 mm clear around it (an allowance, not a measured outline) | 1:1 paper print |
| U7 | HX711, the owner's green board; tank node only | Board 33.5 × 20.4 mm (owner). A 6-pin row (E+, E-, A-, A+, B-, B+) and a 4-pin row (GND, DT, SCK, VCC), 2.54 mm pitch, at opposite short ends. The owner measured the rows 3.3 mm and 4.6 mm from the ends, which puts them 25.6 mm apart; drawn at **25.4 mm**. The 4-pin row lines up with pins 2-5 of the 6-pin row, **from a photo**. Soldered by its pins, parts side up; its two mounting holes are not used | 1:1 paper print |
| U8 | HLK-LD2410C presence radar (ADR-0014) | Board 22 × 16 mm (owner). One 5-pin row, 2.54 mm pitch, centred along a 22 mm edge, 2 mm in from it (owner, 2026-12-14). Soldered by its pins, antenna side up; the body extends away from the pins | 1:1 paper print. Supply voltage (ADR-0014) |

### Pin orders
Seen from the component side, with the first row listed on the left and each row listed from top to bottom (U1: antenna up). U3 and U4: pins along the bottom edge, listed left to right. Checked against the owner's photos. Mark pin 1 and the module outline on the silkscreen.

- **U1, row A:** 3V3, 3V3, RST, 4, 5, 6, 7, 15, 16, 17, 18, 8, 3, 46, 9, 10, 11, 12, 13, 14, 5Vin, GND.
- **U1, row B:** GND, TX, RX, 1, 2, 42, 41, 40, 39, 38, 37, 36, 35, 0, 45, 48, 47, 21, 20, 19, GND, GND. 3V3 in row A is opposite GND in row B.
- **U2:** RO, RE, DE, DI, opposite VCC, B, A, GND in that order.
- **U3, U4:** VDD, GND, SCL, SDA, ADDR, ALRT, A0, A1, A2, A3.
- **U5:** LV1, LV2, LV, GND, LV3, LV4, opposite HV1, HV2, HV, GND, HV3, HV4 in that order.
- **U7:** E+, E-, A-, A+, B-, B+, opposite GND, DT, SCK, VCC (parts side up, the 6-pin row on the left).
- **U8:** TX, RX, OUT, GND, VCC, left to right, seen from the antenna side with the pins at the top (owner's photo).
- **U6:** VIN+ and VOUT+ are on the same long side; VIN- and VOUT- are on the other. Component side up with the input end on the left: VIN- top left, VIN+ bottom left, VOUT- top right, VOUT+ bottom right. Read from the silkscreen on both faces (owner's photos, 2026-12-14). **Mount it component side up**: turned over or end for end, its connections are wrong and 24 V can reach the 5 V rail. Print VIN+, VIN-, VOUT+ and VOUT- on the carrier silkscreen.

## 3. Power
| Net | Path |
|---|---|
| 24V_IN | J1 (+) to F1 |
| 24V | F1 (1 A) to 24V on J2 and J3, U9 input, J4, U6 VIN+, and pressure P+ |
| 5V | U6 VOUT+ **or** J5, to JP1, U5 HV, U8 VCC, LCD and EC terminals |
| 5V_ESP | JP1 to U1 5Vin. Pull JP1 to use USB without the trunk |
| 3V3 | Both U1 3V3 pins, to U2 VCC, U3 and U4 VDD, U5 LV, U7 VCC, 1-Wire supply, and every 3.3 V pull-up. C1 at the pin |
| 12V | U9 (L7812) output to the flow-meter terminals |

**5 V source: fit one, never both.** Either solder U6, or wire the external LM2596 module to J4 (24 V out) and J5 (5 V in). Their outputs share a net, so two bucks would fight each other. Print "FIT U6 OR J4/J5 - NOT BOTH" beside them.

- **External LM2596 (first choice):** set it to 5.22-5.40 V before connecting it.
- **U6:** fixed at 5.0 V, below that target. Fit it only after the ADR-0012 bring-up test passes at 5.0 V and its continuous rating is shown to be at least 1.5 A.

## 4. Signal nets
| GPIO | Signal | Connection |
|---|---|---|
| 1 | PRESSURE_ADC | R_sense top through 10 kΩ; 100 nF from GPIO1 to GND |
| 2 | RADAR_OUT | U8 OUT through 1 kΩ; test pad TP6 |
| 4-7 | NODE_ID_0-3 | 10 kΩ pull-up to 3V3 each, and a wire link to GND. RO skid links GPIO4 only; tank links GPIO5 only |
| 8, 9 | I2C_SDA, I2C_SCL | U3, U4, and U5 LV1 (SDA) and LV2 (SCL); R1 and R2, 4.7 kΩ to 3V3 (see below) |
| 10, 47 | BTN_NEXT, BTN_HOLD | J16 with GND; no other parts |
| 11, 12 | HX711_DOUT, HX711_SCK | U7 DT through 1 kΩ, and U7 SCK |
| 13, 14 | RADAR_RX, RADAR_TX | U8 TX through 1 kΩ to GPIO13; GPIO14 to U8 RX |
| 15 | PULSE_PERMEATE | J6 SIG: 2.2 kΩ to 12V; 10 kΩ in series to the GPIO; 3.6 kΩ from the GPIO to GND |
| 16 | PULSE_CONCENTRATE | J7 SIG: same circuit |
| 17 | RS485_TX | U2 DI |
| 18 | RS485_RX | U2 RO through 1 kΩ; 10 kΩ pull-up to 3V3 on the GPIO side |
| 21 | RS485_DE_RE | U2 DE and RE, tied together; 1 kΩ to GND |
| 38 | ONEWIRE_DQ | J15 DATA; 4.7 kΩ to 3V3 |

Connect all four U1 GND pins to GND. Leave every other U1 GPIO, RST, TX and RX unconnected.

- **I2C pull-ups R1, R2:** footprints on every board. **Leave them empty on the RO skid node** (owner, 2026-12-14). Fit them on the tank node, which has no ADS1115 boards (about 2.7 mA per line with the LCD; proposed, not an owner decision). This rests on resistor markings; the owner will change resistors later if the bring-up test needs it (2026-12-14).
- **RS485 pair:** U2 A to trunk pin 4, U2 B to trunk pin 5, short and side by side. RJ45 pins 3 and 6 stay unconnected in the harness. The shield runs from J2 to J3 and does not touch GND.
- **RS485 bias R3, R4:** 390 Ω from A to 3V3 and from B to GND. Fit on **one board only**, at an end of the trunk.
- **RS485 termination:** none on the carrier. Use the module's `120_S` solder jumper, only at an end of the trunk.

### Analog inputs
| ADC input | Circuit |
|---|---|
| U3 (0x48): ADDR to GND | A0 = feed EC, A1 = permeate EC, each through a 10 kΩ / 10 kΩ divider. A2, A3 unconnected |
| U4 (0x49): **ADDR to 3V3** | A0 = feed, A1 = permeate, A2 = concentrate thermistor: reference resistor from 3V3 to the input, thermistor from the input to GND. A3 = 3V3 through a 10 kΩ / 10 kΩ divider |

ALRT is unconnected on both. Firmware must use this channel order. It follows ADR-0012, where the fourth 0x49 channel reads the 3.3 V rail. The version 2 reference design uses A2 for the rail instead.

## 5. Connectors
The owner solders a custom harness (2026-12-14). Field wiring lands on **2.54 mm pin headers**, the pitch the modules use (owner, 2026-12-14), instead of the earlier 5.08 mm wire holes. 1.0 mm holes, so a wire up to 0.8 mm (20 AWG) can be soldered in place of a plug. Every signal name is printed beside its pin. Each group keeps a pair of 3 mm cable-tie holes for strain relief, 6 mm apart and 4.6 mm behind the pin row, toward the board edge. The barrel jack (5.5 × 2.5 mm, to match the owner's supply plug; owner, 2026-12-14) and RJ45 jacks are part of the harness.

| Ref | Purpose | Pins, in order |
|---|---|---|
| J1 | 24 V supply input | +, -. Label "24 V ONLY - ONE SUPPLY" |
| J2, J3 | Trunk IN and OUT, in parallel | 24V (RJ45 pins 1, 2), GND (7, 8), A (4), B (5), SHIELD. Label "RO BUS - 24V". The harness follows `hardware/interconnect/pinout.yaml` |
| J4 | 24 V to external buck | 24V, GND |
| J5 | 5 V from external buck | 5V, GND |
| J6, J7 | Permeate and concentrate flow meters | 12V, SIG, GND |
| J8, J9 | Feed and permeate EC modules | 5V, SIG, GND |
| J10, J11, J12 | Feed, permeate and concentrate thermistors | T+, GND |
| J13 | Pressure transmitter | P+, P- |
| J14 | LCD, in the backpack's order | GND, 5V, SDA (U5 HV1), SCL (U5 HV2) |
| J15 | 1-Wire | 3V3, DATA, GND. The cable's "+5V" wire carries 3.3 V |
| J16 | Buttons | GPIO10, GPIO47, GND |
| J17 | Load cells, tank node only | E+, E-, A-, A+, to U7. The four-wire harness to the two half-bridge cells (ADR-0003) |

- The meters' built-in thermistors can use J11 and J12, so J6 and J7 do not depend on whether they are used.
- Keep J4 and J5 well apart: swapping them puts 24 V on the 5 V rail. They are at opposite corners: J4 low on the left edge, J5 at the top right.
- A plug on a 2.54 mm header fits either way round, and on the wrong header. Version 1 has no reverse-polarity protection. No keyed headers (owner, 2026-12-14): J1, J4 and J5 stay plain headers, kept apart on the board, and the harness must be checked before power is applied.

## 6. Carrier parts
Resistors are axial metal film, 1 %, 0.25 W unless stated. Quantities are footprints per board.

| Part | Qty | Use |
|---|---|---|
| 10 kΩ | 14 | EC dividers 4, 3V3 divider 2, pulse series 2, node ID 4, GPIO18 pull-up 1, pressure 1 |
| 4.7 kΩ | 3 | 1-Wire 1; I2C 2 (empty on the RO skid node) |
| 1 kΩ | 5 | GPIO18 series, GPIO21 pull-down, HX711 DT (tank node only), radar TX and OUT |
| 2.2 kΩ, 3.6 kΩ | 2 each | Flow pulses. Provisional until a real meter is measured |
| 390 Ω | 2 | RS485 bias, one board only |
| 470 Ω, 0.5 W | 1 | Pressure loop, J13 P- to R_sense. **Sacrificial:** raise it off the board, away from other parts |
| 100 Ω, 0.1 %, 0.25 W | 1 | R_sense, to GND |
| Thermistor reference | 3 | TBD; equals the thermistor's nominal resistance |
| C1: 22 µF solid tantalum, at least 10 V, radial | 1 | U1 3V3 to GND, close to the pin. + to 3V3 |
| 0.33 µF, 50 V, X7R or film, radial | 1 | U9 input to GND |
| 0.1 µF, 50 V, X7R or film, radial | 2 | U9 output to GND; GPIO1 to GND |
| U9: L7812, TO-220 | 1 | Upright, with clearance for a clip-on heatsink. About 0.6-0.7 W at the 50 mA meter allowance |
| F1: 1 A fast glass fuse, 3.6 × 10 mm, axial | 1 | The owner's part, soldered in. Pads 15.24 mm apart, which fit its leads (owner, 2026-12-14) |
| JP1 and 2-pin jumper cap | 1 | USB jumper |
| Node-ID wire links | 4 positions | |
| Test points | 6 | 24V, 12V, 5V, 3V3, GND, GPIO2 (radar OUT) |

## 7. Gates
The ADR-0012 bring-up test is not an ordering gate (owner, 2026-12-26). It runs on a breadboard or the first PCB, and also settles the pulse resistor values and whether 5.0 V is enough.

**Before layout**
- [x] All module dimensions are in section 2. The U2 and U5 row spacings are the nearest 2.54 mm multiples to the measurements, and the owner confirmed both on a hole grid.

**Before applying power**
- [ ] Power brick: check output voltage and polarity with a meter. Version 1 has no reverse-polarity protection.
- [ ] U6, if fitted: check its corner labels against the carrier silkscreen.
- [ ] Follow the power-up steps in `CARRIER_V1_BRINGUP.md`, section 3, and fill in its log.

**Before ordering**
- [ ] Fuse F1 has no stated DC rating. Check the power brick, then blow a spare fuse on it (`CARRIER_V1_BRINGUP.md`, section 1, steps 1 and 2). If it does not clear cleanly, choose a fuse with a stated DC rating before ordering, because its size may change the F1 footprint.
- [x] Radar U8 supply, logic level and pin order (ADR-0014), checked against the Hi-Link LD2410C manual V1.00 (2026-12-26): 5 V, 3.3 V logic, pins TX, RX, OUT, GND, VCC. All match the board.
- [x] Hole-grid fit: U2 rows 10 holes apart, U5 rows 4 holes apart. Both fit (owner, 2026-12-14).
- [x] ESP32 header `walk`: passed, every header label matched its GPIO (owner, 2026-12-14).
- [x] KiCad ERC clean (with KiCad's default global library tables installed; without them it reports only library-link warnings), and the netlist checked by `host_tools/tests/test_carrier_schematic.py` (2026-12-14). Repeat after any schematic change.
- [x] KiCad DRC clean and the board matches the schematic, checked by the same test (2026-12-14). Repeat after any board change.
- [x] Owner review of the layout: approved (owner, 2026-12-14).
- [x] 1:1 paper print with every real module and connector placed on it: `kicad/carrier-v1-fit-check-letter-1to1.pdf`, printed at 100 %. Lay each module parts side up (U8 antenna side up): its own pin labels must match the printed ones, because a mirrored footprint would pass every software check. Make a new print after any board change. Passed for the 100 × 100 mm board (commit 5f55e84): the scale bar measured exactly 100 mm and every module fitted (owner, 2026-12-14).

## 8. Check against the owner's general design rules (2026-12-26)
Rules 19-25 of the owner's electronics rules, which were written after this board was laid out. No circuit or layout change is needed.

| Rule | Result |
|---|---|
| 19. No mains on the board | Met. The 24 V brick is bought. **Open:** check its label for a safety certification mark |
| 20. One bought DC supply, a fuse at the input, a buck module for 5 V | Met. A supply plugged in at the main controller bypasses F1, so it needs its own fuse |
| 21. Outputs default to off | Met. The board drives no pump, valve or heater. The RS485 driver is held off at boot by the 1 kΩ on GPIO21 |
| 22. Hardware cutoff for fire, flood and injury | F1 is the only one, so it depends on the fuse check in section 7. **F1 does not protect the 5 V wiring:** 1 A at 24 V is 24 W, so a 5 V short of up to about 4 A may not blow it. The LM2596 module's own current limit is the only other protection, and it is not verified. Keep the J5 wires short and thick (20 AWG, the largest that fits) |
| 23. Half rating | Met, with one exception, below |
| 24. ESP32 by default | Met |
| 25. Four documents | Schematic, priced parts list and bring-up log exist. **Missing:** a wiring table with wire colours. Section 5 has the pins and destinations; the colours are for the owner to choose |

**Half rating, in normal operation:**

| Part | Load | Rating | Used |
|---|---|---|---|
| **U9 input voltage** | 24 V | 35 V absolute maximum | **69 %** |
| U9 output current | 50 mA (allowance) | 1.5 A | 3 % |
| C2 | 24 V | 50 V | 48 %; above half if the brick gives more than 25 V |
| C3 | 12 V | 50 V | 24 % |
| C1 | 3.3 V | 16 V (the part in `CARRIER_V1_ORDER.md`) | 21 % |
| R23, 470 Ω | 0.19 W at 20 mA | 0.5 W | 38 %. A wiring fault exceeds the rating, by design |
| R24, 100 Ω | 0.04 W at 20 mA | 0.25 W | 16 % |
| Pulse pull-ups, 2.2 kΩ | 0.07 W with the output low | 0.25 W | 26 % |
| Every other fitted resistor | 0.03 W or less | 0.25 W | 11 % or less |
| 24 V tracks, 1 mm | 1 A, limited by F1 | about 2 A at a 10 °C rise | 50 % |
| 5 V tracks, 1 mm | about 1.0 A (the reference budget of 0.82 A plus 0.2 A for the radar) | about 2 A at a 10 °C rise | about 50 % |

- **U9 exception:** accepted for version 1. ST specifies the L7812C's output for inputs of 14.5 to 27 V and its line regulation up to 30 V (DS0422 Rev 38, Tables 1 and 15), so 24 V is normal use. The supply is clean by version 1's conditions of use, and a different regulator would add cost.
- **Not checked, because the figures are not known:** the header pins, the JP1 cap, the harness wire and the thermistor resistors R18-R20. The headers and JP1 need at least 2 A per pin.
- F1 is sized to protect the wiring, and modules run within their supply range, so the half-rating rule does not cover them.
