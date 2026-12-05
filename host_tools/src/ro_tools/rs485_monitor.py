"""Passive RS485 monitor for the HKL-EA8 bench firmware's broadcast frames.

Two firmwares broadcast on the RS485 port at 19200 8E1, and this module decodes
both:

- the bring-up probe (``firmware/hkl_ea8_bringup``): a **beacon** every
  ``period_ms`` (default 1000 ms) while no ``rs485`` test runs;
- the input monitor (``firmware/hkl_ea8_input_monitor``): an **input frame** for
  every accepted change of X1-X8, plus a heartbeat every second (layout in
  ``firmware/hkl_ea8_input_monitor/src/input_frame.h`` and :func:`encode_input_frame`).

It listens on the PC's USB-RS485 adapter, never transmits, and reports:

- every frame (logged at DEBUG), and every input change (INFO);
- **missed** frames (a jump in the sequence number) and **missed input changes**
  (the board's change counter moved more than the frames showed, or the state
  changed without a change frame);
- **input read faults** reported by the board (flag bit 0);
- board **resets** (the sequence number restarts);
- **silences** (no frame for more than two periods plus :data:`SILENCE_MARGIN_S`);
- **junk**: bytes that are not part of a valid frame, such as the ``0x00`` the
  transceiver drives onto the bus during a board reset (one warning per burst, and
  a total when the next frame arrives).

It runs happily in the background while the board is exercised, so link problems
show up as they happen.

Beacon frame, :data:`FRAME_LEN` bytes, integers little-endian::

    0   0xF8   first byte: a reserved Modbus address (248-255), so no Modbus
               device on the bus treats a beacon as a request to it
    1   0xB5   beacon marker
    2   version (:data:`VERSION`)
    3   reset reason (esp_reset_reason_t of the current boot)
    4   sequence number, u32, 0 at boot
    8   uptime in ms, u32
    12  free heap in bytes, u32
    16  beacon period in ms, u16
    18  test pattern 00 FF 55 AA (all-low, all-high and alternating bits)
    22  CRC-16/Modbus over bytes 0-21, low byte first
"""

from __future__ import annotations

import json
import struct
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from loguru import logger

#: First two bytes of every beacon.
MAGIC = b"\xf8\xb5"
#: First two bytes of every input frame.
INPUT_MAGIC = b"\xf8\xb6"
#: Input frame format version.
INPUT_VERSION = 1
#: Input frame length in bytes, CRC included.
INPUT_FRAME_LEN = 26
#: Input frame reasons.
INPUT_REASONS = ("heartbeat", "change", "boot", "flags")
#: Input frame flag bits.
FLAG_READ_FAILED = 0x01
FLAG_RELAY_OFF_NACK = 0x02
#: Beacon format version.
VERSION = 1
#: Fixed test pattern in every beacon.
PATTERN = b"\x00\xff\x55\xaa"
#: Beacon length in bytes, CRC included.
FRAME_LEN = 24
#: Line settings the probe's beacon uses.
DEFAULT_BAUD = 19200
DEFAULT_FORMAT = "8E1"
#: Extra allowance before a gap between beacons counts as a silence, in seconds.
SILENCE_MARGIN_S = 0.5
#: Serial read timeout, in seconds.
READ_TIMEOUT_S = 0.05

_BODY = struct.Struct("<2sBBIIIH4s")  # everything before the CRC
assert _BODY.size + 2 == FRAME_LEN
_INPUT_BODY = struct.Struct("<2sBBIIBBBBIHH")
assert _INPUT_BODY.size + 2 == INPUT_FRAME_LEN

#: esp_reset_reason_t names, as the probe's ``boot.reset_reason`` prints them.
RESET_REASONS = (
    "unknown",
    "poweron",
    "ext",
    "sw",
    "panic",
    "int_wdt",
    "task_wdt",
    "wdt",
    "deepsleep",
    "brownout",
    "sdio",
)


def reset_reason_name(code: int) -> str:
    """Name an ``esp_reset_reason_t`` code.

    :param code: Reset reason from a beacon.
    :returns: The probe's name for it, or ``other`` (as the probe prints it).
    """
    return RESET_REASONS[code] if 0 <= code < len(RESET_REASONS) else "other"


def crc16_modbus(data: bytes) -> int:
    """CRC-16/Modbus (poly 0xA001 reflected, init 0xFFFF).

    :param data: Bytes to check.
    :returns: The CRC; on the wire it is sent low byte first.
    """
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


