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

## Carrier ADRs shortened — 2026-12-14
- ADR-0012 and ADR-0013 now hold only decisions, hard limits and open items. The circuits, calculations, candidate parts and measured board facts moved to `hardware/sensor-node/CARRIER_CIRCUIT_REFERENCE.md`, which is not binding.
- Limits removed: on-board 5 V buck (now external), DIN-rail housing (now a sealed wall box), required DS2482-100 1-Wire chip, switching-only 12 V meter supply, and fixed part numbers. The flow-meter supply jumper loses its 24 V position.
- Added `GLOSSARY.md` and the carrier version 1 session notes. No pin, protocol or safety rule changed.

## Preferred ESP32-S3 board and its dimensions — 2026-12-14
- ADR-0012: the generic ESP32-S3 N16R8 board with silkscreen "ESP32-S3 2025-V1.4" is the project's preferred ESP32-S3 board (owner decision).
- Recorded the owner's measurements in the carrier version 1 notes: header rows 25.4 mm apart (not the 22.86 mm estimated from the photo), 2 x 22 pins at 2.54 mm, PCB 28 x 57 mm, antenna 7 mm past the edge.

## Carrier version 1 settled as a proof of concept — 2026-12-14
- ADR-0012 is now the version 1 spec (owner decisions): through-hole parts and socketed modules, no fault protection beyond one 1 A fuse, supervised use only, and a breadboarded RO skid node before ordering boards. Fault protection, the sealed box and buttons are deferred to version 2.
- ADR-0013: multi-supply injection deferred to version 2; version 1 allows one 24 V supply at a time. ADR-0009 and ADR-0010 gain version 1 circuits: 1-Wire directly on GPIO38, and a bare 4-20 mA loop.
- `pinout.yaml`: GPIO38 is now 1-Wire. Third thermistor input added. No protocol change.

## Carrier version 1 pull-ups and capacitors — 2026-12-14
- ADR-0012: added a 22 µF tantalum on the ESP32 board's 3V3 pin, 4.7 kΩ I2C pull-ups with a 3 mA per line limit, a 10 kΩ pull-up on GPIO18, 1 kΩ series resistors on GPIO11, 13 and 18, and L7812 capacitors of 0.33 µF (input) and 0.1 µF (output).
- ADR-0010 and ADR-0012: added a sacrificial 470 Ω, 0.5 W resistor on the P- side of the version 1 pressure loop.
- `pinout.yaml`: the series resistor on GPIO15 and 16 is the 10 kΩ pulse divider resistor, not a separate 1 kΩ. No pin or protocol change.

