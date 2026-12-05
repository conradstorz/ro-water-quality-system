# ro_tools: host-side protocol tooling

Host-side Python tools for the sensor-node Modbus protocol. They need no hardware: a simulated sensor node stands in for it. `protocol/register_map.yaml` is the single source of truth; this package validates it, generates the Python codec and the firmware's C++ header from it, simulates a sensor node (Modbus TCP and serial RTU) with fault injection, and provides a client and the `ro-tools` CLI.

## Setup and tests

Run from `host_tools/`. Use `uv` only.

```
uv sync
uv run pytest
```

`test_node_wire.py` builds the sensor-node firmware as a PC program and checks it over Modbus RTU on a local socket. It needs PlatformIO (`pio`) and `g++` on PATH and fails without them. The first build may download the pinned `native` platform.

## Commands

The global `-v` / `--verbose` flag (before the command) logs at DEBUG level; the default is INFO. `--tcp` ports must be 0-65535 and `--timeout` must be greater than 0.

```
uv run ro-tools validate [PATH]
uv run ro-tools generate [--check]
uv run ro-tools sim (--tcp HOST:PORT | --serial DEVICE) [--preset NAME] [--period SECONDS] [--nodes TYPE:ID,...] [--stats SECONDS]
uv run ro-tools read (--tcp HOST:PORT | --serial DEVICE) [--unit-id N] [--timeout S]
uv run ro-tools publish-status (--tcp HOST:PORT | --serial DEVICE) --state NAME [options]
```

- `validate`: check the register map; prints `OK: protocol 1.4, 100 input words`, or one violation per line on stderr (exit 1).
  `uv run ro-tools validate`
- `generate`: rewrite `generated/registers.py` and `firmware/lib/ro_protocol/src/ro_registers.hpp`; `--check` writes nothing and exits 1 if either differs from the register map.
  `uv run ro-tools generate --check`
- `sim`: run the simulated sensor node until Ctrl-C. A new snapshot is committed every `--period` seconds (default 1.0). Presets: `healthy` (default), `critical_sensor_invalid`, `stale`, `frozen_sequence`, `silent`, `pressure_failed` (needs a pressure channel; rejected for tank nodes). `--nodes ro_skid:1,tank:2` simulates several nodes on one bus (unit ids 1..15, preset applied to each); without it, one full node on unit 1.
  `uv run ro-tools sim --tcp 127.0.0.1:5020 --preset healthy`
  `uv run ro-tools sim --tcp 127.0.0.1:5020 --nodes ro_skid:1,tank:2`
  With `--serial` the simulator counts what it sees on the line and prints, on exit (including Ctrl-C) and every `--stats` seconds if that is greater than 0 (default 0 = only on exit), one line: `rtu: requests=<n> responses=<n> bad_frames=<n> echo_stripped=<n> silent=<n>`. `requests` = frames with a valid CRC handed to the node(s); `responses` = frames sent back; `bad_frames` = frames discarded for a bad CRC or length; `echo_stripped` = bursts that began with the adapter's echo of our own transmission (stripped); `silent` = valid frames left unanswered (another unit id, exception bit set, or the `silent` preset). `--stats` with `--tcp` is a usage error.
  `uv run ro-tools sim --serial COMy --stats 10` is the PC end of the controller probe's Modbus master test (`modbus read` / `modbus poll`, see `archive/waveshare-esp32-s3-eth-8di-8ro/firmware/controller_bringup/README.md`; archived with the Waveshare board, ADR-0014): 19200 8E1, unit 1, preset `healthy`. During a `modbus poll <n>`, the `rtu:` `requests` figure (a running total since the simulator started) should rise by exactly the probe's `modbus.requests`.
- `read`: print one decoded snapshot (from `--unit-id`, default 1, range 1..15), one line per field, with scaled values and units, the validity bits set, and whether all critical validity bits are set. Exit 2 on communication failure, 3 on a Modbus exception.
  `uv run ro-tools read --tcp 127.0.0.1:5020`
  `uv run ro-tools read --tcp 127.0.0.1:5020 --unit-id 2`
