# ADR-0009: 1-Wire monitoring input

**Status:** Proposed (2026-11-13) — pending owner review. Design basis: `docs/superpowers/specs/2026-11-13-onewire-input-design.md`.

**Decision:** Add a 1-Wire bus to every sensor node (up to 8 mixed-family devices, daisy-chained; 8 is the protocol slot limit, not an electrical rating, which is TBD) as a monitoring only input. 1-Wire data never permits or inhibits RO production; any interlock stays hardwired. Protocol 1.2 to 1.3, additive: the input polling window grows from 100-139 to 100-199 (single window, one coherent snapshot, one read per period), with header registers 140-143 and 8 slots of 7 words from 144. Fault bit 10 `onewire_bus_fault` is monitoring only; 1-Wire bits are never added to `validity_mask` or `critical_validity_bits`. ROM-ID-to-role binding lives in the controller config; a node's self-report never defines a role. Connector: Nilight 3-pin waterproof male/female harness connector, inline, labeled "1-WIRE".

**Rationale:**
- Cheap temperature and monitor devices are useful for logging and display but are not safety measurements.
- A single polling window matches the schema rule that occupied input addresses equal the polling window; a v1.2 reader of 100-139 still works.
- Binding roles in the controller keeps a swapped or rogue device from silently becoming "feed temperature".

**Alternatives rejected:**
- Critical 1-Wire (loss inhibits production): would put a long, unshielded, hot-pluggable bus inside the safety path; rejected.
- A second poll block (separate read of 140-199): the schema requires one polling window, it doubles the reads and breaks snapshot coherence; rejected.
- Paged or windowed access to a device table: more protocol state and torn-read risk for at most 8 devices; rejected.

**Consequences:**
- Generic 3-pin automotive plugs mate with each other; the hazard is mitigated only by labeling and routing away from 24 V and RS485.
- A v1.3 controller polling a v1.2 node gets ILLEGAL_ADDRESS for the longer window; the node reads MISSING and production is inhibited (fail closed).
- Unsupported families are reported by ROM ID only; no value is guessed.

**Resolved in ADR-0012 (2026-11-23):** bus master DS2482S-100+ on I2C at 0x18 (no GPIO); internal pull-up (RWPU 1000-1675 ohm) with active pullup; 33 ohm series resistor; polyfuse Bourns MF-R010; TPD1E10B06 ESD on DATA and +5V.

**Bench-only exception (2026-11-25):** until a DS2482-100 is on hand, the sensor-node bench slice may drive one DS18B20 directly from GPIO38, behind the same driver interface the DS2482 driver will implement (`firmware/sensor_node/README.md`). The carrier design is unchanged.

**Amended by ADR-0012 (2026-12-14):** the DS2482-100 is no longer required; an ESP32-S3 GPIO may drive the bus on the carrier too. The GPIO circuit is settled for version 1 below.

**Version 1 circuit (owner, 2026-12-14, ADR-0012):** GPIO38 drives the bus directly, with a 4.7 kohm pull-up to 3.3 V. Devices are powered from 3.3 V, not 5 V. There is no DS2482, series resistor, fuse or ESD part. The board has screw terminals, and the Nilight plug goes on the cable. Long cables are unproven. The protocol and the monitoring-only rule do not change.

**TBD (do not guess):** connector cavity numbering and voltage/current rating; maximum cable length and device count; production rescan interval (the firmware uses 2 s as a bench value, issue #14); supported DS2438 variants and other families.
