"""Transports for the simulated sensor node: Modbus-TCP and Modbus-RTU serial."""

from __future__ import annotations

import socket
import socketserver
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, Self

from loguru import logger

from ro_tools.generated.registers import SERIAL_BAUD, SERIAL_PARITY, SERIAL_STOP_BITS, UNIT_ID
from ro_tools.sim.frames import (
    FrameError,
    build_mbap,
    build_rtu,
    parse_mbap_header,
    parse_rtu,
    split_rtu_requests,
)
from ro_tools.sim.register_bank import RegisterBank

if TYPE_CHECKING:
    import serial


class Responder:
    """Sits between a transport and the bank: unit filtering and fault injection."""

    def __init__(self, bank: RegisterBank, unit_id: int = UNIT_ID) -> None:
        """Create a responder.

        :param bank: Register bank that answers requests. Its ``device_id`` is set
            to ``unit_id``.
        :param unit_id: The only unit id this responder answers.
        """
        self.bank = bank
        self.unit_id = unit_id
        bank.set_device_id(unit_id)
        self.drop_responses = False
        self.delay_s = 0.0
        self.request_count = 0
        self._count_lock = threading.Lock()

    def respond(self, unit: int, pdu: bytes) -> bytes | None:
        """Answer one request.

        :param unit: Unit id from the frame.
        :param pdu: Request PDU.
        :returns: Response PDU, or None when nothing must be sent (other unit,
            a request whose function code has the 0x80 bit set, or responses
            are being dropped).
        """
        if unit != self.unit_id:
            return None
        if pdu and pdu[0] & 0x80:
            # On a 2-wire serial adapter the simulator hears its own exception
            # responses echoed back; answering them would loop.
            logger.debug("ignoring function code 0x{:02X} (exception bit set)", pdu[0])
            return None
        with self._count_lock:
            self.request_count += 1
            count = self.request_count
        if self.drop_responses:
            logger.debug("dropping response to request {}", count)
            return None
        if self.delay_s > 0:
            time.sleep(self.delay_s)
        resp = self.bank.handle_pdu(pdu)
        if resp[0] & 0x80:
            logger.warning(
                "request function {} answered with exception {}: {}",
                pdu[0] if pdu else "none",
                resp[1],
                self.bank.last_rejection,
            )
        return resp


class SupportsRespond(Protocol):
    """Anything a transport can ask to answer one request (a node or a whole bus)."""

    def respond(self, unit: int, pdu: bytes) -> bytes | None:
        """Answer one request, or return None when nothing must be sent."""
        ...


def _read_exact(rfile, size: int) -> bytes | None:
    data = rfile.read(size)
    return data if len(data) == size else None


class _Handler(socketserver.StreamRequestHandler):
    def setup(self) -> None:
        super().setup()
        self.server.track(self.request)  # type: ignore[attr-defined]

    def finish(self) -> None:
        self.server.untrack(self.request)  # type: ignore[attr-defined]
        super().finish()

    def handle(self) -> None:
        responder: SupportsRespond = self.server.responder  # type: ignore[attr-defined]
        try:
            while True:
                header = _read_exact(self.rfile, 7)
                if header is None:
                    return
                try:
                    transaction, length, unit = parse_mbap_header(header)
                except FrameError as exc:
                    logger.debug("closing connection: {}", exc)
                    return
                pdu = _read_exact(self.rfile, length - 1)
                if pdu is None:
                    return
                resp = responder.respond(unit, pdu)
                if resp is not None:
                    self.wfile.write(build_mbap(transaction, unit, resp))
                    self.wfile.flush()
        except OSError as exc:
            logger.debug("connection ended: {}", exc)


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int], responder: SupportsRespond) -> None:
        super().__init__(address, _Handler)
        self.responder = responder
        self._clients: set[socket.socket] = set()
        self._clients_lock = threading.Lock()

    def track(self, sock: socket.socket) -> None:
        with self._clients_lock:
            self._clients.add(sock)

    def untrack(self, sock: socket.socket) -> None:
        with self._clients_lock:
            self._clients.discard(sock)

    def close_clients(self) -> None:
        with self._clients_lock:
            clients = list(self._clients)
        for sock in clients:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass


class TcpSimServer:
    """Threaded Modbus-TCP server bound at construction."""

    def __init__(self, responder: SupportsRespond, host: str = "127.0.0.1", port: int = 0) -> None:
        """Bind a listening socket.

        :param responder: Responder that answers requests.
        :param host: Interface to bind.
        :param port: Port to bind; 0 picks a free port.
        """
        self._server = _Server((host, port), responder)
        self._thread: threading.Thread | None = None
        self.address: tuple[str, int] = self._server.server_address[:2]

    def start(self) -> None:
        """Serve in a daemon thread."""
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop serving and release the port."""
        if self._thread is not None:
            self._server.shutdown()
            self._thread.join()
            self._thread = None
        self._server.server_close()
        self._server.close_clients()

    def __enter__(self) -> Self:
        """Start the server."""
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        """Stop the server."""
        self.stop()


class SerialLike(Protocol):
    """The part of a serial port the RTU loop uses."""

    def read(self, size: int = 1) -> bytes:
        """Read up to ``size`` bytes; b"" on timeout."""
        ...

    def write(self, data: bytes) -> int | None:
        """Write ``data``."""
        ...


@dataclass
class RtuStats:
    """Counters kept by :func:`serve_rtu_on` (evidence of what the PC end saw).

    The loop thread increments the counters; another thread may read them for a
    summary (plain int reads, no lock needed for a display-only figure).
    """

    #: Idle-gap bursts received (including bursts that were only an echo).
    bursts: int = 0
    #: Frames with a valid CRC handed to the responder.
    frames_dispatched: int = 0
    #: Frames discarded by :func:`~ro_tools.sim.frames.parse_rtu` (bad CRC, too short).
    bad_frames: int = 0
    #: Bursts that began with the echo of our own last transmission.
    echo_stripped_bursts: int = 0
    #: Response frames written.
    responses_sent: int = 0
    #: Dispatched frames the responder did not answer (other unit, dropped, exception bit).
    silent: int = 0

    def summary(self) -> str:
        """Format the one-line summary printed by ``ro-tools sim --stats``.

        :returns: ``rtu: requests=<n> responses=<n> bad_frames=<n> echo_stripped=<n>
            silent=<n>``.
        """
        return (
            f"rtu: requests={self.frames_dispatched} responses={self.responses_sent}"
            f" bad_frames={self.bad_frames} echo_stripped={self.echo_stripped_bursts}"
            f" silent={self.silent}"
        )


def serve_rtu_on(
    responder: SupportsRespond,
    port: SerialLike,
    stop: threading.Event,
    *,
    stats: RtuStats | None = None,
) -> None:
    """Run the RTU loop on an open port until ``stop`` is set.

    Bytes are grouped into a burst by an idle gap (a read timeout with bytes
    buffered). A burst is split into frames with
    :func:`~ro_tools.sim.frames.split_rtu_requests`, so closely spaced frames
    are each answered. Frames with a bad CRC are discarded silently.

    A 2-wire adapter may echo what is transmitted. The frames written since
    the last burst are remembered; a burst that begins with exactly those
    bytes has them stripped before dispatch. The memory is cleared by the
    next burst whether or not it matched, so a genuine later request that
    looks identical is only ever dropped once per transmission.

    :param responder: Responder that answers requests (a node or a bus).
    :param port: Open port with a short read timeout.
    :param stop: Set to end the loop.
    :param stats: Optional counters to update; the loop behaves the same without them.
    """
    if stats is None:
        stats = RtuStats()
    buf = bytearray()
    sent = bytearray()
    while not stop.is_set():
        chunk = port.read(1)
        if chunk:
            buf += chunk
            if len(buf) > 256:
                buf.clear()
            continue
        if not buf:
            continue
        burst, buf = bytes(buf), bytearray()
        stats.bursts += 1
        if sent and burst.startswith(sent):
            logger.debug("stripping {} echoed byte(s)", len(sent))
            burst = burst[len(sent) :]
            stats.echo_stripped_bursts += 1
        sent.clear()
        for frame in split_rtu_requests(burst):
            try:
                unit, pdu = parse_rtu(frame)
            except FrameError as exc:
                logger.debug("discarding frame: {}", exc)
                stats.bad_frames += 1
                continue
            stats.frames_dispatched += 1
            resp = responder.respond(unit, pdu)
            if resp is None:
                stats.silent += 1
                continue
            out = build_rtu(unit, resp)
            port.write(out)
            sent += out
            stats.responses_sent += 1


def open_serial_port(
    device: str,
    *,
    baud: int = SERIAL_BAUD,
    parity: str = SERIAL_PARITY,
    stop_bits: int = SERIAL_STOP_BITS,
) -> serial.Serial:
    """Open a serial device for :func:`serve_rtu_on` (8 data bits).

    The 20 ms read timeout is the idle-gap detector: longer than the 3.5
    character gap at 19200 baud, far shorter than the 1 s poll period.

    :param device: Serial device name, e.g. ``COM5``.
    :param baud: Baud rate.
    :param parity: Parity letter.
    :param stop_bits: Stop bits.
    :returns: The open port; the caller closes it.
    :raises serial.SerialException: If the device cannot be opened.
    """
    import serial

    return serial.Serial(
        device, baudrate=baud, bytesize=8, parity=parity, stopbits=stop_bits, timeout=0.02
    )