- `publish-status`: write one display-only controller status block (exit 2 / 3 as for `read`). Options: `--pump off|on|unknown` (default `unknown`), `--fault-code`, `--severity`, `--fault-count`, `--sequence`. Range errors exit 1 before any connection is opened. Consistency is not checked locally: the simulator rejects inconsistent fault code/severity/count with a Modbus exception (exit 3) and logs the reason at WARNING.
  `uv run ro-tools publish-status --tcp 127.0.0.1:5020 --state production --pump on --sequence 1`

## Bench bring-up

```
uv run ro-tools bringup --port DEVICE [--board sensor-node|controller|hkl-ea8] [--pre-erase] [--no-reset] [--logs DIR] [--timeout S]
uv run ro-tools rs485-echo --port DEVICE --baud B [--format 8N1|8E1] [--frames N] [--timeout S] [--adapter-echo auto|yes|no] [--seed N]
uv run ro-tools rs485-monitor --port DEVICE [--baud B] [--format 8N1|8E1] [--duration S] [--summary-every S] [--logs DIR]
```

- `bringup`: capture a bring-up probe report (`PROBE <section>.<key>=<value>` lines) until `PROBE report.end` or `--timeout` (default 120 s), and save the raw log plus a JSON file of the parsed values in `logs/` (repo root). Exit 0 on a complete report, 1 on a partial one, 2 on a serial error.
  - `--board sensor-node` (default, `firmware/bringup`, CH343 "COM" port): resets the board into the app and reads the boot report; `--no-reset` sends `report` instead. Files: `logs/bringup-<ts>.{log,json}`.
  - `--board controller` (the archived Waveshare ESP32-S3 probe, `archive/waveshare-esp32-s3-eth-8di-8ro/firmware/controller_bringup`, native USB-C port; not for the current HKL-EA8 controller, ADR-0014): never resets (native USB re-enumerates on reset; `--no-reset` is accepted and changes nothing), sends `report`. Files: `logs/controller-bringup-<ts>.{log,json}`.
  - `--board hkl-ea8` (the current main controller, ADR-0014; classic ESP32, CH340 port). Without `--pre-erase`: captures the report of `firmware/hkl_ea8_bringup`. It never pulses DTR/RTS (the CH340 auto-reset is wired to EN and GPIO0) and sends `report`. Files: `logs/hkl-ea8-bringup-<ts>.{log,json}`. With `--pre-erase`, the factory backup below.
    - **Board preparation:** USB gives the board no power, so power its DC input (12 V or 24 V, current-limited) with nothing on the relay, input, RS485 or expansion terminals. Then put it in download mode: hold `DL`, press and release `RES`, release `DL`.
    - **What it runs:** `esptool --chip esp32` chip-id, MAC, `flash-id` and flash status (no `get-security-info`: the ESP32 ROM does not implement it). Then the full 16 MB `read-flash 0 0x1000000` to `logs/hkl-ea8-factory-<ts>.bin`, *before* `espefuse summary`; output goes to `logs/hkl-ea8-preerase-<ts>.log`.
    - **The chip stays in the bootloader.** Every esptool step uses `--after no-reset`, so the vendor firmware, which cycles the relays, is never restarted.
    - **Speed:** at esptool's default 115200 baud the read takes about 25 minutes.
  - `--pre-erase`: only read-only `esptool` / `espefuse` commands, before the factory image is erased. Sensor node: chip, MAC, flash ID/status/SFDP, security info, eFuse summary → `logs/bringup-preerase-<ts>.log`. Controller (ESP32-S3 only, `--chip esp32s3`; it cannot back up the HKL-EA8): chip, MAC, `flash-id`, eFuse summary, then a full 16 MB `read-flash 0 0x1000000` backup of the shipped image → `logs/controller-factory-<ts>.bin`; output → `logs/controller-preerase-<ts>.log`. The esptool steps before the backup run with `--after no-reset` (the chip stays in the ROM bootloader, so the native USB port is not re-enumerated mid-sequence); the backup, the last step, ends with `--after hard-reset` back into the app. It exits 1 unless every step exited 0 and the image is exactly 16 MB; an incomplete image is moved to `*.bin.partial`. A complete image gets `<image>.sha256` (sha256sum format) beside it. Do not erase the board after exit 1. Every command passes `bringup_capture.ESPTOOL_ALLOWED` / `ESPEFUSE_ALLOWED`; write, erase, burn and RAM-load commands (and any argument containing those words, so keep them out of `--logs`) are refused in code and by tests.
  `uv run ro-tools bringup --board controller --port COM12 --pre-erase`
  `uv run ro-tools bringup --board hkl-ea8 --port COM8 --pre-erase`
  `uv run ro-tools bringup --board controller --port COM12`
