# Main-controller board bring-up probe — plan

Date: 2026-12-01. Branch `feat/controller-bringup-probe` (from `feat/esp32-sensor-node-adapters`, which carries the pinned pioarduino platform, PR #23).

## Goal

A bench-only firmware for the Waveshare ESP32-S3-ETH-8DI-8RO main-controller board that records every board feature firmware can see, plus host tooling to capture the report and run an RS485 echo test. It is the counterpart of `firmware/bringup` (sensor node). **Not** the controller runtime and not issue #22.

Owner decisions (2026-12-01):
- Relays: off by default; `arm YES` unlocks one-at-a-time pulses and a CH1-CH8 sweep. Relays never follow the inputs.
- Radios: Ethernet (W5500), passive Wi-Fi scan, passive BLE scan — each only on command.
- RS485: echo test against the PC's USB-RS485 adapter, host-initiated.
- Framework: Arduino-ESP32 on the pinned pioarduino platform `55.03.313` (ADR-0007), separate PlatformIO project, `core_dir = ~/.platformio-pioarduino`.

## Board facts (vendor, all unverified; from `hardware/main-controller/reference/README.md`, vendor demo, wiki)

| Function | Pin / value |
|---|---|
| I2C | SDA GPIO42, SCL GPIO41 |
| TCA9554PWR relay expander | I2C 0x20; regs 0 input, 1 output, 2 polarity, 3 config (1 = input). Relay CHn = bit n-1. Vendor inits: write output 0x00, then config 0x00. "0x00 = all off" is a demo assumption. |
| PCF85063ATL RTC | I2C 0x51 (datasheet address), INT on GPIO40 |
| DI1-DI8 | GPIO4-GPIO11, demo uses INPUT_PULLUP; ESPHome marks them inverted |
| RS485 | UART1, TX GPIO17, RX GPIO18, no DE pin listed (auto direction assumed) |
| W5500 | INT 12, MOSI 13, MISO 14, SCLK 15, CS 16; RST GPIO39 from demo only |
| TF card | SD_MMC 1-bit: CLK 48, CMD 47, D0 45 |
| WS2812 RGB | GPIO38 |
| Buzzer | GPIO46 (demo: LEDC PWM 1 kHz, 8-bit, duty 200) |
| BOOT | GPIO0 |
| USB-C | native USB (wiki: "enable USB CDC on boot"; vendor IDE settings "USB Mode: Hardware CDC and JTAG") |
| Module | ESP32-S3-WROOM-1U-N16R8: 16 MB flash, 8 MB **OPI** PSRAM |

Straps: GPIO0, 3, 45, 46. GPIO45 is also SD D0 and the VDD_SPI strap.

## Shared contract (firmware ↔ host)

**Report lines:** `PROBE <section>.<key>=<value>` at 115200 (native USB CDC, baud nominal), same grammar as the sensor-node probe so `bringup_capture.parse_probe_line` works unchanged. A report ends with `PROBE report.end=1`. Values are raw evidence, not conclusions. Free-text lines are allowed but never start with `PROBE `.

**Boot snapshot:** at the very start of `setup()`, before any expander write, read TCA9554 regs 0-3, reset reason, strap latch (`GPIO_STRAP_REG`). Stored in RAM; every `report` reprints it as `boot.*` (never re-read). This is the evidence of whether relay state survives an ESP32 reset (the TCA9554 has no reset pin).

**RS485 echo protocol:** console command `rs485 echo <baud> <8N1|8E1>` puts the probe in echo mode on UART1: every byte received is sent back unchanged once the line has been idle for 5 ms (whole chunk). Probe prints `PROBE rs485.echo_mode=<baud>,<fmt>` on entry and on exit `PROBE rs485.echo_rx_bytes=…`, `rs485.echo_tx_bytes=…`, `rs485.self_heard_bytes=…` (bytes received during/just after its own transmit, which reveals whether the board hears itself), `rs485.uart_errors=…`. Any key on the console exits. Host tool `ro-tools rs485-echo --port <adapter> --baud <b> --format <8N1|8E1> --frames N` sends N frames (random 8-32 bytes, with a sequence byte), strips the adapter's own echo of what it sent (the PC adapter hears itself), waits for the reply, and counts: ok, timeout, mismatch, short; reports min/max/mean round-trip ms. Required test points in the README: 9600 8N1 (vendor), 19200 8E1 (project).

## Firmware: `firmware/controller_bringup/`

PlatformIO env `controller_bringup`: pioarduino 55.03.313 archive URL (copy from `firmware/sensor_node/platformio.ini`), `framework = arduino`, `board = esp32-s3-devkitc-1`, 16 MB flash, `board_build.arduino.memory_type = dio_opi` (DIO flash for the same reason as the sensor node until the JEDEC ID is known; OPI PSRAM), `-DBOARD_HAS_PSRAM`, `-DARDUINO_USB_MODE=1 -DARDUINO_USB_CDC_ON_BOOT=1`, a 16 MB partition table with a large single app (Wi-Fi + BLE + ETH linked). Project code built with the sensor node's strict warning flags where practical.

**Pin policy** (one module, `pin_policy.*`, is the only code that calls `pinMode`/drives GPIO or writes the TCA9554; a host test greps for this):

| Pins | Policy |
|---|---|
| 0 | read-only (BOOT button events) |
| 3 | never configured (strap) |
| 4-11 | inputs with pull-up (DI) |
| 17, 18 | UART1 only |
| 12-16, 39 | W5500 via ETH library, only after `eth` |
| 38 | WS2812 via `rgbLedWrite`, only on `rgb` command |
| 40 | input (RTC INT) |
| 41, 42 | I2C |
| 45, 47, 48 | SD_MMC, only after `sd` |
| 46 | buzzer via LEDC, only on `buzz` (strap; driven only after boot) |
| 19, 20, 22-37, 43, 44 | never configured |

This differs from #22's "nothing driven on 0, 38, 45, 46" because this probe's purpose is to exercise those features; #22 is the runtime test firmware.

**Probes in the boot report** (`report` reruns all read-only ones):
- `build.*` (Arduino/IDF versions), `reset.*`, `chip.*` (model, rev, cores, features), `mac.*` (base MAC only), `flash.*` (JEDEC ID, size), `psram.*` (found, size, short pattern test), `heap.*`, `temp.internal_c`, `strap.*`, `efuse.*` VDD_SPI fields (`EFUSE_VDD_SPI_FORCE`, `EFUSE_VDD_SPI_TIEH`, `EFUSE_VDD_SPI_XPD` via `esp_efuse_read_field_*`).
- `i2c.scan` (addresses found on 41/42).
- `tca9554.*`: boot snapshot regs, then the init sequence (write output 0x00, read back, write config 0x00, read back), each step printed.
- `rtc.*`: PCF85063 control/status regs, OS (oscillator stop) flag, time read twice 1.5 s apart (does it tick), INT pin level. Never written except `rtc set` (armed).
- `di.*`: level of each DI GPIO with pull-up, GPIO0 level.
- `report.not_covered` list (owner observations: relay LEDs/clicks/NO-NC continuity, relay state at power-on/reset/download/flashing, DI wetting voltage, power topology under USB-only, termination jumper, RS485 A/B polarity and bias).

**Console commands** (line-based on `Serial`):
| Command | Effect |
|---|---|
| `help`, `report` | |
| `di watch` | print `di.event=di:<n>,gpio:<g>,level:<0/1>,ms:<t>` on each debounced change (20 ms); any key exits |
| `rgb` | WS2812 cycles R, G, B, W, off at ~10 % (no arming) |
| `buzz` | 200 ms at 1 kHz (no arming) |
| `sd` | mount SD_MMC 1-bit; card type, size, used, root listing count; `sd write` writes/reads back/deletes `/probe.txt` |
| `eth` | W5500 via Arduino `ETH` (ETH_PHY_W5500, SPI pins above): MAC, link, speed, duplex, DHCP IP within 15 s; no sockets opened; `eth off` stops |
| `wifi` | passive scan; count, per-AP RSSI and channel only (no SSID/BSSID); radio off afterwards |
| `ble` | passive BLE scan 5 s; advertiser count and RSSI histogram only (no addresses/names); BLE off afterwards |
| `rs485 echo <baud> <fmt>` | see contract |
| `rs485 tx <baud> <fmt>` | send a 0x55 pattern for 3 s (watch TX LED), report self-heard bytes |
| `arm` → `arm YES` | arms; prints warning: nothing connected to relay terminals, USB-C power only |
| `relay <1-8>` | armed: write output byte with exactly that bit set, read back, hold 1 s, write 0x00, read back. Never read-modify-write. |
| `relay sweep` | armed: CH1..CH8 in turn, 1 s on, 1 s off, `relay.active=<n>`; any key stops (all off) |
| `relay hold <1-8>` | armed: set that bit and leave it until `relay off` or reset (for the owner's RST-press variant) |
| `relay off` | write 0x00 (always allowed) |
| `wdt test <1-8>` | armed: set the relay, then stop feeding the task watchdog; next boot's `boot.tca9554_*` shows whether the bit survived |
| `rtc set <unix>` | armed: write RTC time |
| `disarm` | disarm and relay off |

Task watchdog enabled (5 s, panic → reset) and fed by the loop. Before any intentional restart other than `wdt test`, relays are written off. Relay auto-off: any relay held by `relay <n>` is forced off after its interval even if the console blocks.

No vendor demo code is copied (ADR-0007); it is a source of facts only.

## Host tools (`host_tools/`)

- `ro-tools bringup --board controller`: default `--no-reset` behaviour for this board (native USB re-enumerates on reset), sends `report`, captures to `logs/controller-bringup-<ts>.{log,json}`. The sensor-node default stays unchanged.
- Pre-erase allowlist: add read-only `read-flash` (full 16 MB backup of the shipped image) and `flash-id` to `ESPTOOL_ALLOWED` if not present; `--pre-erase` for the controller runs flash-id, a full read-flash to `logs/controller-factory-<ts>.bin`, and the existing espefuse reads. Write/erase still refused.
- `ro-tools rs485-echo` (see contract), with tests using a fake serial object (adapter self-echo stripped; timeouts; mismatches).
- Tests: capture parsing for the controller report, the pin-policy grep over `firmware/controller_bringup/src`, allowlist still refuses write commands.

## Docs

- `firmware/controller_bringup/README.md`: safety preconditions (vendor firmware masters RS485 at 9600 and switches relays from DI/BT/Wi-Fi: back up then replace it before connecting anything; nothing on relay terminals; USB-C only, combined power unverified; "no click / no RS485 bytes under USB power" may be a power finding), build, back-up, flash, capture, commands, pin policy, probe→question table, not-covered list. No measured value goes into the reference README "Still open" list or `hardware/main-controller/HARDWARE_SPEC.md` until the owner runs it.
- CHANGELOG entry.

## Verification

- `pio run -e controller_bringup` builds (in `firmware/controller_bringup/`).
- `uv run pytest` in `host_tools/` passes.
- Bench run: owner.
