# HKL-EA8 input monitor

A bench firmware for the main controller, a Hankerila HKL-EA8 (ADR-0014). It watches the eight digital inputs X1-X8 and broadcasts every change on RS485 at 19200 8E1, so a PC with a USB-RS485 adapter can follow them with `ro-tools rs485-monitor`.

**This is not the controller runtime.** Board facts and sources are in `hardware/main-controller/reference/README.md`.

## What it does

- **At boot, before anything else:** starts the I2C bus (GPIO4 SDA, GPIO5 SCL, 100 kHz) and writes `0xFF` to the relay expander (PCF8574, 0x24). The port is active-low, so `0xFF` keeps every relay de-energized.
- Opens UART1 (GPIO13 TX, GPIO14 RX) at 19200 8E1 and never closes it. When GPIO13 is released, the board's auto-direction transceiver drives the bus (reference README "RS485").
- **Reads the input expander every 5 ms** (PCF8574, 0x26; a low bit is an active input). A new level is accepted once it has held for 20 ms. Each input is timed separately, so one chattering input does not delay the others. 5 ms and 20 ms are bench choices, not board facts.
- **Sends a frame for every accepted change, at once**, and a heartbeat frame with the full state every second. It also sends a frame at boot, and one whenever a read starts or stops failing.
- **A failed input read** keeps the last accepted state, sets flag bit 0 and counts the error. Any I2C error is a fault (reference README safety finding 3); the hardwired interlocks remain the protection.
- **Console** (CH340, 115200 8N1): one line per change, boot or flags frame. Press Enter for the current state.

**The firmware never energizes a relay.** The only value it ever writes to the relay expander is `0xFF`. It never writes the input expander: a PCF8574 pin reads its input while its latch is HIGH, which it is from power-on. It configures and drives no GPIO, never writes the DAC, and does not touch the ADS1115, buzzer, IR or HMI/1-Wire port. `host_tools/tests/test_hkl_ea8_input_monitor.py` checks the source for all of this.

The analog inputs (ADS1115) are not monitored. Their channels are not part of the RO design (ADR-0014), and reading them means writing the ADS1115's configuration.

## Frame

26 bytes, integers little-endian, CRC-16/Modbus at the end. The full layout is in `src/input_frame.h`.

| Bytes | Field |
|---|---|
| 0-2 | `F8 B6`, version 1. `0xF8` is a reserved Modbus address (248-255), so a Modbus device on the bus would not answer a frame. |
| 3 | Reason: 0 heartbeat, 1 change, 2 boot, 3 flags changed |
| 4-11 | Sequence number (0 at boot, +1 per frame), uptime in ms |
| 12-13 | Active inputs (bit n = X(n+1)), changed inputs |
| 14-15 | Flags (bit 0 input read failed, bit 1 boot relay all-off not acknowledged), reset reason |
| 16-23 | Changes since boot, heartbeat period, failed reads since boot |

The host test builds `src/debounce.h` and `src/input_frame.h` with g++ (`host_test/logic_cli.cpp`). It compares each frame byte for byte with `ro_tools.rs485_monitor.encode_input_frame`, and checks the debouncer against a Python model.

## Safety preconditions

- **Factory image backed up** (2026-12-03, `hkl-ea8-factory-20261203-204615.bin`; reference README "Backed up").
- **Nothing on the relay terminals.** Only switches or a bench signal on X1-X8 and S1 (S1 is the optocouplers' common: to DC+ for inputs switched to GND, to GND for inputs switched to DC+). Nothing on RS485 but the USB-RS485 adapter. Power the board from a current-limited 12 V or 24 V supply on CN15.
- **The input voltage range and threshold are not documented** (reference README "Still open"). Use the board's own supply voltage as the input signal.

## Build, flash, watch

From PowerShell (not Git Bash):

```
cd firmware/hkl_ea8_input_monitor
pio run
pio run -t upload --upload-port COM8
```

Then, on the PC, in its own terminal:

```
uv run ro-tools rs485-monitor --port COM3
```

The monitor logs each change at INFO (for example `input change at 51234 ms: X1 on`). It warns about missed frames and about missed input changes, which it catches in two ways: the board's change counter moved more than the change frames showed, or the state changed without a change frame. It also warns about input read faults, resets, silences and junk bytes. Logs go to `logs/rs485-monitor-<ts>.{log,json}`.

To go back to the bring-up probe, flash `firmware/hkl_ea8_bringup`. To restore the vendor firmware, see that probe's README.
