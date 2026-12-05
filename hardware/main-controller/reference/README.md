# Main controller reference: Hankerila HKL-EA8

Vendor and community documentation for the main controller board, gathered 2026-12-03, plus the owner's observations and the first bench results. The board was selected in ADR-0014. The previous candidate, the Waveshare ESP32-S3-ETH-8DI-8RO, is archived in `archive/waveshare-esp32-s3-eth-8di-8ro/`.

**Almost nothing here is verified on the bench.** Each fact carries its source. Confirm every item marked *unverified* before wiring field devices (AGENTS.md rules 3 and 5).

Source key:

| Key | Source |
|---|---|
| **V** | Vendor product introduction document (`HKL-EA8-product-introduction.pdf`) |
| **S** | Vendor schematic `SCH_HKL-EA8-V3.0.02.pdf` (dated 2025-11-08). It states that it "conceals the design of the power circuit and the USB download interface". |
| **D** | Vendor demo code (`Hankerila-EA8-demo-code.zip`) |
| **E** | ESPHome community device page (`esphome-device-page.html`) |
| **O** | Owner observation of the owner's board, 2026-12-03 |
| **B** | Bench measurement with esptool 5.7.0, 2026-12-03 |

## Sources

| Source | URL |
|---|---|
| Vendor repository (README, product document, demo zip with schematic). Commit `f925c7510eed`, 2025-11-08. | https://github.com/hankerila-MA/HKL-EA8 |
| Product introduction document, as hosted by the vendor's AliExpress store | https://ae01.alicdn.com/kf/Ae620593ec94549f19bfa5e83a9f93654S.pdf |
| ESPHome community config | https://devices.esphome.io/devices/hankerila-ea8/ |

The KinCony KC868-A8 uses the same LAN8720 pins and PCF8574 relay address (ESPHome page `kincony-kc868-a8`), so it may share a design ancestor. Nothing from it is used here.

## Files in this folder

| File | What it is |
|---|---|
| `HKL-EA8-product-introduction.pdf` | Vendor product document (14 pages), downloaded from the AliExpress CDN URL above. SHA-256 starts `bada25cb3b0ce056`. The vendor repository holds a different file of the same title (SHA-256 starts `773e345b1f2232db`), which is not stored here. |
| `SCH_HKL-EA8-V3.0.02.pdf` | Vendor schematic, extracted from the demo zip. SHA-256 starts `35e45211545f4132`. |
| `Hankerila-EA8-demo-code.zip` | Vendor demo package as downloaded: Arduino sketches, an ESPHome YAML (`0.esphome/Hankerila-EA8.yaml`), the schematic, screenshots and an ESPHome install video. SHA-256 starts `3b8ed7794fb8fb18`. Kept zipped. Reference only; vendor code must not ship (ADR-0007). |
| `esphome-device-page.html` | Saved copy of the ESPHome device page. SHA-256 starts `87130956307bcf2a`. |
| `datasheets/esp32_datasheet_en.pdf` | Espressif ESP32 chip datasheet |
| `datasheets/esp32-wroom-32e_esp32-wroom-32ue_datasheet_en.pdf` | Espressif ESP32-WROOM-32E/32UE module datasheet |
| `datasheets/Microchip_LAN8720A.pdf` | Ethernet PHY datasheet |
| `datasheets/Microchip_MCP4725.pdf` | DAC datasheet |

The PCF8574 and ADS1115 datasheets are already in `hardware/sensor-node/datasheets/` (`TI_PCF8574_SCPS068K.pdf`, `TI_ADS1115_SBAS444E.pdf`).

## Identity and bench results

| Item | Value | Source |
|---|---|---|
| Board | Hankerila HKL-EA8 | O |
| Module | Espressif ESP32-WROOM-32E. The owner read the marking as "esp32-wroom-32exx0h28"; the suffix is not decoded here. | O |
| Chip | ESP32-D0WD-V3, revision v3.0, 40 MHz crystal | B |
| Flash | 16 MB detected, JEDEC manufacturer `0x20`, device `0x4018`. Flash voltage set by strapping pin: 3.3 V. | B |
| PSRAM | None expected on a WROOM-32E (module datasheet). Not measured. | — |
| USB-serial | WCH CH340 (USB `VID_1A86&PID_7523`) | B |
| Buttons | Labelled `DL` (download, GPIO0) and `RES` (reset) | O, S |
| Supply | DC 12 V or 24 V | O, V |

