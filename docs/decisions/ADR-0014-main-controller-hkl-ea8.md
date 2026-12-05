# ADR-0014: Main controller board is the Hankerila HKL-EA8

**Status:** Accepted (2026-12-03, owner decision). Replaces the Waveshare ESP32-S3-ETH-8DI-8RO as the main controller; that choice was recorded in the hardware docs, not in an ADR. Amends ADR-0001 (the controller is a classic ESP32, not an ESP32-S3), ADR-0007 (rationale and controller build target) and ADR-0013 (controller supply range). Pending the bench checks below.

## Context

- **What was found on 2026-12-03:**
  - The board the owner connected for bring-up identified itself (esptool 5.7.0) as an ESP32-D0WD-V3 behind a CH340 USB-serial bridge, not the ESP32-S3 that the hardware docs and the controller bring-up probe assumed.
  - The owner read it as a Hankerila HKL-EA8 with an ESP32-WROOM-32E module.
  - Its USB-C port gives the board no power. The CH340 enumerates only while the DC input is powered.
- **Owner decision:** move the project forward with this board. Archive the Waveshare plans and specs so they can be brought back.

## Decision

1. The main controller is the **Hankerila HKL-EA8**. Board facts, sources and open questions are in `hardware/main-controller/reference/README.md`. The spec and wiring are in `hardware/main-controller/HARDWARE_SPEC.md` and `WIRING.md`.
2. **Everything Waveshare-specific is archived intact** in `archive/waveshare-esp32-s3-eth-8di-8ro/`, with a README that explains how to restore it:
   - the hardware spec, wiring and vendor reference;
   - the controller bring-up probe firmware;
   - the two probe plans.

   The ESP32-S3 datasheets moved to `hardware/sensor-node/datasheets/`, because the sensor node is an ESP32-S3 and ADR-0010 and ADR-0012 cite them.
3. **The RO design keeps its relay allocation:**
   - board relay 1 = K1 (pump contactor coil through the hardwired safety loop);
   - relay 2 = K2 (concentrate bypass);
   - relay 3 = K3 (permeate dump);
   - relay 4 = K4 (alarm);
   - relays 5-8 spare.
4. **Only these board features are part of the design:** relays, RS485 and Ethernet.
   - **Not part of the design:** the inputs, ADS1115 channels, DAC, HMI/1-Wire port, IR, buzzer and I2C expansion connectors. Using any of them needs its own decision.
   - None may replace a hardwired protection.

## Consequences

- **Relay power-up state is a gate.**
  - The relays are driven from a PCF8574 (I2C 0x24) through an unnamed 14-pin gate (U74/U75) and a Darlington array. The vendor's own sources disagree on whether a HIGH pin energizes a relay.
  - A PCF8574 has no reset input and powers up with all pins HIGH. If HIGH energizes, every relay closes at power-up and through every ESP32 reset, which breaks AGENTS.md rule 3 ("default outputs off").
  - **Before any load is connected:**
    - read U74/U75;
    - measure the relay state at power-up with `DL` held;
    - confirm each relay releases on power loss (the vendor claims "magnetic latching"; the schematic shows ordinary relays).
  - **If the relays energize at power-up, this ADR is reopened.**
  - **Observed 2026-12-03 (owner):** with `DL` held at power-up no relay acts, so the relays start off and a PCF8574 LOW energizes a relay (port byte active-low). The gate is passed on observation. A meter check of NO-COM on all eight relays and the power-loss check remain before loads are connected.
- **A hung controller does not release the relays.**
  - ADR-0007 requires a hung controller to leave K1 de-energized. On this board the PCF8574 holds its last output through an ESP32 hang or watchdog reset.
  - The task watchdog still resets the ESP32, and the first thing firmware does at boot must be to write the relay port to all-off.
  - Between the hang and that write, K1 keeps its last state. Only the hardwired safety loop (WIRING.md section 4) protects the system during that window.
  - The same was true of the Waveshare board's TCA9554.
- **I2C is safety-relevant.**
  - Relays and inputs share one I2C bus, which is also brought out on two expansion connectors.
  - Firmware must read back every relay write and treat any I2C error as a fault that inhibits production.
  - The expansion connectors stay empty.
- **Runtime (ADR-0007) is unchanged:** C++ on Arduino-ESP32 ≥ 3.0 with PlatformIO, on the pinned pioarduino platform.
  - The controller build targets a classic ESP32. The bring-up probe builds with `board = esp32dev` and a 16 MB flash override; the runtime's board definition is still TBD.
  - The vendor targets Arduino-ESP32 2.0.17 and a third-party PCF8574 library. Neither is adopted, and vendor code stays reference only.
  - The Arduino 3.x Ethernet API differs from the vendor demo's 2.0.x calls.
- **RS485:**
  - The board's MS2548 transceiver uses automatic direction control and is not isolated.
  - Its 120 Ω termination (R71) and bias resistors appear to be permanently fitted, and it has no reference terminal. The trunk GND comes from the power-input GND (WIRING.md section 3).
  - Bench 2026-12-04: echo test passed at 9600 8N1 and 19200 8E1, no self-echo. The transceiver drives the bus whenever GPIO13 is released (reset, boot, UART stopped), so the runtime opens UART1 early in `setup()` and never stops or reconfigures it; nodes discard the one garbage character a controller reset puts on the bus (Modbus RTU framing).
  - The controller is at the head of the chain, so a fixed termination there agrees with ADR-0008 and ADR-0012. ADR-0012's optional controller-end bias is probably unnecessary; decide after the Stage D idle-bus check.
- **Power:**
  - The board accepts DC 12 V or 24 V (vendor; no range published). ADR-0013's "controller accepts 7-36 V" is replaced by this.
  - USB does not power the board, so bench flashing needs a current-limited 12 V or 24 V supply on the DC input, with nothing connected to the relay, input, RS485 or expansion terminals.
- **Host tools:**
  - `ro-tools bringup --board controller` and `ro-tools rs485-echo` target the archived Waveshare probe.
  - The controller pre-erase plan is hard-coded for an ESP32-S3 (`--chip esp32s3`), so it cannot back up this board.
  - A backup and bring-up path for the HKL-EA8 is follow-up work: chip `esp32`, 16 MB flash (measured), CH340 port. Done: `ro-tools bringup --board hkl-ea8 --pre-erase` backed up the factory image (2026-12-03), and the bring-up probe `firmware/hkl_ea8_bringup` (`board = esp32dev`, 16 MB) replaced the vendor firmware (2026-12-04).
- **Documentation:**
  - ADR-0001's title and text name an ESP32-S3; read them as "the main controller" (amended by this ADR).
  - `README.md`, the implementation brief, the Modbus spec and the TODO list are updated to name a classic ESP32 controller.

## Alternatives considered

- **Keep the Waveshare ESP32-S3-ETH-8DI-8RO:** not chosen by the owner. Its documentation, probe firmware and plans are archived and can be restored (archive README).