@dataclass(frozen=True)
class Beacon:
    """The contents of one beacon frame."""

    reset_reason: int
    seq: int
    uptime_ms: int
    free_heap: int
    period_ms: int

    def describe(self) -> str:
        """One line for the log."""
        return (
            f"beacon seq={self.seq} uptime_ms={self.uptime_ms} heap={self.free_heap}"
            f" reset_reason={self.reset_reason} period_ms={self.period_ms}"
        )


def _inputs_text(mask: int) -> str:
    return ",".join(f"X{i + 1}" for i in range(8) if mask >> i & 1) or "none"


@dataclass(frozen=True)
class InputFrame:
    """The contents of one input-monitor frame."""

    reason: int
    seq: int
    uptime_ms: int
    #: Bit n set = input X(n+1) active.
    active: int
    changed: int
    flags: int
    reset_reason: int
    #: Accepted input changes since boot (one per input per change).
    change_count: int
    period_ms: int
    read_errors: int

    @property
    def reason_name(self) -> str:
        """``heartbeat``, ``change``, ``boot`` or ``flags``."""
        r = self.reason
        return INPUT_REASONS[r] if r < len(INPUT_REASONS) else f"reason{r}"

    def describe(self) -> str:
        """One line for the log."""
        return (
            f"inputs seq={self.seq} uptime_ms={self.uptime_ms} {self.reason_name}"
            f" active={_inputs_text(self.active)} changed={_inputs_text(self.changed)}"
            f" flags=0x{self.flags:02x} changes={self.change_count}"
            f" read_errors={self.read_errors}"
        )


#: Any decoded frame.
Frame = Beacon | InputFrame


def encode_input_frame(f: InputFrame) -> bytes:
    """Build the frame the input monitor sends for ``f``.

    :param f: Frame contents.
    :returns: :data:`INPUT_FRAME_LEN` bytes.
    """
    body = _INPUT_BODY.pack(
        INPUT_MAGIC,
        INPUT_VERSION,
        f.reason,
        f.seq,
        f.uptime_ms,
        f.active,
        f.changed,
        f.flags,
        f.reset_reason,
        f.change_count,
        f.period_ms,
        f.read_errors,
    )
    return body + struct.pack("<H", crc16_modbus(body))


def decode_input_frame(frame: bytes) -> InputFrame:
    """Check and decode one input frame.

    :param frame: Exactly :data:`INPUT_FRAME_LEN` bytes.
    :returns: The frame.
    :raises ValueError: On a wrong length, marker, version or CRC.
    """
    if len(frame) != INPUT_FRAME_LEN:
        raise ValueError(f"length {len(frame)}, expected {INPUT_FRAME_LEN}")
    body, (crc,) = frame[:-2], struct.unpack("<H", frame[-2:])
    if crc16_modbus(body) != crc:
        raise ValueError("CRC mismatch")
    magic, version, *fields = _INPUT_BODY.unpack(body)
    if magic != INPUT_MAGIC or version != INPUT_VERSION:
        raise ValueError("not a version-1 input frame")
    return InputFrame(*fields)


def encode_beacon(b: Beacon) -> bytes:
    """Build the frame the probe sends for ``b`` (used by tests and simulations).

    :param b: Beacon contents.
    :returns: :data:`FRAME_LEN` bytes.
    """
    body = _BODY.pack(
        MAGIC, VERSION, b.reset_reason, b.seq, b.uptime_ms, b.free_heap, b.period_ms, PATTERN
    )
    return body + struct.pack("<H", crc16_modbus(body))


def decode_beacon(frame: bytes) -> Beacon:
    """Check and decode one frame.

    :param frame: Exactly :data:`FRAME_LEN` bytes.
    :returns: The beacon.
    :raises ValueError: On a wrong length, marker, version, pattern or CRC.
    """
    if len(frame) != FRAME_LEN:
        raise ValueError(f"length {len(frame)}, expected {FRAME_LEN}")
    body, (crc,) = frame[:-2], struct.unpack("<H", frame[-2:])
    if crc16_modbus(body) != crc:
        raise ValueError("CRC mismatch")
    magic, version, reason, seq, uptime, heap, period, pattern = _BODY.unpack(body)
    if magic != MAGIC or version != VERSION or pattern != PATTERN:
        raise ValueError("not a version-1 beacon")
    return Beacon(reset_reason=reason, seq=seq, uptime_ms=uptime, free_heap=heap, period_ms=period)


