# Controller bring-up probe: Modbus RTU master test — plan

Date: 2026-12-02. Branch `feat/controller-bringup-probe` (extends commit dd8a338).

## Goal

The probe's `rs485 echo` proves bytes cross the wire with a loose 5 ms idle gap. It does not prove what the controller runtime needs: Modbus RTU framing, CRC and 8E1 parity at the project setting (19200 8E1, unit 1, `protocol/register_map.yaml`) through the board's auto-direction transceiver, and the master code path.

**Limit:** the PC end cannot reply in under about 20 ms (the simulator's idle detector is a 20 ms read timeout, plus USB-adapter latency), so this test cannot show a transceiver that releases the bus too slowly for a fast slave. The measured turnaround is the PC's, not the board's. The real bus-release test is controller to sensor node. Add a read-only Modbus RTU **master** command to the probe, and make the PC end (the existing serial simulator, `ro-tools sim --serial`) report what it saw.

Owner decision (2026-12-02): item 1 of the follow-up list; the PC must run the other end of the link.

## Safety

- Read-only: the probe only ever sends FC03 or FC04. Any other function code is refused in the parser and never built. No arming needed (no actuator, no relay, no write).
- UART1 is opened only through `pp::rs485_begin` (pin policy). Nothing else on the bus except the PC's USB-RS485 adapter (same wiring as the echo test).
- The simulator prints `SIMULATED VALUES ONLY` (unchanged).

## Firmware: `firmware/controller_bringup/`

- `platformio.ini`: `lib_extra_dirs = ../lib` so `ro_registers.hpp` (generated, header-only constants) is included. Use its `UNIT_ID`, `SERIAL_BAUD`, `SERIAL_PARITY`, `INPUT_START`, `INPUT_COUNT`, `ADDR_PROTOCOL_MAJOR`, `PROTOCOL_MAJOR`, `POLL_PERIOD_MS`; never hard-code them.
- `pin_policy`: `rs485_begin` sets the UART1 RX buffer to 1024 bytes before `begin` (a 100-register reply is 205 bytes). Harmless to the echo/tx commands.
- New `src/probes_modbus.cpp`, `void cmd_modbus(const char *arg);` in `probes.h`, dispatch and help lines in `main.cpp`.
- UART fixed at the protocol setting (SERIAL_BAUD, 8 data bits, SERIAL_PARITY, 1 stop → `SERIAL_8E1`), because the simulator uses the same fixed setting. Next to the hard-coded `SERIAL_8E1`: `static_assert(SERIAL_PARITY == 'E' && SERIAL_DATA_BITS == 8 && SERIAL_STOP_BITS == 1, ...)` so a register-map change breaks the build.
- After `pp::rs485_begin`, call `Serial1.setRxFIFOFull(1)` (as `open_uart` in `probes_io.cpp` does) so bytes reach `available()` at once; timing figures depend on it. Install the `onReceiveError` counter the same way.
- CRC16 (Modbus, poly 0xA001, init 0xFFFF, low byte first) implemented locally (the sensor node's is in its own library; do not link that library).

Commands:

| Command | Effect |
|---|---|
| `modbus read <unit> <3\|4> <addr> <count>` | one request (unit 1-247, count 1-125); prints the outcome and `modbus.regs=addr:<a>,values:<hex>,<hex>,...` |
| `modbus poll <n> [period_ms]` | n (1-100000) requests of FC04 `INPUT_START`/`INPUT_COUNT` to `UNIT_ID`, one every period (default `POLL_PERIOD_MS`, min 50); any key stops early; prints a summary |

Request/response handling (one transaction):
1. Before sending: drain any bytes waiting (count them as `stray_bytes`), then ensure ≥ 3.5 character times of idle. 8E1 is 11 bits per character: 3.5 chars at 19200 ≈ 2005 µs (compute from the baud; the 1750 µs floor applies only above 19200).
2. Send the 8-byte request, `Serial1.flush()`, record `t_tx_end = micros()`.
3. Receive until the expected length (excluding a possible self-echo prefix) has arrived, or an exception frame (5 bytes, fc | 0x80) is complete, or the response timeout (500 ms) expires. **Do not end a frame on a 3.5-character gap:** USB-RS485 adapters deliver a 205-byte reply in USB-sized chunks with multi-ms gaps. Record gaps instead: the largest inter-byte gap within a reply (`max_gap_us`) and the number of gaps over 3.5 character times (`gap_over_3t5`). After the expected length, wait 3.5 char times and count any further bytes as `trailing_bytes`.
4. Self-echo: if the received bytes start with the exact 8 request bytes, strip them and count the transaction in `self_echo`. This answers "does the board hear its own transmit" under Modbus timing.
5. Turnaround: time from `t_tx_end` to the first byte that is not part of the stripped echo (µs). Round trip: from request start to end of reply (ms).
6. Classify exactly one outcome: `ok`, `timeout` (no reply bytes), `short` (fewer bytes than a minimal frame / expected length after idle), `crc_error`, `exception` (fc | 0x80, valid CRC; remember the last exception code), `bad_reply` (wrong unit, wrong fc, byte count ≠ 2×count). For `poll`, an `ok` reply whose first register ≠ `PROTOCOL_MAJOR` is counted as `protocol_mismatch` instead of `ok` (wrong register block or byte order).
7. UART errors via the existing `onReceiveError` counter pattern.

Output (raw evidence, `PROBE` grammar):
- `modbus.mode=unit:<u>,fc:<f>,addr:<a>,count:<c>,baud:19200,fmt:8E1[,n:<n>,period_ms:<p>]` on entry.
- `read`: `modbus.outcome=<outcome>`, `modbus.turnaround_us=<n>`, `modbus.rtt_ms=<n>`, `modbus.self_echo=<0|1>`, `modbus.max_gap_us=<n>`, `modbus.gap_over_3t5=<n>`, `modbus.exception_code=<n>` when one, `modbus.regs=...` on ok.
- `poll` summary: `modbus.requests`, `modbus.ok`, `modbus.timeout`, `modbus.short`, `modbus.crc_error`, `modbus.exception` (`count:<n>,last_code:<c>`), `modbus.bad_reply`, `modbus.protocol_mismatch`, `modbus.self_echo`, `modbus.stray_bytes`, `modbus.trailing_bytes`, `modbus.uart_errors`, `modbus.max_gap_us` (largest over all replies), `modbus.gap_over_3t5` (total), `modbus.turnaround_us=min:..,max:..,mean:..` and `modbus.rtt_ms=min:..,max:..,mean:..` over replies that arrived (omit or `none` if none), `modbus.stopped_early=<0|1>`.
- Free-text progress every 10 polls via `say()` (never starts with `PROBE `).
- Bad arguments: `modbus.refused=usage:modbus read <unit> <3|4> <addr> <count> | modbus poll <n> [period_ms]`.
- Every wait feeds the watchdog (`feed()` / `wait_ms()`); `key_pressed()` checked between polls.

## Host: the PC end (`host_tools/`)

The PC end is the existing serial simulator: `uv run ro-tools sim --serial COMy` (19200 8E1, unit 1, preset `healthy`, adapter echo already stripped). Add evidence on the PC side:

- `ro_tools/sim/server.py`: an `RtuStats` dataclass (bursts, frames_dispatched, bad_frames (FrameError), echo_stripped_bursts, responses_sent, silent (responder returned None)) passed optionally to `serve_rtu_on(..., stats=None)`; behaviour without stats unchanged.
- `ro-tools sim`: for `--serial`, keep an `RtuStats` and print one line `rtu: requests=<n> responses=<n> bad_frames=<n> echo_stripped=<n> silent=<n>` every `--stats SECONDS` (default 0 = off) and always once on exit (Ctrl-C). `--stats` with `--tcp` is a usage error. Plain `print`, not logger, so it is visible at INFO.
- Tests (pytest, fake serial objects as in `tests/test_server.py`): counters for a good request, a bad-CRC frame, an echoed burst, a request for another unit (silent); CLI rejects `--stats` with `--tcp`.

## Docs

- `firmware/controller_bringup/README.md`: commands table rows; a "Modbus master test" section (wiring as the echo test; run `uv run ro-tools sim --serial COMy` on the PC, then `modbus read 1 4 100 2` and `modbus poll 100` on the probe; what each counter means; the PC's `rtu:` line should match `modbus.requests`); a row in "What each probe answers" (`modbus.*`: Modbus RTU framing, CRC and 8E1 parity at 19200 through the auto-direction transceiver; self-echo; inter-byte gaps). State the limit from the Goal: the turnaround figure is the PC's, so bus-release speed is tested later against the sensor node.
- `host_tools/README.md`: `--stats`.
- `CHANGELOG.md` entry.
- No protocol change (no register address, scaling, signedness or access change).

## Verification

- `pio run -e controller_bringup` in `firmware/controller_bringup/` builds.
- `uv run pytest` in `host_tools/` passes (including the pin-policy grep).
- Bench run: owner.
