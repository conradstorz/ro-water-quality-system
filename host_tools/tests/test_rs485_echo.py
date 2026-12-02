"""RS485 echo test against the controller bring-up probe (fake serial, fake clock)."""

from __future__ import annotations

import random
from collections.abc import Callable

import pytest

from ro_tools import cli
from ro_tools import rs485_echo as re485

Probe = Callable[[bytes], bytes | None]


class _FakeLine:
    """A USB-RS485 adapter on a bus with an echo-mode probe, on a fake clock.

    ``write`` schedules the adapter's self-echo (if ``adapter_echo``) right away and
    the probe's reply (``probe(frame)``) after ``reply_delay_s``. ``read`` advances the
    clock by one read timeout and returns the bytes that have arrived by then.
    """

    def __init__(
        self,
        *,
        adapter_echo: bool,
        probe: Probe,
        reply_delay_s: float = 0.02,
        step_s: float = 0.005,
    ) -> None:
        self.t = 0.0
        self.adapter_echo = adapter_echo
        self.probe = probe
        self.reply_delay_s = reply_delay_s
        self.step_s = step_s
        self.pending: list[tuple[float, int]] = []
        self.written: list[bytes] = []
        self.resets = 0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.t

    def write(self, data: bytes) -> int:
        self.written.append(bytes(data))
        if self.adapter_echo:
            self.pending += [(self.t + 0.001, b) for b in data]
        reply = self.probe(bytes(data))
        if reply:
            self.pending += [(self.t + self.reply_delay_s, b) for b in reply]
        return len(data)

    def read(self, size: int = 1) -> bytes:
        self.t += self.step_s
        ready = [b for when, b in self.pending if when <= self.t][:size]
        taken = 0
        rest: list[tuple[float, int]] = []
        for when, b in self.pending:
            if when <= self.t and taken < len(ready):
                taken += 1
            else:
                rest.append((when, b))
        self.pending = rest
        return bytes(ready)

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += s

    def reset_input_buffer(self) -> None:
        self.resets += 1
        self.pending = [(w, b) for w, b in self.pending if w > self.t]


def _echo(frame: bytes) -> bytes:
    return frame


def _silent(_frame: bytes) -> None:
    return None


def _run(line: _FakeLine, frames: int = 5, adapter_echo: bool | None = None) -> re485.EchoReport:
    return re485.run_echo_test(
        line,
        frames=frames,
        timeout_s=0.5,
        baud=9600,
        fmt="8N1",
        rng=random.Random(1),
        adapter_echo=adapter_echo,
        clock=line.clock,
        sleep=line.sleep,
    )


# ------------------------------------------------------------------ frames


def test_inter_frame_gap_outlasts_probe_self_heard_window():
    """The probe drops bytes within 3 chars + 1 ms after its echo (firmware probes_io.cpp)."""
    line = _FakeLine(adapter_echo=True, probe=_echo)
    _run(line, frames=4)
    window_9600_8e1 = 3 * 11 / 9600 + 0.001
    assert len(line.sleeps) == 3
    assert all(s > 2 * window_9600_8e1 for s in line.sleeps)


def test_make_frame_length_and_sequence_byte():
    rng = random.Random(0)
    for seq in range(300):
        frame = re485.make_frame(seq, rng)
        assert re485.MIN_FRAME <= len(frame) <= re485.MAX_FRAME
        assert frame[0] == seq % 256
    assert re485.MIN_FRAME == 8 and re485.MAX_FRAME == 32


@pytest.mark.parametrize(
    "rx,echo,status",
    [
        (b"ABCDEFGH", False, re485.Status.OK),
        (b"", False, re485.Status.TIMEOUT),
        (b"ABC", False, re485.Status.SHORT),
        (b"ABX", False, re485.Status.MISMATCH),
        (b"ABCDEFGX", False, re485.Status.MISMATCH),
        (b"ABCDEFGHI", False, re485.Status.MISMATCH),
        (b"ABCDEFGHABCDEFGH", True, re485.Status.OK),
        (b"ABCDEFGH", True, re485.Status.TIMEOUT),
        (b"ABCD", True, re485.Status.TIMEOUT),
        (b"ABCDEFGHABC", True, re485.Status.SHORT),
        (b"ABCDEFGHABCDEFGX", True, re485.Status.MISMATCH),
        (b"ABCDXFGHABCDEFGH", True, re485.Status.MISMATCH),
    ],
)
def test_classify(rx, echo, status):
    assert re485.classify(b"ABCDEFGH", rx, echo) is status


# ----------------------------------------------------------- run_echo_test


def test_echoing_adapter_all_ok():
    line = _FakeLine(adapter_echo=True, probe=_echo)
    rep = _run(line)
    assert rep.adapter_echo is True
    assert rep.counts[re485.Status.OK] == 5 and rep.all_ok
    assert rep.rtt_ms_min is not None and rep.rtt_ms_min >= 20.0
    assert rep.rtt_ms_max is not None and rep.rtt_ms_max < 100.0
    assert rep.bytes_sent == sum(len(f) for f in line.written)
    assert line.resets == 5


def test_non_echoing_adapter_all_ok():
    line = _FakeLine(adapter_echo=False, probe=_echo)
    rep = _run(line, adapter_echo=False)
    assert rep.adapter_echo is False
    assert rep.counts[re485.Status.OK] == 5 and rep.all_ok


def test_non_echoing_adapter_auto_is_ambiguous_without_evidence():
    """Every frame came back once: board reply or adapter self-echo? Never a pass."""
    line = _FakeLine(adapter_echo=False, probe=_echo)
    rep = _run(line)
    assert rep.adapter_echo is None
    assert rep.counts[re485.Status.AMBIGUOUS] == 5
    assert not rep.all_ok