- `rs485-echo`: with the HKL-EA8 probe (`firmware/hkl_ea8_bringup`) or the archived Waveshare controller probe in `rs485 echo <baud> <fmt>` mode (same contract), send `--frames` frames (default 100) of 8-32 random bytes, first byte = sequence number, from the PC's USB-RS485 adapter and wait up to `--timeout` (default 1 s) per frame. Each frame is counted `ok`, `timeout`, `mismatch` (wrong or extra bytes), `short` (correct but incomplete) or `ambiguous`; round-trip min/max/mean (ms, to the last reply byte) is printed for ok frames, plus the byte total the probe should report as `rs485.echo_rx_bytes`. Exit 0 only if every frame is ok; 1 otherwise; 2 on a serial error. Required test points: 9600 8N1 (vendor) and 19200 8E1 (project).
  `uv run ro-tools rs485-echo --port COM8 --baud 9600 --format 8N1 --frames 200`
  `uv run ro-tools rs485-echo --port COM8 --baud 19200 --format 8E1 --frames 200`

  Adapter self-echo: a 2-wire adapter may hear its own transmission, and the probe replies with the same bytes, so content cannot tell them apart. Byte counts can: an echoing adapter returns each frame twice (or once if the board is silent), a non-echoing one once (or not at all). `--adapter-echo auto` (default) infers the mode from a frame received twice (echoes) or a frame with no bytes at all (does not echo), and strips the echo. If every frame came back exactly once the run is `ambiguous` and fails: confirm with the probe's `echo_rx_bytes` and rerun with `--adapter-echo yes` or `no`.
- `rs485-monitor`: listen, never transmit, on the PC's USB-RS485 adapter for the frames the HKL-EA8 bench firmware broadcasts at 19200 8E1. It decodes two kinds: the bring-up probe's beacon (one per second by default; `rs485 beacon on [ms] | off` on the probe console), and the input monitor's frames (`firmware/hkl_ea8_input_monitor`: one per accepted X1-X8 change plus a 1 s heartbeat). Input changes are logged at INFO (`input change at 51234 ms: X1 on`). Missed input changes (the board's change counter, or the state, moved without a change frame) and input read faults the board reports are warnings and make the exit status 1. Meant to run in the background, in its own terminal, while the probe is exercised. It logs a WARNING for each missed beacon (sequence jump), board reset (sequence restarts; the beacon carries the reset reason), silence (no beacon for more than two periods plus 0.5 s) and junk (bytes that are not a valid beacon, with their hex). Every `--summary-every` seconds (default 60) it logs a summary line and rewrites `logs/rs485-monitor-<ts>.json`; every beacon goes to `logs/rs485-monitor-<ts>.log`. It stops after `--duration` seconds or on Ctrl-C. Exit 0 if beacons arrived with none missed and no junk bytes (junk before the first beacon does not count: the monitor may start mid-frame); 1 otherwise; 2 on a serial error. Stop it before `rs485-echo`: both need the adapter's port. Beacon layout: `host_tools/src/ro_tools/rs485_monitor.py`.
  `uv run ro-tools rs485-monitor --port COM3`

## 1-Wire device names

