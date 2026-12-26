# ADR-0012: Sensor-node carrier board, version 1 (proof of concept)

**Status:** Proposed (2026-11-23; rewritten 2026-12-14 as the version 1 spec, with the choices below confirmed by the owner; pull-ups, series resistors and capacitor values added the same day; amended 2026-12-26: a breadboard is no longer required before ordering). Pending the bring-up test.

**Decision:** Every **sensor node** uses one **carrier board** design. Version 1 exists to prove that the design works. It assumes a benign environment: correct wiring, a clean 24 V supply and no surges. It therefore leaves out parts whose only job is to survive a fault. Version 2 adds them, after version 1 is proven.

## Conditions of use
Version 1 is acceptable only under these conditions.
- It runs on the bench or supervised. Its readings never permit RO production.
- It is monitoring hardware. It drives no pump or valve, and the hardwired protections stay independent (AGENTS.md rules 3 and 4).
- Wire it with the power off, and check polarity first. **A wiring mistake can destroy the board.**
- It is an open board on standoffs, kept away from water spray.

## What stays and what goes
A part stays if normal operation needs it. Dividers and level shifters stay, because a healthy 5 V or 12 V signal would damage a 3.3 V pin. There are two exceptions: a single 24 V fuse, kept because a short could otherwise overheat the wiring, and one sacrificial resistor in the pressure loop, which protects GPIO1 from a likely wiring mistake.

## Version 1 design
**Build:** a 2-layer KiCad board under `hardware/sensor-node/`, hand-soldered, with through-hole parts and sockets for ready-made modules.

