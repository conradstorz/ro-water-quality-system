# ADR-0014: Presence radar on the sensor node

**Status:** Proposed (2026-12-14). The owner chose the module and wants it on the carrier. Its purpose, supply and mounting below are proposals awaiting the owner's confirmation.

**Decision:** The carrier board carries one **HLK-LD2410C** 24 GHz presence radar module (owner's part). It tells the sensor node whether someone is near, so that the LCD can show itself when a person walks up. Presence is **display-only**: it never permits or inhibits RO production, never enters `validity_mask` or the critical set, and never commands an actuator (AGENTS.md rules 3 and 4). A missing or faulty radar only means the LCD behaves as it does without one.

## Module
- 5-pin header on the parts side, marked TX, RX, OUT, GND and VCC, with the patch antennas on the other side. Its own 3.3 V regulator is on board (owner's photos, 2026-12-14). Four extra pads on one edge, including VIN and GND, are not used.
- Supply: 5 V from a source able to deliver more than 200 mA (79 mA average), with 3.3 V logic. Default serial rate 256000 baud, 1 stop bit, no parity. Confirmed 2026-12-26 in Hi-Link's LD2410C manual V1.00 (2022-11-7, machine-translated copy: https://tehno32.ru/sites/default/files/download/hlk_ld2410/hlkld2410c.pdf), sections 4.2, 5.1 and 7.
- Settings (range, sensitivity, hold time) can be changed over its serial link or with Hi-Link's phone app over Bluetooth.

## On the carrier (version 1, ADR-0012)
- Board 22 × 16 mm, the 5-pin header centred along a 22 mm edge, 2 mm in from it (owner, 2026-12-14). Soldered by its header pins, lying flat, with the antenna side facing up and away from the carrier. Nothing tall and no metal above the antenna. Any enclosure lid over it is plastic.
- VCC from 5 V, GND to ground.
- OUT to GPIO2 through 1 kΩ in series. GPIO2 was the spare ADC test pad.
- Serial link on the two GPIOs freed by the single HX711 (ADR-0003, ADR-0012). Radar TX to GPIO13 through 1 kΩ in series. GPIO14 to radar RX. The 1 kΩ resistors limit current into the two inputs, which can glitch at power-up, the same as the other push-pull sources on the carrier.

## Consequences
- The carrier gains one module footprint and two resistors. `pinout.yaml`, the KiCad design and the parts list change with the next board update.
- The radar may also sense moving water, fans or vibrating pipes near the skid. The firmware must treat presence as a hint for the display, not as a fact.
- The radar draws current all the time from the 5 V supply. Add it to the 5 V budget.

## Open (do not guess; AGENTS.md rule 5)
- Owner to confirm the purpose (LCD wake only), and the flat antenna-up mounting.
- LCD behaviour: what "show itself" means (backlight on, or leave a blank screen), the timeout after the last presence, and whether critical faults light the display without presence. This goes in `docs/specs/EXCEPTION_DRIVEN_LCD_AND_FAULTS_SPEC.md`.
- Whether presence is reported over Modbus. Doing that is a protocol change, and the value would be display-only like the 1-Wire names.
- The settings the firmware writes to the radar, if any.
