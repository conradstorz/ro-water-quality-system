# ADR-0007: Firmware runtime for both ESP32 boards

**Status:** Accepted (2026-11-25; proposed 2026-11-12). Resolves the "embedded firmware platform selection" item in `README.md` and Stage B/C of `docs/CLAUDE_IMPLEMENTATION_BRIEF.md`.

**Decision:** Use C++ on the Arduino-ESP32 core (>= 3.0, which is built on ESP-IDF) for both the sensor node and the main controller, built with PlatformIO and a single shared toolchain. Keep all decision logic (fault-priority engine, validity/freshness checks, snapshot assembly, diversion and production state machine, register codec) in a framework-independent C++ library with no Arduino or ESP-IDF includes, tested on the host with PlatformIO's `native` environment. Hardware access (UART, I2C, GPIO, pulse counting, flash) sits behind small interfaces with mock implementations for host tests. ESP-IDF APIs (FreeRTOS tasks, PCNT, task watchdog) are called directly from the Arduino core where needed. Native ESP-IDF stays available as a later migration if the Arduino layer proves limiting.

**Rationale:**
- The vendor documents and supports only Arduino for the Waveshare `ESP32-S3-ETH-8DI-8RO`; its pin map, TCA9554 relay expander and RS485 demo code are Arduino (`hardware/main-controller/reference/README.md`). No ESP-IDF or MicroPython instructions are published.
- One language and toolchain across both boards lets the shared logic library and register constants be used on both, and on the host.
- The Arduino core exposes ESP-IDF underneath, so hardware pulse counting (PCNT), FreeRTOS tasks and the task watchdog are available for the sensor node without a separate framework.
- Rules out: MicroPython, because garbage-collection pauses and slower execution do not suit timing-sensitive RS485 framing, pulse counting and a safety-supervising state machine (and README already says not to assume it on the industrial board); ESPHome, because validity/freshness gating, deterministic fault arbitration, the actuator state machine, and host-side unit testing of that logic do not fit its component model. ESPHome does provide a `modbus_server` component, so this rejection rests on the component model, not on missing Modbus server support; its fit to the protocol's requirements (19200 8E1, coherent snapshot reads, exception behavior) was not evaluated.

**Consequences:**
- Add a C++ generator to `ro_tools` (or equivalent) so register addresses, scales, enums and fault codes come from `protocol/register_map.yaml` for firmware as well as the existing Python codec. Firmware constants must never be hand-copied (AGENTS.md rule 2).
- Cross-check: the existing Python simulator and client must pass against the firmware's host-built codec using the shared YAML, including address-base, signed and 32-bit word-order tests.
- Firmware directories (`firmware/sensor_node/`, `firmware/main_controller/`) become PlatformIO projects sharing a `lib/` logic library; vendor demo code is reference only and must not ship (reference/README.md finding 1).
- Hardware-dependent items stay mock-backed until bench verified (AGENTS.md rule 5).
- Project code must keep relay init order safe: write the output register to all-off before enabling the pins as outputs, as the demo does (reference/README.md finding 3).
- Enable the task watchdog on both boards; a hung main controller must leave K1 de-energized.
- Loguru and `uv` apply to host tools only, not firmware.