## Carrier version 1 parts and simulation — 2026-12-14
- Added `hardware/sensor-node/CARRIER_V1_PARTS.md`: the owner's MAX3485 module (pinout) and LM2596S-ADJ buck, measurements still needed, and what blocks the PCB layout. Added the ADS1115 board, 4-channel level shifter and 2004A LCD (0x20); the TXB0108 shifter is not for I2C.
- Added `hardware/sensor-node/CARRIER_V1_PCB_SPEC.md`: through-hole PCB footprints, nets, connectors, parts and open gates. External connections are wire holes for the owner's soldered harness (ADR-0012).
- Added the carrier version 1 KiCad schematic and module footprints in `hardware/sensor-node/kicad/`, and a netlist test that skips when KiCad is not installed.
- Added a first carrier version 1 PCB layout (125.6 × 124 mm, 2 layers), a board check in the same test, and a 1:1 fit-check print. Not reviewed or ordered.
- ADR-0012 (owner): the PCB takes either the external LM2596 or the small on-board 5 V buck, never both; the carrier's I2C pull-ups stay empty on the RO skid node.
- Added Falstad simulations of the carrier in `hardware/sensor-node/sim/`.
- ADR-0012, `pinout.yaml`: the version 1 pull-down on GPIO21 (RS485 DE/RE) is now 1 kΩ instead of 10 kΩ, because the owner's MAX3485 module has a 10 kΩ pull-up on DE. No pin or protocol change.
- ADR-0003 (owner): the two front load cells are half-bridge cells joined into one full bridge on a single HX711, so the tank weight is one combined reading. The register map still has left and right channels; changing that needs a protocol version change.
- ADR-0012 (owner): one HX711 board of the owner's type (single VCC, run from 3.3 V) mounted on the carrier, with E+, E−, A− and A+ on wire holes at the board edge, replaces the two SparkFun HX711 sockets. GPIO13 and GPIO14 are no longer used for load cells. `pinout.yaml` and the KiCad design follow with the board change.
- Added ADR-0014 (proposed): an HLK-LD2410C presence radar on the carrier, display-only, OUT on GPIO2 and its serial link on GPIO13 and GPIO14.
- `HARDWARE_SPEC.md`: one HX711 reading both load cells as one bridge (ADR-0003, ADR-0012), and the RO skid thermistor list matches ADR-0012.
- Carrier version 1 KiCad design: one HX711 board (U7) on the carrier with load-cell holes J17, and the HLK-LD2410C radar (U8) on GPIO2, GPIO13 and GPIO14. The board grows to 125.6 × 146 mm. `pinout.yaml`: GPIO2 RADAR_OUT, GPIO11/12 HX711_DOUT/SCK, GPIO13/14 RADAR_RX/TX.
- Carrier version 1 (owner): board at most 100 × 100 mm; the ADS1115 boards mount upright; field wiring moves from 5.08 mm wire holes to 2.54 mm pin headers (ADR-0012). The KiCad layout must be redone to match.
- Carrier version 1 KiCad layout redone at 100 × 100 mm: ADS1115 boards upright on a right-angle header and vertical socket (owner), field wiring on 2.54 mm headers with cable-tie holes, 19 resistors under the socketed ESP32 and RS485 modules (allowed by `carrier-v1.kicad_dru`), supply tracks 1.0 mm (24 V, 5 V) and 0.8 mm (12 V, 3.3 V). No circuit change.
- Carrier version 1: the scripts that generate the KiCad design are now in `hardware/sensor-node/kicad/tools/`, with `build.sh` to rebuild it; routing is repeatable. The board was rebuilt with them (same placement, new routing, DRC clean) and the fit-check PDF no longer prints the copper pour.

## Breadboard is the owner's choice — 2026-12-26
- ADR-0012 (owner): breadboarding is no longer required before ordering carrier version 1; the first PCB may serve as the breadboard. The same checks are now the "bring-up test", run on whichever comes first. PCB spec, parts list and TODO updated to match. No circuit, pin or protocol change.

## Carrier version 1 bring-up and order list — 2026-12-26
- Added `CARRIER_V1_BRINGUP.md` (power-up steps, fuse check and log) and `CARRIER_V1_ORDER.md` (priced parts list). Corrected the PCB spec's status, and confirmed the radar's 5 V supply, 3.3 V logic and pin order from its manual (ADR-0014). No circuit, pin or protocol change.

## Carrier version 1 fuse gate and rules check — 2026-12-26
- The F1 fuse check now comes before ordering, because a failure may change the footprint. Checked the board against the owner's general design rules 19-25 (`CARRIER_V1_PCB_SPEC.md`, section 8): one accepted exception, the L7812 input at 69 % of its maximum. No circuit, pin or protocol change.

## Sensor node: 1-Wire probe service — 2026-12-26
- Sensor-node firmware, PC build (issue #14): DS18B20 probes on a fake 1-Wire bus appear in registers 140-199 with ROM ID, temperature, present and valid; each completed acquisition commits one snapshot. ROM and scratchpad CRCs are checked, and implausible data is not valid. The rescan interval is 2 s, a bench value. The ESP32-S3 build has no bus driver yet (issue #19). No protocol change.
- Probe faults (issue #15): removed probes are marked missing, unrenewed values stale, and a shorted bus is reported without further resets until the line is high again. Fault bit 10 is raised. A probe that misses the convert command, or restarts while converting (85.00 degC), no longer shows a valid value. No protocol change.
