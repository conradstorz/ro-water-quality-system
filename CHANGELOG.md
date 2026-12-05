# Changelog
## 0.1 — 2026-11-10
- Initial Git-ready architecture, subsystem spec, Modbus contract, hardware and safety scaffolding.

## Draft 0.3
- Added optional 20x4 I2C sensor-node LCD specification and ADR-0004.

## Draft 0.4 — 2026-11-11
- Specified exception-driven LCD fault priority, deterministic arbitration, controller-status freshness, and fail-safe display behavior.
- Added optional atomic Modbus FC16 display-only controller-status extension (holding registers 220–227); input measurement addresses unchanged.
- Added fault-code catalog, ADR-0005, and LCD fault-injection acceptance matrix.

## Firmware runtime decision — 2026-11-12
- Added ADR-0007 (proposed): C++ on Arduino-ESP32 (>= 3.0) with PlatformIO for both boards, framework-independent logic library tested on the host; MicroPython and ESPHome rejected (ESPHome on component-model fit, not Modbus server support).

## Permeate diversion decision — 2026-11-12
- Added ADR-0006 (proposed): permeate diversion is a normally closed quality-control dump valve on a tee drain branch, not a fail-to-drain safety function.
- Updated safety requirements, P&ID, acceptance tests, main-controller relay K3 description and AGENTS.md rule 3 to match; added permeate back-pressure requirement (highest line point about 5 ft above membrane).

## Stage A protocol tooling — 2026-11-11
- Added `ro_tools` host package: register-map validator, Python codec generator, simulated Modbus sensor node (TCP and serial RTU) with fault injection, pymodbus-based client, and `ro-tools` CLI.
- Added machine-readable enums, controller-flag bits, and fault codes to `protocol/register_map.yaml` (additive; protocol remains 1.1, no address/scale/signedness/access change).
- FC03 read-back of status registers 220–227 is permitted; status writes with inconsistent fault code/severity/count are rejected.
- Corrected `protocol/examples/sample_snapshot.json` protocol version to 1.1.
- Client verifies every reply against its request (function code, register count, FC16 echo, exception code) and raises `ProtocolError`; exception errors report the request's function code.
- Status-block safeguards: `ControllerStatus` has no defaults, `read_status()` returns `None` for a never-written block, the simulated bank exposes `last_status_sequence_progress_ms` (schema models `require_sequence_progress`), and the boot counter saturates and flags overflow on `reboot()`.
- Simulator logs each rejected request at WARNING with its reason (`bank.last_rejection`) and ignores requests with function code >= 0x80; added `ro-tools -v`.
- Schema hardening: duplicate YAML mapping keys and duplicate `critical_validity_bits` are rejected, Python keywords and unusable generated member names are rejected, wrong-typed values are reported as violations instead of `TypeError`, and generated masks use bitwise OR.
- Serial simulator: suppresses the echo of its own transmission and splits closely spaced RTU frames by request length instead of discarding the merged burst.

## Multi-node bus and RJ45 interconnect — 2026-11-13
- Protocol 1.2: added `node_type` (register 133) and `installed_mask` (register 134) for node identity on a multi-node bus. No existing address, scale, signedness or access changed; `validity_mask` must be a subset of `installed_mask`, and the simulator rejects a violation.
- Simulator: per-node profiles (`node_type`, `installed_mask`), a `Bus` that routes requests by unit id (1..15), and a `pressure_failed` preset (needs a pressure channel; rejected for tank nodes).
- `monitor` reference model: per-node health (OK, MISSING, WRONG_NODE, STALE, INVALID) and a production-permit check that fails closed. A backward or non-advancing sequence, a node reset not acknowledged by boot counter, a missing critical node, and an empty critical mask all deny production. A critical `NodeConfig` must require at least one validity bit.
- CLI: `ro-tools read --unit-id N` and `ro-tools sim --nodes TYPE:ID,...`.
- Interconnect: ADR-0008 (RJ45 24 V node bus, RS485 on the center pair, daisy chain, red cable and jacks, Ethernet hazard), pinout in `hardware/interconnect/pinout.yaml`, and `NODE_BUS_INTERCONNECT.md`. The pinout doc is checked against the YAML by a test.
- Optional pressure channel documented for every node. Not installed is not a fault; installed but implausible or lost is. The independent hardwired pressure cutoff remains mandatory.
- Hardware docs: main controller and power docs now state that the controller runs from the same 24 V supply as the node bus. Valve and contactor-coil rail voltage is TBD (12 V in the earlier plan). Termination, bias, trunk length, voltage drop, per-node current and transceiver choice remain TBD.

