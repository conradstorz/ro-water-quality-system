# Carrier version 1: order list and cost

Prices were found by web search on 2026-12-26, in US dollars, and not checked at a checkout. **The owner places every order.** This covers five bare boards and the parts for one RO skid node.

## Boards
| Setting | Value |
|---|---|
| File | `kicad/fab/carrier-v1-gerbers.zip` (SHA-256 starts `7974c09b64019870`). All files, silkscreen included, matched a fresh export of the board on 2026-12-26, apart from timestamps |
| Size, layers, quantity | 100 × 100 mm, 2 layers, 5 boards |
| Thickness, copper, finish | 1.6 mm, 1 oz, HASL |
| Everything else | The fab's cheapest standard option. No assembly, no stencil |

JLCPCB's price for five such boards is reported as $2 in its desktop app and about $4 on its website. Shipping and US import duty cost more than the boards, and no current figure was found. **Allow $10-30 delivered (estimate).** The fab's checkout gives the real figure.

## Parts to buy, one RO skid node
| Part | Ref | Qty | Unit | Total | Price basis |
|---|---|---|---|---|---|
| 10 kΩ, 1 %, 0.25 W (Yageo MFR-25FBF52-10K) | R6, R9, R12, R14-R17, R21, R22, R25, R27-R30 | 14 | 0.042 | 0.59 | DigiKey, price for 10 |
| 1 kΩ, same series | R5, R7, R32, R33 | 4 | 0.10 | 0.40 | Assumed equal to the 10 kΩ price for 1 |
| 4.7 kΩ, same series | R26 | 1 | 0.10 | 0.10 | Same assumption |
| 2.2 kΩ, same series | R8, R11 | 2 | 0.10 | 0.20 | Same assumption |
| 3.6 kΩ, same series | R10, R13 | 2 | 0.10 | 0.20 | Same assumption |
| 390 Ω, same series | R3, R4 | 2 | 0.10 | 0.20 | Same assumption |
| 470 Ω, 1 %, 0.5 W metal film | R23 | 1 | 0.25 | 0.25 | Estimate |
| 100 Ω, 0.1 %, 0.25 W (Yageo MFP-25BRD52-100R) | R24 | 1 | 0.60 | 0.60 | DigiKey |
| 22 µF, 16 V solid tantalum, 2.5 mm pitch (Kyocera AVX TAP226K016SCS) | C1 | 1 | 0.39 | 0.39 | RS Canada; currency not confirmed. The KEMET T350F226K016AT at DigiKey costs 4.76 |
| 0.33 µF, 50 V, X7R radial, 5 mm pitch (Kyocera AVX SR205C334KAR) | C2 | 1 | 0.66 | 0.66 | DigiKey; confirm the lead pitch |
| 0.1 µF, 50 V, X7R radial, 5 mm pitch | C3, C4 | 2 | 0.25 | 0.50 | Estimate |
| L7812CV, TO-220 | U9 | 1 | 1.09 | 1.09 | DigiKey (L7812CV-DG) |
| 1 × 40 female header, 2.54 mm, pack of 2 | Sockets for U1-U5 | 2 packs | 1.19 | 2.38 | ProtoSupplies. Three strips are needed; one pin is lost at each cut |
| 1 × 40 right-angle male header | U3, U4 modules | 1 | 1.25 | 1.25 | Pololu 967 |
| 1 × 40 straight male header | J1-J16, JP1 | 2 | 0.95 | 1.90 | Pololu 965 |
| 2-pin jumper cap | JP1 | 1 | 0.10 | 0.10 | Estimate |
| **Parts total, before shipping and tax** | | | | **10.81** | 9.96 from listed or same-series prices, 0.85 estimated |

**Expected total: about $21-41** for the boards delivered plus these parts, before parts shipping and tax. Shipping from several sellers could exceed the price of the parts, so buy from one seller where possible. A resistor kit is an alternative, but the common 73-value kits seem to lack 3.6 kΩ.

**Tank node:** the board can be one of the five. Add R1 and R2 (4.7 kΩ) and R31 (1 kΩ), about $0.30. Leave out U3, U4 and their parts.

## Already owned
ESP32 board, MAX3485 module, two ADS1115 boards, level shifter, LCD, radar, LM2596 module, HX711 board, power brick, and the 1 A fuses. Keep spare fuses: one is used up by the check in `CARRIER_V1_BRINGUP.md`.

## Not priced
- **Harness:** two RJ45 jacks, a 5.5 × 2.5 mm barrel jack, header plugs, wire and cable ties.
- **Mounting:** four M3 standoffs and screws, and a clip-on heatsink for U9 if it runs hot.
- **Thermistor resistors R18-R20:** value TBD until the thermistors are measured.
- **A fuse with a stated DC rating:** only if the fuse check fails. None was confirmed in the 3.6 × 10 mm size; the 1 A Littelfuse parts found list 250 VAC only.

## Before clicking "order"
Every item in `CARRIER_V1_PCB_SPEC.md`, section 7, "Before ordering" must be ticked. **The fuse check is still open (2026-12-26).**

## Price sources
- [JLCPCB price discussion](https://3dpcb.space/blog/jlcpcb-vs-pcbway/)
- [Yageo 10 kΩ](https://www.digikey.com/en/products/detail/yageo/MFR-25FBF52-10K/13219), [Yageo 100 Ω 0.1 %](https://digikey.com/product-detail/en/yageo/MFP-25BRD52-100R/100ADCT-ND/2059113)
- [Tantalum, RS](https://ca.rs-online.com/capacitors/tantalum-capacitors/?a10=AVX&n8479=TLJ+Series), [Tantalum, KEMET](https://www.digikey.com/en/products/detail/kemet/T350F226K016AT/818435)
- [0.33 µF](https://www.digikey.com/en/products/detail/kyocera-avx/SR205C334KAR/3065591), [L7812CV-DG](https://www.digikey.com/en/products/detail/stmicroelectronics/L7812CV-DG/2832889)
- [Female headers](https://protosupplies.com/product/header-female-1x40/), [right-angle headers](https://www.pololu.com/product/967), [straight headers](https://www.pololu.com/product/965)
- [Littelfuse 1 A fuses at Mouser](https://www.mouser.com/c/circuit-protection/fuses/?current+rating=1+A&m=Littelfuse&voltage+rating+ac=250+VAC)