**USB has no power path.** With a USB-A to USB-C cable and no DC supply, the board shows no sign of power and Windows sees no device. Two cables were tried, and the owner reports there is no power path from USB to the ESP32 (O). With the DC input powered, the CH340 enumerates (B). So the CH340 is powered from the board's own rail, and **flashing needs DC power**. The power and USB circuits are not in the schematic (S).

**Download mode works.** Hold `DL`, press and release `RES`, release `DL`; esptool then connects (B).

**The CH340 auto-reset works (B, 2026-12-04).** With the probe running, `pio run -t upload` entered the ROM bootloader with no button pressed, and esptool's RTS reset afterwards started the app. So DTR/RTS reach GPIO0 and EN, and opening the port with DTR or RTS asserted can reset the board. `ro-tools bringup --board hkl-ea8` keeps both released.

**Shipped firmware.** At power-up it switches the relays on in sequence and sounds the buzzer (O). What else it does is unknown.

**Backed up 2026-12-03 (B)** with `ro-tools bringup --board hkl-ea8 --pre-erase`:
- **Image:** `logs/hkl-ea8-factory-20261203-204615.bin`, 16,777,216 bytes, read in 1527 s at 115200 baud. SHA-256 `f0b69f801624e9104e96d593991b693f5a89ab803b8067db9f6bbc1740679fc5`.
- **Not in git:** `logs/` is ignored. Keep the image and its `.sha256` file outside the repository.
- **Restorable:** `FLASH_CRYPT_CNT = 0`, `ABS_DONE_0` and `ABS_DONE_1` are false, `JTAG_DISABLE` is false. Flash is not encrypted and secure boot is off, so the image is plaintext and can be written back to restore the factory state.
- **Contents:**
  - bootloader at 0x1000;
  - Arduino's default 4 MB partition table (nvs, otadata, app0 and app1 at 1.25 MB each, spiffs, coredump), so only the first 4 MB of the 16 MB flash is partitioned;
  - `app0` holds an Arduino build (`arduino-lib-builder`, ESP-IDF v4.4.7, built 2024-03-05, which is the Arduino-ESP32 2.0.x line);
  - `app1` is empty.
- esptool's `get-security-info` is not implemented by the ESP32 ROM; the eFuse summary covers the same flags.

**Bring-up probe, 2026-12-04 (B).** `firmware/hkl_ea8_bringup` (MVP) was flashed, replacing the vendor firmware. Capture: `ro-tools bringup --board hkl-ea8`, log `logs/hkl-ea8-bringup-20261204-160729.log`. Nothing was connected to any terminal.
- **I2C bus:** a read-based scan of 0x08-0x77 found exactly 0x24, 0x26, 0x48 and 0x60, the four devices the sources name.
- **Relays:** the boot-time all-off write (`0xFF` to 0x24) was acknowledged about 15 ms after reset, and the port read back `0xFF`.
- **Inputs:** 0x26 reads `0xFF` with nothing connected (no input active).
- **ADS1115:** registers at their power-on defaults (config `0x8583`, thresholds `0x8000`/`0x7FFF`).
- **MCP4725:** status shows a power-on reset; the DAC register and the EEPROM both hold code 2048 (mid-scale) with normal output (power-down bits 0). **So DAC1 is not 0 V at power-up.** With the 5 V supply and the gain-2 stage drawn (S), it would sit near 5 V. Not measured. Leave `DAC1` unconnected.
- **Chip:** 16 MB flash detected, no PSRAM, 240 MHz. The build's prebuilt sdkconfig reports a 4 MB flash size; the app partition fits in 4 MB, so this does not matter for the probe.

## ESP32 pin map

