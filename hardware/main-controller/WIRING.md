# Main controller wiring (draft, unverified)

Scope: Hankerila HKL-EA8 main controller (ADR-0014). Covers the power input, RS485 to the sensor nodes, and relays K1 (pump contactor), K2 (concentrate bypass) and K3 (permeate dump).

**Status: logical wiring only.**
- Terminal names come from the vendor schematic and product photos (`reference/README.md`). Every name marked `[T]` below must be read from the board silkscreen and confirmed with a meter before connecting anything.
- **Do not connect any load until all of these are done:**
  - project firmware has replaced the vendor firmware (done 2026-12-04: the bring-up probe, `firmware/hkl_ea8_bringup`);
  - relays are confirmed off at power-up with a meter (observed 2026-12-03: no relay acts with `DL` held; LOW = energized);
  - relay release on power loss has been checked.

  These are reference README safety findings 1, 2 and 4.

## 1. Overview

```
   24 VDC SUPPLY (one supply)            12 VDC RAIL (valves / contactor coil only;
   (fused per branch)                     final voltage and supply TBD)
          |                                        |
   +------+--------------+                 +-------+----------------+
   |                     |                 |                        |
F1 (board)        F4 (24 V trunk,     F2 (K2 / K3 valves)   F3 (K1 contactor
   |               fuse per node)             |              coil + safety loop)
   v                     |                    |                        |
+--------------------------------------+      |                        |
| MAIN CONTROLLER (HKL-EA8)            |      |                        |
|                                      |      |                        |
|  CN15 [T] GND GND 12V/24V (24 V)     |      |                        |
|                                      |      |                        |
|  P12 [T] RS485 A  B ----------> RJ45 trunk jack (A pin 4, B pin 5)
|  CN15 GND (reference) ---------> trunk GND (pins 7/8), see section 3
|                                      |      |                        |
|  Relay 1 [T] COM / NO  ------------- +------+------> safety loop -> contactor coil
|  Relay 2 [T] COM / NO or NC -------- +--> concentrate bypass valve
|  Relay 3 [T] COM / NO  ------------- +--> permeate dump valve (NC type)
+--------------------------------------+

RJ45 trunk (24 V + GND + RS485, daisy chain): controller -> node 1 (RO skid) -> node 2 (tank) -> ...
Each sensor node takes 24 V from the trunk; it has its own regulation (sensor-node/HARDWARE_SPEC.md).
```

## 2. Power input

| From | To | Notes |
|---|---|---|
| 24 VDC supply (+) via F1 | CN15 `12V/24V` `[T]` | The board accepts DC 12 V or 24 V. No range or limits are published. It runs from the same 24 V supply as the trunk (interconnect spec). Size F1 for the board, TBD. |
| 24 VDC supply (-) | CN15 `GND` `[T]` (two GND pins) | Common return with the trunk GND (pins 7/8). This GND is also the RS485 reference (section 3). The 12 V valve/coil rail return relationship is TBD. Keep all of it separate from mains earth. |
| 24 VDC via F4 | RJ45 trunk +24V (pins 1, 2) | Per ADR-0013, the controller either has its own supply, injected through the same chain fuse, reverse block and OR-ing diode as a node's barrel jack, or runs from the trunk. The controller-end trunk interface is TBD. |

- **USB-C gives the board no power** (owner, 2026-12-03). The CH340 enumerates only while CN15 is powered.
- **For programming on the bench:** power CN15 from a current-limited 12 V or 24 V supply, with nothing on the relay, input, RS485 or expansion terminals.
- Whether the USB connector's 5 V line (VBUS) truly connects to nothing can be confirmed with a meter (board unpowered). Until then, treat combined USB + DC as "owner observed, not measured".

## 3. RS485 to the sensor nodes

Link parameters (from `docs/specs/SENSOR_NODE_MODBUS_RS485_SPEC.md`): 19200 8E1. The controller is the master, polling unit ids 1..15 (start with 1 = RO skid, 2 = tank). Sensor nodes are servers; each node's id comes from its hardwired ID jumper.

