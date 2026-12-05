"""Passive RS485 monitor (``ro-tools rs485-monitor``): beacon frames, parser, stats, CLI."""

from __future__ import annotations

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ro_tools import cli
from ro_tools import rs485_monitor as mon


def _beacon(seq: int, *, reason: int = 1, period_ms: int = 1000) -> mon.Beacon:
    return mon.Beacon(
        reset_reason=reason,
        seq=seq,
        uptime_ms=(seq * period_ms) % 2**32,
        free_heap=250_000,
        period_ms=period_ms,
    )


def test_crc16_modbus_known_vector():
    # Read holding register 0 of slave 1: the textbook frame ends 84 0A.
    assert mon.crc16_modbus(bytes.fromhex("010300000001")) == 0x0A84


def test_encoded_beacon_layout():
    frame = mon.encode_beacon(_beacon(0x01020304))
    assert len(frame) == mon.FRAME_LEN == 24
    assert frame[:3] == b"\xf8\xb5\x01"
    assert frame[4:8] == bytes([4, 3, 2, 1])  # little-endian
    assert frame[18:22] == mon.PATTERN
    assert frame[0] >= 248  # reserved Modbus address: no node answers a beacon


@given(
    reason=st.integers(0, 255),
    seq=st.integers(0, 2**32 - 1),
    uptime=st.integers(0, 2**32 - 1),
    heap=st.integers(0, 2**32 - 1),
    period=st.integers(0, 2**16 - 1),
)
def test_beacon_round_trip(reason, seq, uptime, heap, period):
    b = mon.Beacon(reason, seq, uptime, heap, period)
    assert mon.decode_beacon(mon.encode_beacon(b)) == b


@given(pos=st.integers(0, mon.FRAME_LEN - 1), bit=st.integers(0, 7))
def test_any_single_bit_error_is_rejected(pos, bit):
    frame = bytearray(mon.encode_beacon(_beacon(7)))
    frame[pos] ^= 1 << bit
    with pytest.raises(ValueError):
        mon.decode_beacon(bytes(frame))


def _feed_all(chunks: list[bytes]) -> list[mon.Event]:
    parser = mon.FrameParser()
    events: list[mon.Event] = []
    for i, c in enumerate(chunks):
        events += parser.feed(c, float(i))
    return events


@given(
    junk=st.lists(st.binary(max_size=10), min_size=4, max_size=4),
    cuts=st.lists(st.integers(0, 120), max_size=12),
)
def test_parser_finds_every_beacon_whatever_the_chunking(junk, cuts):
    beacons = [_beacon(i) for i in range(3)]
    stream = junk[0]
    for b, j in zip(beacons, junk[1:], strict=True):
        stream += mon.encode_beacon(b) + j
    points = sorted({min(c, len(stream)) for c in cuts})
    chunks = [stream[a:b] for a, b in zip([0, *points], [*points, len(stream)], strict=True)]
    events = _feed_all(chunks)
    got = [e.frame for e in events if isinstance(e, mon.FrameEvent)]
    assert got == beacons
    junk_out = b"".join(e.data for e in events if isinstance(e, mon.JunkEvent))
    # All junk is reported, except a tail that could still start a beacon (held back).
    expected = b"".join(junk)
    held = expected[len(junk_out) :]
    assert expected.startswith(junk_out)
    assert held == b"" or (
        held[:1] == b"\xf8" and len(held) < max(mon.FRAME_LEN, mon.INPUT_FRAME_LEN)
    )


def test_corrupted_beacon_does_not_hide_the_next():
    bad = bytearray(mon.encode_beacon(_beacon(1)))
    bad[10] ^= 0xFF
    events = _feed_all([bytes(bad) + mon.encode_beacon(_beacon(2))])
    assert [type(e) for e in events] == [mon.JunkEvent, mon.FrameEvent]
    assert events[0].data == bytes(bad)
    assert events[1].frame.seq == 2


def _run_stats(events: list[mon.Event]) -> tuple[mon.MonitorStats, list[str]]:
    stats = mon.MonitorStats()
    notes: list[str] = []
    for e in events:
        notes += [n.text for n in stats.update(e)]
    return stats, notes


def test_stats_clean_run():
    stats, notes = _run_stats([mon.FrameEvent(float(i), _beacon(i)) for i in range(5)])
    assert notes == []
    assert stats.frames == 5 and stats.clean
    assert stats.to_dict()["interval_ms"] == {"min": 1000.0, "max": 1000.0, "mean": 1000.0}