## 1-Wire input protocol — 2026-11-13
- Protocol 1.3: 1-Wire block 140-199, additive. Header (device count, bus status, scan generation, age) plus 8 slots of 7 words (64-bit ROM ID, primary, secondary, status); fault bit 10 `onewire_bus_fault`; polling window 100-199 (100 words). No existing address, scale, signedness or access changed; 1-Wire bits are not in validity or critical masks.

## 1-Wire hardware docs and ADR-0009 — 2026-11-13
- ADR-0009 (proposed): monitoring-only 1-Wire input, controller-side ROM-ID binding, single polling window 100-199; critical 1-Wire, a second poll block and paged access rejected.
- `pinout.yaml` `onewire:` section, `NODE_BUS_INTERCONNECT.md` 1-Wire section, sensor-node `HARDWARE_SPEC.md` front end and acceptance cases. Connector cavities, ratings, pull-up, GPIO, polyfuse and cable length are TBD. Checked by `test_interconnect_docs.py`.

## RO feed pressure transmitter and ADR-0010 — 2026-11-23
- ADR-0010 (proposed): Lefoo LFT2000 0-16 bar 2-wire 4-20 mA on the RO feed, loop powered from the 24 V trunk through an LM317 current limiter (about 29 mA) and PTC, 100 ohm sense resistor read directly by ESP32-S3 GPIO1 (ADC1_CH0) through 10 kohm, 100 nF and a BAT54S clamp. A shorted transmitter reads as overrange, not damage. Monitoring only; bit 6 stays non-critical; no software pressure trip. NE43 interpretation: 3.8-20.5 mA valid, outside sets `pressure_fault`.
- Same front end on every node; 4-20 mA is the only pressure signal. The solder jumper, the 0.5-4.5 V option and the tank node ADS1115 are removed.
- No protocol change: `pressure_raw_adc` keeps u16/counts and documents ESP32 12-bit counts. Full scale 232.1 psi fits `ro_feed_pressure_psi_x10`.
- Updated sensor-node hardware spec, Modbus spec, register reference, calibration and acceptance plan; checked by `test_pressure_docs.py`.

## 1-Wire device names, protocol 1.4 and ADR-0011 — 2026-11-23
- ADR-0011 (proposed): the owner names 1-Wire devices by ROM in `config/onewire_bindings.yaml`; the main controller sends each node the bound ROMs it reports as a display-only name table. Per-value entries, node-side NVS names and names in the input block rejected; controller firmware embedding deferred.
- Protocol 1.4, additive: holding 240-322 (83 registers, `write_multiple_only`, one FC16 write, FC03 read-back), `protocol/ONEWIRE_NAME_TABLE.md`. Invalid writes are rejected whole and the previous table is kept; RAM only; a 1.3 node answers ILLEGAL_DATA_ADDRESS. Names never affect validity, health or `production_permitted`. No existing address, scale, signedness or access changed.
- Owner decision (option A): column 20 of every LCD row on every page is reserved for a fault indicator: a space in normal operation, `*` while any WARNING or CRITICAL fault is active. Labels are 1-11 characters (`label_max_chars: 11`); 1-Wire rows are label + space + 7-character value + column 20. 1-Wire pages join NORMAL rotation after diagnostics and never preempt. Both LCD specs, LCD fault tests and the acceptance plan updated.
- Host tools: bindings validation, name-table codec and node-side validation (including all-zero ROM rejection), simulator support, reference LCD renderer with a column-20 indicator, `ro-tools onewire scan | validate | push` (`push` exits 4 for an unsupported node). Docs checked by `test_onewire_names_docs.py`.
- `protocol/examples/sample_snapshot.json` and the README `validate` example now say protocol 1.4.

