# HKL-EA8 bring-up probe (MVP)

A bench-only firmware for the main controller, a Hankerila HKL-EA8 (ADR-0014). It records board facts that firmware can see. Each fact is printed as one machine-parseable line:

```
PROBE <section>.<key>=<value>
```

Values are raw evidence (register bytes, counts, error codes), never conclusions. `ro-tools bringup --board hkl-ea8` saves the raw log and a JSON file of the key/values.

**This is not the controller runtime.** It uses the same toolchain as the runtime will (ADR-0007: Arduino-ESP32 3.3.13 on the pinned pioarduino platform), but nothing here is a template for it. Board facts and sources are in `hardware/main-controller/reference/README.md`.

## What it does

- **At boot, before anything else:** starts the I2C bus (GPIO4 SDA, GPIO5 SCL, 100 kHz) and writes `0xFF` to the relay expander (PCF8574, 0x24). The port is active-low, so `0xFF` keeps every relay de-energized. It then reads the port back.
- **RS485 beacon** from boot: one 24-byte frame per second at 19200 8E1, for `ro-tools rs485-monitor`.
- **One read-only report** at boot, and again on `report`:
  - boot record: reset reason, strap latch register (raw), the all-off write result and the port read-back;
  - build, chip, MAC, flash size, heap, task-watchdog setup;
  - I2C scan (read-based: a one-byte read at each address, never a write); 0x24, 0x26, 0x48 and 0x60 are expected;
  - relay port levels (0x24) and input levels X1-X8 (0x26; a low bit is an active input);
  - ADS1115 registers 0-3 (only the pointer register is written, to select them);
  - MCP4725 status, DAC register and EEPROM (a plain read, no write);
  - beacon state (`rs485.beacon`: on/off, period, frames sent).
- **Console commands** (UART0 through the CH340, 115200 8N1):

| Command | Effect |
|---|---|
| `help` | List the commands |
| `report` | Rerun the read-only report |
| `inputs watch` | Print X1-X8 changes until any key |
| `relay off` | Write `0xFF` again (all off) and read it back |
| `eth`, `eth off` | Start the LAN8720 (MDC 23, MDIO 18, clock out on GPIO17, PHY address 0), wait up to 15 s for link and DHCP; stop it. No sockets are opened. |
| `rs485 tx <baud> <8N1\|8E1>` | Send `0x55` for 3 s on the RS485 port; report bytes sent, self-heard bytes and UART errors |
| `rs485 echo <baud> <8N1\|8E1>` | Echo mode (see "RS485 tests"); any key exits and prints the counters |
| `rs485 beacon on [ms]`, `rs485 beacon off` | Beacon every `ms` (100-60000, default 1000) at 19200 8E1, or stop it (see "RS485 beacon") |

**The probe never energizes a relay.** The only value it ever writes to the relay expander is `0xFF`. It configures and drives no GPIO, never writes the DAC and does not touch the buzzer, IR or HMI/1-Wire port. On RS485 it transmits only the beacon (on from boot) and, while `rs485 tx` or `rs485 echo` runs, the test traffic; UART1 is open from boot. `host_tools/tests/test_hkl_ea8_bringup_policy.py` checks the source for all of this.

The report ends with `report.not_covered`, the items firmware cannot see (relay contacts, power-loss release, voltages, terminal labels).

## Safety preconditions

- **Factory image backed up.** The full 16 MB dump was taken on 2026-12-03 (`hkl-ea8-factory-20261203-204615.bin`, SHA-256 `f0b69f80…9fc5`; reference README, "Backed up"). Flashing overwrites the vendor firmware; that image restores it.
- **Nothing on the terminals:** no load on the relays, nothing on X1-X8/S1, analog, HMI/1-Wire or the I2C expansion connectors, and nothing on RS485 but a USB-RS485 adapter for the echo test. The board is powered only from a current-limited 12 V or 24 V supply on CN15; USB-C carries data only.
- **No eFuse is ever written.** Flashing writes the bootloader (0x1000), partition table (0x8000), `boot_app0.bin` (0xE000) and the app (0x10000) only.

## RS485 tests