| GPIO | Function | Source | Notes |
|---|---|---|---|
| 0 | `DL` button | S, O | Strapping pin (low at reset = download mode) |
| 1, 3 | UART0 TX, RX to the CH340 | S (`U0T`, `U0R`) | Console and flashing |
| 2 | Net `GPIO2` through R107 | S | Destination not shown. Strapping pin. |
| 4 | I2C SDA | V, S, D, E | Shared bus (see "I2C bus") |
| 5 | I2C SCL | V, S, D, E | Strapping pin |
| 12 | Buzzer (`BEEP` through R106) | V, S, D, E | Strapping pin MTDI: must be low at reset for a 3.3 V flash supply. B reports 3.3 V, so it is low. |
| 13 | RS485 TX (DI of U22) | V, S, D, E | |
| 14 | RS485 RX (RO of U22 through buffer U23) | V, S, D, E | The ESPHome page also puts `one_wire` on GPIO14. That conflicts with S and D; see "HMI / 1-Wire port". |
| 15 | HMI RX, or 1-Wire bus 1 (jumper H2) | V, S, D | Strapping pin MTDO |
| 16 | HMI TX, or 1-Wire bus 2 (jumper H2) | V, S, D | |
| 17 | LAN8720 reference clock output (`CLK_NET`) | V, S, D, E | `ETH_CLOCK_GPIO17_OUT` in D |
| 18 | LAN8720 MDIO | V, S, D, E | |
| 19, 21, 22 | EMAC TXD0, TX_EN, TXD1 | S | Fixed RMII pins |
| 23 | LAN8720 MDC | V, S, D, E | |
| 25, 26, 27 | EMAC RXD0, RXD1, CRS_DV | S | Fixed RMII pins |
| 32 | IR transmitter | V, S, D, E | 38 kHz carrier (V) |
| 33 | IR receiver | V, S, D, E | |
| 34, 35, 36, 39 | Nets `GPIO34`, `GPIO35`, `GPIO36`, `GPIO39` | S | Destination not shown. These are input-only pins. |
| 6-11 | Module flash | ESP32 datasheet | Not usable |

Ethernet PHY address 0 and no PHY power pin (`ETH_POWER_PIN -1` in D, `phy_addr: 0` in E). The PHY's `nRST` is on net `RST_NET`, whose driver is not shown (S).

## I2C bus (GPIO4 SDA, GPIO5 SCL)

| Address | Device | Function | Source |
|---|---|---|---|
| `0x24` | PCF8574 U14 | Relay outputs 1-8 | V, S, D, E |
| `0x26` | PCF8574 U41 | Inputs X1-X8 | V, S, D, E |
| `0x48` | ADS1115 U46 | Analog inputs | V, S, D, E |
| `0x60` | MCP4725 U43 | DAC output. The schematic text says "MCP4825"; U43's 6-pin pinout and every other source say MCP4725. | V, S, D, E |

Pull-ups to 3.3 V are drawn beside each PCF8574: R54-R56 and R25-R27 (S). Resistors drawn beside the ADS1115 (R61, R62) and the MCP4725 (R65, R66) connect to the 5 V net (S). Both chips run from 5 V (S). Values and fitting are not shown. **Measure the idle SDA and SCL voltage before connecting anything to the bus.** ESP32 GPIOs are not 5 V tolerant (ESP32 datasheet).

The same bus is brought out on the two expansion connectors (see below).

## Relay outputs

- **Drive chain (S):**
  - PCF8574 U14 pins P0-P7 drive nets OT1-OT8, which have resistor-network pull-ups (RN1, RN2) to 3.3 V.
  - OT1-OT8 go into U74 and U75, two 14-pin hex logic gates. **The schematic does not name the part.**
  - Their outputs OUT1-OUT8 drive U18, an 18-pin array with pins Input 1-8, GND, COM and Output 1-8. That pinout matches a ULN2803-type Darlington driver; COM is on 12 V.
  - U18 drives RLY1-RLY8, the coils of relays K17-K24, which are fed from 12 V.
- **Relays:** marked JQC-3FF, 12VDC-1ZS(551), contacts 10 A 277 VAC / 12 A 125 VAC (V, photo).
  - The terminals are `NOn`, `PCOMn`, `NCn` for each channel (S); V's photo labels them NO, COM, NC.
  - This is a resistive contact rating; the project never switches the pump motor through a board relay (`docs/safety/SAFETY_REQUIREMENTS.md`).

**Relay polarity: the sources disagree, and the bench settled it:**

| Source | Relay energized when the PCF8574 pin is |
|---|---|
| Vendor ESPHome YAML in the demo zip (`inverted: false`) | HIGH |
| Vendor demo `2_Wire_PCF8574_Input_trigger_output.ino` (prints "Relay 1 turned ON" after writing LOW) | LOW |
| ESPHome community page (`inverted: true`) | LOW |

