# Archive: Waveshare ESP32-S3-ETH-8DI-8RO main controller

Archived 2026-12-03 by ADR-0014, when the owner chose the Hankerila HKL-EA8 as the main controller. Everything is kept as it was, so the Waveshare board can be brought back. **Nothing here is current.** The current controller documentation is in `hardware/main-controller/`.

## Contents

| Path here | Was at | What it is |
|---|---|---|
| `hardware/HARDWARE_SPEC.md` | `hardware/main-controller/HARDWARE_SPEC.md` | Board spec and relay allocation |
| `hardware/WIRING.md` | `hardware/main-controller/WIRING.md` | Draft wiring |
| `hardware/box-label-ESP32-S3-ETH-8DI-8RO.jpg` | `hardware/main-controller/` | Box label photo |
| `hardware/reference/` | `hardware/main-controller/reference/` | Vendor wiki copies, ESPHome page, demo zip, images, tools, pin map, safety findings |
| `firmware/controller_bringup/` | `firmware/controller_bringup/` | Bench bring-up probe (Arduino-ESP32 3.3.13, native USB) |
| `plans/2026-12-01-controller-bringup-probe.md` | `docs/superpowers/plans/` | Probe plan |
| `plans/2026-12-02-controller-modbus-master-probe.md` | `docs/superpowers/plans/` | Modbus master test plan |

**Moved elsewhere, not archived:** the ESP32-S3 datasheets from `hardware/reference/datasheets/` are now in `hardware/sensor-node/datasheets/`, because the sensor node is an ESP32-S3 and ADR-0010 and ADR-0012 cite them.

**Paths inside these files are as written before archiving.** They still say `hardware/main-controller/...` and `firmware/controller_bringup`. Two exceptions:
- `firmware/controller_bringup/platformio.ini` now points `lib_extra_dirs` at `../../../../firmware/lib`, so the probe still builds from here (`pio run -e controller_bringup`; ESP32 builds need PowerShell on Windows, not Git Bash).
- Its header comment names this archive's reference README.

## Still in the live tree

- `host_tools`: `ro-tools bringup --board controller` (native-USB capture and the ESP32-S3 pre-erase backup plan) and `ro-tools rs485-echo` were written for this probe. They stay in place.
- `host_tools/tests/test_controller_bringup_policy.py` checks this archived probe's pin policy and README.
- ADR-0007's rationale and its 2026-11-27 amendment describe the Waveshare board and are left as history.

## Bench state when archived

- No Waveshare board was bench-tested. The board connected on 2026-12-03 was an HKL-EA8 (ADR-0014).
- The probe was built on 2026-12-03 (RAM 16.6 %, flash 16.6 % of the 8 MB app partition) and never flashed.

## To restore

1. `git mv` each path back to its "Was at" location, and move the three ESP32-S3 datasheets back to `hardware/reference/datasheets/` (or update the ADR-0010/0012 references).
2. Revert `lib_extra_dirs` in the probe's `platformio.ini` to `../lib`, and update the policy test's path.
3. Write an ADR that supersedes ADR-0014, and revert the board names in `README.md`, `docs/CLAUDE_IMPLEMENTATION_BRIEF.md`, the Modbus spec, `docs/TODO.md`, ADR-0013 and `hardware/power/POWER_AND_WIRING.md`.
