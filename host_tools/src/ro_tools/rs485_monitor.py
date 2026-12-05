"""Passive RS485 monitor for the HKL-EA8 bring-up probe's beacon.

The probe (``firmware/hkl_ea8_bringup``) sends one beacon frame on the RS485 port
every ``period_ms`` (default 1000 ms at 19200 8E1) while no ``rs485`` test runs. This
module listens on the PC's USB-RS485 adapter, never transmits, and reports:

- every beacon (sequence number, board uptime, free heap, reset reason);
- **missed** beacons (a jump in the sequence number);
- board **resets** (the sequence number restarts);
- **silences** (no beacon for more than two periods plus :data:`SILENCE_MARGIN_S`);
- **junk**: bytes that are not part of a valid beacon, such as the ``0x00`` the
  transceiver drives onto the bus during a board reset (one warning per burst, and
  a total when the next beacon arrives).

It runs happily in the background while other probe commands are used on the
console, so link problems show up while the board is being exercised.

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
class BeaconEvent:
    """A valid beacon, received at monotonic time ``t``."""

    t: float
    beacon: Beacon


@dataclass(frozen=True)
class JunkEvent:
    """Bytes that are not part of a valid beacon, received at monotonic time ``t``."""

    t: float
    data: bytes


Event = BeaconEvent | JunkEvent


class BeaconParser:
    """Split a received byte stream into beacons and junk.

    Bytes are held back only while they could still be the start of a beacon; a
    candidate that fails the checks gives up its first byte as junk and the search
    resumes at the next byte, so a corrupted beacon cannot hide the one after it.
    """

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes, t: float) -> list[Event]:
        """Add received bytes.

        :param data: Bytes just read (may be empty).
        :param t: Monotonic time they were read.
        :returns: The beacons and junk they completed, in stream order.
        """
        self._buf += data
        events: list[Event] = []
        junk = bytearray()
        while self._buf:
            start = self._buf.find(MAGIC)
            if start < 0:
                # Keep a trailing first magic byte: it may start the next beacon.
                keep = 1 if self._buf[-1] == MAGIC[0] else 0
                junk += self._buf[: len(self._buf) - keep]
                del self._buf[: len(self._buf) - keep]
                break
            junk += self._buf[:start]
            del self._buf[:start]
            if len(self._buf) < FRAME_LEN:
                break
            try:
                beacon = decode_beacon(bytes(self._buf[:FRAME_LEN]))
            except ValueError:
                junk.append(self._buf[0])
                del self._buf[0]
                continue
            if junk:
                events.append(JunkEvent(t, bytes(junk)))
                junk = bytearray()
            events.append(BeaconEvent(t, beacon))
            del self._buf[:FRAME_LEN]
        if junk:
            events.append(JunkEvent(t, bytes(junk)))
        return events


@dataclass
class MonitorStats:
    """Running totals; :meth:`update` returns a message for each notable event."""

    beacons: int = 0
    missed: int = 0
    resets: int = 0
    silences: int = 0
    #: Junk bytes before the first beacon (the monitor may start mid-frame).
    leadin_bytes: int = 0
    junk_bytes: int = 0
    #: Junk bursts: runs of junk with no beacon in between (one warning each).
    junk_events: int = 0
    first_t: float | None = None
    last_t: float | None = None
    last: Beacon | None = None
    intervals_s: list[float] = field(default_factory=list)
    _burst_bytes: int = field(default=0, repr=False)
    _burst_chunks: int = field(default=0, repr=False)
    _burst_t0: float = field(default=0.0, repr=False)

    def update(self, ev: Event) -> list[str]:
        """Account for one event.

        :param ev: Parser output.
        :returns: Warnings to log (missed beacons, reset, silence, junk); empty for
            an ordinary beacon.
        """
        if isinstance(ev, JunkEvent):
            if self.beacons == 0:
                self.leadin_bytes += len(ev.data)
                return []
            self.junk_bytes += len(ev.data)
            self._burst_bytes += len(ev.data)
            self._burst_chunks += 1
            if self._burst_chunks > 1:
                return []  # same burst: summed up when the next beacon arrives
            self.junk_events += 1
            self._burst_t0 = ev.t
            return [f"junk {len(ev.data)} byte(s): {_hex(ev.data)}"]
        notes: list[str] = []
        if self._burst_chunks > 1:
            notes.append(
                f"junk burst ended: {self._burst_bytes} byte(s) over {ev.t - self._burst_t0:.1f} s"
            )
        self._burst_bytes = self._burst_chunks = 0
        b = ev.beacon
        if self.last is not None and self.last_t is not None:
            dt = ev.t - self.last_t
            if b.seq <= self.last.seq:
                self.resets += 1
                notes.append(
                    f"board reset: seq {self.last.seq} -> {b.seq}, reset reason"
                    f" {b.reset_reason}:{reset_reason_name(b.reset_reason)},"
                    f" uptime {b.uptime_ms} ms, {dt:.1f} s since the last beacon"
                )
            else:
                self.intervals_s.append(dt)
                if b.seq > self.last.seq + 1:
                    lost = b.seq - self.last.seq - 1
                    self.missed += lost
                    notes.append(f"missed {lost} beacon(s): seq {self.last.seq} -> {b.seq}")
            if dt > 2 * b.period_ms / 1000 + SILENCE_MARGIN_S:
                self.silences += 1
                notes.append(f"silence: {dt:.2f} s without a beacon (period {b.period_ms} ms)")
        if self.first_t is None:
            self.first_t = ev.t
        self.beacons += 1
        self.last, self.last_t = b, ev.t
        return notes

    @property
    def clean(self) -> bool:
        """True if beacons arrived and none were missed or corrupted."""
        return self.beacons > 0 and self.missed == 0 and self.junk_bytes == 0

    def to_dict(self) -> dict[str, Any]:
        """Summary as JSON-ready values."""
        iv = self.intervals_s
        return {
            "beacons": self.beacons,
            "missed": self.missed,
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
            "last": None if self.last is None else self.last.__dict__,
            "clean": self.clean,
        }

    def summary_line(self) -> str:
        """One-line summary for the console."""
        d = self.to_dict()
        iv = d["interval_ms"]
        ivs = f" interval_ms min={iv['min']} max={iv['max']} mean={iv['mean']}" if iv else ""
        last = (
            f" last seq={self.last.seq} uptime={self.last.uptime_ms / 1000:.0f}s"
            f" heap={self.last.free_heap}"
            if self.last
            else ""
        )
        return (
            f"beacons={d['beacons']} missed={d['missed']} resets={d['resets']}"
            f" silences={d['silences']} junk_bytes={d['junk_bytes']}{ivs}{last}"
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

    Each beacon is logged at DEBUG, each notable event at WARNING, and a summary at
    INFO every ``summary_every_s``.

    :param ser: Open serial port (read only).
    :param duration_s: How long to listen, in seconds; None for no limit.
    :param summary_every_s: Interval between summaries, in seconds.
    :param on_summary: Called with the stats at every summary (e.g. to save them).
    :param clock: Monotonic clock (injectable for tests).
    :returns: The final stats.
    """
    parser = BeaconParser()
    stats = MonitorStats()
    t0 = clock()
    next_summary = t0 + summary_every_s
    try:
        while duration_s is None or clock() - t0 < duration_s:
            data = ser.read(256)
            now = clock()
            for ev in parser.feed(data, now):
                prev_t = stats.last_t
                for note in stats.update(ev):
                    logger.warning(note)
                if isinstance(ev, BeaconEvent):
                    b = ev.beacon
                    dt = "" if prev_t is None else f" dt_ms={(ev.t - prev_t) * 1000:.1f}"
                    logger.debug(
                        "beacon seq={} uptime_ms={} heap={} reset_reason={} period_ms={}{}",
                        b.seq,
                        b.uptime_ms,
                        b.free_heap,
                        b.reset_reason,
                        b.period_ms,
                        dt,
                    )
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