| Main controller `[T]` | Sensor nodes (trunk pins) | Notes |
|---|---|---|
| P12 `A` | RS485 A (D+), pin 4 | Same polarity at both ends. Vendor A/B labelling may differ from the node transceiver's; confirm on the bench with no loads connected. |
| P12 `B` | RS485 B (D-), pin 5 | Twisted pair. |
| CN15 `GND` | Trunk GND, pins 7 and 8 | P12 has no reference terminal. The board's RS485 is not isolated: the MS2548 transceiver runs from the board's own 5 V, so its reference is the board GND. Take the trunk GND from the power-input GND. No earth bond. |

- **Multi-node trunk:**
  - P12 and the CN15 GND feed an RJ45 trunk jack wired per `hardware/interconnect/pinout.yaml` (A pin 4, B pin 5, GND pins 7 and 8), and a daisy chain of nodes (`hardware/interconnect/NODE_BUS_INTERCONNECT.md`).
  - Never plug the trunk into the controller's Ethernet jack.
- **Termination:**
  - The schematic shows R71, 120 Ω across A-B, with no jumper, so the controller end appears to be permanently terminated.
  - That suits its place at the head of the chain. The far-end node fits its J_TERM jumper; every other node leaves it off (ADR-0012, section 3; interconnect doc, "Termination and bias").
  - Measure A-B resistance with the board unpowered and the bus disconnected to confirm R71 (about 120 Ω expected).
- **Bias:**
  - The schematic shows bias resistors R69/R70 on the board; values unknown.
  - The node transceivers (THVD1450) have failsafe receivers and need none.
  - ADR-0012's optional controller-end bias (390 Ω from 3.3 V or 680 Ω from 5 V) is probably redundant. Confirm on the bench with an idle bus before adding any.
- **Direction control:** automatic (MS2548). The board has no DE/RE pin from the ESP32 (vendor document and schematic). Confirm turnaround timing at 19200 8E1 on the bench. Bench 2026-12-04 (reference README): the board does not hear its own transmission; the echo test passed at 9600 8N1 and 19200 8E1; the P12 `A`/`B` labels match a standard adapter's. The board drives the bus whenever GPIO13 is released (during reset and boot, or with UART1 stopped), so firmware opens UART1 early and never stops it.
- **Cabling:** shielded Cat5e/Cat6 trunk with RS485 on a twisted pair. Keep it away from AC motor conductors. Bond the shield at the controller end only (interconnect doc, "Shield").
- **Vendor firmware:** do not connect the bus while it is loaded. What it transmits is unknown.

## 4. Relay outputs

- **Contacts:** each board relay is SPDT (terminals `NOn`, `COM`/`PCOMn`, `NCn`), rated 10 A 277 VAC / 12 A 125 VAC on a resistive load.
- **Drive:** a PCF8574 at I2C 0x24 drives the relays, active-low: LOW energizes a relay (observed 2026-12-03, reference README).
- **Loads:** all three loads below are low-power DC. The pump is never switched directly (see K1).

| Relay | Load | Contacts used | Energized | De-energized (reset / power loss) |
|---|---|---|---|---|
| K1 (board relay 1) | Booster contactor coil, via the hardwired safety loop (section 5) | COM + NO | Pump enable requested | Pump off |
| K2 (board relay 2) | Concentrate bypass valve (normally open motorized ball valve) | COM + NO or NC, depends on actuator | Valve closed for production | Valve open (power-off default, ADR-0002) |
| K3 (board relay 3) | Permeate dump solenoid (normally closed) on the tee drain branch | COM + NO | Dump to drain | Valve closed, permeate to tank (ADR-0006) |

**"De-energized" does not mean "ESP32 reset".** The PCF8574 holds its outputs through an ESP32 reset, hang or watchdog reset; only a power cycle resets it, and then it powers up with all pins HIGH. The right-hand column holds only for power loss, or once firmware has written all-off. It also holds at power-up: the PCF8574 pins start HIGH, which is de-energized (observed 2026-12-03, reference README, safety finding 1). This is why the hardwired safety loop below is mandatory.

