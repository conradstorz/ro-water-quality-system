"""1-Wire probes on the host-built sensor node, observed only on the Modbus wire.

The fake bus replays the ROM IDs and scratchpad bytes given here, so the CRCs are
made by Python and checked by the node.
"""

import time
from collections.abc import Callable

import pytest
from conftest import NodeProcess, OneWireNodeRunner

from ro_tools.client import SensorNodeClient
from ro_tools.generated.registers import Snapshot
from ro_tools.onewire import dallas_crc8, decode_slots, make_rom

PROBE = make_rom(0x28, 0x0123456789AB)
PRESENT = 1
VALID = 2
CRC_ERROR = 8
UNSUPPORTED_FAMILY = 16
BUS_NO_PRESENCE = 2
BUS_CRC_ERRORS = 4
BUS_OVERFLOW = 8
_DEADLINE_S = 5.0


def scratchpad(raw: int) -> bytes:
    """:returns: A DS18B20 scratchpad at 12 bits holding the temperature word ``raw``."""
    data = raw.to_bytes(2, "little") + bytes.fromhex("4b467fff0c10")
    return data + bytes([dallas_crc8(data)])


def _read(node: NodeProcess) -> Snapshot:
    with SensorNodeClient.rtu_over_tcp("127.0.0.1", node.port, unit_id=1) as client:
        return client.read_snapshot()


def _read_until(node: NodeProcess, condition: Callable[[Snapshot], bool]) -> Snapshot:
    deadline = time.monotonic() + _DEADLINE_S
    while True:
        snapshot = _read(node)
        if condition(snapshot):
            return snapshot
        assert time.monotonic() < deadline, f"never happened; last {snapshot}"


def _first_acquisition(node: NodeProcess) -> Snapshot:
    return _read_until(node, lambda s: s.snapshot_sequence >= 1)


# Temperature words of the DS18B20 datasheet, Table 2. For -25.0625 degC its hex
# column misprints FF6Fh; its binary column is FE6Fh.
@pytest.mark.parametrize(
    ("raw", "centi_degc"),
    [
        (0x07D0, 12500),
        (0x0191, 2506),
        (0x00A2, 1013),  # 10.125 degC: halves round away from zero
        (0x0000, 0),
        (0xFFF8, -50),
        (0xFF5E, -1013),
        (0xFE6F, -2506),
        (0xFC90, -5500),
    ],
)
def test_slot_shows_the_probe(
    run_onewire_node: OneWireNodeRunner, raw: int, centi_degc: int
) -> None:
    with run_onewire_node((PROBE, scratchpad(raw))) as node:
        snapshot = _first_acquisition(node)
    (slot,) = decode_slots(snapshot)
    assert (slot.slot, slot.rom, slot.rom & 0xFF) == (0, PROBE, 0x28)
    assert (slot.primary, slot.secondary) == (centi_degc, 0)
    assert slot.status == PRESENT | VALID
    assert snapshot.onewire_device_count == 1
    assert snapshot.onewire_bus_status == 0


def test_temperature_follows_the_probe(run_onewire_node: OneWireNodeRunner) -> None:
    with run_onewire_node((PROBE, scratchpad(0x0191))) as node:
        before = _first_acquisition(node)
        node.set_probe(PROBE, scratchpad(0xFE6F))
        after = _read_until(node, lambda s: s.onewire_s0_primary != 2506)
    assert before.onewire_s0_primary == 2506
    assert after.onewire_s0_primary == -2506
    assert after.onewire_s0_status == PRESENT | VALID
    assert after.snapshot_sequence > before.snapshot_sequence


def test_node_answers_during_a_conversion(run_onewire_node: OneWireNodeRunner) -> None:
    """At real speed the first conversion takes 750 ms."""
    with run_onewire_node((PROBE, scratchpad(0x0191)), time_scale=1) as node:
        started = time.monotonic()
        replies = 0
        while time.monotonic() - started < 0.5:
            asked = time.monotonic()
            snapshot = _read(node)
            assert time.monotonic() - asked < 0.3
            assert (snapshot.snapshot_sequence, snapshot.module_status) == (0, 0)
            assert decode_slots(snapshot) == ()
            replies += 1
        assert replies >= 3
        done = _first_acquisition(node)
    assert (done.snapshot_sequence, done.module_status) == (1, 1)
    assert done.onewire_s0_primary == 2506