def test_stats_leadin_junk_is_not_an_error():
    stats, notes = _run_stats([mon.JunkEvent(0.0, b"\x12\x34"), mon.FrameEvent(1.0, _beacon(0))])
    assert stats.leadin_bytes == 2 and stats.junk_bytes == 0 and stats.clean
    assert notes == []


def test_stats_missed_and_silence():
    stats, notes = _run_stats([mon.FrameEvent(0.0, _beacon(0)), mon.FrameEvent(4.0, _beacon(4))])
    assert stats.missed == 3 and stats.silences == 1 and not stats.clean
    assert any("missed 3" in n for n in notes) and any("silence" in n for n in notes)


def test_stats_reset_with_reset_glitch():
    stats, notes = _run_stats(
        [
            mon.FrameEvent(0.0, _beacon(41)),
            mon.JunkEvent(0.5, b"\x00"),
            mon.FrameEvent(1.0, _beacon(0, reason=2)),
        ]
    )
    assert stats.resets == 1 and stats.missed == 0
    assert stats.junk_bytes == 1 and not stats.clean
    assert any("board reset" in n and "2:ext" in n for n in notes)
    assert any("junk 1 byte(s): 00" in n for n in notes)


def test_reset_reason_names_match_probe():
    assert mon.reset_reason_name(1) == "poweron"
    assert mon.reset_reason_name(6) == "task_wdt"
    assert mon.reset_reason_name(99) == "other"


class _FakePort:
    """Delivers one chunk per read on a fake clock that advances 0.1 s per read."""

    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = list(chunks)
        self.t = 0.0
        self.closed = False

    def clock(self) -> float:
        return self.t

    def read(self, size: int = 1) -> bytes:
        self.t += 0.1
        return self.chunks.pop(0)[:size] if self.chunks else b""

    def close(self) -> None:
        self.closed = True

    def write(self, data: bytes) -> int:  # pragma: no cover - must never be called
        raise AssertionError("the monitor must never transmit")


def test_run_monitor_stops_after_duration_and_summarizes():
    port = _FakePort([mon.encode_beacon(_beacon(i)) for i in range(3)])
    summaries: list[int] = []
    stats = mon.run_monitor(
        port,
        duration_s=2.0,
        summary_every_s=0.5,
        on_summary=lambda s: summaries.append(s.frames),
        clock=port.clock,
    )
    assert stats.frames == 3 and stats.clean
    assert summaries and summaries[-1] == 3
    assert port.t == pytest.approx(2.0)


@pytest.mark.parametrize(("extra", "status"), [(b"", cli.EXIT_OK), (b"\x00", cli.EXIT_FAIL)])
def test_cli_rs485_monitor_writes_log_and_json(tmp_path, monkeypatch, extra, status):
    frames = [mon.encode_beacon(_beacon(0)), extra + mon.encode_beacon(_beacon(1))]
    port = _FakePort(frames)
    monkeypatch.setattr(mon, "open_port", lambda device, baud, fmt: port)
    real_run = mon.run_monitor

    def run(ser, **kw):
        return real_run(ser, **{**kw, "clock": port.clock})

    monkeypatch.setattr(mon, "run_monitor", run)
    rc = cli.main(["rs485-monitor", "--port", "COM3", "--duration", "1", "--logs", str(tmp_path)])
    assert rc == status
    assert port.closed
    (summary,) = tmp_path.glob("rs485-monitor-*.json")
    doc = json.loads(summary.read_text(encoding="utf-8"))
    assert doc["frames"] == 2 and doc["baud"] == 19200 and doc["format"] == "8E1"
    assert doc["junk_bytes"] == len(extra)
    (log,) = tmp_path.glob("rs485-monitor-*.log")
    assert "beacon seq=1" in log.read_text(encoding="utf-8")


def test_cli_rs485_monitor_serial_error(tmp_path, monkeypatch):
    def fail(device, baud, fmt):
        raise OSError("could not open port")

    monkeypatch.setattr(mon, "open_port", fail)
    rc = cli.main(["rs485-monitor", "--port", "COM99", "--duration", "1", "--logs", str(tmp_path)])
    assert rc == cli.EXIT_COMMS


def test_stats_junk_burst_gives_two_warnings_not_one_per_read():
    events: list[mon.Event] = [mon.FrameEvent(0.0, _beacon(0))]
    events += [mon.JunkEvent(0.1 * i, b"f" * 100) for i in range(1, 31)]
    events.append(mon.FrameEvent(4.0, _beacon(1)))
    stats, notes = _run_stats(events)
    junk_notes = [n for n in notes if "junk" in n]
    assert len(junk_notes) == 2
    assert "junk burst ended: 3000 byte(s) over 3.9 s" in junk_notes[1]
    assert stats.junk_bytes == 3000 and stats.junk_events == 1
