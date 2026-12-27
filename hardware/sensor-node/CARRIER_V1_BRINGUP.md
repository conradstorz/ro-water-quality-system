# Carrier version 1: first power-up and bring-up log

Use this for every new version 1 board. ADR-0012 decides the circuit; pin orders and labels are in `CARRIER_V1_PCB_SPEC.md`. Copy the log in section 4 once per board. Do not go on to the next step until the current one passes.

**Version 1 has no reverse-polarity or miswiring protection.** Switch the 24 V off and wait for TP1 to fall below 1 V before fitting or soldering anything. No pump, valve or mains wiring is connected during bring-up.

## 1. Before the board
**Do steps 1 and 2 before ordering the boards:** a failed fuse check may change the F1 footprint.

1. **Power brick (GPJYD CJ-2406):** read the label, then measure the plug. Record voltage, polarity, rated current and any safety certification mark. Stop unless it gives about 24 V and the harness puts + on J1 "+".
2. **Fuse check.** F1 is the board's only protection against overheated wiring. It is marked 1 A, 250 V, with no DC rating stated, so test a spare from the same batch:
   - Clip the spare across the 24 V supply inside a covered metal tin or ceramic dish, on a surface that cannot burn. Wear eye protection. Keep your hands clear and have a switch or plug within reach.
   - Switch on for 5 seconds at most, then off.
   - **Pass:** it opens at once, with no flame, no lasting arc and no burst body, and a meter still reads it as open afterwards.
   - **Fail:** anything else. If it does not open, the brick may be limiting its current below what blows the fuse. Record it and stop; the owner then chooses a fuse with a stated DC rating of at least 32 V, or another supply.
   - This shows that the fuse can clear this supply. It does not replace a DC rating.
3. **LM2596, off the board:** feed it from the 24 V supply with nothing on its output. Set 5.22-5.40 V.
4. **ESP32, off the board:** over USB, erase it and flash `firmware/sensor_node`, following that README's safety list, with `-DRO_RS485_DE_PIN=21`. **Never run the bring-up probe with the board in the carrier:** it applies pulls to the header pins and can drive them.

## 2. Assembly before first power
Solder the resistors under U1 and U2 first, lying flat. Then fit the other resistors, capacitors, F1, U9, the sockets, the pin headers and the node ID link.

- **Leave out for now:** U7 and U8 (both soldered in, so they come last), every socketed module, and the JP1 jumper cap.
- **Never fit U6 together with the LM2596.** Leave U6 out of the first board (ADR-0012).
- **RO skid node:** link ID0 only. Leave out R1, R2, R31, J17 and U7.
- **Tank node:** link ID1 only. Fit R1, R2, R31, J17 and U7.
- **R3, R4:** on one board only, at an end of the trunk.
- **R18, R19, R20:** leave out until the thermistors are measured.
- **C1 is polarized:** + goes to 3V3. Raise R23 off the board.

## 3. Power-up steps
Measure from TP5 (GND). "Modules out" means that U1 to U5 are not in their sockets.

| Step | Do | Pass |
|---|---|---|
| 1 | Inspect under a bright light: solder bridges, dry joints, C1 and U9 the right way round | Nothing found |
| 2 | Power off, modules out. Check resistance from GND to TP1, TP2, TP3, TP4 and J1 "+". Then check between each pair of TP1, TP2, TP3 and TP4 | No reading below 100 Ω. Record all of them |
| 3 | Clip a 1 kΩ resistor from 12V to GND at J6, because the L7812 needs a load of at least 5 mA. Connect 24 V to J1. Nothing on J4 or J5 | TP1 about 24 V. TP2 11.5-12.5 V. TP3 and TP4 0 V. Nothing warm except U9 |
| 4 | Power off. Wire the LM2596 input to J4, with its output **not** connected. Power on | LM2596 output 5.22-5.40 V, with the polarity checked |
| 5 | Power off. Connect the LM2596 output to J5. Power on | TP3 5.22-5.40 V. TP1 and TP2 as before |
| 6 | Still powered, U1 not fitted: measure every U1 socket hole. Take care not to bridge two | GPIO15 and GPIO16 about 2.7 V. Every other hole 0 V, including 5Vin |
| 7 | Power off. Fit U1 and the JP1 cap. Power on, no USB | TP4 3.2-3.4 V and steady. TP3 still 5.22-5.40 V. Regulator on U1 not too hot to touch |
| 8 | Power off, fit **one** item, power on, then measure TP1 to TP4. Order: U2; U5; the LCD; U3; U4 | Rails unchanged after each one. LCD backlight lit |
| 9 | Power off. Measure SDA and SCL to 3V3, and the LCD side to 5V | Current is within ADR-0012's 3 mA per line |
| 10 | Connect the field wiring one connector at a time, power off each time: 1-Wire, EC, flow meters, thermistors, pressure. Remove the 1 kΩ load once a flow meter is on | Rails unchanged after each one. TP2 stays at 11.5-12.5 V with the meters as its only load |
| 11 | Power off. Solder in U8 (antenna side up) and, on the tank node only, U7 (parts side up). Power on | Rails unchanged |

The pass limits for resistance, 12 V and 3.3 V are proposed for this check. The 5 V limits are ADR-0012's.

After step 11, do the ADR-0012 bring-up test. Its sensor readings need sensor drivers, which `firmware/sensor_node` does not have yet. RS485 can be tested now.

If any step fails, switch off, record it, and find the cause before going on. If F1 blows, do not just replace it: find the short first.

## 4. Log
### Board 1: carrier V1, RO skid node
Built by / date: ____

| Check | Expected | Measured | Date |
|---|---|---|---|
| Brick: voltage, polarity, rated current | about 24 V | | |
| Spare fuse on 24 V DC | opens cleanly | | |
| Step 1: inspection | nothing found | | |
| Step 2: GND to TP1 / TP2 / TP3 / TP4 / J1+ | above 100 Ω | | |
| Step 2: between the rails | above 100 Ω | | |
| Step 3: TP1 / TP2 | 24 V / 11.5-12.5 V | | |
| Step 4: LM2596 output, not connected | 5.22-5.40 V | | |
| Step 5: TP3 | 5.22-5.40 V | | |
| Step 6: GPIO15 / GPIO16 / all others | 2.7 V / 2.7 V / 0 V | | |
| Step 7: TP4 / TP3 | 3.2-3.4 V / 5.22-5.40 V | | |
| Step 8: rails after U2, U5, LCD, U3, U4 | unchanged | | |
| Step 9: SDA, SCL current | 3 mA or less | | |
| Step 10: rails after each field connector | unchanged | | |
| Step 11: rails after U8 | unchanged | | |

**Unknowns this board settles** (ADR-0012, "Open")

| Unknown | Result | Date |
|---|---|---|
| Flow meter: output type, wire colours, supply current | | |
| EC modules: output range | | |
| Thermistors: nominal resistance | | |
| LM2596: output and temperature under full load | | |
| Load-cell bridge resistance (tank node) | | |

**Hand-made fixes.** Record every cut track, added wire and changed value, and put it into the KiCad scripts or the version 2 list.

| Date | Fix | Why | Carried into the design? |
|---|---|---|---|
| | | | |
