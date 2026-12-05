"""RS485 echo test against a controller bring-up probe.

Probe sources, same echo contract: ``firmware/hkl_ea8_bringup`` (HKL-EA8, the current
main controller) and ``archive/waveshare-esp32-s3-eth-8di-8ro/firmware/controller_bringup``.

The probe, in ``rs485 echo <baud> <fmt>`` mode, sends every received chunk back
unchanged after 5 ms of line idle. This module sends frames of random length
(:data:`MIN_FRAME`-:data:`MAX_FRAME` bytes, first byte = sequence number) from the
PC's USB-RS485 adapter and classifies each answer as ok, timeout, mismatch or short.

**Adapter self-echo.** A 2-wire adapter may hear its own transmission. Because the
probe replies with the *same bytes*, content alone cannot tell a board reply from the
adapter's echo; byte counts can:

=================  ===================  =====================
adapter            board replied        board silent
=================  ===================  =====================
echoes             frame twice (2n)     frame once (n)
does not echo      frame once (n)       nothing (0)
=================  ===================  =====================

With ``adapter_echo=None`` (auto) the mode is inferred from the frames: one frame
received twice proves an echoing adapter, one frame with no bytes at all proves a
non-echoing one (echo wins if both are seen: fail closed). If every frame came back
exactly once the run is **ambiguous** and never passes; rerun with the mode forced.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol

from loguru import logger

#: Shortest and longest frame, in bytes (including the sequence byte).
MIN_FRAME = 8
MAX_FRAME = 32
#: Supported line formats and their bits per character (start + 8 data + parity + stop).
FORMATS: dict[str, int] = {"8N1": 10, "8E1": 11}
#: Probe idle gap that ends a chunk before it echoes, in seconds (contract).
PROBE_IDLE_S = 0.005
#: Extra allowance (USB latency) when waiting for a possible second copy, in seconds.
SETTLE_MARGIN_S = 0.05
#: Pause before each frame after the first, in seconds. After it echoes, the probe
#: drops bytes arriving within 3 character times + 1 ms as self-heard (4.4 ms at
#: 9600 8E1), so a frame sent sooner would lose its first bytes.
INTER_FRAME_GAP_S = 0.02
#: Serial read timeout used by :func:`open_port`, in seconds.
READ_TIMEOUT_S = 0.005


class SerialLike(Protocol):
    """The subset of :class:`serial.Serial` the echo test uses."""

    def read(self, size: int = 1) -> bytes:
        """Read up to ``size`` bytes (returns early on the read timeout)."""
        ...

    def write(self, data: bytes) -> int | None:
        """Write ``data``."""
        ...

    def reset_input_buffer(self) -> None:
        """Discard received, unread bytes."""
        ...


class Status(str, Enum):
    """Outcome of one frame."""

    OK = "ok"
    TIMEOUT = "timeout"
    MISMATCH = "mismatch"
    SHORT = "short"
    #: Frame came back once and the adapter echo mode is unknown (see module doc).
    AMBIGUOUS = "ambiguous"


@dataclass
class FrameResult:
    """One frame and what came back.

    :ivar seq: Sequence number (the frame's first byte is ``seq % 256``).
    :ivar frame: Bytes sent.
    :ivar rx: All bytes received for this frame (adapter echo included, if any).
    :ivar rx_done_s: Seconds from write to the last received byte (``None`` if none).
    :ivar status: Classification (set once the echo mode is known).
    """

    seq: int
    frame: bytes
    rx: bytes
    rx_done_s: float | None
    status: Status = Status.AMBIGUOUS

    @property
    def rtt_ms(self) -> float | None:
        """Round trip to the last reply byte, in ms; only for ok frames."""
        if self.status is not Status.OK or self.rx_done_s is None:
            return None
        return self.rx_done_s * 1000.0


@dataclass
class EchoReport:
    """Result of :func:`run_echo_test`.

    :ivar baud: Line speed.
    :ivar fmt: Line format (``8N1`` / ``8E1``).
    :ivar adapter_echo: ``True``/``False`` if known (forced or inferred), else ``None``.
    :ivar results: Per-frame results in order.
    """

    baud: int
    fmt: str
    adapter_echo: bool | None
    results: list[FrameResult] = field(default_factory=list)

    @property
    def counts(self) -> dict[Status, int]:
        """Number of frames per status (every status present)."""
        out = {s: 0 for s in Status}
        for r in self.results:
            out[r.status] += 1
        return out

    @property
    def bytes_sent(self) -> int:
        """Total bytes written (what the probe should report as ``echo_rx_bytes``)."""
        return sum(len(r.frame) for r in self.results)

    def _rtts(self) -> list[float]:
        return [r.rtt_ms for r in self.results if r.rtt_ms is not None]

    @property
    def rtt_ms_min(self) -> float | None:
        """Shortest ok round trip, ms."""
        rtts = self._rtts()
        return min(rtts) if rtts else None

    @property
    def rtt_ms_max(self) -> float | None:
        """Longest ok round trip, ms."""
        rtts = self._rtts()
        return max(rtts) if rtts else None

    @property
    def rtt_ms_mean(self) -> float | None:
        """Mean ok round trip, ms."""
        rtts = self._rtts()
        return sum(rtts) / len(rtts) if rtts else None

    @property
    def all_ok(self) -> bool:
        """True only if at least one frame was sent and every frame is ok."""
        return bool(self.results) and all(r.status is Status.OK for r in self.results)

    def summary_lines(self) -> list[str]:
        """Human-readable summary.

        :returns: Lines to print.
        """
        c = self.counts
        echo = {True: "yes", False: "no", None: "undetermined"}[self.adapter_echo]
        lines = [
            f"rs485 echo {self.baud} {self.fmt}: frames={len(self.results)} "
            + " ".join(f"{s.value}={c[s]}" for s in Status),
            f"adapter_echo={echo}",
        ]
        if self._rtts():
            lines.append(
                f"rtt_ms min={self.rtt_ms_min:.1f} max={self.rtt_ms_max:.1f} "
                f"mean={self.rtt_ms_mean:.1f}"
            )
        else:
            lines.append("rtt_ms n/a (no ok frame)")
        lines.append(
            f"bytes_sent={self.bytes_sent}; on exit the probe should report "
            f"PROBE rs485.echo_rx_bytes={self.bytes_sent}"
        )
        if c[Status.AMBIGUOUS]:
            lines.append(
                "AMBIGUOUS: every answer arrived once; that is a board reply (adapter does "
                "not echo) or the adapter's own echo (board silent). Check the probe's "
                "echo_rx_bytes, then rerun with --adapter-echo yes|no."
            )
        lines.append("RESULT: PASS" if self.all_ok else "RESULT: FAIL")
        return lines

    def to_json_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable summary.

        :returns: Counts, echo mode, round-trip statistics and bytes sent.
        """
        return {
            "baud": self.baud,
            "format": self.fmt,
            "frames": len(self.results),
            "counts": {s.value: n for s, n in self.counts.items()},
            "adapter_echo": self.adapter_echo,
            "rtt_ms": {"min": self.rtt_ms_min, "max": self.rtt_ms_max, "mean": self.rtt_ms_mean},
            "bytes_sent": self.bytes_sent,
            "all_ok": self.all_ok,
        }


def make_frame(seq: int, rng: random.Random) -> bytes:
    """Build one test frame.

    :param seq: Sequence number; the first byte is ``seq % 256``.
    :param rng: Random source for the length and the payload.
    :returns: :data:`MIN_FRAME`-:data:`MAX_FRAME` bytes.
    """
    length = rng.randint(MIN_FRAME, MAX_FRAME)
    return bytes([seq % 256]) + bytes(rng.randrange(256) for _ in range(length - 1))


def classify(frame: bytes, rx: bytes, adapter_echo: bool) -> Status:
    """Classify what came back for one frame, for a known adapter echo mode.

    :param frame: Bytes sent.
    :param rx: Bytes received (adapter echo first, if it echoes).
    :param adapter_echo: Whether the adapter echoes its own transmission.
    :returns: ``OK`` (reply equals frame), ``TIMEOUT`` (no reply byte), ``SHORT``
        (a correct but incomplete reply) or ``MISMATCH`` (wrong bytes, a corrupted
        adapter echo, or extra bytes).
    """
    n = len(frame)
    reply = rx
    if adapter_echo:
        head = rx[:n]
        if not frame.startswith(head):
            return Status.MISMATCH
        reply = rx[n:]
    if not reply:
        return Status.TIMEOUT
    if reply == frame:
        return Status.OK
    if len(reply) < n and frame.startswith(reply):
        return Status.SHORT
    return Status.MISMATCH


def infer_adapter_echo(results: Sequence[FrameResult]) -> bool | None:
    """Infer the adapter echo mode from frames already received.

    :param results: Frames so far.
    :returns: ``True`` if some frame came back as its echo plus more; ``False`` if some
        frame got no byte at all (an echoing adapter always returns its echo); ``None``
        if neither was seen. Echo wins over no-echo (fail closed).
    """
    echo = any(len(r.rx) > len(r.frame) and r.rx.startswith(r.frame) for r in results)
    silent = any(not r.rx for r in results)
    if echo and silent:
        logger.warning("conflicting adapter echo evidence; assuming the adapter echoes")
    if echo:
        return True
    if silent:
        return False
    return None


def _status_unknown_mode(frame: bytes, rx: bytes) -> Status:
    """Classify with the echo mode unknown: agree under both modes, else ambiguous.

    :param frame: Bytes sent.
    :param rx: Bytes received.
    :returns: The status both modes agree on, or ``AMBIGUOUS``.
    """
    with_echo = classify(frame, rx, True)
    without = classify(frame, rx, False)
    return with_echo if with_echo is without else Status.AMBIGUOUS


def _exchange(
    ser: SerialLike,
    frame: bytes,
    timeout_s: float,
    char_s: float,
    adapter_echo: bool | None,
    clock: Callable[[], float],
) -> tuple[bytes, float | None]:
    """Send one frame and collect what comes back.

    Waits for ``n`` bytes (no echo), ``2n`` bytes (echo) or, with the mode unknown,
    for ``2n`` bytes but at most a short settle window after the ``n``-th byte.

    :returns: ``(received bytes, seconds from write to last byte or None)``.
    """
    n = len(frame)
    want = n if adapter_echo is False else 2 * n
    settle_s = PROBE_IDLE_S + 2 * n * char_s + SETTLE_MARGIN_S
    ser.reset_input_buffer()
    t0 = clock()
    ser.write(frame)
    deadline = t0 + timeout_s
    settle_deadline: float | None = None
    rx = bytearray()
    t_last: float | None = None
    while len(rx) < want:
        now = clock()
        if now >= deadline or (settle_deadline is not None and now >= settle_deadline):
            break
        chunk = ser.read(want - len(rx))
        if not chunk:
            continue
        rx += chunk
        t_last = clock()
        if adapter_echo is None and settle_deadline is None and len(rx) >= n:
            settle_deadline = t_last + settle_s
    return bytes(rx), (None if t_last is None else t_last - t0)


def run_echo_test(
    ser: SerialLike,
    *,
    frames: int,
    timeout_s: float,
    baud: int,
    fmt: str,
    rng: random.Random | None = None,
    adapter_echo: bool | None = None,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> EchoReport:
    """Run the echo test on an open port.

    :param ser: Open serial port (injected; see :func:`open_port`).
    :param frames: Number of frames to send.
    :param timeout_s: Per-frame reply timeout.
    :param baud: Line speed (for the settle window and the report).
    :param fmt: ``8N1`` or ``8E1``.
    :param rng: Random source; a fresh :class:`random.Random` if ``None``.
    :param adapter_echo: Force the adapter echo mode, or ``None`` to infer it.
    :param clock: Monotonic clock in seconds; :func:`time.perf_counter` if ``None``.
    :param sleep: Pause function for :data:`INTER_FRAME_GAP_S`; :func:`time.sleep` if ``None``.
    :returns: The report; see :attr:`EchoReport.all_ok`.
    :raises ValueError: On an unknown format or a non-positive frame count.
    """
    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt!r}; expected one of {sorted(FORMATS)}")
    if frames < 1:
        raise ValueError("frames must be at least 1")
    rng = rng or random.Random()
    clock = clock or time.perf_counter
    sleep = sleep or time.sleep
    char_s = FORMATS[fmt] / baud
    mode = adapter_echo
    results: list[FrameResult] = []
    for seq in range(frames):
        frame = make_frame(seq, rng)
        if seq:
            sleep(INTER_FRAME_GAP_S)
        rx, done = _exchange(ser, frame, timeout_s, char_s, mode, clock)
        results.append(FrameResult(seq, frame, rx, done))
        if mode is None:
            mode = infer_adapter_echo(results)
            if mode is not None:
                logger.info("adapter echo {} (inferred at frame {})", mode, seq)
    for r in results:
        r.status = (
            _status_unknown_mode(r.frame, r.rx) if mode is None else classify(r.frame, r.rx, mode)
        )
        if r.status is not Status.OK:
            logger.debug(
                "frame {}: {} sent={} rx={}", r.seq, r.status.value, r.frame.hex(), r.rx.hex()
            )
    return EchoReport(baud=baud, fmt=fmt, adapter_echo=mode, results=results)


def open_port(device: str, baud: int, fmt: str) -> Any:
    """Open the USB-RS485 adapter.

    :param device: Serial device, e.g. ``COM8``.
    :param baud: Line speed.
    :param fmt: ``8N1`` or ``8E1``.
    :returns: An open :class:`serial.Serial` with a short read timeout.
    :raises ValueError: On an unknown format.
    """
    import serial  # local import: tests of the pure functions need no serial port

    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt!r}")
    parity = serial.PARITY_EVEN if fmt == "8E1" else serial.PARITY_NONE
    return serial.Serial(
        port=device,
        baudrate=baud,
        bytesize=serial.EIGHTBITS,
        parity=parity,
        stopbits=serial.STOPBITS_ONE,
        timeout=READ_TIMEOUT_S,
    )