def test_echoing_adapter_silent_board_is_timeout_not_ok():
    line = _FakeLine(adapter_echo=True, probe=_silent)
    rep = _run(line)
    assert rep.counts[re485.Status.OK] == 0
    assert not rep.all_ok
    line = _FakeLine(adapter_echo=True, probe=_silent)
    rep = _run(line, adapter_echo=True)
    assert rep.counts[re485.Status.TIMEOUT] == 5 and not rep.all_ok


def test_auto_detects_no_echo_from_a_silent_frame():
    calls = {"n": 0}

    def flaky(frame: bytes) -> bytes | None:
        calls["n"] += 1
        return None if calls["n"] == 2 else frame

    line = _FakeLine(adapter_echo=False, probe=flaky)
    rep = _run(line)
    assert rep.adapter_echo is False
    assert rep.counts[re485.Status.OK] == 4
    assert rep.counts[re485.Status.TIMEOUT] == 1
    assert not rep.all_ok


def test_auto_reclassifies_frames_seen_before_echo_was_detected():
    """Frame 1: board silent (adapter echo only). Frame 2: echo + reply -> echo mode."""
    calls = {"n": 0}

    def late(frame: bytes) -> bytes | None:
        calls["n"] += 1
        return None if calls["n"] == 1 else frame

    line = _FakeLine(adapter_echo=True, probe=late)
    rep = _run(line, frames=3)
    assert rep.adapter_echo is True
    assert rep.results[0].status is re485.Status.TIMEOUT
    assert rep.counts[re485.Status.OK] == 2


def test_timeout_all_frames():
    line = _FakeLine(adapter_echo=False, probe=_silent)
    rep = _run(line, frames=3)
    assert rep.counts[re485.Status.TIMEOUT] == 3
    assert rep.rtt_ms_mean is None and not rep.all_ok


def test_corrupted_reply_is_mismatch():
    def corrupt(frame: bytes) -> bytes:
        return frame[:-1] + bytes([frame[-1] ^ 0x01])

    for adapter_echo in (True, False):
        line = _FakeLine(adapter_echo=adapter_echo, probe=corrupt)
        rep = _run(line, frames=3, adapter_echo=adapter_echo)
        assert rep.counts[re485.Status.MISMATCH] == 3, adapter_echo
        assert not rep.all_ok


def test_short_reply_is_short():
    def short(frame: bytes) -> bytes:
        return frame[:4]

    for adapter_echo in (True, False):
        line = _FakeLine(adapter_echo=adapter_echo, probe=short)
        rep = _run(line, frames=3, adapter_echo=adapter_echo)
        assert rep.counts[re485.Status.SHORT] == 3, adapter_echo
        assert not rep.all_ok


def test_stale_reply_from_previous_frame_is_not_ok():
    """A reply that arrives after the frame timed out must not count for the next frame."""
    line = _FakeLine(adapter_echo=False, probe=_echo, reply_delay_s=0.7)
    rep = _run(line, frames=3, adapter_echo=False)
    assert rep.counts[re485.Status.OK] == 0
    assert not rep.all_ok


def test_summary_lines_mention_counts_and_cross_check():
    line = _FakeLine(adapter_echo=True, probe=_echo)
    rep = _run(line, frames=2)
    text = "\n".join(rep.summary_lines())
    assert "ok=2" in text and "timeout=0" in text
    assert f"echo_rx_bytes={rep.bytes_sent}" in text


# --------------------------------------------------------------------- CLI


def test_cli_rs485_echo_parser():
    args = cli.build_parser().parse_args(
        ["rs485-echo", "--port", "COM8", "--baud", "19200", "--format", "8E1", "--frames", "50"]
    )
    assert (args.port, args.baud, args.format, args.frames) == ("COM8", 19200, "8E1", 50)
    assert args.adapter_echo == "auto"


def test_cli_rs485_echo_rejects_bad_format():
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(
            ["rs485-echo", "--port", "COM8", "--baud", "9600", "--format", "7O2"]
        )


def test_cli_rs485_echo_exit_codes(monkeypatch):
    seen = {}

    def fake_open(port: str, baud: int, fmt: str) -> _FakeLine:
        seen.update(port=port, baud=baud, fmt=fmt)
        line = _FakeLine(adapter_echo=True, probe=_echo)
        seen["line"] = line
        return line

    monkeypatch.setattr(re485, "open_port", fake_open)
    monkeypatch.setattr(re485.time, "perf_counter", lambda: seen["line"].t)
    argv = ["rs485-echo", "--port", "COM8", "--baud", "9600", "--frames", "3", "--timeout", "0.5"]
    assert cli.main(argv) == 0
    assert seen["fmt"] == "8N1"

    def failing_open(port: str, baud: int, fmt: str) -> _FakeLine:
        line = _FakeLine(adapter_echo=True, probe=_silent)
        seen["line"] = line
        return line

    monkeypatch.setattr(re485, "open_port", failing_open)
    assert cli.main(argv) == 1

    def broken_open(port: str, baud: int, fmt: str) -> _FakeLine:
        raise OSError("no such port")

    monkeypatch.setattr(re485, "open_port", broken_open)
    assert cli.main(argv) == 2


def test_open_port_parity(monkeypatch):
    import serial

    made = {}

    class _S:
        def __init__(self, **kw):
            made.update(kw)

    monkeypatch.setattr(serial, "Serial", _S)
    re485.open_port("COM8", 19200, "8E1")
    assert made["parity"] == serial.PARITY_EVEN and made["baudrate"] == 19200
    assert made["bytesize"] == serial.EIGHTBITS and made["stopbits"] == serial.STOPBITS_ONE
    re485.open_port("COM8", 9600, "8N1")
    assert made["parity"] == serial.PARITY_NONE