The port is UART1 on GPIO13 (TX, to the MS2548's DI) and GPIO14 (RX). The transceiver switches direction by itself; the ESP32 has no direction pin. The board's 120 Ω termination (R71) and bias resistors appear to be always fitted (reference README "RS485").

**`rs485 tx` needs nothing connected.** It shows whether the board hears its own transmission (`rs485.self_heard_bytes`). Run it at both test points:

```
rs485 tx 9600 8N1
rs485 tx 19200 8E1
```

**`rs485 echo` needs a USB-RS485 adapter** on the PC: adapter A to the board's P12 `A`, B to `B`, adapter GND to the board's CN15 `GND` (P12 has no reference terminal), and nothing else on the bus. Do not plug anything into the Ethernet jack for this. The echo contract is the archived Waveshare probe's, so the host tool works unchanged. For each test point, enter echo mode on the probe console, then from the PC:

```
rs485 echo 9600 8N1        (probe console)
uv run ro-tools rs485-echo --port COMy --baud 9600 --format 8N1 --frames 200
rs485 echo 19200 8E1       (probe console)
uv run ro-tools rs485-echo --port COMy --baud 19200 --format 8E1 --frames 200
```

Press a key on the probe console between the points to leave echo mode and print the counters. 9600 8N1 is the vendor demo's setting; 19200 8E1 is the project's Modbus link (`docs/specs/SENSOR_NODE_MODBUS_RS485_SPEC.md`). If every frame fails, swap A and B at the adapter (vendor A/B labels may differ) and record which way works.

The probe console and the RS485 adapter are two different COM ports: the console is the CH340 (COM8 on the owner's PC), the adapter an FTDI FT232R (COM3). That adapter does not hear its own transmission, so pass `--adapter-echo no`; without it every frame is `ambiguous`.

**Result, 2026-12-04:** both test points passed (500 of 500 frames, 0 UART errors), and the A/B labels match the adapter's (reference README "RS485").

**UART1 stays open.** The probe opens UART1 at boot (19200 8E1, idle, nothing sent) and stops it only to change settings. When GPIO13 is released, the transceiver drives the bus: one `0x00` reached the adapter at every UART stop or restart and during a reset. So expect one stray byte when a test changes the baud rate or format.

## RS485 beacon

From boot the probe sends one beacon frame per `period_ms` (default 1000) at 19200 8E1, so a passive monitor on the PC can watch the link while the board is exercised from the console. The beacon pauses while `rs485 tx` or `rs485 echo` runs and resumes afterwards at 19200 8E1 (so a test at other settings ends with one stray `0x00`, see above). `rs485 beacon on 200` speeds it up; `rs485 beacon off` stops it.

A frame is 24 bytes: `F8 B5`, version, reset reason, sequence number (0 at boot), uptime in ms, free heap, period, the test pattern `00 FF 55 AA` and a CRC-16/Modbus. The full layout is in `host_tools/src/ro_tools/rs485_monitor.py`; a test keeps the two in step. `0xF8` is a reserved Modbus address (248-255), so a Modbus device on the bus would not answer a beacon. The bench rule stays: nothing on RS485 but the USB-RS485 adapter.

Run the monitor in its own terminal (stop it before `rs485-echo`, which needs the same port):

```
uv run ro-tools rs485-monitor --port COM3
```

It logs every beacon to `logs/rs485-monitor-<ts>.log` and warns about missed beacons, board resets (with the reset reason the new boot reports), silences and junk bytes.

**Result, 2026-12-04:** 1 s beacons arrived 957-1034 ms apart with none missed. `rs485 tx 9600 8N1` showed up as one junk burst (5069 bytes; 0x55 at 9600 reads as 0x66 at 19200) and a 3.2 s silence while the beacon paused. A reset through the CH340's RTS gave one `0x00`, then a beacon with sequence 0 sent 19 ms after boot. That reset reports reason 1 (`poweron`): the ESP32 reports a reset through EN as power-on.

## Build and flash

Run from PowerShell, not Git Bash (Espressif's `idf_tools.py` refuses MSYS):

```
cd firmware/hkl_ea8_bringup
pio run
pio run -t upload --upload-port COM8
```

If esptool cannot reset the chip into the bootloader, enter download mode by hand: hold `DL`, press and release `RES`, release `DL`, then upload. After the upload, press `RES` if the probe does not start.

## Capture

```
uv run ro-tools bringup --board hkl-ea8 --port COM8
```

The tool never pulses DTR/RTS (an RTS pulse resets the board through the CH340 auto-reset). It sends `report` and saves `logs/hkl-ea8-bringup-<ts>.log` and `.json`.

## Restoring the factory firmware

```
esptool --chip esp32 --port COM8 write-flash 0 hkl-ea8-factory-20261203-204615.bin
```

Check the image against its `.sha256` file first. This writes the whole 16 MB.