| Function | Version 1 |
|---|---|
| Processor | Generic ESP32-S3 N16R8 board, silkscreen "ESP32-S3 2025-V1.4", on headers 25.4 mm apart (not the DevKitC-1 spacing) |
| Pins | `hardware/sensor-node/pinout.yaml` |
| 24 V input | Barrel jack, then a 1 A fuse, then the trunk and this board. It is the only fuse. One supply at a time (ADR-0013) |
| Trunk | Two RJ45 jacks in parallel (`hardware/interconnect/pinout.yaml`) |
| 5 V | One buck module: the owner's external LM2596 on 2-pin terminals (first choice), or the owner's small fixed 5 V module soldered to the board (owner, 2026-12-14). The PCB has places for both; **fit only one** |
| USB jumper | A 2-pin jumper in the 5 V feed to the ESP32 board |
| 3.3 V capacitor | 22 µF solid tantalum, at least 10 V, from the ESP32 board's 3V3 pin to GND, close to the pin. It keeps the board's 1117 regulator stable. It is polarized: + to 3V3 |
| 12 V for flow meters | L7812 (TO-220) from 24 V, with 0.33 µF from input to GND and 0.1 µF from output to GND, both 50 V X7R ceramic or film, close to the pins. The meter supply has no 24 V position, because the CF-B7 is rated 5-15 V |
| RS485 | 3.3 V module (MAX3485 or SP3485 type) with direction-control pins; 1 kΩ pull-down on GPIO21, strong enough to hold the driver off at boot against the 10 kΩ pull-up on the owner's module (`hardware/sensor-node/CARRIER_V1_PARTS.md`). GPIO18 (RX) has 1 kΩ in series from the module and a 10 kΩ pull-up to 3.3 V on the GPIO side, because the module's receiver output floats while the node transmits |
| RS485 idle bias | 390 Ω from A to 3.3 V and 390 Ω from B to GND, at one end of the trunk only. The MAX3485 is guaranteed fail-safe only with open inputs, not on a terminated idle bus. Count any bias resistors already on the modules |
| Module supplies | 3.3 V: both ADS1115 modules, the RS485 module, the HX711 board and the level shifter's low side. 5 V: the LCD, the presence radar and the level shifter's high side |
| Flow pulses (2) | 2.2 kΩ pull-up to 12 V, 10 kΩ in series to the GPIO, 3.6 kΩ from the GPIO to GND. The 10 kΩ also limits current into the pin, so there is no separate 1 kΩ |
| EC (2) | ADS1115 module at 0x48; 10 kΩ / 10 kΩ divider per input |
| Thermistors (3: feed, permeate, concentrate) | ADS1115 module at 0x49; one reference resistor per input from 3.3 V. The fourth channel reads the 3.3 V rail through a 10 kΩ / 10 kΩ divider |
| Pressure, 4-20 mA | Loop with a 470 Ω, 0.5 W series resistor between terminal P− and the 100 Ω sense resistor, which GPIO1 reads (ADR-0010, version 1 amendment). The 470 Ω is sacrificial: a wiring fault may destroy it |
| 1-Wire | GPIO38 directly, 4.7 kΩ pull-up to 3.3 V, devices powered from 3.3 V (ADR-0009) |
| Load cells (one bridge) | One HX711 board of the owner's type: green, 33.5 × 20.4 mm, a 6-pin row (E+, E−, A−, A+, B−, B+) and a 4-pin row (GND, DT, SCK, VCC) at opposite ends, a single VCC for analog and logic (owner, 2026-12-14). Mounted on the carrier by its pins, parts side up; tank node only. VCC from 3.3 V, so that DT can drive the ESP32 directly. 1 kΩ in series from DT to GPIO11; SCK on GPIO12. E+, E−, A− and A+ run to four header pins at the board edge for the four-wire harness to the two half-bridge cells (ADR-0003); B− and B+ are not connected. GPIO13 and GPIO14 are no longer used for load cells |
| Presence radar | HLK-LD2410C (ADR-0014), soldered by its pins, antenna side up; every node. VCC from 5 V. OUT to GPIO2 through 1 kΩ in series; its TX to GPIO13 through 1 kΩ in series; GPIO14 to its RX. Display-only |
| I2C pull-ups | 4.7 kΩ from SDA (GPIO8) and from SCL (GPIO9) to 3.3 V, on the carrier; bus at 100 kHz. Left empty on the RO skid node, where the modules' own pull-ups are enough (owner, 2026-12-14; confirm by measuring the modules) |
| LCD | I2C through a BSS138 level-shifter module |
| Node ID | Wire links on GPIO4-7, with 10 kΩ pull-ups |
| Buttons | Not fitted; GPIO10 and GPIO47 go to header pins |
| Field wiring | 2.54 mm pin headers, the pitch the modules use, for a custom harness that the owner solders (owner, 2026-12-14; replaces 5.08 mm wire holes to fit the 100 × 100 mm board). The RJ45 jacks, barrel jack and 1-Wire plug are on the harness, not the PCB |

**Pulse input levels (calculated):** with a 12 V supply, an open-collector output gives 12 × 3.6 / 15.8 = 2.73 V and a 12 V push-pull output gives 12 × 3.6 / 13.6 = 3.18 V. Both are above the 2.48 V the ESP32 needs (0.75 × 3.3 V). The meter must sink about 5.5 mA. The resistor values are provisional until a real meter is measured; an output of 5 V or less needs different values.

**I2C pull-ups:** plug-in modules usually carry their own pull-ups, in parallel with the carrier's. Each line must need at most 3 mA to pull low, the current at which the ADS1115 and PCF8574 low levels are specified. The carrier's 4.7 kΩ uses 0.70 mA. With the power off, measure SDA and SCL to 3.3 V, and the LCD side to 5 V, then check 3.3 V / R + 5.4 V / R(LCD side) ≤ 3 mA per line. If it is higher, remove module pull-ups.