## LCD texts fit columns 1-19 — 2026-11-23
- `STARTING / DATA WAIT` becomes `STARTING: DATA WAIT`.
- Row 4 of critical pages shows `RO: <text>` from a fixed per-state table (`START FLUSH`, `STOP FLUSH`, `MAINTENANCE`, ...) instead of raw enum names.
- Fault page header: `!! CRITICAL` / `! WARNING` with `n/m` right-aligned to column 19; counts above 99 show `99+`.
- Checked by `test_lcd_texts_docs.py`.

## Sensor-node carrier board and ADR-0012 — 2026-11-23
- ADR-0012 (proposed): an ESP32-S3-DevKitC-1-N16R8 on headers (owner decision 2026-11-24; the DevKitC-1-N8 is EOL). GPIO35-37 belong to the octal PSRAM.
  - GPIO map in `hardware/sensor-node/pinout.yaml`. It avoids strapping, USB, JTAG, UART0, octal-PSRAM and RGB-LED pins; GPIO1 stays pressure; buttons on GPIO10 and GPIO47.
  - Trunk input: MF-R065 PTC, MBRS3100, SMBJ33A, LMR36015 buck to 5 V, and the DevKitC SGM2212 for 3.3 V.
  - Per-node budget: 286.0 mA from 24 V, replacing the 200 mA assumption.
  - THVD1450 failsafe RS485 with SM712. Termination: controller cap on, far-end node J_TERM. Conditional controller bias values.
  - Universal pulse front end. DS2482-100 1-Wire master (0x18) with MF-R010 and TPD1E10B06.
  - ADS1115 at 0x48/0x49 with divider and clamp. HX711 with DVDD on 3.3 V (SparkFun board, SJ2 open). PCA9306 for the LCD.
  - BOM, and datasheets in `hardware/sensor-node/datasheets/`.
- Review fixes: a 120 ohm 3V3 bleeder sinks the worst-case 24 V fault injection (26.4 mA), because the DevKitC LDO cannot sink; 1 kohm series resistors on push-pull-driven pins that glitch at power-up (GPIO11, 13, 15, 16, 18); LMR36015 inductor 15 µH per Table 10-1.
- Corrected the 1-Wire ROM notation line in `NODE_BUS_INTERCONNECT.md`: the CLI prints wire order, family byte first and CRC last.
- HX711 excitation is 4.30 V AVDD, not 5 V.
- ADR-0008/0009 TBD lines, interconnect, power and controller wiring docs updated. Checked by `test_sensor_node_carrier_docs.py`. The 1-Wire guards in `test_interconnect_docs.py` now require ADR-0012 values instead of TBD for the closed keys.