def _flipped(data: bytes, index: int) -> bytes:
    return data[:index] + bytes([data[index] ^ 0x01]) + data[index + 1 :]


@pytest.mark.parametrize("index", range(9))
def test_scratchpad_with_a_bad_crc_is_not_valid(
    run_onewire_node: OneWireNodeRunner, index: int
) -> None:
    corrupt = _flipped(scratchpad(0x0191), index)
    with run_onewire_node((PROBE, corrupt)) as node:
        snapshot = _first_acquisition(node)
    (slot,) = decode_slots(snapshot)
    assert slot.rom == PROBE
    assert slot.status == PRESENT | CRC_ERROR
    assert slot.primary == 0
    assert snapshot.onewire_bus_status == BUS_CRC_ERRORS


def _with_crc(data: str) -> bytes:
    raw = bytes.fromhex(data)
    return raw + bytes([dallas_crc8(raw)])


@pytest.mark.parametrize(
    "implausible",
    [
        bytes(9),  # a bus stuck low: the CRC of zeros is zero
        _with_crc("91010000ff000c10"),  # configuration bit 7 always reads 0
        _with_crc("910100007e000c10"),  # configuration bits 0-4 always read 1
        scratchpad(0x07D1),  # above the +125 degC the part can measure
        scratchpad(0xFC8F),  # below -55 degC
    ],
    ids=["all_zero", "config_bit_7", "config_low_bits", "too_hot", "too_cold"],
)
def test_implausible_scratchpad_is_not_valid(
    run_onewire_node: OneWireNodeRunner, implausible: bytes
) -> None:
    with run_onewire_node((PROBE, implausible)) as node:
        (slot,) = decode_slots(_first_acquisition(node))
    assert (slot.rom, slot.status, slot.primary) == (PROBE, PRESENT, 0)


@pytest.mark.parametrize("rom", [PROBE ^ (1 << 20), PROBE ^ (1 << 60), 0])
def test_device_with_a_bad_rom_is_not_listed(run_onewire_node: OneWireNodeRunner, rom: int) -> None:
    with run_onewire_node((rom, scratchpad(0x0191))) as node:
        snapshot = _first_acquisition(node)
    assert decode_slots(snapshot) == ()
    assert snapshot.onewire_device_count == 0
    assert snapshot.onewire_bus_status == BUS_CRC_ERRORS


def test_probe_sets_no_process_channel(run_onewire_node: OneWireNodeRunner) -> None:
    with run_onewire_node((PROBE, scratchpad(0x0191))) as node:
        snapshot = _first_acquisition(node)
    assert snapshot.onewire_s0_status == PRESENT | VALID
    assert snapshot.validity_mask == 0
    assert snapshot.installed_mask == 0
    assert snapshot.permeate_temp_c_x100 == 0
    assert snapshot.concentrate_temp_c_x100 == 0
    assert snapshot.feed_temp_c_x100 == 0
    assert snapshot.critical_age_ms == 65535


def test_sequence_advances_once_per_acquisition(run_onewire_node: OneWireNodeRunner) -> None:
    """At 4x speed an acquisition completes every 0.5 s."""
    with run_onewire_node((PROBE, scratchpad(0x0191)), time_scale=4) as node:
        first = _first_acquisition(node)
        started = time.monotonic()
        seen = [first.snapshot_sequence]
        while (elapsed := time.monotonic() - started) < 1.75:
            seen.append(_read(node).snapshot_sequence)
    assert len(seen) > 12  # many more reads than acquisitions
    assert seen == sorted(seen)
    advanced = seen[-1] - seen[0]
    assert 2 <= advanced <= elapsed / 0.5 + 1


def test_empty_bus_is_a_completed_acquisition(run_onewire_node: OneWireNodeRunner) -> None:
    with run_onewire_node() as node:
        snapshot = _first_acquisition(node)
    assert snapshot.module_status == 1
    assert decode_slots(snapshot) == ()
    assert snapshot.onewire_device_count == 0
    assert snapshot.onewire_bus_status == BUS_NO_PRESENCE


