# Carrier version 1: parts on hand and open questions

Recorded 2026-12-14 from the owner's photos and statements. The design is in ADR-0012, which wins over this file. Photos had no scale, so **no footprint may be taken from them**.

## Parts on hand
| Part | Known | Status |
|---|---|---|
| RS485 module, red | Chip MAX3485 (owner); pinout below | Use, powered from 3.3 V only, with the 1 kΩ pull-down on GPIO21 |
| Buck module, blue | LM2596S-ADJ (chip marking), trimmer-adjustable; capacitors marked 100 µF 50 V (input) and 220 µF 35 V (output) | Use from 24 V, off the board on 2-pin terminals. Set 5.22-5.40 V before connecting. The module's continuous current rating is not verified (ADR-0012 needs at least 1.5 A) |
| Adafruit DS2484 I2C to 1-Wire board | Header: VIN, GND, SCL, SDA, 1WIRE, SLPZ (silkscreen) | Not used in version 1 (GPIO38 drives 1-Wire). Keep in case long cables need it |
| DRV8833 board | Motor driver (silkscreen) | Not used. It is not a level shifter |
| ADS1115 board, blue | Header: VDD, GND, SCL, SDA, ADDR, ALRT, A0, A1, A2, A3 (silkscreen). Resistors marked 103 (10 kΩ) at SCL, SDA, ADDR and ALRT | Use, powered from 3.3 V only. The owner has the two the RO skid node needs (both the same board, owner) |
| 4-channel level shifter, small blue | Discrete-transistor type. One side: LV1, LV2, LV, GND, LV3, LV4; other side: HV1, HV2, HV, GND, HV3, HV4 (silkscreen). Resistors marked 103 (10 kΩ) on both sides of each channel. Transistor marking not read | Use for the LCD I2C: LV to 3.3 V, HV to 5 V |
| LCD, 2004A-V1.1 with HW-061 I2C backpack | 20 × 4 characters. Backpack header: GND, VCC, SDA, SCL (silkscreen). Address 0x20 (owner's marking; A0, A1 and A2 look bridged, which agrees for a PCF8574). Two resistors marked 472 (4.7 kΩ), probably the SDA and SCL pull-ups | Use from 5 V, through the level shifter |
| Adafruit TXB0108 level shifter | 8-channel, auto-direction (silkscreen) | **Do not use for I2C.** Its push-pull outputs conflict with open-drain lines and pull-ups |
| Small buck module, black | VIN+, VIN-, VOUT+, VOUT-; 15 µH inductor (marked 150); no trimmer visible; chip marking not readable. 5 V output, 35 V input (owner; taken as the maximum). Hole spacing (owner, 2026-12-14): 9 mm between + and - at each end, 14 mm between the input and output ends | Optional: it has a place on the PCB, as an alternative to the LM2596. Its input range suits 24 V, but 5.0 V is below the 5.22-5.40 V target, so it needs the ADR-0012 breadboard test to pass at 5.0 V, and a current rating of at least 1.5 A (unknown). The LM2596 module remains the first choice |
| HX711 board, green | Pins E+, E-, A-, A+, B-, B+ and GND, DT, SCK, VCC (silkscreen); a single VCC. 33.5 × 20.4 mm (owner, 2026-12-14) | Use one, on the carrier from 3.3 V, tank node only (ADR-0012) |
| HLK-LD2410C radar | Header TX, RX, OUT, GND, VCC (silkscreen); a regulator marked 6209A on board. 22 × 16 mm, header centred 2 mm from a long edge (owner, 2026-12-14) | Use on the carrier, from 5 V (ADR-0014) |
| Power brick | GPJYD, model CJ-2406 | Plug 5.5 × 2.5 mm coaxial (owner, 2026-12-14). Output voltage, current and polarity **not confirmed** |

## RS485 module
Two 4-pin headers, one near each end, with pins pointing down, so it can plug into sockets with its parts facing up. It also has a 3-way screw terminal, which the carrier does not need.

| Module pin | Carrier connection |
|---|---|
| RO (RXD) | GPIO18, through 1 kΩ, with the 10 kΩ pull-up on the GPIO side |
| RE, DE | Tied together on the carrier, to GPIO21 with its 1 kΩ pull-down |
| DI (TXD) | GPIO17 |
| VCC, GND | 3.3 V, GND |
| B, A | Trunk pins 5, 4 |

Pin order by silkscreen: RO, RE, DE, DI on one header; VCC, B, A, GND on the other. RO is opposite VCC, and DI is opposite GND.

Its 120 Ω terminator is in series with solder jumper `120_S`, which looks open in the photo. Leave it open except at an end of the trunk.

**Measured by the owner, 2026-12-14 (module unplugged):**

| Between | Reading | Meaning |
|---|---|---|
| DE to VCC / GND | 9.9 kΩ / 48 kΩ | 10 kΩ pull-up on DE |
| RO to VCC / GND | 9.9 kΩ / 48 kΩ | 10 kΩ pull-up on RO |
| A and B to VCC / GND | 9.9 kΩ / 48 kΩ | 10 kΩ pull-up on **each** line |
| A to B | 20 kΩ | Terminator off; agrees with two 10 kΩ pull-ups in series |

- **DE:** against the module's 10 kΩ pull-up, the original 10 kΩ pull-down would have left DE at 1.65 V while GPIO21 floats at boot, an undefined level that may enable the driver. The owner changed the pull-down to **1 kΩ** on 2026-12-14. DE then sits at 0.30 V, or 0.55 V if RE also has a 10 kΩ pull-up (not measured). GPIO21 sources about 3.3 mA while transmitting. Check the MAX3485 input-low limit in its datasheet; 0.8 V is assumed here and was not looked up.
- **RO:** the pull-up agrees with the carrier's own, so there is no conflict.
- **A and B:** the pull-ups are equal, so they give no idle bias. The carrier's 390 Ω pair is still needed. Two modules lower the calculated idle voltage only from 235.7 mV to 234.4 mV.

**Size (owner, 2026-12-14):** 38 × 16 mm; headers 25 mm apart; pin spacing about 2.5 mm. These are probably 25.4 mm and 2.54 mm. Confirm by plugging the module into perfboard: the rows should be exactly 10 holes apart.

## Still to measure
The owner deferred the remaining resistance checks and the brick's plug size (2026-12-14): resistors will be substituted later if needed, and external connections are a custom harness. They do not block the layout.
- [ ] RE to VCC: pull-up or not.
- [x] RS485 header positions (owner, 2026-12-14): rows 25 mm apart, one flush with a board end, the other 13 mm from the opposite end. This agrees with the 38 mm length.
- [x] RS485: the RO, RE, DE, DI row is the flush one (owner, 2026-12-14).
- [x] RS485: rows 10 holes apart, confirmed by fit (owner, 2026-12-14).
- [ ] ADS1115 board, unpowered: SCL and SDA to VDD (expect 10 kΩ), and ADDR to GND (expect 10 kΩ, which makes 0x48 the default; the 0x49 board then needs ADDR tied to VDD).
- [ ] Level shifter, unpowered: each LVx to LV and each HVx to HV (expect 10 kΩ).
- [ ] LCD backpack, unpowered: SDA and SCL to VCC (expect 4.7 kΩ).
- [x] ADS1115 board (owner, 2026-12-14): 28 × 17 mm; 23 mm from first to last pin centre, so 2.54 mm pitch. Held by its pins only.
- [x] ADS1115 board: pin row about 1 mm from the nearest long edge (owner, 2026-12-14). The photo suggests nearer 1.7 mm to the pin centres, so 1 mm may be to the pin or pad edge; the PCB clearance covers both.
- [x] Level shifter (owner, 2026-12-14): 15 × 12 mm, rows 10 mm apart (probably 10.16 mm), 2.54 mm pitch.
- [x] Level shifter: rows 4 holes apart, confirmed by fit (owner, 2026-12-14).
- [ ] Power brick: output rating, polarity, and plug outer and inner diameter. ADR-0012's barrel jack depends on it.

## Still needed before ordering the PCB
- ESP32 board: the header `walk` and a 1:1 paper print, both passed (owner, 2026-12-14). The USB connectors do not overhang, and height does not matter (owner, 2026-12-14).

These do not block the layout, because they only change which resistor is fitted: the thermistor reference value, the flow-pulse values, and the EC divider.

## Simulation
`sim/carrier-v1.falstad.txt` (passive circuits) and `sim/carrier-v1-full.falstad.txt` (full board, with stand-in signals for the ESP32). Open them with File > Open File at https://www.falstad.com/circuit/. Regulators are ideal and loads are budget figures, so they do not replace the breadboard test.

- **I2C:** with pull-ups of 10 kΩ on both ADS1115 modules and on each side of the level shifter (these match the resistor markings on the owner's boards, but are not measured), each line sinks 2.2 mA. A 4.7 kΩ pull-up on the LCD backpack, as its markings suggest, raises it to about 3.4 mA, above ADR-0012's 3 mA limit. The owner therefore decided (2026-12-14) to leave the carrier's two 4.7 kΩ I2C pull-ups unfitted on the RO skid node, which gives about 2.7 mA with no module rework. Measure the real modules first.
- **RS485 idle:** 236 mV with the bias fitted, 36 mV above the 200 mV receiver threshold. Without bias, the idle line can read as a false start bit.
