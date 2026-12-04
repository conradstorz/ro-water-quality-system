# Main-controller board bring-up probe

A bench-only firmware for the main-controller board, Waveshare ESP32-S3-ETH-8DI-8RO (`hardware/main-controller/reference/README.md`). It records every board feature that firmware can see. Each fact is printed as one machine-parseable line:

```
PROBE <section>.<key>=<value>
```

This is the same grammar as the sensor-node probe (`firmware/bringup`), so `ro-tools bringup` parses it unchanged. Values are raw evidence (register values, counts, levels), never conclusions. A report ends with `PROBE report.end=<n>`. Free-text lines never start with `PROBE `.

**This is not the controller runtime** (issue #22) and is not a template for it. It uses Arduino-ESP32 3.3.13 on the pinned pioarduino platform `55.03.313` (ADR-0007). No vendor demo code is used: the demo was read for facts only (ADR-0007, reference finding 1).

**Every board fact below comes from the vendor (wiki, demo headers) or the ESPHome page and is unverified.** That includes the pin map, the TCA9554 address and "output 0x00 = all relays off", the RTC wiring, the absence of an RS485 direction pin, the W5500 reset on GPIO39, and the module's flash and PSRAM types.

## Safety preconditions

- **Replace the vendor firmware before connecting anything.** The shipped firmware is presumed (unverified) to be the vendor demo or test image. That demo switches relays from the digital inputs, Bluetooth and a Wi-Fi web page, and masters the RS485 bus at 9600 8N1 (reference findings 1 and 2). Back it up first (see below), then flash this probe.
- **Nothing on the relay terminals.** No load, no meter in circuit, no field wiring. The owner's NO/NC continuity check is done with the board unpowered or with a meter only.
- **Nothing on the DI terminals** except the owner's deliberate test contact during `di watch`.
- **USB-C power only.** No 7-36 V supply. Whether USB-C and the DC input may be connected at the same time is unverified (reference README "Still open").
- **Absence of evidence may be a power finding.** Under USB-C power alone the relay coils, the isolated DI side or the isolated RS485 side may be unpowered. "No click", "no DI change" or "no RS485 bytes" may mean "not powered from USB", not "broken". Record it as such.
- **Never energize the mains pump** or connect the board to the RO system (AGENTS.md rule 3).
- **No eFuse is ever written.** The probe only reads eFuses. `ro-tools bringup --pre-erase` runs only allowlisted read commands.

### Pin policy

`src/pin_policy.cpp` / `src/pin_policy.h` is the only code that configures or drives a GPIO, attaches a pin to a peripheral (UART1, SD_MMC, ETH, LEDC, RGB) or uses the I2C bus. A host test greps `src/` for this.

| Pins | Policy |
|---|---|
| 0 | read-only (BOOT button events), reset-default pull-up |
| 3 | never configured (strap) |
| 4-11 | inputs with pull-up (DI1-DI8) |
| 17, 18 | UART1 only (RS485 TX, RX) |
| 12-16, 39 | W5500 through the ETH library, only after `eth` |
| 38 | WS2812 through `rgbLedWrite`, only on `rgb` |
| 40 | input (RTC INT) |
| 41, 42 | I2C (SCL, SDA) |
| 45, 47, 48 | SD_MMC 1-bit, only after `sd` |
| 46 | buzzer through LEDC, only on `buzz` (strap; driven only after boot) |
| 19, 20, 22-37, 43, 44 | never configured |

This differs from issue #22's "nothing driven on 0, 38, 45, 46" because this probe's purpose is to exercise those features.

Relay rules:
- All relays off by default. The boot sequence is: snapshot, then write the output register to 0x00, read it back, write the config register to 0x00 (all outputs), read it back.
- Relay channels 1-8 only after `arm`, then `arm YES`. `relay off` is always allowed.
- Every write is the whole output byte with at most one bit set, followed by a read-back. Never read-modify-write. A failed init or a read-back mismatch refuses all further relay channels until reboot.
- A `relay <n>` pulse has an independent 1.5 s auto-off timer, so the relay goes off even if the console loop blocks.
- A shutdown handler writes all relays off before any software restart. The `wdt test` panic reset is the deliberate exception.
- Relays never follow the DI inputs.

Task watchdog: 5 s, panic and reset, subscribed for the loop task after the boot report and fed by every loop and wait.

Radios: run only on command. Wi-Fi and BLE scans are passive (no probe or scan requests) and log only counts, RSSI and channel. They never log an SSID, BSSID, BLE address or device name. Ethernet opens no socket of its own; the ETH library's DHCP client is the only traffic.

## Build

```
cd firmware/controller_bringup
pio run -e controller_bringup
```

Settings that differ from the stock `esp32-s3-devkitc-1` board file:
- 16 MB flash.
- Custom partition table `partitions_controller_bringup.csv`: NVS, otadata at 0xE000 (where the Arduino upload writes `boot_app0.bin`), an 8 MB factory app (Wi-Fi, NimBLE and ETH are all linked), and a coredump partition (the core writes a core dump on panic, which `wdt test` triggers on purpose).
- `memory_type = dio_opi`: DIO flash and octal PSRAM, with `-DBOARD_HAS_PSRAM`. If the PSRAM guess is wrong, the probe reports `psram.found=0` instead of aborting.
- Native USB CDC console (`ARDUINO_USB_MODE=1`, `ARDUINO_USB_CDC_ON_BOOT=1`). The core's UART0 console (GPIO43/44) is not brought out, so all output goes to `Serial`.

DIO, not QIO, for the same reason as the sensor node (ADR-0007 "Flash mode"). This module's flash JEDEC ID is not yet known; the probe reports it as `flash.jedec_id`.

PlatformIO directory: `core_dir = ~/.platformio-pioarduino`, shared with `firmware/sensor_node` (ADR-0007).

## Back up the shipped image (before any erase)

Erasing destroys the shipped vendor image. Back it up first. Put the board in download mode: hold BOOT, press and release RESET, release BOOT. Then:

```
cd host_tools
uv run ro-tools bringup --board controller --port COMx --pre-erase
```

This runs only read-only esptool and espefuse commands: `flash-id`, a full 16 MB `read-flash` to `logs/controller-factory-<ts>.bin`, and the eFuse reads. Write, erase and burn commands are refused in code. Keep the `.bin` (with its SHA-256) outside the repository, next to the sensor-node backup. The demo zip's factory restore image, `Firmware/ESP32-S3-POE-ETH-8DI-8RO.bin`, is named for the PoE variant. Whether it fits this board is unverified, so the restore source is this board's own dump.

### Gate: confirm the USB-C port is native USB

This firmware prints only to native USB (USB-Serial/JTAG, `ARDUINO_USB_CDC_ON_BOOT=1`); the wiki implies it but it is unverified, and a CH34x driver is linked from the wiki too. Before flashing, check either:
- `logs/controller-preerase-<ts>.log`: esptool's chip-id output reports `USB mode: USB-Serial/JTAG`; or
- Device Manager: the port's hardware ID is `VID_303A`.

If it shows a WCH bridge (`VID_1A86`) instead, **stop**: the probe would flash fine and then print nothing. The build must be changed to a UART0 console first.

## Flash

Only after the safety preconditions and the backup.

```
cd firmware/controller_bringup
pio run -e controller_bringup -t erase --upload-port COMx
pio run -e controller_bringup -t upload --upload-port COMx
```

Erasing clears the vendor's NVS (stored Wi-Fi credentials and settings) as well. If the port shows "waiting for download" after flashing, press RESET (wiki). The native USB port re-enumerates on every reset, so its COM number may change.

## Capture

```
cd host_tools
uv run ro-tools bringup --board controller --port COMx
```

For this board the default is no reset, because native USB re-enumerates on reset. The tool sends `report`, reads until `PROBE report.end`, and writes `logs/controller-bringup-<ts>.log` (raw) and `.json` (key/values). The boot report is usually lost before the host opens the port; `report` reprints everything, including the boot snapshot.

For interactive commands, use any terminal at 115200 on the native USB port (`pio device monitor -b 115200`). The baud rate is nominal on USB CDC.

## Console commands

| Command | Effect |
|---|---|
| `help` | list commands |
| `report` | rerun every read-only probe; reprints the stored `boot.*` snapshot (never re-read) |
| `di watch` | print `di.event=di:<n>,gpio:<g>,level:<0/1>,ms:<t>` on each debounced change (20 ms), plus `boot_button.event`; any key exits |
| `rgb` | WS2812 cycles red, green, blue, white, off at about 10 % (no arming) |
| `buzz` | buzzer 200 ms at 1 kHz (no arming) |
| `sd` | mount SD_MMC 1-bit (never formats): card type, size, total, used, root entry count, then unmount |
| `sd write` | as `sd`, plus write, read back and delete `/probe.txt` |
| `eth` | start the W5500 (ETH_PHY_W5500 on SPI2): MAC, link, speed, duplex, DHCP IP within 15 s; no sockets opened |
| `eth off` | stop Ethernet |
| `wifi` | passive scan: AP count, per-AP RSSI and channel (first 32), RSSI histogram; radio off afterwards |
| `ble` | passive BLE scan 5 s: advertiser count and RSSI histogram only; BLE off afterwards |
| `rs485 echo <baud> <8N1\|8E1>` | echo mode on UART1 (see below); any key exits |
| `rs485 tx <baud> <8N1\|8E1>` | send 0x55 for 3 s (watch the TX LED); reports bytes sent and self-heard bytes |
| `modbus read <unit> <3\|4> <addr> <count>` | one Modbus RTU request at 19200 8E1 (FC03 or FC04 only; unit 1-247, count 1-125); prints the outcome, timing and register values (see below) |
| `modbus poll <n> [period_ms]` | n FC04 requests for the sensor-node input block (100-199, unit 1), one every period (default 1000 ms, 50-60000); any key stops; prints counters |
| `arm` | prints the warning: nothing connected to the relay terminals, USB-C power only, vendor firmware replaced. Then type `arm YES` |
| `arm YES` | arms (only directly after `arm`) |
| `relay <1-8>` | armed: output byte with only that bit set, read back, hold 1 s, write 0x00, read back |
| `relay sweep` | armed: CH1..CH8 in turn, 1 s on, 1 s off, printing `relay.active=<n>`; any key stops (all off) |
| `relay hold <1-8>` | armed: set that bit and leave it until `relay off`, `disarm` or reset (for the RST-press variant) |
| `relay off` | write 0x00 (always allowed) |
| `wdt test <1-8>` | armed: set that relay, then stop feeding the task watchdog. After the reset, run `report`: `boot.tca9554_reg1_output` and `boot.tca9554_reg3_config` show whether the bit survived an ESP32 reset |
| `rtc set <unix>` | armed: write the RTC time (UTC, years 2000-2099), clearing the oscillator-stop flag |
| `disarm` | disarm and all relays off |

### Relay state across resets

The TCA9554 has no reset pin (vendor data, unverified), so its registers may keep their values across an ESP32 reset. The boot snapshot records them before the probe writes anything. To test:
- **RST button:** `arm`, `arm YES`, `relay hold 3`, press RST, reconnect, `report`. Compare `boot.tca9554_reg1_output` and `boot.tca9554_reg3_config`, and note whether CH3 stayed on (LED or click) between the press and the probe's init.
- **Watchdog:** `wdt test 3`, wait about 5 s for the reset, reconnect, `report` (`boot.reset_reason` should read `task_wdt`).
- **Power cycle:** unplug USB-C and plug it back in, then `report` (`boot.reset_reason=poweron`).

**Read the snapshot only if `boot.reset_reason` matches the test** (`task_wdt` for the watchdog; for RST expect `poweron`, because the ESP32-S3 EN/CHIP_PU pin resets the whole chip and the ROM reports it as a power-on reset; `ext` would also be plausible; record what appears). Any other reason (for example a USB-triggered reset when a terminal opened the port) means the chip booted again after the test reset; the probe cleared the relays after its first snapshot, so the evidence is gone and the test must be rerun. Open the port with DTR and RTS deasserted: `pio device monitor` uses the `monitor_dtr = 0` / `monitor_rts = 0` set in `platformio.ini`, and `ro-tools bringup` deasserts both before opening. In another terminal program, turn DTR and RTS off before connecting.

### RS485 echo test

`rs485 echo <baud> <fmt>` puts UART1 in echo mode. Every byte received is sent back unchanged once the line has been idle for 5 ms (whole chunk). Bytes received while the probe transmits, or within three character times after, are counted as `rs485.self_heard_bytes` and are not echoed. This shows whether the board hears its own transmit. On exit, the probe prints `rs485.echo_rx_bytes`, `rs485.echo_tx_bytes`, `rs485.echo_chunks`, `rs485.self_heard_bytes` and `rs485.uart_errors`.

Wiring: the PC's USB-RS485 adapter A to the board's A, B to B, and nothing else on the bus. The termination jumper position and A/B polarity are owner observations.

Required test points:

| Baud | Format | Why |
|---|---|---|
| 9600 | 8N1 | the vendor demo's setting |
| 19200 | 8E1 | the project's Modbus setting (`protocol/register_map.yaml`) |

For each point, enter echo mode on the probe, then from the PC:

```
cd host_tools
uv run ro-tools rs485-echo --port COMy --baud 9600 --format 8N1 --frames 200
uv run ro-tools rs485-echo --port COMy --baud 19200 --format 8E1 --frames 200
```

Press a key on the probe console between points to leave echo mode and print the counters, then start the next point with the new settings.

### Modbus master test

`modbus read` and `modbus poll` make the probe a read-only Modbus RTU master at the project setting (19200 8E1, unit 1, `protocol/register_map.yaml`). They only ever send FC03 or FC04, so they need no arming. The PC end is the serial simulator, which answers as a sensor node with simulated values.

Wiring is the same as the echo test: the PC's USB-RS485 adapter A to A, B to B, and nothing else on the bus.

On the PC:

```
cd host_tools
uv run ro-tools sim --serial COMy --stats 10
```

On the probe console:

```
modbus read 1 4 100 2
modbus poll 100
```

`modbus read 1 4 100 2` should return `modbus.outcome=ok` and `modbus.regs=addr:100,values:0x0001,0x0004` (protocol 1.4). The `modbus poll` summary keys:

| Key | Meaning |
|---|---|
| `modbus.requests`, `modbus.ok` | requests sent, valid replies |
| `modbus.timeout` | no reply byte within 500 ms |
| `modbus.short` | reply bytes stopped before the expected length |
| `modbus.crc_error` | full-length reply with a bad CRC (also how a parity fault usually shows) |
| `modbus.exception` | Modbus exception replies, with the last code |
| `modbus.bad_reply` | valid CRC but wrong unit, function code or byte count |
| `modbus.protocol_mismatch` | valid reply, but the protocol-major register is not 1 (wrong block or byte order) |
| `modbus.self_echo` | replies that began with an exact copy of the request: the board hears its own transmit |
| `modbus.stray_bytes`, `modbus.trailing_bytes` | bytes on the bus before a request, or within 3.5 characters after a complete reply |
| `modbus.max_gap_us`, `modbus.gap_over_3t5` | the largest gap between reply bytes, and how many gaps exceeded 3.5 characters (about 2 ms) |
| `modbus.turnaround_us`, `modbus.rtt_ms` | end of the request to the first reply byte; request start to reply end (min, max, mean) |
| `modbus.uart_errors` | UART errors (parity, framing, overrun) |

The simulator prints `rtu: requests=<n> responses=<n> bad_frames=<n> echo_stripped=<n> silent=<n>` every 10 s and on Ctrl-C. Its `requests` counts every request since the simulator started (the `modbus read` above included), so during a `modbus poll <n>` it should rise by exactly `modbus.requests`. If it rises by less, requests are being lost on the way to the PC. `bad_frames` counts requests that arrived with a bad CRC.

What it cannot show:
- **Bus-release speed.** The PC needs about 20 ms to reply (the simulator's 20 ms idle detector plus USB latency), so `turnaround_us` measures the PC, not the board. Whether the auto-direction transceiver lets go of the bus fast enough for a slave that replies in about 2 ms is tested later, controller to sensor node.
- **Gaps from the adapter.** A USB adapter often sends a long reply in USB-sized chunks, so `gap_over_3t5` above 0 here is expected. The probe never ends a frame on a gap; it waits for the expected length. The real sensor node should show no gaps.
- **A partial self-echo.** Echo stripping needs all 8 request bytes. If the board hears only part of its own transmission (for example the first byte lost while the transceiver turns round), nothing is stripped, the leftover bytes shift the reply, and the run shows `crc_error` or `bad_reply` with `self_echo=0`. That is not a parity or CRC fault. Compare `rs485 tx` (`rs485.self_heard_bytes`) to tell them apart.

## What each probe answers

| Section (keys) | Evidence | Question |
|---|---|---|
| `boot.*` | TCA9554 regs 0-3, reset reason and strap latch captured before any expander write | does relay state survive an ESP32 reset (RST, watchdog, power cycle)? |
| `build.*`, `reset.*`, `uptime.*` | Arduino and IDF versions, flash/PSRAM build settings, reset reason | build sanity |
| `chip.*`, `mac.*` | model, revision, cores, features, base MAC | is this the ESP32-S3 the wiki says? |
| `flash.*` | JEDEC ID, physical and configured size, mode | 16 MB flash; is DIO still the right choice (vendor 0x1C or another)? |
| `psram.*` | found, size, 256 KB pattern test | 8 MB octal PSRAM (N16R8) works |
| `heap.*`, `temp.internal_c` | heap totals, on-die temperature | context |
| `strap.*` | GPIO_STRAP_REG; bits 5..2 = GPIO3, 45, 0, 46 | strap levels at reset; GPIO45 (SD D0) and GPIO46 (buzzer) are straps |
| `efuse.VDD_SPI_*` | VDD_SPI force, TIEH, XPD | flash supply voltage, given GPIO45 is also the VDD_SPI strap |
| `wdt.*` | task-watchdog configuration and subscription | build sanity |
| `policy.*` | the pin policy as built | build sanity |
| `i2c.scan` | addresses that ACK on SDA 42 / SCL 41 | expander at 0x20 and RTC at 0x51 as the vendor says? |
| `tca9554.*` | init steps (ACK, read-back), current regs, auto-off timer | does the expander accept the safe init order? |
| `rtc.*` | control regs, OS flag, time read twice 1.5 s apart, INT level | is the PCF85063 present and does it tick (battery header state)? |
| `di.*` | each DI level with pull-up, GPIO0 level | idle level of the inputs (ESPHome says inverted) |
| `di.event` (opt-in) | debounced changes during `di watch` | DI-to-GPIO mapping and polarity; DI wetting under USB power |
| `rgb.*`, `buzz.*` (opt-in) | step printed while the owner watches or listens | WS2812 on GPIO38, buzzer on GPIO46 |
| `sd.*` (opt-in) | mount, card type, sizes, write/read-back | TF slot wiring (1-bit, CLK 48, CMD 47, D0 45) |
| `eth.*` (opt-in) | MAC, link, speed, duplex, DHCP IP | W5500 wiring including RST on GPIO39 |
| `wifi.*`, `ble.*` (opt-in) | counts, RSSI, channel | external antenna (SMA) connected and working |
| `rs485.*` (opt-in) | echo counters, self-heard bytes, UART errors | RS485 at 9600 8N1 and 19200 8E1; auto direction; does the board hear itself? |
| `modbus.*` (opt-in) | outcome counters, self-echo, reply gaps, timing | Modbus RTU framing, CRC and 8E1 parity at 19200 through the auto-direction transceiver; does the board hear itself? (turnaround is the PC's; bus-release speed is tested against the sensor node) |
| `relay.*`, `wdt.test*` (opt-in) | status and read-back of every write | relay CHn = bit n-1; relay state after reset |

### Not covered (printed as `report.not_covered`)

Firmware cannot see these. The owner observes or measures them:
- `relay_leds_clicks_no_nc_continuity`: relay LEDs, audible clicks, and NO/NC continuity per channel during `relay sweep`.
- `relay_state_at_power_on`, `relay_state_during_reset`, `relay_state_in_download_mode`, `relay_state_while_flashing`: relay state before the probe's init runs (reference finding 3).
- `di_wetting_voltage`: DI input voltage range, thresholds, and wet/dry contact wiring.
- `power_topology_usb_only`: which sections (relay coils, isolated DI, isolated RS485) are powered from USB-C alone.
- `usb_plus_dc_supply`: whether USB-C and the 7-36 V input may be connected together.
- `rs485_termination_jumper`: termination jumper position.
- `rs485_ab_polarity_and_bias`: A/B polarity and bias resistors.
- `rtc_battery_retention`: whether the RTC keeps time on its battery header (procedure below).
- `pin_header_mapping`: what the board's pin header carries; the probe does not walk it.

### RTC battery retention

1. `arm`, `arm YES`, `rtc set <current unix time>`, then `report`: `rtc.*` shows the time and the oscillator-stop flag cleared.
2. Unplug USB-C for a few minutes, once **without** and once **with** a cell on the battery header (cell type is an owner fact; not stated by the wiki).
3. Plug in, `report`. Record whether the time continued across the outage and whether the oscillator-stop flag is set.

**No measured value from this probe goes into the reference README "Still open" list or `hardware/main-controller/HARDWARE_SPEC.md` until the owner runs it on the board.**