**Amendment (2026-11-25, issue #12):**
- **Modbus RTU server:** a minimal in-repo implementation, not a library (owner choice, 2026-11-25). The sensor node needs functions 03 and 04 only. The FC16 status block and name table are deferred; adding them extends this server.
- **Native test framework:** pytest at the Modbus wire boundary. All node logic builds into a PC program with fake hardware (`firmware/sensor_node/`, env `native`); pytest builds it with `pio run` and exchanges RTU frames with it over a local TCP socket using the existing Python client. C++ unit tests are added only where the wire cannot reach a case; they would use Unity 2.6.1 under `pio test`, which is not yet used or verified here.
- **Pinned versions:** PlatformIO platform `platformio/native@1.2.1`, C++17 without exceptions or RTTI. Verified with PlatformIO Core 6.2.0 and g++ 16.2.0 (MinGW) on Windows; Core and the host compiler are not pinned.
- **Layout:** the generated register header is in `firmware/lib/ro_protocol/` (shared by both boards); sensor-node logic is in `firmware/sensor_node/lib/sensor_node/`; the PC program is in `firmware/sensor_node/src/host/`. The module names and directories depart from section 9 of the Modbus spec (`drivers/`, `services/`, `protocol/{modbus_server,register_codec}`): the code is in `ro_hal`, `ro_node`, `ro_modbus_rtu` and the generated `ro_registers`.
- **ESP32 platform still TBD (issue #17):** the official `espressif32@6.13.0` declares `framework-arduinoespressif32 ~3.20017.0`, which is Arduino-ESP32 2.0.17 and does not meet the >= 3.0 requirement above. The bring-up probe's use of it (`framework = espidf`) does not carry over. No replacement is named until it has been built. (Resolved by the next amendment.)

**Amendment (2026-11-27, issue #17): ESP32 platform pin**
- **Platform:** the community pioarduino fork of `platform-espressif32`, release `55.03.313`, pinned by its archive URL `https://github.com/pioarduino/platform-espressif32/releases/download/55.03.313/platform-espressif32.zip` (env `esp32s3`). Archive SHA-256 as downloaded 2026-11-27: `ff81417ffa1167113517dcf0a6a957eda683a7ad66dc91f8bffb151b4d554193` (recorded, not enforced by PlatformIO).
- **Built with (resolved by `pio pkg list`):** Arduino-ESP32 3.3.13; its prebuilt libraries `5.5.0+sha.a45de8ccca1` (built with ESP-IDF `v5.5.6-436-ga45de8ccca1`); `toolchain-xtensa-esp-elf` 14.4.0+20261030; esptool 5.6.0. The platform names these by exact URL. PlatformIO Core 6.2.0 on Windows. Compiled and linked only; not yet run on a board.
- **Separate PlatformIO directory:** `firmware/sensor_node/` sets `core_dir = ~/.platformio-pioarduino`. Tried on a copy of the shared `~/.platformio`, this platform replaced the Xtensa toolchain, GDB and esptool packages used by the bring-up probe's `espressif32@6.13.0`, and the probe then failed to build.
- **Not chosen:** release `61.04.00` (Arduino-ESP32 4.0.0, ESP-IDF 6.1.1), a new major version published days earlier.
- **Language flags:** the core compiles as C++2a; project code (`src/`, `lib/sensor_node/`) is built as C++17 without exceptions or RTTI, with the native env's `-Wall -Wextra -Werror`, plus flags that undo the core's own warning suppressions.
- **PSRAM:** not enabled by the project, but with the board's `dio_qspi` configuration the core's startup code still probes for quad PSRAM. The module's PSRAM is octal, so the probe is expected to fail and continue; GPIO35-37 are not part of the quad configuration. Not verified on hardware.
- **Task watchdog deferred (issue #18):** this build does not enable or feed a task watchdog from project code, so the "enable the task watchdog" consequence above is not yet met for the sensor node.
- **Layout:** the ESP32 adapters and `setup()`/`loop()` are in `firmware/sensor_node/src/esp32/` (`main.cpp`, `ro_esp32_hal.*`). This extends the departure from section 9 of the Modbus spec noted above: there is no `drivers/rs485`.
- **Flash mode:** `board_build.flash_mode = dio`, although ADR-0012 section 1 says project firmware uses the quad mode set in eFuse. The eFuse reports the flash interface as quad (4 data lines, not octal; eFuse `FLASH_TYPE`, `logs/bringup-preerase-20261125-111016.log`, not committed); DIO uses two of them for data. The reason is the one in `firmware/bringup/README.md`: ESP-IDF 5.5.3's QIO-enable table has no entry for the flash vendor 0x1C, so QIO would make the bootloader write the status register of an unknown part. Whether the same holds for the ESP-IDF 5.5.6 bootloader used here is unverified. QIO with this part is an open item (`docs/TODO.md`).

**Amendment (2026-12-03, ADR-0014): main controller board changed**
- **New board:** the main controller is the Hankerila HKL-EA8, a classic ESP32 (ESP32-D0WD-V3 on an ESP32-WROOM-32E, CH340 USB-serial), not the Waveshare ESP32-S3-ETH-8DI-8RO.
  - The rationale's first bullet and the 2026-11-27 amendment describe the Waveshare board and are kept as history.
  - The Waveshare reference and the controller bring-up probe are in `archive/waveshare-esp32-s3-eth-8di-8ro/`.
- **The decision itself is unchanged:** C++ on Arduino-ESP32 >= 3.0 with PlatformIO, on the same pinned pioarduino platform.
  - The HKL-EA8 vendor documents Arduino (core 2.0.17, board NodeMCU-32S) and ESPHome; neither version is adopted.
  - The controller build will target a classic ESP32; the board definition is TBD and nothing has been built for it yet.
- **Relay init order:** "write the output register to all-off before enabling the pins as outputs" does not map onto this board. A PCF8574 has no direction or output-enable register: writing the port byte is the only control, and its pins power up HIGH.
  - Relay polarity, observed 2026-12-03: a PCF8574 LOW energizes a relay, so the port byte is active-low, power-up (`0xFF`) is all-off, and firmware writes `0xFF` for all-off (`hardware/main-controller/reference/README.md`, safety finding 1).
- **Watchdog:** the task-watchdog consequence still applies. A watchdog reset does not reset the PCF8574, so firmware must write the relay port to all-off (`0xFF`) as its first I2C action after every boot.

**TBD (do not guess):** ADC library for the sensor node (ADS1115 or better); how to persist calibration with version + CRC (NVS versus a flash partition); whether to adopt ESP-IDF directly if the Arduino layer blocks a requirement.
