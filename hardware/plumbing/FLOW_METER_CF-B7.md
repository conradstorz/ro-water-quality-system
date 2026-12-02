# Flow meter: CF-B7 (owner-supplied)

> **⚠ NOT AMERICAN PIPE THREAD.** Both ends are **G1/2 male (BSPP, ISO 228-1 parallel)**, not 1/2" NPT.
> - Do **not** thread NPT fittings onto it. Both are 14 TPI, but BSPP has a 55° thread angle and a parallel profile, while NPT has 60° and a taper, so an NPT fitting will start, then bind or leak.
> - G threads seal on a **flat washer or O-ring against the face**, not on the threads. Thread tape or dope does not seal a parallel thread.
> - To join US plumbing, use a **G1/2 (BSPP) female to 1/2" NPT** adapter, or a G1/2 female union with a flat gasket. Buy the adapters before installing.
> - Confirm with a thread gauge on the actual part before ordering fittings (the thread is from retailer listings, see Sources).

## Identification
Recorded 2026-11-30 from the engraving on the owner's meter:

| Marking | Meaning |
|---|---|
| `Zj260411` | Batch or date code (not a spec) |
| `Model:CF-B7` | Model. Sold as CF-B7ZJ (Senstree/Digiten); appears to be the same design as the YF-B7 |
| `F=11Q` | Pulse frequency F (Hz) = 11 × Q (L/min) |

## Specification
From retailer listings, not a manufacturer datasheet (none found). Treat as provisional until measured.

| Item | Value | Source |
|---|---|---|
| Connections | G1/2 male BSPP, both ends | listing |
| Body | Brass | listing |
| Flow range | 1-25 L/min | listing |
| K-factor (nominal) | F = 11 × Q → **660 pulses per litre** | engraving |
| Maximum pressure | 1.75 MPa (17.5 bar, about 254 psi) | listing |
| Supply | 5-15 V DC; **system supplies 12 V** (owner decision 2026-11-30) | listing |
| Temperature sensor | Built-in NTC (YF-B7 equivalent: probe in an M8 thread) | listing |
| Pulse output type (open collector or push-pull) | **TBD**, measure | — |
| NTC nominal resistance and beta | **TBD**, measure | — |
| Wire colours and pinout | **TBD**, record from the part | — |
| Potable-water / lead-free brass rating | **TBD** | — |

## Constraints on this design
- **Supply is 12 V** (owner decision 2026-11-30), from a separate 12 V buck on the sensor-node carrier, not the 5 V buck (ADR-0012, sections 2 and 4). Set JP_SUPPLY to 12 V; **never 24 V**, which exceeds the 15 V maximum.
- **The K-factor needs calibration** (AGENTS.md rule 5). 660 pulses/L is nominal; calibrate against a timed volume at the flow the meter will actually see, and record the result.
- **Check the low end of the range.** The listed minimum is 1 L/min. Permeate and concentrate flows depend on the membrane (model TBD); if either runs near or below 1 L/min, the reading is unreliable and must be treated as such.
- Whether this model is used at both positions (permeate and concentrate) is TBD.

## Sources
- CF-B7ZJ listing (G1/2 male, NTC, 1-25 L/min, 1.75 MPa, 5-15 V, F=11Q): https://www.desertcart.sn/products/178903054-cf-b7zj-senstree-g1-2-inch-male-thread-brass-water.md
- CF-B7ZJ listing (G1/2 male, temperature sensor): https://www.desertcart.co.th/products/268318205
- YF-B7 (equivalent; 17.5 bar, M8 probe thread): https://www.tinytronics.nl/en/sensors/liquid/yf-b7-water-flow-sensor-with-temperature-sensor-brass-g1-2
- YF-B7 F=(11*Q): https://docs.smarthomeshop.io/en/waterflowkit/technical-specifications
