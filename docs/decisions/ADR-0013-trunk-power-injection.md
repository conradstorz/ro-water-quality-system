# ADR-0013: 24 V trunk power injection at any node

**Status:** Proposed (2026-11-30, owner decision). Amends ADR-0008 (one supply at the controller) and ADR-0012 (carrier input stage). Pending circuit design and Stage D bench verification.

**Decision:** The 24 V trunk rail starts at a **barrel jack**, which every carrier board has. A 24 V supply may be plugged into **any node, and into more than one node at once**. Whatever is plugged in powers the trunk, and through the trunk every node that needs it. The main controller **may or may not** have its own supply. When it has one, that supply also feeds the trunk. When it has none, the controller runs from the trunk.

## Circuit concept (each carrier)
```
Barrel jack (+) -- F_INJ 1 A fast glass fuse -- D_INJ onsemi MBRS3100T3G (anode->cathode) --+-- trunk +24V (RJ45 IN/OUT pins 1, 2)
Barrel jack (-) ------------------------------------------------------------------+-- trunk GND (pins 7, 8)
trunk +24V -- F1 MF-R065 -- D1 MBRS3100 -- 24V_PROT -- node loads (ADR-0012, section 2, unchanged)
```
- **D_INJ, one series Schottky per jack, does both jobs (owner decision 2026-11-30):** onsemi **MBRS3100T3G**, the same part as the carrier's D1 (`hardware/sensor-node/datasheets/onsemi_MBRS3100T3G_Rev8.pdf`): VRRM 100 V, IF(AV) 3.0 A, IFSM 130 A, VF max 0.79 V at 3 A and 25 °C, SMC package, RθJA 85 °C/W on 600 mm² of 1 oz copper, TJ max 175 °C (Maximum Ratings, Thermal and Electrical Characteristics).
  - **Reverse polarity:** a reversed adapter is blocked, so the trunk never sees −24 V. D1 alone protects only its own node.
  - **OR-ing:** several supplies may be plugged in at once. D_INJ stops one supply back-feeding another, and stops the trunk feeding a jack with nothing plugged in. The highest-voltage supply carries most of the load; uneven sharing between supplies within a few tenths of a volt is harmless.
  - **Thermal, worst case VF 0.79 V:** 1.0 A gives 0.79 W and TJ ≈ 50 + 0.79 × 85 = 117 °C at 50 °C ambient; 1.5 A gives 1.19 W and TJ ≈ 151 °C. About 1 A is comfortable; near 1.5 A needs more copper or an ideal-diode controller.
  - **Drop:** D_INJ plus each node's D1 is at most 2 × 0.79 = 1.58 V, so a node sees about 22.4 V from a 24 V supply before cable drop. The 4-20 mA loop (ADR-0010) and the 12 V buck (U8, ADR-0012) keep headroom.
  - **Rejected for now:** an ideal-diode controller with an external 60 V N-MOSFET (for example TI LM74700-Q1 with an FQP30N06L). Lower loss, but more parts, and only needed if the chain current or drop requires it.
- **F_INJ is a glass cartridge fuse, fast-acting, 1 A (owner decision 2026-11-30: chosen over a PTC on cost; the owner already holds these; rating kept conservative and raised only when a measurement shows the need).** Owner's part: generic unbranded axial-lead glass fuse, **3.6 × 10 mm, marked F/1A, 250 V** (AC; no DC rating stated). It solders into the board (or into 3.6 mm clips if found); replacing it means desoldering, which is acceptable because it opens only on a fault. A 24 V adapter cannot exceed its breaking capacity. With no datasheet there is no time-current curve, so D_INJ is sized for the UL 248-14 worst case below. Keep spares.
  - **Continuous load:** 75 % of the rating is 0.75 A. Two nodes are 2 × 305.6 = 611 mA (a conservative computed budget), leaving 139 mA for the controller if it runs from the trunk. Measure the real chain current in Stage D. If the fuse blows without a fault, or the measured chain exceeds 0.75 A, raise the rating; D_INJ then needs recomputing.
  - **D_INJ coordination:** the fuse may carry 2 × 1 = 2 A for up to 2 min. At 0.79 V that is 1.58 W, so D_INJ needs RθJA ≤ (175 − 50) / 1.58 = 79 °C/W, slightly better than the datasheet's 85 °C/W on 600 mm² of 1 oz copper. Give D_INJ somewhat more than 600 mm² (or copper on both layers), or use the fuse's datasheet clearing time at 200 % if it is seconds rather than minutes. Verify D_INJ temperature at 2 A in Stage D.
- **Chain fuse at every jack:** any node may be the only source, so each jack's fuse carries the whole chain's current. That current includes the controller when the controller runs from the trunk. F_INJ replaces the controller trunk fuse F4 (`hardware/main-controller/WIRING.md`). The node fuse F1 still protects only its own node.
- **The node load path is unchanged.** Each node still takes its power from the trunk through F1 and D1. A node with a supply plugged in powers itself through the trunk like any other node.

## Controller end
- **With its own supply:** the controller end uses the same injection circuit (fuse, reverse block, OR-ing diode) onto the trunk.
- **Without a supply:** the controller is powered from the trunk +24 V. It accepts DC 12 V or 24 V (Hankerila HKL-EA8, ADR-0014; `hardware/main-controller/WIRING.md`). The 7-36 V written here before applied to the archived Waveshare board.
- The controller board has no such circuit of its own, so a small trunk interface at the controller end is needed. Its form is open.

## Rationale
- Any node can be the place where power is available, so no dedicated supply run to the controller or to a particular node is needed.
- OR-ing makes a second plugged-in supply harmless instead of a fault.

## Consequences
- Whole-chain current flows through the injecting node's jack, F_INJ, its RJ45 pins 1 and 2, and the 24 AWG trunk pairs. A **maximum chain current** (and so a node count) must be set from the RJ45 contact and conductor ratings.
- Voltage drop depends on where the supply is plugged in. The far end of the chain from the injection point sees the most drop. Injecting in the middle halves the worst-case run.
- **Wrong-voltage hazard:** the barrel jack size matches common 12 V adapters. A 12 V adapter still runs the 5 V buck, but it starves the 12 V flow-meter buck (U8, ADR-0012) and the 4-20 mA loop (ADR-0010). Label each jack "24 V ONLY"; consider a non-standard jack size or a keyed connector.
- **Ground scheme:** each supply's negative joins trunk GND. Supplies with earthed outputs plugged in at two nodes form an earth loop through the trunk. Use supplies with floating (unearthed) DC outputs, or verify the ground scheme in Stage D (ADR-0008 already lists the ground scheme as unverified).
- The display-only and monitoring rules are unaffected: power injection carries no data and commands nothing.

## Open (do not guess; AGENTS.md rule 5)
- Barrel jack size, current rating and polarity convention (centre-positive assumed only as a label requirement until chosen).
- F_INJ: the owner's fuse has no DC rating or time-current curve. Bench-check it in Stage D (it must open on a 24 V short, and hold the measured chain current for hours). A surge TVS at each jack (recommended: Bourns SMBJ33A, as TVS1; a surge entering at a jack otherwise reaches the trunk before any node's TVS1).
- Maximum chain current and node count, from the RJ45 contact and Cat5e conductor ratings and the D_INJ thermal figures above (about 1 A suggested).
- Controller-end trunk interface.
- 24 V supply model(s), and whether their outputs float.
- Stage D: voltage drop at the far node with injection at each end; two supplies plugged in at once; reversed adapter; 12 V adapter.
