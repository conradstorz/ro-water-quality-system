# ADR-0013: 24 V trunk power injection at any node

**Status:** Deferred to carrier version 2 (owner, 2026-12-14). Proposed 2026-11-30; amends ADR-0008 (one supply at the controller).

**Version 1 (ADR-0012):** every carrier board still has the barrel jack and can feed the whole trunk, but **only one 24 V supply may be connected to the trunk at a time**, including any supply at the main controller. Version 1 has a 1 A fuse at the jack and no diode, so a second supply could back-feed the first and a reversed supply can destroy the boards. Label each jack "24 V ONLY - ONE SUPPLY". The rest of this ADR describes version 2.

**Decision:** Every **carrier board** has a 24 V barrel jack that feeds the trunk. A supply may be plugged into **any node, and into more than one at once**, and it powers every node through the trunk. The main controller may have its own supply, which feeds the trunk the same way, or it may run from the trunk.

## Required at each jack
- A fuse sized for the whole chain's current, because any node may be the only source.
- Reverse-polarity blocking.
- Isolation between supplies, so that one cannot back-feed another. A single series Schottky diode does this and the reverse blocking.
- A "24 V ONLY" label. Jack size 5.5 × 2.5 mm, centre-positive, unless the owner's supply has a different plug.

The parts are not fixed. A worked starting point (1 A glass fuse, MBRS3100T3G diode, 0.75 A continuous chain limit, thermal figures) is in `hardware/sensor-node/CARRIER_CIRCUIT_REFERENCE.md`, section 10. Changing the fuse rating means recalculating the diode's heating.

## Consequences
- Whole-chain current flows through the injecting node's jack, fuse, RJ45 pins 1, 2, 7 and 8, and the trunk pairs. Their ratings set the maximum chain current and node count.
- The node farthest from the supply sees the most voltage drop.
- A 12 V adapter would run some circuits and starve the meter supply and the 4-20 mA loop. The jack size and label reduce this risk but do not remove it.
- Supplies with earthed outputs at two nodes form a ground loop. Use floating outputs, or verify the ground scheme in Stage D.

## Open (do not guess; AGENTS.md rule 5)
- The owner's 24 V supply: plug size, and whether its output floats.
- Maximum chain current and node count.
- Whether to add a surge clamp at the jack.
- The trunk interface at the controller end, handled as a separate task.
- Stage D (version 2 boards only; several of these would destroy a version 1 board): the fuse opens on a 24 V short and holds the measured chain current; diode temperature; voltage drop at the far node; two supplies at once; reversed adapter; 12 V adapter.