@dataclass(frozen=True)
class FrameEvent:
    """A valid frame (beacon or input frame), received at monotonic time ``t``."""

    t: float
    frame: Frame


@dataclass(frozen=True)
class JunkEvent:
    """Bytes that are not part of a valid frame, received at monotonic time ``t``."""

    t: float
    data: bytes


Event = FrameEvent | JunkEvent

#: Second byte -> (frame length, decoder). Every frame starts with 0xF8.
_DECODERS: dict[int, tuple[int, Callable[[bytes], Frame]]] = {
    MAGIC[1]: (FRAME_LEN, decode_beacon),
    INPUT_MAGIC[1]: (INPUT_FRAME_LEN, decode_input_frame),
}


class FrameParser:
    """Split a received byte stream into frames and junk.

    Bytes are held back only while they could still be the start of a frame; a
    candidate that fails the checks gives up its first byte as junk and the search
    resumes at the next byte, so a corrupted frame cannot hide the one after it.
    """

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes, t: float) -> list[Event]:
        """Add received bytes.

        :param data: Bytes just read (may be empty).
        :param t: Monotonic time they were read.
        :returns: The frames and junk they completed, in stream order.
        """
        self._buf += data
        events: list[Event] = []
        junk = bytearray()
        while self._buf:
            start = self._buf.find(MAGIC[0])
            if start < 0:
                junk += self._buf
                self._buf.clear()
                break
            junk += self._buf[:start]
            del self._buf[:start]
            if len(self._buf) < 2:
                break  # a lone 0xF8 may start the next frame
            kind = _DECODERS.get(self._buf[1])
            if kind is None:
                junk.append(self._buf[0])
                del self._buf[0]
                continue
            length, decode = kind
            if len(self._buf) < length:
                break
            try:
                frame = decode(bytes(self._buf[:length]))
            except ValueError:
                junk.append(self._buf[0])
                del self._buf[0]
                continue
            if junk:
                events.append(JunkEvent(t, bytes(junk)))
                junk = bytearray()
            events.append(FrameEvent(t, frame))
            del self._buf[:length]
        if junk:
            events.append(JunkEvent(t, bytes(junk)))
        return events


@dataclass(frozen=True)
class Note:
    """Something worth logging: ``level`` is a loguru level name."""

    level: str
    text: str