## Sensor-node carrier reworked for the owner's ESP32-S3 board — 2026-11-25
- ADR-0012: the owner now uses a generic ESP32-S3 N16R8 board, DevKitC-1 pin-compatible (silkscreen ESP32-S3 2025-V1.4), instead of the DevKitC-1-N16R8. The DevKitC-1 user guide stays the pin-compatibility reference; the GPIO map is unchanged. Photos are in `hardware/sensor-node/reference/`.
- The board's regulator is a generic 1117-3.3, designed to AMS1117 maximums (1.3 V dropout at 0.8 A, θJA 90 °C/W). The old path (buck 5.0 V, 1N5819HW D2, possible on-board SL diode) gave 4.04 V against the 4.60 V needed. The buck is raised to 5.31 V nominal (RFBB 23.2 kΩ, 0.1 % resistors, 5.22-5.40 V). A first revision also replaced D2 with a TI LM66100 ideal diode (4.713 V, RON 120 mΩ max); see the owner decision below.
- Added C_3V3 (22 µF tantalum) for 1117 stability. Budget is now 305.6 mA from 24 V. The Wi-Fi-off rule stays (Wi-Fi TX gives TJ 141 °C at 50 °C ambient). EC modules, the LCD module and a 5 V flow meter must accept 5.40 V (owner facts).
- New Stage D items: RGB LED GPIO, 5Vin SL diode, SL orientation, IN-OUT/USB-OTG jumpers, 1117 temperature and dropout, 3V3 oscillation, `esptool` genuineness check.
- AMS1117 and LM66100 datasheets added. `test_sensor_node_carrier_docs.py` checks the 1117 limits and the dropout headroom.
- Owner decision (same day): D2 is deleted and no ideal diode replaces it; the buck feeds the board's 5Vin pin directly. With the buck still at 5.22-5.40 V and one on-board SL diode assumed, the 1117 input is 4.772 V (172 mV margin; 73 mV against the 1117's 3.399 V output maximum). Operating rule: connect USB only while the 24 V trunk is powered (recorded in ADR-0012, HARDWARE_SPEC and the acceptance plan). The LM66100 option is recorded as rejected.
- Bench (esptool v5.7.0 `flash-id`, COM port): ESP32-S3 (QFN56) v0.2, embedded PSRAM 8 MB AP_3v3 (not R8V; GPIO47/48 are 3.3 V), 16 MB flash (0x1C/0x7018), USB bridge WCH CH343. The genuine-module and bridge bench items are closed in ADR-0012.
- Bench note: static review of the board's factory flash dump (SHA-256 `cd0f30ac…273e`, kept outside the repo). It is Espressif's stock `led_strip` demo (IDF v4.4-dev, 2021), with no Wi-Fi, TCP/IP or Bluetooth stack linked, erased NVS and phy_init partitions, matching image hashes, and no data past the app. Recorded in ADR-0012 section 1.
- RGB LED GPIO closed: the factory firmware's RMT config drives a WS2812 on GPIO48, and the owner saw the LED colour-cycle under it. `pinout.yaml` now excludes only 48; GPIO38 becomes an unassigned spare (20 usable pins). The board's three discrete LEDs (red, green, blue) are recorded, and what drives them is a new Stage D item.

