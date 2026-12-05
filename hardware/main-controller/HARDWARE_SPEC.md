# Industrial main controller hardware

Board: **Hankerila HKL-EA8** (ADR-0014, 2026-12-03). It uses an ESP32-WROOM-32E module with a classic ESP32-D0WD-V3 chip, not an ESP32-S3. The earlier candidate, the Waveshare ESP32-S3-ETH-8DI-8RO, is archived in `archive/waveshare-esp32-s3-eth-8di-8ro/`.

The vendor documents, schematic, pin map, bench results and open questions are in `reference/README.md`. Almost nothing there is bench-verified yet.

## Advertised

- 8 SPDT relays, 10 A 277 VAC / 12 A 125 VAC. This is a resistive contact rating.
- 8 optocoupled NPN/PNP inputs (X1-X8, common S1).
- RS485 with automatic direction control.
- LAN8720 Ethernet, Wi-Fi, Bluetooth 4.2.
- ADS1115 analog inputs: 0-5 V (`ADC1`), 0/4-20 mA (`ADC2`), and a current-transformer jack.
- MCP4725 0-10 V output (`DAC1`).
- HMI or 1-Wire port (jumper H2), two I2C expansion connectors (5 V and 12 V), IR send and receive, buzzer.
- DC 12 V or 24 V input. USB-C with a CH340 is for programming.

The relays and inputs sit behind two PCF8574 I2C expanders (0x24 and 0x26) on GPIO4/GPIO5, not on direct GPIO.

## Verify

1. **Relay polarity and power-on state.** Observed 2026-12-03: with `DL` held at power-up no relay acts, so relays start off and a PCF8574 LOW energizes a relay. Still to do: confirm NO-COM open with a meter (reference README, safety finding 1).
2. Relay release on power loss, since the vendor claims "magnetic latching" (reference finding 4).
3. Terminal labels and pinout.
4. Input electrical thresholds and isolation.
5. I2C and 1-Wire pull-up voltages.
6. RS485 termination, bias and polarity.
7. Supply range.
8. Firmware recovery (restore the factory image). CH340 auto-reset and flashing work (2026-12-04).
9. Relay derating for motor and inductive loads.
10. Safety approvals.

## Proposed relays

Unchanged from the earlier plan; it is independent of the board:
- **K1:** motor-rated booster contactor coil control.
- **K2:** flush actuator on the valve/coil rail.
- **K3:** normally closed permeate dump valve on the tee drain branch, also on the valve/coil rail (energize to dump; unpowered = to tank, ADR-0006).
- **K4:** alarm.
- **K5-K8:** spare.

Independent safety contacts are wired in series with the pump-enable circuit. No 120 VAC motor is switched directly by a board relay. Board relay numbering (1-8) maps to K1-K8 in that order unless WIRING.md says otherwise.

## Power

- **Board:** 24 V supply (the same supply as the RJ45 node bus; `hardware/power/POWER_AND_WIRING.md`) into the board's DC 12 V / 24 V input. The input range beyond "12 V or 24 V" is not published.
- **Valve and contactor-coil rail (K2, K3, K1 coil):** 12 V in the earlier plan; final voltage and supply TBD. The board has its own 12 V rail for its relay coils, and it is brought out on the 12 V I2C expansion connector. Do not use that rail for field loads without a decision.
- **USB:** gives the board no power. The CH340 works only while the DC input is powered.