@dataclass
class MonitorStats:
    """Running totals; :meth:`update` returns a :class:`Note` per notable event."""

    frames: int = 0
    missed: int = 0
    resets: int = 0
    silences: int = 0
    #: Input changes seen in change frames (one per input).
    input_changes: int = 0
    #: Input changes the board counted but no change frame showed.
    missed_changes: int = 0
    #: Times the board started reporting failed input reads.
    read_faults: int = 0
    #: Junk bytes before the first frame (the monitor may start mid-frame).
    leadin_bytes: int = 0
    junk_bytes: int = 0
    #: Junk bursts: runs of junk with no frame in between (one warning each).
    junk_events: int = 0
    first_t: float | None = None
    last_t: float | None = None
    last: Frame | None = None
    intervals_s: list[float] = field(default_factory=list)
    _burst_bytes: int = field(default=0, repr=False)
    _burst_chunks: int = field(default=0, repr=False)
    _burst_t0: float = field(default=0.0, repr=False)

    def update(self, ev: Event) -> list[Note]:
        """Account for one event.

        :param ev: Parser output.
        :returns: Notes to log: WARNING for missed frames or changes, resets,
            silences, read faults and junk; INFO for input changes and boots. Empty
            for an ordinary beacon or heartbeat.
        """
        if isinstance(ev, JunkEvent):
            if self.frames == 0:
                self.leadin_bytes += len(ev.data)
                return []
            self.junk_bytes += len(ev.data)
            self._burst_bytes += len(ev.data)
            self._burst_chunks += 1
            if self._burst_chunks > 1:
                return []  # same burst: summed up when the next frame arrives
            self.junk_events += 1
            self._burst_t0 = ev.t
            return [Note("WARNING", f"junk {len(ev.data)} byte(s): {_hex(ev.data)}")]
        notes: list[Note] = []
        if self._burst_chunks > 1:
            notes.append(
                Note(
                    "WARNING",
                    f"junk burst ended: {self._burst_bytes} byte(s)"
                    f" over {ev.t - self._burst_t0:.1f} s",
                )
            )
        self._burst_bytes = self._burst_chunks = 0
        b = ev.frame
        reset = False
        if self.last is not None and self.last_t is not None:
            dt = ev.t - self.last_t
            if b.seq <= self.last.seq:
                reset = True
                self.resets += 1
                notes.append(
                    Note(
                        "WARNING",
                        f"board reset: seq {self.last.seq} -> {b.seq}, reset reason"
                        f" {b.reset_reason}:{reset_reason_name(b.reset_reason)},"
                        f" uptime {b.uptime_ms} ms, {dt:.1f} s since the last frame",
                    )
                )
            else:
                self.intervals_s.append(dt)
                if b.seq > self.last.seq + 1:
                    lost = b.seq - self.last.seq - 1
                    self.missed += lost
                    notes.append(
                        Note("WARNING", f"missed {lost} frame(s): seq {self.last.seq} -> {b.seq}")
                    )
            if dt > 2 * b.period_ms / 1000 + SILENCE_MARGIN_S:
                self.silences += 1
                notes.append(
                    Note(
                        "WARNING",
                        f"silence: {dt:.2f} s without a frame (period {b.period_ms} ms)",
                    )
                )
        if isinstance(b, InputFrame):
            prev = self.last if isinstance(self.last, InputFrame) and not reset else None
            notes += self._input_notes(b, prev)
        if self.first_t is None:
            self.first_t = ev.t
        self.frames += 1
        self.last, self.last_t = b, ev.t
        return notes

    def _input_notes(self, f: InputFrame, prev: InputFrame | None) -> list[Note]:
        """Changes, missed changes and read faults for one input frame.

        :param f: The new frame.
        :param prev: The previous input frame of the same boot, if any.
        :returns: Notes to log.
        """
        notes: list[Note] = []
        if f.reason_name == "boot" or prev is None:
            notes.append(
                Note(
                    "INFO",
                    f"inputs ({f.reason_name}): active {_inputs_text(f.active)},"
                    f" {f.change_count} change(s) since boot",
                )
            )
        if f.reason_name == "change":
            self.input_changes += f.changed.bit_count()
            edges = ", ".join(
                f"X{i + 1} {'on' if f.active >> i & 1 else 'off'}"
                for i in range(8)
                if f.changed >> i & 1
            )
            notes.append(Note("INFO", f"input change at {f.uptime_ms} ms: {edges}"))
        if prev is not None:
            shown = f.changed.bit_count() if f.reason_name == "change" else 0
            unseen = f.change_count - prev.change_count - shown
            expected = prev.active ^ (f.changed if f.reason_name == "change" else 0)
            if unseen > 0 or f.active != expected:
                lost = max(unseen, (f.active ^ expected).bit_count())
                self.missed_changes += lost
                notes.append(
                    Note(
                        "WARNING",
                        f"missed {lost} input change(s): active {_inputs_text(expected)}"
                        f" expected, {_inputs_text(f.active)} reported",
                    )
                )
        was_failing = prev is not None and prev.flags & FLAG_READ_FAILED
        if f.flags & FLAG_READ_FAILED and not was_failing:
            self.read_faults += 1
            notes.append(
                Note("WARNING", f"board reports failed input reads ({f.read_errors} so far)")
            )
        elif was_failing and not f.flags & FLAG_READ_FAILED:
            notes.append(Note("INFO", f"input reads recovered ({f.read_errors} failed)"))
        if f.flags & FLAG_RELAY_OFF_NACK and (prev is None or not prev.flags & FLAG_RELAY_OFF_NACK):
            notes.append(Note("WARNING", "board reports the boot relay all-off write failed"))
        return notes

    @property
    def clean(self) -> bool:
        """True if frames arrived and none, nor any input change, was missed or
        corrupted, and the board reported no input read fault."""
        return (
            self.frames > 0
            and self.missed == 0
            and self.junk_bytes == 0
            and self.missed_changes == 0
            and self.read_faults == 0
        )

    def to_dict(self) -> dict[str, Any]:
        """Summary as JSON-ready values."""
        iv = self.intervals_s
        return {
            "frames": self.frames,
            "missed": self.missed,
            "input_changes": self.input_changes,
            "missed_changes": self.missed_changes,
            "read_faults": self.read_faults,
            "resets": self.resets,
            "silences": self.silences,
            "junk_bytes": self.junk_bytes,
            "junk_events": self.junk_events,
            "leadin_bytes": self.leadin_bytes,
            "interval_ms": (
                {
                    "min": round(min(iv) * 1000, 1),
                    "max": round(max(iv) * 1000, 1),
                    "mean": round(sum(iv) / len(iv) * 1000, 1),
                }
                if iv
                else None
            ),
            "last": None
            if self.last is None
            else {"kind": type(self.last).__name__, **self.last.__dict__},
            "clean": self.clean,
        }

    def summary_line(self) -> str:
        """One-line summary for the console."""
        d = self.to_dict()
        iv = d["interval_ms"]
        ivs = f" interval_ms min={iv['min']} max={iv['max']} mean={iv['mean']}" if iv else ""
        last = f" last: {self.last.describe()}" if self.last else ""
        inputs = (
            f" input_changes={self.input_changes} missed_changes={self.missed_changes}"
            f" read_faults={self.read_faults}"
            if isinstance(self.last, InputFrame)
            else ""
        )
        return (
            f"frames={d['frames']} missed={d['missed']} resets={d['resets']}"
            f" silences={d['silences']} junk_bytes={d['junk_bytes']}{inputs}{ivs}{last}"
        )