### K1: pump contactor (through the safety loop)

```
 +12 V -- F3 --+-- [HP cutoff NC] --+-- [HH level float NC] --+-- K1 COM
               |                    |                         |
               |  (independent hardwired contacts, in series  |
               |   with the coil; wired so opening any of     |
               |   them drops pump enable regardless of K1)   |
               |                                              K1 NO
               |                                               |
               +-------------- contactor coil (12 V) ----------+-- return (12 V -)
                                  |
                       flyback diode across coil
```

- Contactor main contacts, overload and relief are outside this diagram. They are the motor-rated 120 VAC circuit (`docs/safety/SAFETY_REQUIREMENTS.md`).
- Safety contacts are NC and in series with the coil, so a wire break or tripped switch drops the contactor even with the controller disconnected (acceptance test, "Actuators and safety").
- Low feed pressure / dry-run protection also belongs in this loop where the pump design needs it.

### K2: concentrate bypass valve

```
 +12 V -- F2 -- K2 COM
                K2 NO (or NC, per actuator wiring) -- valve actuator -- return (12 V -)
                           flyback diode / suppression per actuator type
```

- Power loss must leave the valve open. The candidate USS-MSV00072 is provisional, and may be a two-wire auto-return actuator rather than a simple DC solenoid (`hardware/power/POWER_AND_WIRING.md`). Wire per the actuator datasheet. TBD.
- If the actuator is energize-to-close, close it only for production.

### K3: permeate dump valve

```
 +12 V -- F2 -- K3 COM
                K3 NO -- NC solenoid valve coil -- return (12 V -)
                         flyback diode across coil (DC coil)
```

- The coil is energized for the whole dump, which may last minutes at each start. Verify coil rating, duty cycle and heating. Valve model TBD.
- Fuse F2 covers both K2 and K3. Size it to actuator inrush, TBD.

## 5. Protective earth, separation and fusing

- Keep mains (pump contactor main contacts) and the low-voltage rails (24 V, 12 V) physically separated. The board relay contacts only see the valve/coil rail (12 V, final voltage TBD).
- Fuse each branch (F1-F4; F4 is the 24 V trunk fuse, fuse per node). Values TBD until the loads are identified.
- DC coils get flyback diodes; AC coils would need RC snubbers or varistors instead.

## 6. Other board terminals (not used in the RO design)

| Terminal | Status |
|---|---|
| Inputs X1-X8, S1 | Not assigned. They could later report safety-loop status (for example an auxiliary contact on the HP cutoff), but only as status: the hardwired loop acts alone. Needs a decision. |
| `ADC1`, `ADC2`, `DAC1`, CT jack | Not used. RO feed pressure is on the sensor node (ADR-0010). `DAC1` is not 0 V at power-up: the MCP4725 EEPROM holds mid-scale (probe, 2026-12-04; reference README). Leave it unconnected. |
| HMI / 1-Wire port (P15, jumper H2) | Not used. |
| I2C expansion connectors (5 V and 12 V) | Leave empty: they carry the relay expander's I2C bus (reference README, safety finding 3). |
| Ethernet | Home Assistant integration (README architecture). Never plug the RJ45 node trunk in here. |

## 7. Open items before bench power-up with loads

1. Read and record the actual terminal labels (`[T]`), then replace each placeholder.
2. Confirm with a meter that every relay is open (NO-COM) at power-up with `DL` held; no relay acted on 2026-12-03. Measure relay state during reset and with firmware hung.
3. Confirm each relay releases on power loss.
4. Confirm RS485 A/B polarity, the R71 termination and the idle-bus bias.
5. Measure the I2C idle voltage.
6. Choose the K2 actuator and confirm the fail-open wiring.
7. Select the NC dump valve and the fuse values.
8. Confirm the reference-ground scheme: board GND = trunk GND, non-isolated (verify in Stage D).
