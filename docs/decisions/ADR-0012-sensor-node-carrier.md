# ADR-0012: Sensor-node carrier board, version 1 (proof of concept)

**Status:** Proposed (2026-11-23; rewritten 2026-12-14 as the version 1 spec, with the choices below confirmed by the owner). Pending the breadboard test.

**Decision:** Every **sensor node** uses one **carrier board** design. Version 1 exists to prove that the design works. It assumes a benign environment: correct wiring, a clean 24 V supply and no surges. It therefore leaves out parts whose only job is to survive a fault. Version 2 adds them, after version 1 is proven.

## Conditions of use
Version 1 is acceptable only under these conditions.
- It runs on the bench or supervised. Its readings never permit RO production.
- It is monitoring hardware. It drives no pump or valve, and the hardwired protections stay independent (AGENTS.md rules 3 and 4).
- Wire it with the power off, and check polarity first. **A wiring mistake can destroy the board.**
- It is an open board on standoffs, kept away from water spray.

## What stays and what goes
A part stays if normal operation needs it. Dividers and level shifters stay, because a healthy 5 V or 12 V signal would damage a 3.3 V pin. The one exception is a single 24 V fuse, kept because a short could otherwise overheat the wiring.

## Version 1 design
**Build:** a 2-layer KiCad board under `hardware/sensor-node/`, hand-soldered, with through-hole parts and sockets for ready-made modules.

| Function | Version 1 |
|---|---|
| Processor | Generic ESP32-S3 N16R8 board, silkscreen "ESP32-S3 2025-V1.4", on headers 25.4 mm apart (not the DevKitC-1 spacing) |
| Pins | `hardware/sensor-node/pinout.yaml` |
| 24 V input | Barrel jack, then a 1 A fuse, then the trunk and this board. It is the only fuse. One supply at a time (ADR-0013) |
| Trunk | Two RJ45 jacks in parallel (`hardware/interconnect/pinout.yaml`) |
| 5 V | The owner's external buck module, on 2-pin terminals |
| USB jumper | A 2-pin jumper in the 5 V feed to the ESP32 board |
| 12 V for flow meters | L7812 (TO-220) from 24 V, with input and output capacitors. The meter supply has no 24 V position, because the CF-B7 is rated 5-15 V |
| RS485 | 3.3 V module (MAX3485 or SP3485 type) with direction-control pins; 10 kΩ pull-down on GPIO21 |
| RS485 idle bias | 390 Ω from A to 3.3 V and 390 Ω from B to GND, at one end of the trunk only. The MAX3485 is guaranteed fail-safe only with open inputs, not on a terminated idle bus. Count any bias resistors already on the modules |
| Module supplies | 3.3 V: both ADS1115 modules, the RS485 module, HX711 VDD and the level shifter's low side. 5 V: HX711 VCC, the LCD and the level shifter's high side |
| Flow pulses (2) | 2.2 kΩ pull-up to 12 V, 10 kΩ in series to the GPIO, 3.6 kΩ from the GPIO to GND |
| EC (2) | ADS1115 module at 0x48; 10 kΩ / 10 kΩ divider per input |
| Thermistors (3: feed, permeate, concentrate) | ADS1115 module at 0x49; one reference resistor per input from 3.3 V. The fourth channel reads the 3.3 V rail through a 10 kΩ / 10 kΩ divider |
| Pressure, 4-20 mA | Bare loop with a 100 Ω sense resistor to GPIO1 (ADR-0010, version 1 amendment) |
| 1-Wire | GPIO38 directly, 4.7 kΩ pull-up to 3.3 V, devices powered from 3.3 V (ADR-0009) |
| Load cells (2) | Sockets for SparkFun HX711 boards with SJ2 open; tank node only |
| LCD | I2C through a BSS138 level-shifter module |
| Node ID | Wire links on GPIO4-7, with 10 kΩ pull-ups |
| Buttons | Not fitted; GPIO10 and GPIO47 go to header pins |
| Field wiring | 5.08 mm screw terminals. The 1-Wire plug goes on the cable |

**Pulse input levels (calculated):** with a 12 V supply, an open-collector output gives 12 × 3.6 / 15.8 = 2.73 V and a 12 V push-pull output gives 12 × 3.6 / 13.6 = 3.18 V. Both are above the 2.48 V the ESP32 needs (0.75 × 3.3 V). The meter must sink about 5.5 mA. The resistor values are provisional until a real meter is measured; an output of 5 V or less needs different values.

## Limits that stay
- No 5 V, 12 V or 24 V signal connects directly to an ESP32 pin. An ADS1115 or RS485 module powered from 5 V would break this rule through its own pull-ups or output.
- GPIO0, 3, 45, 46 (strapping), 19, 20 (USB), 35-37 (PSRAM), 43, 44 (console) and 48 (board LED) are not used. GPIO39-42 stay free for JTAG.
- **Set the buck's output before connecting it, and keep it below 5.5 V**, the limit of several parts on that rail. The calculated target is 5.22-5.40 V, which allows for a possible diode in the ESP32 board's 5Vin path. The breadboard test may allow 5.0 V.
- Do not use a 5 V RS485 module (MAX485 type): it would send 5 V into the ESP32.
- Many RS485 modules have a 120 Ω terminator fitted. Remove it on every node that is not at an end of the trunk.
- Connect USB only while the 24 V trunk is powered, or with the USB jumper pulled.

## Before ordering boards
Breadboard one complete RO skid node. It must show:
- RS485 talking to the main controller (issue #17), with both terminators and the bias fitted and no stray bytes while the bus is idle;
- pulses from a real flow meter, with its output type, wire colours and supply current recorded;
- a stable 3.3 V rail when fed from the owner's buck, including during Wi-Fi transmission;
- a correct reading on every input, including 1-Wire on GPIO38.

Also check the header map with the bring-up probe's `walk`, and check every footprint, especially the ESP32 header spacing, against a 1:1 paper print.

Then order five bare boards and build one as the RO skid node. Build the tank node after the first one works.

## Deferred to version 2
Worked circuits for most of these are in `hardware/sensor-node/CARRIER_CIRCUIT_REFERENCE.md`. It is not binding, and this ADR wins where they differ. Older references to "ADR-0012 section N" mean section N of that file.
- Reverse-polarity protection, surge clamps and ESD parts.
- A fuse per node, and fuses on the meter, 1-Wire and pressure supplies.
- Clamps on every field input, so that miswiring does no damage, and the 3.3 V bleeder that supports them.
- The pressure loop's current limiter.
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
- LCD module.
- The buck's model and its continuous current rating (at least 1.5 A).