def _hex(data: bytes, limit: int = 32) -> str:
    text = data[:limit].hex(" ")
    return text + (f" ... (+{len(data) - limit})" if len(data) > limit else "")


class SerialLike(Protocol):
    """The subset of :class:`serial.Serial` the monitor uses (it never writes)."""

    def read(self, size: int = 1) -> bytes:
        """Read up to ``size`` bytes (returns early on the read timeout)."""
        ...


def run_monitor(
    ser: SerialLike,
    *,
    duration_s: float | None,
    summary_every_s: float = 60.0,
    on_summary: Callable[[MonitorStats], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> MonitorStats:
    """Listen until ``duration_s`` has passed (forever if None) or Ctrl-C.

    Each frame is logged at DEBUG, each note at its level, and a summary at INFO
    every ``summary_every_s``.

    :param ser: Open serial port (read only).
    :param duration_s: How long to listen, in seconds; None for no limit.
    :param summary_every_s: Interval between summaries, in seconds.
    :param on_summary: Called with the stats at every summary (e.g. to save them).
    :param clock: Monotonic clock (injectable for tests).
    :returns: The final stats.
    """
    parser = FrameParser()
    stats = MonitorStats()
    t0 = clock()
    next_summary = t0 + summary_every_s
    try:
        while duration_s is None or clock() - t0 < duration_s:
            data = ser.read(256)
            now = clock()
            for ev in parser.feed(data, now):
                prev_t = stats.last_t
                notes = stats.update(ev)
                if isinstance(ev, FrameEvent):
                    dt = "" if prev_t is None else f" dt_ms={(ev.t - prev_t) * 1000:.1f}"
                    logger.debug("{}{}", ev.frame.describe(), dt)
                for note in notes:
                    logger.log(note.level, note.text)
            if now >= next_summary:
                next_summary = now + summary_every_s
                logger.info(stats.summary_line())
                if on_summary is not None:
                    on_summary(stats)
    except KeyboardInterrupt:
        logger.info("stopped by Ctrl-C")
    return stats


def write_summary(stats: MonitorStats, path: Path, *, port: str, baud: int, fmt: str) -> None:
    """Save the stats as JSON (overwritten at every summary, so a killed run keeps data).

    :param stats: Current stats.
    :param path: Output file.
    :param port: Serial device listened on.
    :param baud: Line speed.
    :param fmt: Line format.
    """
    doc = {"port": port, "baud": baud, "format": fmt, **stats.to_dict()}
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")


def open_port(device: str, baud: int, fmt: str) -> Any:
    """Open the USB-RS485 adapter for listening.

    :param device: Serial device, e.g. ``COM3``.
    :param baud: Line speed.
    :param fmt: ``8N1`` or ``8E1``.
    :returns: An open :class:`serial.Serial`.
    :raises ValueError: On an unknown format.
    """
    from ro_tools import rs485_echo

    ser = rs485_echo.open_port(device, baud, fmt)
    ser.timeout = READ_TIMEOUT_S
    return ser