`config/onewire_bindings.yaml` (repo root, the default for `--bindings PATH`) maps each 1-Wire ROM to a `role` and a display `label` (1-11 LCD-safe characters; column 20 of every LCD row is reserved for a fault/status indicator). Names are display-only: they never affect validity, node health or `production_permitted`.

```
uv run ro-tools onewire scan (--tcp HOST:PORT | --serial DEVICE) [--unit-id N] [--timeout S] [--bindings PATH]
uv run ro-tools onewire validate [--bindings PATH]
uv run ro-tools onewire push (--tcp HOST:PORT | --serial DEVICE) [--unit-id N] [--timeout S] [--bindings PATH]
```

Commissioning workflow:

1. `onewire scan --unit-id N` reads one snapshot and lists each present device: ROM text, family, reading(s) (`---` when unusable) and its role/label or `UNBOUND`. It then prints a YAML stub per unbound ROM. A missing bindings file means everything is unbound; an invalid one prints its violations and exits 1.
2. Paste the stubs under `devices:` (replace `devices: []` with `devices:`) and replace each `TODO` with a role (`^[a-z][a-z0-9_]{0,31}$`) and a label.
3. `onewire validate` prints every violation (exit 1) or `OK: N 1-Wire device(s)`.
4. `onewire push --unit-id N` writes that node's name table (only the bound ROMs it reports, sorted, at most 8) with one FC16 write, reads it back and compares. Exit codes:

   | Exit | Meaning |
   |---|---|
   | 0 | Written and verified by read-back |
   | 1 | Invalid or missing bindings file (nothing written), or read-back mismatch |
   | 2 | Communication failure |
   | 3 | Any other Modbus exception, e.g. a table the node rejects (ILLEGAL_DATA_VALUE) |
   | 4 | The node has no name table: it answered ILLEGAL_DATA_ADDRESS (`node does not support names (protocol 1.3?)`) |

Keep the ROM quoted, as the stub prints it: `rom: "2801100000000055"`. An unquoted all-digit ROM is read by YAML as a number and fails validation.

In production the main controller pushes automatically; `NamePushPolicy` in `onewire_names.py` models when (first contact, or a change of `boot_counter`, `onewire_scan_generation` or bindings revision; a node that answers ILLEGAL_DATA_ADDRESS is skipped until its `boot_counter` changes).

## Safeguards

- The client checks that every reply answers its request (function code, register count, FC16 echo) and raises `ProtocolError` otherwise. `ModbusExceptionError.function_code` is the function code of the request that was sent.
- `SensorNodeClient.read_status()` returns `None` when the node holds an all-zero block (no valid status received since boot), never a zero-valued status. A non-zero block that fails validation raises `ProtocolError`.
- `ControllerStatus` has no defaults: every field, including `pump_commanded`, must be passed explicitly.
- The simulated bank exposes `last_valid_status_received_ms` and `last_status_sequence_progress_ms` (advanced only when the status sequence changes), plus `last_rejection` for the reason behind the latest exception response. A boot counter at its u32 maximum saturates and sets the overflow bit on `reboot()`.
- The simulator does not reply to a request whose function code has the 0x80 bit set (it may be hearing its own exception response on a 2-wire serial line).
- The serial simulator strips the echo of its own last transmission (2-wire adapters) before dispatching, and splits an idle-gap burst into frames by Modbus request length, so back-to-back requests are each answered.

## Generated code

`src/ro_tools/generated/registers.py` is generated and is never hand-edited. After any change to `protocol/register_map.yaml`, regenerate it with `uv run ro-tools generate`.

## Simulated values

All values served by the simulator are simulated. They are not equipment limits and carry no hardware assumptions.

## Not implemented here

Snapshot acceptance, freshness expiry and fault prioritisation are deliberately not implemented. `read` displays register contents only; it makes no accept/reject decision and no claim that the system or water is safe.

## Known limitation: run from a repository checkout

`ro-tools` reads `protocol/register_map.yaml` from the repository, relative to the source tree. Use the default editable install (`uv sync`). A non-editable install or a built wheel does not contain the register map, so `validate`, `generate` and `read` will report a missing map.