**L7812:** the capacitor values are the ones the part is specified with (ST DS0422 Rev 38, Table 15; https://www.st.com/resource/en/datasheet/l78.pdf). The same table needs a 5 mA minimum load for regulation. The pulse resistors draw only about 1.5 mA, so the meters must draw the rest; check the 12 V rail with the real meters in the bring-up test.

**Series resistors:** the 1 kΩ parts limit current if a GPIO glitches as an output at power-up while a module drives it (`pinout.yaml`, `series_ohm`).

## Limits that stay
- No 5 V, 12 V or 24 V signal connects directly to an ESP32 pin. An ADS1115 or RS485 module powered from 5 V would break this rule through its own pull-ups or output.
- GPIO0, 3, 45, 46 (strapping), 19, 20 (USB), 35-37 (PSRAM), 43, 44 (console) and 48 (board LED) are not used. GPIO39-42 stay free for JTAG.
- **Set the buck's output before connecting it, and keep it below 5.5 V**, the limit of several parts on that rail. The calculated target is 5.22-5.40 V, which allows for a possible diode in the ESP32 board's 5Vin path. The bring-up test may allow 5.0 V.
- Do not use a 5 V RS485 module (MAX485 type): it would send 5 V into the ESP32.
- Many RS485 modules have a 120 Ω terminator fitted. Remove it on every node that is not at an end of the trunk.
- Connect USB only while the 24 V trunk is powered, or with the USB jumper pulled.

## Bring-up test
The owner decides whether to breadboard first; the first PCB may serve as the breadboard (owner, 2026-12-26). The test is therefore not a condition of ordering. It runs on the first complete RO skid node, breadboard or PCB, and other documents that say "ADR-0012 breadboard test" mean this test. It must show:
- RS485 talking to the main controller (issue #17), with both terminators and the bias fitted and no stray bytes while the bus is idle;
- pulses from a real flow meter, with its output type, wire colours and supply current recorded;
- a stable 3.3 V rail when fed from the owner's buck, including during Wi-Fi transmission, with the 22 µF capacitor fitted;
- a 12 V rail that stays in regulation with the meters connected;
- I2C pull-up current within 3 mA per line, with every module plugged in;
- a correct reading on every input, including 1-Wire on GPIO38.

Without a breadboard, the first PCB also tests the unknowns listed under "Open" below. A wrong guess may mean changing resistors or reworking the board. On that PCB, use the external LM2596 rather than the small 5 V module, which needs this test to pass first.

## Before ordering boards
Check the header map with the bring-up probe's `walk`, and check every footprint, especially the ESP32 header spacing, against a 1:1 paper print. The full checklist is in `hardware/sensor-node/CARRIER_V1_PCB_SPEC.md`, section 7.

Then order five bare boards and build one as the RO skid node. Build the tank node after the first one works.

## Deferred to version 2
Worked circuits for most of these are in `hardware/sensor-node/CARRIER_CIRCUIT_REFERENCE.md`. It is not binding, and this ADR wins where they differ. Older references to "ADR-0012 section N" mean section N of that file.
- Reverse-polarity protection, surge clamps and ESD parts.
- A fuse per node, and fuses on the meter, 1-Wire and pressure supplies.
- Clamps on every field input, so that miswiring does no damage, and the 3.3 V bleeder that supports them.
- The pressure loop's active current limiter and resettable fuse.
- Several 24 V supplies at once (ADR-0013).
- A dedicated 1-Wire chip, if long cables need it.
- Diagnostic buttons.
- The sealed IP65 wall box, with glands along the bottom edge and the LCD and buttons in the lid.
- SMD parts and factory assembly.

## Open (do not guess; AGENTS.md rule 5)
- Flow-meter output type, wire colours and supply current.
- EC module output range. The 10 kΩ / 10 kΩ divider is safe up to 5.5 V.
- Thermistor nominal resistance, which sets the reference resistors.
- Load-cell bridge resistance.
- The buck module's continuous current rating (at least 1.5 A). Neither of the owner's modules (LM2596S-ADJ, small fixed 5 V) has a verified rating, and the small one's 5.0 V output must first pass the bring-up test.
- Module details and measurements: `hardware/sensor-node/CARRIER_V1_PARTS.md`. PCB footprints, nets and connectors: `hardware/sensor-node/CARRIER_V1_PCB_SPEC.md`.