def _probes(count: int) -> list[tuple[int, bytes]]:
    """Distinct probes; the serials differ in low and high bits, to branch the search."""
    return [
        (make_rom(0x28, serial * 0x010000000101), scratchpad(16 * serial))
        for serial in range(1, count + 1)
    ]


def test_several_probes_are_sorted_by_rom(run_onewire_node: OneWireNodeRunner) -> None:
    probes = _probes(8)
    with run_onewire_node(*probes) as node:
        snapshot = _first_acquisition(node)
    slots = decode_slots(snapshot)
    expected = {rom: 100 * serial for serial, (rom, _) in enumerate(probes, start=1)}
    assert [slot.rom for slot in slots] == sorted(expected)
    assert {slot.rom: slot.primary for slot in slots} == expected
    assert {slot.status for slot in slots} == {PRESENT | VALID}
    assert snapshot.onewire_device_count == 8
    assert snapshot.onewire_bus_status == 0


def test_more_than_eight_probes_overflow(run_onewire_node: OneWireNodeRunner) -> None:
    probes = _probes(11)
    with run_onewire_node(*probes) as node:
        snapshot = _first_acquisition(node)
    slots = decode_slots(snapshot)
    assert [slot.rom for slot in slots] == sorted(rom for rom, _ in probes)[:8]
    assert {slot.status for slot in slots} == {PRESENT | VALID}
    assert snapshot.onewire_bus_status == BUS_OVERFLOW


@pytest.mark.parametrize("family", [0x26, 0x10])
def test_other_families_show_their_rom_only(
    run_onewire_node: OneWireNodeRunner, family: int
) -> None:
    other = make_rom(family, 0x42)
    with run_onewire_node((other, scratchpad(0x0191)), (PROBE, scratchpad(0x0191))) as node:
        slots = {slot.rom: slot for slot in decode_slots(_first_acquisition(node))}
    assert slots[other].status == PRESENT | UNSUPPORTED_FAMILY
    assert (slots[other].primary, slots[other].secondary) == (0, 0)
    assert slots[PROBE].status == PRESENT | VALID


def test_scan_generation_changes_with_the_set_of_devices(
    run_onewire_node: OneWireNodeRunner,
) -> None:
    second = make_rom(0x28, 0x42)
    with run_onewire_node((PROBE, scratchpad(0x0191))) as node:
        first = _first_acquisition(node)
        later = _read_until(node, lambda s: s.snapshot_sequence >= first.snapshot_sequence + 3)
        assert later.onewire_scan_generation == first.onewire_scan_generation
        node.set_probe(second, scratchpad(0x0191))
        added = _read_until(node, lambda s: s.onewire_device_count == 2)
    assert added.onewire_scan_generation == first.onewire_scan_generation + 1


def test_age_grows_until_the_next_acquisition(run_onewire_node: OneWireNodeRunner) -> None:
    """At real speed acquisitions complete 2 s apart; the age is taken at the read."""
    with run_onewire_node((PROBE, scratchpad(0x0191)), time_scale=1) as node:
        assert _read(node).onewire_age_ms == 65535  # nothing acquired yet
        first = _first_acquisition(node)
        time.sleep(0.6)
        later = _read(node)
    assert first.onewire_age_ms < 400
    assert later.snapshot_sequence == first.snapshot_sequence
    assert 550 <= later.onewire_age_ms - first.onewire_age_ms <= 1100


@pytest.mark.parametrize("bus_fault", ["mute", "stuck-low"])
def test_unreadable_bus_is_not_reported_as_empty(
    run_onewire_node: OneWireNodeRunner, bus_fault: str
) -> None:
    """Something answered the reset, but no ROM ID could be read."""
    with run_onewire_node(bus_fault=bus_fault) as node:
        snapshot = _first_acquisition(node)
    assert decode_slots(snapshot) == ()
    assert snapshot.onewire_bus_status == BUS_CRC_ERRORS
