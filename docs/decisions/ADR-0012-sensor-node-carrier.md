# ADR-0012: Sensor-node carrier board

**Status:** Proposed (2026-11-23; rewritten 2026-12-14 to drop early limits). Pending owner review and Stage D bench verification.

**Decision:** Every **sensor node** is built on one **carrier board** design, the same for every node type. Version 1 favors a simple board, few SMD parts and low fabrication cost. This ADR fixes only what is listed here. Worked circuits, calculations and measured board facts are in `hardware/sensor-node/CARRIER_CIRCUIT_REFERENCE.md`, which is not binding. Older references to "ADR-0012 section N" mean section N of that file.

## Decided
- **Processor:** the project's preferred ESP32-S3 board (owner, 2026-12-14): the generic ESP32-S3 N16R8 board with silkscreen "ESP32-S3 2025-V1.4", on headers. Its pin order matches the DevKitC-1, but its header rows are 25.4 mm apart. Measured dimensions are in `hardware/sensor-node/CARRIER_V1_DESIGN_NOTES.md`.
- **Pins:** `hardware/sensor-node/pinout.yaml` is the GPIO map.
- **5 V supply:** an external buck converter, not on the carrier board.
- **Flow-meter supply:** 12 V, separate from the 5 V supply. The regulator type is free, linear or switching. The supply jumper has no 24 V position, because the CF-B7 is rated 5-15 V.
- **1-Wire:** no support chip is required; an ESP32-S3 GPIO may drive the bus.
- **SMD parts** are acceptable where they simplify the board, for example the ADS1115 and the LCD level shifter.
- **Enclosure:** a sealed IP65 wall box with glands along the bottom edge and the LCD and buttons in the lid.
- **Design files:** KiCad, under `hardware/sensor-node/`.

## Limits that stay
These come from safety rules or part ratings, not from early design choices.
- The carrier is monitoring hardware. It drives no pump or valve, and the hardwired protections stay independent (AGENTS.md rules 3 and 4).
- No 5 V, 12 V or 24 V signal connects directly to an ESP32 pin. Every field input has protection against miswiring.
- GPIO0, 3, 45, 46 (strapping), 19, 20 (USB), 35-37 (PSRAM), 43, 44 (console) and 48 (board LED) are not used. GPIO39-42 stay free for JTAG.
- The 5 V supply must stay below 5.5 V, the limit of several parts on that rail, and high enough for the ESP32 board's own 3.3 V regulator. The calculated band is 5.22-5.40 V; the bench check of the 5Vin path may allow a plain 5.0 V supply.
- The external buck's input must survive the trunk surge clamp (53.3 V with the SMBJ33A).
- Connect USB only while the 24 V trunk is powered, unless the 5 V feed to the ESP32 board is disconnected.

## Open
- Who solders the SMD parts, and so the parts list.
- Which front ends version 1 carries. All of them was agreed before the owner asked for a simpler board.
- The external buck model.
- The 1-Wire GPIO circuit. GPIO38 is free and proposed; until it is settled, `pinout.yaml` and the 1-Wire entries in the hardware docs still show the DS2482-100.
- A third thermistor input: the register map has three process temperatures, the reference circuit has two inputs.
- Owner facts: flow-meter output type, EC module output range, thermistor nominal resistance, load-cell bridge resistance, LCD module, 1-Wire connector cavities.

**Before ordering boards**, these must pass on the bench: the 5Vin diode path and 1117 dropout, the header `walk`, the header row spacing, RS485 (issue #17), and the flow-meter output type and wire colours.

Session notes, including recommendations not yet answered: `hardware/sensor-node/CARRIER_V1_DESIGN_NOTES.md`.