**Resolved by observation (2026-12-03): LOW = energized, HIGH = de-energized.**
- With `DL` held during power-up, the ROM bootloader runs and nothing writes the I2C bus, so the PCF8574 stays in its power-on state with every pin HIGH.
- The owner reports that this "stops any relay actions from happening" and that there is no sign of the usual boot sequence (O).
- So HIGH is de-energized, U74/U75 invert the signal, and the vendor ESPHome YAML (`inverted: false`) is wrong for relays.
- **Still to confirm:**
  - NO-COM continuity with a meter in that state, for all eight relays;
  - the U74/U75 marking (optional; it would confirm the inversion).

## Digital inputs X1-X8

- **Circuit (S, V):** each input Xn goes through a series resistor (R1-R8) to a 4-pin optocoupler (U1-U8) with a dual-colour indicator LED.
  - The LED lights red for NPN and green for PNP (V).
  - The optocoupler outputs IND1-IND8 go to PCF8574 U41, with pull-ups.
- **Active input reads LOW** at the PCF8574. The vendor input demo treats LOW as "pressed" (D), and the ESPHome page inverts the inputs (E).
- **S1 is the common of all eight input optocouplers** (S):
  - NPN mode: S1 to DC+, inputs switched to GND.
  - PNP mode: S1 to GND, inputs switched to DC+.
- **Not stated by any source:**
  - input voltage range, threshold and current;
  - isolation rating;
  - whether the optocouplers are bidirectional parts (the NPN/PNP choice implies it).

## Analog inputs and output

Terminal P11 carries, in order: 5V, ANALOG01, ANALOG02, GND, DAC_OUT1 (S). The owner reads the labels `DAC1`, `ADC1`, `ADC2` on the board (O).

| Channel | Path | Range | Source |
|---|---|---|---|
| ADS1115 AIN0-AIN1, differential | Current-transformer input on a 3.5 mm jack J6 (PJ325) with an L-C filter. The vendor demo uses an SCT013-30A-1V. | CT dependent | V, S, D |
| `ADC1` to AIN2 | Op-amp U73.1 on the 12 V rail, then AIN2 | 0-5 V | V, S. The ESPHome page's table says 0-10 V; V and S both say 0-5 V. |
| `ADC2` to AIN3 | 200 Ω 0.1 % shunt R60, then op-amp U73.2, then AIN3 | 0/4-20 mA (20 mA × 200 Ω = 4.0 V) | V, S |
| `DAC1` | MCP4725 (5 V supply), then op-amp U45 non-inverting with gain 2 (Rf R63 = Ri R64 = 10 kΩ), 12 V rail | 0-10 V, load 40-60 mA, ±0.5 % FS | V, S, D |

The ADS1115 runs from 5 V (S). None of these channels is part of the RO design (ADR-0014).

## RS485