## Sensor-node bring-up probe firmware — 2026-11-25
- `firmware/bringup/`: a bench-only ESP-IDF 5.5 firmware (PlatformIO `espressif32@6.13.0`, `framework = espidf`) for the ESP32-S3 N16R8 clone board. Not the node runtime; ADR-0007 is unaffected. It prints every board fact as `PROBE <section>.<key>=<value>`: build and clocks, chip and eFuse fields, strap latch, flash ID/size/throughput, a full PSRAM pattern test, heap and partitions, die temperature, brownout, USB-Serial-JTAG, a passive pull-up/pull-down scan and ADC1 read of every header candidate, a 32 kHz crystal start test on GPIO15/16, BOOT-button events and an RGB LED cycle on GPIO48. Ends with `report.not_covered` (the meter/scope Stage D items).
- A `pin_policy` module is the only GPIO-configuring code: flash/PSRAM, USB and UART0 pins are never touched, straps are read-only, GPIO48 is RMT-only. Default boot drives no header pin; `drive` and `sweep` (discrete-LED identification) need `arm` then `arm YES`. `walk` maps header silkscreen to GPIO.
- Flash mode is DIO: the flash vendor 0x1C is not in ESP-IDF's QIO-enable table. The default env links no Wi-Fi; the `bringup_wifi` env adds a passive scan for the PCB/IPEX antenna question.
- Host tools: `ro-tools bringup --port COMx` captures the report to `logs/bringup-<ts>.log` and `.json`; `--pre-erase` runs only allowlisted read-only `esptool`/`espefuse` commands. Tests: `test_bringup_capture.py` (parser, allowlist refuses write/erase/burn in both spellings, GPIO calls confined to `pin_policy.c`).
- Bench run on the owner's board, 2026-11-25: factory image erased, probe flashed, and results recorded in ADR-0012 section 1. The results: no burned security eFuses; 8 MB PSRAM with 0 errors; flash 0x1C/0x7018, 16 MB, DIO; no 32 kHz crystal; no load on any free GPIO; BOOT is GPIO0.
- Fixes found on the bench: a 1 kHz FreeRTOS tick (at 100 Hz the 5 ms button poll rounded to 0 ticks and starved IDLE0); `sweep`/`walk` ignore the CR/LF that ends a command; the pre-erase SFDP read uses 4-byte calls (esptool v5's limit).

## Node-ID jumpers replace the DIP switch — 2026-11-25
- Owner decision: hardwired jumpers from GPIO4-7 to GND set the node ID (RO skid: GPIO4; tank: GPIO5). GPIO map, pull-ups, ID range and protocol are unchanged. `pinout.yaml` kind `dip` is now `id_jumper`; ADR-0012, ADR-0008, hardware specs, Modbus spec and carrier test updated.

## Sensor-node RS485 slice agreed — 2026-11-25
- ADR-0007 accepted. First slice (one DS18B20 over RS485) and bench wiring recorded in `firmware/sensor_node/README.md`; bench-only direct-GPIO 1-Wire noted in ADR-0009.
- Spec section 5 now defines `critical_age_ms` for a node with no critical channel (65535), when operational is set, and `sensor_error_code` 0. The simulator follows the first. No protocol version change.

## Sensor node answers a snapshot read on the PC — 2026-11-25
- First sensor-node firmware (issue #12): framework-independent node logic and a minimal in-repo Modbus RTU server (functions 03, 04) serving input 100-199 and holding 200-202, with hardware behind interfaces. It builds as a PC program (PlatformIO `native`) that speaks RTU over a local socket. No sensors, no ESP32 build, no actuator code.
- The node reports protocol 1.3 as its own capability (the register map stays 1.4; no map change).
- `ro-tools generate [--check]` now also writes and verifies the C++ header `firmware/lib/ro_protocol/src/ro_registers.hpp`.
- Client: `SensorNodeClient.rtu_over_tcp`. Tests build the node and check it at the wire (`test_node_wire.py`); they need `pio` and `g++` on PATH.
- ADR-0007 amended: in-repo server, pytest wire seam as the native test framework, `native@1.2.1` pinned; ESP32 platform pin left TBD.
- Holding 202 `device_id` now equals the node's unit ID, in the firmware and the simulator (owner decision). No address, type or access change; no protocol version change.

## Sensor node builds for the ESP32-S3 — 2026-11-27
- New `esp32s3` env (issue #17): pioarduino `platform-espressif32` 55.03.313 pinned by URL (Arduino-ESP32 3.3.13); `native` is still the default and keeps its platform, but now also gets the strict flags in `lib/sensor_node/library.json` and uses the separate PlatformIO directory below.
- Arduino adapters in `firmware/sensor_node/src/esp32/`: UART1 (19200 8E1, optional driver-enable, off by default), `micros()` clock, node-ID jumpers. 2006 us frame gap. No actuator, protocol or register change.
- The Modbus RTU server discards the next received frame if it is exactly the reply it just sent, so an echoing transceiver does not draw a spurious exception. Tested on the PC (`test_node_wire.py`).
- Not yet run on hardware; transceiver direction control and echo behavior are TBD.
- Both sensor-node envs now use their own PlatformIO directory, `~/.platformio-pioarduino` (downloads again on first build), so the new platform does not replace the bring-up probe's packages.
- ADR-0007 amended with the platform pin; sensor-node README has build and flash steps.

## Flow meter identified — 2026-11-30
- Recorded the owner's CF-B7 flow meter in `hardware/plumbing/FLOW_METER_CF-B7.md`: **G1/2 BSPP (parallel) threads on both ends, not American NPT**, so adapters are required; F = 11 x Q (660 pulses/L nominal); 5-15 V supply, so the carrier pulse-supply jumper must be on 5 V; built-in NTC. Specs from retailer listings; output type, NTC values and calibration still TBD. P&ID, sensor-node hardware spec and TODO updated.
- Flow-meter supply agreed at 12 V (owner decision): ADR-0012 adds a separate 12 V buck U8 (part TBD) beside the 5 V buck and a 5/12/24 V JP_SUPPLY; the CF-B7 runs on 12 V, never 24 V.

## Trunk power injection at any node — 2026-11-30
- Added ADR-0013 (proposed, owner decision): every carrier gets a 24 V barrel jack where the trunk rail begins. A supply may be plugged into any node, several at once; each jack has a chain fuse, reverse-polarity block and OR-ing diode. The controller may have its own supply or run from the trunk. Parts, chain-current limit and controller-end interface TBD. ADR-0008, ADR-0012, interconnect, power and controller wiring docs amended.
- ADR-0013: the jack diode D_INJ is an onsemi MBRS3100T3G Schottky (reverse block and OR-ing in one part); ideal-diode controller rejected for now. About 1 A chain current is thermally comfortable; jack TVS and F_INJ still open.
- ADR-0013: jack chain fuse F_INJ is a 5 x 20 mm fast-acting 1.25 A glass fuse (owner decision, cost); chain load at most 0.94 A; D_INJ needs RthJA at most 63 C/W to survive 2.5 A for 2 min.
- ADR-0013: F_INJ lowered to 0.75 A fast-acting (owner decision: conservative until a measurement shows the need). D_INJ needs no extra copper at this rating. The computed two-node budget (611 mA) exceeds its 0.56 A continuous limit, so measure the chain in Stage D and raise to 1.25 A if needed.
- ADR-0013: F_INJ is now 1 A fast-acting (the owner already holds these). Continuous limit 0.75 A covers two nodes (611 mA). D_INJ needs RthJA at most 79 C/W (a little more than 600 mm2 copper). Fuse body size and DC rating to confirm.
- ADR-0013: F_INJ is the owner's generic 3.6 x 10 mm axial F/1A 250 V glass fuse, soldered in. No DC rating or time-current curve, so it is bench-checked in Stage D and D_INJ stays sized for the worst case.

## Main-controller board bring-up probe — 2026-12-01
- Added `firmware/controller_bringup/`: a bench-only Arduino-ESP32 probe for the Waveshare ESP32-S3-ETH-8DI-8RO (pinned pioarduino 55.03.313). It records the relay expander state before any write at boot, plus chip, flash, PSRAM, straps, VDD_SPI eFuse, I2C, RTC, DI and BOOT readings. Commands drive the RGB LED, buzzer, SD card, W5500 Ethernet (DHCP only), passive Wi-Fi/BLE scans (counts and RSSI only) and RS485 echo/transmit. Relays require arming, switch one at a time and never follow inputs. The task watchdog is on, and `wdt test` shows whether a relay survives a watchdog reset. Built only; not yet run on the board.
- `ro-tools bringup --board controller` (no reset; `--pre-erase` makes a full 16 MB backup of the shipped image) and `ro-tools rs485-echo` (adapter self-echo detection, ok/timeout/mismatch/short counts, round-trip times).

## Controller probe: Modbus master test — 2026-12-02
- `firmware/controller_bringup`: `modbus read <unit> <3|4> <addr> <count>` and `modbus poll <n> [period_ms]` make the probe a read-only Modbus RTU master at 19200 8E1 (FC03/FC04 only, constants from `ro_registers.hpp`). They report outcome counts, self-echo, reply gaps and timing. Frames end on the expected length, never on a gap. UART1 RX buffer raised to 1024 bytes. Built only; not yet run on the board.
- `ro-tools sim --serial ... --stats SECONDS`: the PC end prints `rtu: requests= responses= bad_frames= echo_stripped= silent=` periodically and on exit. No protocol change.

## Main controller is the Hankerila HKL-EA8 — 2026-12-03
- **Bench finding:** the board on the bench identified (esptool, read-only) as an ESP32-D0WD-V3 behind a CH340, not the Waveshare ESP32-S3. The owner identified it as a Hankerila HKL-EA8 and chose it as the main controller (ADR-0014, accepted). Nothing was erased or flashed.
- **Archived:** the Waveshare spec, wiring, vendor reference, controller bring-up probe and its two plans are in `archive/waveshare-esp32-s3-eth-8di-8ro/`, with a restore guide. The ESP32-S3 datasheets moved to `hardware/sensor-node/datasheets/`; ADR-0010 and ADR-0012 paths updated.
- **New docs:** `hardware/main-controller/` has a new HARDWARE_SPEC, WIRING and `reference/README.md`. The reference README covers:
  - the vendor product document, schematic V3.0.02 and demo code (stored);
  - the ESPHome page and chip datasheets;
  - the pin map and I2C devices;
  - the owner's observations: jumper H2 HMI/1-Wire, HMI port, 5 V and 12 V I2C ports, DL/RES buttons, no USB power path;
  - safety findings.
- **Safety:** relay polarity is unknown. Vendor sources disagree, and the PCF8574 powers up HIGH, so the relays may all energize at power-up. Relays hold their state through an ESP32 reset or hang. RS485 is not isolated and has fixed 120 ohm termination. Bench checks are listed in `docs/TODO.md`.
- **Relay polarity observed** (owner, same day): with `DL` held at power-up no relay acts. So the PCF8574's power-on HIGH is de-energized, the relay port byte is active-low (`0xFF` = all off), and the relays start off. The vendor ESPHome YAML has relay polarity backwards. Meter confirmation is still a TODO.
- **Amended:**
  - ADR-0001: the controller is not an ESP32-S3.
  - ADR-0007: board change, PCF8574 init and watchdog notes.
  - ADR-0013: supply is DC 12 or 24 V, not 7-36 V.
  - README, implementation brief, Modbus spec wording, power plan and TODO also updated.
  - Dated design specs and plans are left as history.
- **Host tools:** no behavior change. Help text, docstrings and README now say `--board controller`, its ESP32-S3 pre-erase backup and `rs485-echo` target the archived Waveshare probe. The probe policy test follows the probe to the archive. An HKL-EA8 backup path is a TODO.


## HKL-EA8 factory firmware backup — 2026-12-03
- `ro-tools bringup --board hkl-ea8 --pre-erase`: a read-only backup of the HKL-EA8 main controller (ADR-0014). It runs `esptool --chip esp32` identification, then a full 16 MB `read-flash` to `logs/hkl-ea8-factory-<ts>.bin`, then `espefuse summary`. Every esptool step uses `--after no-reset`, so the vendor firmware is not restarted. `--board hkl-ea8` without `--pre-erase` exits 1, since there is no probe yet.
- `--chip` is now an allowlisted parameter (`esp32s3`, `esp32`); the existing plans are unchanged.
- The controller and HKL-EA8 backups share `run_factory_backup`. A complete image now gets a `<image>.sha256` file beside it.
- **Bench, 2026-12-03:**
  - The owner's board's factory firmware is backed up: 16 MB, 1527 s, plaintext (no flash encryption or secure boot), SHA-256 in `hardware/main-controller/reference/README.md`.
  - It is an Arduino-ESP32 2.0.x build (ESP-IDF v4.4.7) on the default 4 MB partition table.
  - The first run showed that the ESP32 ROM lacks `get-security-info`, so the step was removed from the plan.
- The `.sha256` file is now written with an LF line ending; on Windows it had CRLF, which `sha256sum -c` rejects.

## HKL-EA8 bring-up probe (MVP) — 2026-12-04
- `firmware/hkl_ea8_bringup`: a bench probe for the HKL-EA8 on Arduino-ESP32 3.3.13 (`esp32dev`, 16 MB). The first I2C action after every boot writes `0xFF` (all relays off) to the relay expander. It prints a read-only report: boot record, chip, I2C scan, relay and input ports, ADS1115 registers, MCP4725 status and EEPROM. Commands: `report`, `inputs watch`, `relay off`, `eth`/`eth off`. It never energizes a relay, drives a GPIO, writes the DAC or transmits on RS485.
- `host_tools/tests/test_hkl_ea8_bringup_policy.py` checks the source: no GPIO calls, I2C writes only in `i2c_bus.cpp` and only all-off or an ADS1115 pointer select, the all-off write first in `setup()`, and a classic ESP32 16 MB target.
- `ro-tools bringup --board hkl-ea8` without `--pre-erase` now captures the probe report (no DTR/RTS pulse, sends `report`).
- RS485 check: `rs485 tx <baud> <8N1|8E1>` (send `0x55` for 3 s, count self-heard bytes) and `rs485 echo <baud> <8N1|8E1>`, with the archived Waveshare probe's echo contract so `ro-tools rs485-echo` works unchanged. Only `rs485.cpp` may use UART1; tests check that, the GPIO13/14 pins and the 5 ms echo idle against the host tool.
- **Bench, 2026-12-04:** flashed over the vendor firmware. I2C found exactly 0x24, 0x26, 0x48 and 0x60; the all-off write was acknowledged and read back `0xFF`. The MCP4725 EEPROM holds mid-scale, so `DAC1` is not 0 V at power-up. The CH340 auto-reset works. `rs485 tx` at 9600 8N1 and 19200 8E1: the UART ran at the set rate and the board heard none of its own transmission.
- **RS485 bench, 2026-12-04, FTDI USB-RS485 adapter:** every `rs485 tx` byte reached the adapter (A/B labels match); `ro-tools rs485-echo --frames 500 --adapter-echo no` passed at 9600 8N1 and 19200 8E1 (500/500, 0 UART errors). The transceiver drives a `0x00` onto the bus whenever GPIO13 is released, so the probe now opens UART1 idle at boot (19200 8E1) and ends it only to change settings; a test checks this.
- RS485 beacon: from boot the probe sends a 24-byte frame every second at 19200 8E1 (`F8 B5`, reset reason, sequence, uptime, free heap, period, test pattern, CRC-16/Modbus). It pauses while `rs485 tx`/`echo` runs; `rs485 beacon on [ms] | off` changes it. The first byte is a reserved Modbus address. The report shows the beacon state; `ch340_auto_reset` left `report.not_covered`.
- `ro-tools rs485-monitor`: passive listener for the beacon, meant to run in the background. It logs every beacon and warns about missed beacons, resets, silences and junk bursts, and writes `logs/rs485-monitor-<ts>.{log,json}`. A test checks that the firmware and the host tool agree on the frame layout.
- **Beacon bench, 2026-12-04:** 1 s beacons arrived 957-1034 ms apart, none missed. A 9600-baud `rs485 tx` showed up as one junk burst and a silence. An RTS reset showed one `0x00`, then sequence 0 at 19 ms uptime, reset reason `poweron`.

## HKL-EA8 input monitor — 2026-12-04
- `firmware/hkl_ea8_input_monitor`: a bench firmware that reads X1-X8 (PCF8574 0x26) every 5 ms. Each input is debounced separately (20 ms). Every accepted change is broadcast at once on RS485 (19200 8E1) as a 26-byte frame (`F8 B6`, reason, sequence, uptime, active and changed inputs, flags, reset reason, change counter, CRC-16/Modbus). There is also a 1 s heartbeat and a frame at boot or when a read starts or stops failing. It writes relays all-off first, and UART1 is never closed. It drives no GPIO and writes nothing on I2C except the relay all-off byte; a policy test checks this.
- The debouncer and the frame encoder are plain C++ headers. The host tests build them with g++ and compare each frame byte for byte with the Python encoder, and the debouncer against a Python model and its timing rules.
- `ro-tools rs485-monitor` decodes input frames as well as the probe's beacon. It logs input changes and warns about missed changes (by change counter and by state) and board-reported read faults. Stats and JSON now count `frames` (formerly `beacons`).
- **Bench, 2026-12-04:** flashed. Boot frame, heartbeats 966-1042 ms apart, and an RTS reset (one `0x00`, then sequence 0 at 28 ms) all decoded. Input changes are not yet tested on the board: nothing is wired to X1-X8.