| Item | Value | Source |
|---|---|---|
| Transceiver | MS2548 (U22) on 5 V. Automatic direction control: no DE/RE pin from the ESP32. | V, S |
| RX path | RO through R67 to buffer U23 (5-pin, OE#, VCC 3.3 V), then GPIO14 | S |
| TX path | GPIO13 to DI | S |
| Termination | R71, 120 Ω across A-B. No jumper is drawn, so it appears to be always fitted. | S, V (photo shows R71 "120R") |
| Bias | R69 and R70 are drawn on A and B; values not shown | S |
| Protection | Series fuses F1 and F2 on A and B; D41-D43 | S |
| Terminal | P12: two pins, A and B. **No GND/reference terminal.** | S, V (photo) |
| Isolation | None drawn: the transceiver runs from the board's own 5 V | S |
| Rate | Up to 115200 bit/s | V |

**Bench, 2026-12-04 (B), nothing connected to P12:** the probe's `rs485 tx` sent `0x55` for 3 s on UART1 (GPIO13 TX, GPIO14 RX).
- 9600 8N1: 3040 bytes accepted, 0 heard back, 0 UART errors. 19200 8E1: 5376 bytes, 0 heard back, 0 errors. The byte counts match the line rate for 3 s plus the UART buffers, so the UART ran at the set rate.
- **The board does not hear its own transmission.** That suggests the MS2548's receiver is disabled while it drives, which would mean a Modbus master on this board needs no echo stripping.

**Bench, 2026-12-04 (B), with the PC's USB-RS485 adapter** (FTDI FT232R, COM3) on P12 and nothing else on the bus:
- **Board to PC:** during `rs485 tx` the adapter received every byte: 3040 of 3040 `0x55` at 9600 8N1 and 5376 of 5376 at 19200 8E1. **The P12 `A`/`B` labels match the adapter's A/B.**
- **Both directions:** `rs485 echo` with `ro-tools rs485-echo --frames 500 --adapter-echo no` passed at both test points: 500 of 500 frames, board RX = TX (10109 and 10404 bytes), 0 UART errors, 0 self-heard. Round trip 24-76 ms, mostly PC-side USB latency. This adapter does not hear its own transmission: in the first run every frame came back exactly once, and the one-way test had shown those copies were the board's.
- **The board drives the bus whenever GPIO13 is not driven high.** One `0x00` reached the adapter at every UART1 stop or restart, and one during an ESP32 reset and boot. With UART1 open, TX idles high and the transceiver stays in receive. So the auto-direction circuit treats a released or low DI as data and drives a "0" until the UART takes the pin. How long the bus stays driven during a reset is not measured (scope or meter).

## Ethernet, Wi-Fi, Bluetooth

- **Ethernet:** LAN8720A PHY over RMII to an RJ45 jack with magnetics, 10/100 Mbit/s (V, S).
- **Wi-Fi and Bluetooth:** 2.4 GHz Wi-Fi 802.11b/g/n and Bluetooth 4.2 from the module (V).
- The ESPHome page says Wi-Fi and Ethernet cannot be used together. That is an ESPHome limitation, not a stated hardware limit.

## HMI / 1-Wire port and jumper H2

- **Connector P15** (4 pins): GND, TX, RX, 5V (S, and silkscreen "GND TX RX 5V", O).
- **Jumper H2** (2 × 3 pins): labelled HMI on one side and 1-WIRE on the other (O, S). The owner describes it as two jumper blocks; the schematic draws one 6-pin header.
  - **Caps on left and centre: HMI.** P15 is a UART on GPIO15 (RX) and GPIO16 (TX). The vendor HMI demo uses 9600 8N1 and toggles relays on text commands (D).
  - **Caps on centre and right: 1-Wire.** Two 4.7 kΩ pull-ups are switched in (S). GPIO15 and GPIO16 each become a 1-Wire bus, and the vendor demo reads one DS18B20 on each (D).
- **Pull-up rail is unconfirmed.** The demo comment says the 1-Wire pull-up goes "between 5V and DATA" (D). Measure the idle voltage on GPIO15 and GPIO16 in 1-Wire mode before trusting it (ESP32 GPIOs are not 5 V tolerant).
- The ESPHome page's `one_wire` on GPIO14 conflicts with S and D, which both put 1-Wire on GPIO15/16.

## I2C expansion connectors

- **The owner sees two connectors labelled `IIC PORT`.** Both have SDA, SCL and GND; the fourth pin is +5 V on one and +12 V on the other (O).
- **The schematic names them** "5V IIC expansion port" (P17: SDA, SCL, GND, 5V) and "12V IIC expansion port", meant for the vendor's DO8 relay and ADI16 input expansion boards (P0: 12V, GND, SCL, SDA) (S).
- The product document also shows a 4-pin `SHT3X` sensor header (P01) on the same bus (V, S).
- All of them carry the board's internal I2C bus, the one that also drives the relays (see safety finding 3).

## Buzzer and IR

- **Buzzer:** on GPIO12 through R106 and a transistor (S, D).
- **IR:** transmitter on GPIO32 and receiver module on GPIO33 (V, S, D).

## Power

- **Input terminal CN15:** GND, GND, 12V/24V (V, photo). DC 12 V or 24 V (V, O).
- **Protection:** the vendor claims overvoltage, undervoltage and overcurrent protection, with no values (V). The power circuit is not in the schematic (S).
- **Rails seen on the schematic:**
  - 12 V: relay coils, U18 COM, the op-amps, the 12 V expansion port.
  - 5 V: RS485, ADS1115, MCP4725, the HMI port, the 5 V expansion port.
  - 3.3 V, and a separate 3VNET for the PHY.
- **Unknown:** whether the 12 V rail is the input itself when the board runs from 12 V, and the input voltage limits.

## Programming (vendor)

- **Arduino IDE:** the vendor uses Arduino-ESP32 core 2.0.17, board "NodeMCU-32S", and Renzo Mischianti's PCF8574 library (V, D).
- **ESPHome:** an ESPHome YAML on the esp-idf framework is included (D).
- **Runtime choice:** the project's runtime is still ADR-0007 (C++ on Arduino-ESP32 ≥ 3.0 with PlatformIO). The vendor's core version is not adopted (ADR-0014).

## Safety-relevant findings

These bear on `docs/safety/SAFETY_REQUIREMENTS.md` and on AGENTS.md rule 3.

1. **Relay power-up state: off (observed 2026-12-03).**
   - A PCF8574 has no reset input. Its pins go HIGH at power-on (TI datasheet) and keep their last state across an ESP32 reset.
   - With `DL` held at power-up, no relay acted (O). So HIGH is de-energized, and the relays start off until firmware writes the port.
   - **Still true:** a relay that firmware has energized stays energized through an ESP32 reset, hang or watchdog reset until firmware writes it off or power is removed (finding 3).
   - **Firmware rule:** the relay port byte is active-low. Write `0xFF` (all off) as the first I2C action after every boot. Never write `0x00`, which energizes all eight.
   - Confirm with a meter (NO-COM open on all eight relays) before connecting loads.
2. **The shipped firmware switches relays on its own.**
   - At power-up it cycles the relays (O). The vendor demos also switch relays from the digital inputs, from HMI serial commands and from web pages (D).
   - Treat the shipped firmware as unknown. Connect no load and no RS485 bus while it is loaded.
3. **Relays and inputs depend on a shared I2C bus that leaves the board.**
   - A bus fault, including one on an expansion cable, freezes the relays in their last state and stops input reads.
   - A hung or resetting ESP32 does not release the relays either (finding 1).
   - Firmware must treat any I2C error as a fault. The hardwired interlocks remain the protection.
   - Do not use the expansion connectors in the RO build without a decision.
4. **The "magnetic latching" claim is contradicted.**
   - The product document says the relays "adopt magnetic latching technology" (V).
   - The schematic shows single-coil relays driven continuously from 12 V through the Darlington array, which is how a non-latching relay is driven (S).
   - Bench check, with no load: energize a relay, remove DC power, and confirm NO-COM opens.
5. **RS485 is not isolated** and has no reference terminal. Its 120 Ω termination and bias resistors appear to be always fitted. See WIRING.md section 3. **The board drives the bus while GPIO13 is released** (reset, boot, UART stopped; bench 2026-12-04): firmware must open UART1 early in boot and never stop it, and the nodes must tolerate one garbage character when the controller resets.
6. **The board uses strapping pins:** GPIO12 (buzzer), GPIO15 (HMI/1-Wire), GPIO5 (SCL), GPIO2 and GPIO0.
   - A device on the HMI port that pulls GPIO15 low at reset only silences the ROM boot log.
   - Anything that holds GPIO12 high at reset selects a 1.8 V flash supply and stops the boot (ESP32 datasheet).
7. **Possible 5 V on ESP32 pins:** check the I2C and 1-Wire pull-ups (sections above).

## Still open

- Meter confirmation of relays off at power-up with `DL` held (polarity observed 2026-12-03: LOW = energized); relay state during reset and with firmware hung; U74/U75 marking (optional).
- Relay release on power loss (finding 4).
- Input voltage range, thresholds, current and isolation for X1-X8.
- I2C idle voltage, and which pull-ups are fitted.
- RS485 bias resistor values, and the measured termination.
- Supply input range, power circuit, and the 12 V rail source.
- What the shipped firmware does (backed up 2026-12-03, replaced 2026-12-04; not analysed).
- `DAC1` voltage at power-up (the MCP4725 EEPROM holds mid-scale).
- How long the RS485 bus is driven to "0" during an ESP32 reset and boot (GPIO13 released).
- Where the GPIO2 and GPIO34/35/36/39 nets go.
- Safety approvals: none stated.
