"""Capture and parse the bring-up probe output.

Boards: the sensor node (``firmware/bringup``, CH343 "COM" port), the archived
Waveshare main-controller board
(``archive/waveshare-esp32-s3-eth-8di-8ro/firmware/controller_bringup``,
native USB CDC), and the HKL-EA8 main controller (ADR-0014; classic ESP32, CH340
port; pre-erase backup only, no probe yet). Both probes print the same
``PROBE <section>.<key>=<value>`` grammar.

Two modes:

* **pre-erase**: run a fixed set of *read-only* ``esptool`` / ``espefuse`` commands
  against the board (still holding its factory firmware) and save their output. For
  the controllers this includes a full 16 MB ``read-flash`` backup of the shipped
  image, with a ``.sha256`` file beside it. A hard allowlist refuses every write, erase, burn or RAM-load command.
* **capture**: read the probe's serial output until ``PROBE report.end`` (or a
  timeout), save the raw log and a JSON file of the parsed ``PROBE`` key/values.

The parser records raw evidence only; it draws no conclusion about the board.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from loguru import logger

#: Repository ``logs/`` directory (anchored to the repo, not the working directory).
DEFAULT_LOG_DIR: Path = Path(__file__).resolve().parents[3] / "logs"
#: Probe console baud rate (UART0, CH343 "COM" port).
BAUD = 115200
#: Key whose appearance ends a capture.
END_KEY = "report.end"

#: Read-only esptool v5 sub-commands. Nothing else may be run.
ESPTOOL_ALLOWED: frozenset[str] = frozenset(
    {
        "chip-id",
        "read-mac",
        "flash-id",
        "get-security-info",
        "read-flash-sfdp",
        "read-flash-status",
        # read-only: copies flash to a host file (controller factory-image backup)
        "read-flash",
        "version",
    }
)
#: Read-only espefuse v5 sub-commands. Nothing else may be run.
ESPEFUSE_ALLOWED: frozenset[str] = frozenset({"summary", "dump", "check-error"})
_ALLOWED: dict[str, frozenset[str]] = {"esptool": ESPTOOL_ALLOWED, "espefuse": ESPEFUSE_ALLOWED}
#: esptool v5 ``--after`` values that may be passed (espefuse has no ``--after``).
#: ``no-reset`` keeps the chip in the ROM bootloader between commands.
AFTER_ALLOWED: frozenset[str] = frozenset({"no-reset", "hard-reset"})
#: esptool/espefuse ``--chip`` values that may be passed: the sensor node and the archived
#: Waveshare controller (ESP32-S3), and the HKL-EA8 controller (classic ESP32).
CHIPS_ALLOWED: frozenset[str] = frozenset({"esp32s3", "esp32"})
#: Substrings that are refused anywhere in an argument list (defence in depth).
_FORBIDDEN_FRAGMENTS: tuple[str, ...] = (
    "write",
    "erase",
    "burn",
    "load-ram",
    "load_ram",
    "do-not-confirm",
    "do_not_confirm",
)

#: The fixed pre-erase plan: (tool, sub-command, extra arguments).
PRE_ERASE_PLAN: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("esptool", "version", ()),
    ("esptool", "chip-id", ()),
    ("esptool", "read-mac", ()),
    ("esptool", "flash-id", ()),
    ("esptool", "read-flash-status", ()),
    ("esptool", "get-security-info", ()),
    # esptool v5 reads 1-4 SFDP bytes per call: SFDP header (0x00-0x07) and
    # the first parameter header (0x08-0x0F).
    ("esptool", "read-flash-sfdp", ("0", "4")),
    ("esptool", "read-flash-sfdp", ("4", "4")),
    ("esptool", "read-flash-sfdp", ("8", "4")),
    ("esptool", "read-flash-sfdp", ("12", "4")),
    ("espefuse", "summary", ()),
)

#: Archived Waveshare controller module flash size (ESP32-S3-WROOM-1U-N16R8, vendor data).
#: The pre-erase plan below is ESP32-S3 only; it cannot back up the HKL-EA8 (ADR-0014).
CONTROLLER_FLASH_SIZE = 0x1000000
#: HKL-EA8 module flash size: 16 MB, measured by ``esptool flash-id`` on 2026-12-03
#: (manufacturer 0x20, device 0x4018; ``hardware/main-controller/reference/README.md``).
HKL_EA8_FLASH_SIZE = 0x1000000
#: Subprocess timeout for ordinary commands, in seconds.
COMMAND_TIMEOUT_S = 120.0
#: Subprocess timeout for ``read-flash`` (16 MB; slow on a UART bridge), in seconds.
READ_FLASH_TIMEOUT_S = 3600.0

_PROBE_RE = re.compile(
    r"(?:^|[\s>])PROBE (?P<key>[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+)=(?P<value>.*)$"
)
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class ForbiddenCommandError(ValueError):
    """Raised when a command is not on the read-only allowlist."""


def normalize_subcommand(name: str) -> str:
    """Normalize an esptool/espefuse sub-command name (v4 underscores to v5 hyphens).

    :param name: Sub-command as typed.
    :returns: Lower-case, hyphenated name.
    """
    return name.strip().lower().replace("_", "-")


def check_command(tool: str, subcommand: str, args: Sequence[str] = ()) -> None:
    """Refuse anything that is not an allowlisted read-only command.

    :param tool: ``"esptool"`` or ``"espefuse"``.
    :param subcommand: Sub-command name (either spelling).
    :param args: Extra arguments after the sub-command.
    :raises ForbiddenCommandError: If the tool, sub-command or any argument is not allowed.
    """
    allowed = _ALLOWED.get(tool)
    if allowed is None:
        raise ForbiddenCommandError(f"tool not allowed: {tool!r}")
    sub = normalize_subcommand(subcommand)
    if sub not in allowed:
        raise ForbiddenCommandError(f"{tool} {subcommand!r} is not a permitted read-only command")
    for token in (subcommand, *args):
        low = token.lower()
        for frag in _FORBIDDEN_FRAGMENTS:
            if frag in low:
                raise ForbiddenCommandError(f"argument {token!r} contains forbidden {frag!r}")


def build_command(
    tool: str,
    port: str,
    subcommand: str,
    args: Sequence[str] = (),
    executable: str | None = None,
    after: str | None = None,
    chip: str = "esp32s3",
) -> list[str]:
    """Build an argument vector for an allowlisted command.

    :param tool: ``"esptool"`` or ``"espefuse"``.
    :param port: Serial port, e.g. ``COM5``.
    :param subcommand: Sub-command name.
    :param args: Extra arguments.
    :param executable: Executable path; defaults to ``tool``.
    :param after: esptool ``--after`` value from :data:`AFTER_ALLOWED`, or ``None``
        for esptool's default.
    :param chip: ``--chip`` value from :data:`CHIPS_ALLOWED`.
    :returns: Argument vector for :func:`subprocess.run`.
    :raises ForbiddenCommandError: If the command, the ``--after`` value or the chip is
        not allowed.
    """
    check_command(tool, subcommand, args)
    if chip not in CHIPS_ALLOWED:
        raise ForbiddenCommandError(f"--chip {chip!r} not allowed")
    sub = normalize_subcommand(subcommand)
    exe = executable or tool
    if after is not None and (tool != "esptool" or sub == "version" or after not in AFTER_ALLOWED):
        raise ForbiddenCommandError(f"--after {after!r} not allowed for {tool} {sub}")
    if sub == "version":
        return [exe, sub]
    options = ["--after", after] if after is not None else []
    return [exe, "--chip", chip, "--port", port, *options, sub, *args]


Runner = Callable[[list[str]], tuple[int, str]]


def command_timeout_s(argv: Sequence[str]) -> float:
    """Return the subprocess timeout for an argument vector.

    :param argv: Argument vector from :func:`build_command`.
    :returns: :data:`READ_FLASH_TIMEOUT_S` for ``read-flash``, else :data:`COMMAND_TIMEOUT_S`.
    """
    return READ_FLASH_TIMEOUT_S if "read-flash" in argv else COMMAND_TIMEOUT_S


def _subprocess_runner(argv: list[str]) -> tuple[int, str]:
    """Run a command and return its exit status and combined output.

    :param argv: Argument vector.
    :returns: ``(returncode, stdout+stderr)``.
    """
    proc = subprocess.run(
        argv, capture_output=True, text=True, timeout=command_timeout_s(argv), check=False
    )
    return proc.returncode, proc.stdout + proc.stderr


def timestamp() -> str:
    """Return a filename-safe local timestamp (no ``:``, which Windows forbids).

    :returns: ``YYYYmmdd-HHMMSS``.
    """
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def run_pre_erase(
    port: str,
    log_dir: Path = DEFAULT_LOG_DIR,
    runner: Runner | None = None,
    executables: dict[str, str] | None = None,
) -> Path:
    """Run the read-only pre-erase plan and save every command's output.

    :param port: Serial port of the board's "COM" (CH343) USB port.
    :param log_dir: Output directory.
    :param runner: Command runner (injected by tests); defaults to :mod:`subprocess`.
    :param executables: Optional ``{"esptool": path, "espefuse": path}`` overrides.
    :returns: Path of the written log.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    out = log_dir / f"bringup-preerase-{timestamp()}.log"
    _run_plan(port, PRE_ERASE_PLAN, out, runner, executables)
    return out


#: One plan step: (tool, sub-command, args) or (tool, sub-command, args, ``--after``).
PlanStep = tuple[str, str, tuple[str, ...]] | tuple[str, str, tuple[str, ...], str | None]


def controller_pre_erase_plan(
    bin_path: Path,
) -> tuple[tuple[str, str, tuple[str, ...], str | None], ...]:
    """Return the read-only pre-erase plan for the main-controller board.

    Every esptool step but the last runs with ``--after no-reset`` so the chip stays
    in the ROM bootloader and the native USB port is not re-enumerated mid-sequence.
    ``espefuse`` (which has no ``--after`` option) runs before the last esptool step;
    that last step, the full ``read-flash``, ends with ``--after hard-reset`` back
    into the app.

    :param bin_path: Host file for the full flash backup.
    :returns: ``(tool, sub-command, args, after)`` steps: identification, ``flash-id``,
        ``espefuse summary``, then a full :data:`CONTROLLER_FLASH_SIZE` ``read-flash``
        to ``bin_path``.
    """
    return (
        ("esptool", "version", (), None),
        ("esptool", "chip-id", (), "no-reset"),
        ("esptool", "read-mac", (), "no-reset"),
        ("esptool", "flash-id", (), "no-reset"),
        ("espefuse", "summary", (), None),
        (
            "esptool",
            "read-flash",
            ("0", hex(CONTROLLER_FLASH_SIZE), str(bin_path)),
            "hard-reset",
        ),
    )


def hkl_ea8_pre_erase_plan(
    bin_path: Path,
) -> tuple[tuple[str, str, tuple[str, ...], str | None], ...]:
    """Return the read-only pre-erase plan for the HKL-EA8 main controller (ADR-0014).

    The board is entered into the ROM bootloader by hand (hold ``DL``, press and release
    ``RES``, release ``DL``) with the DC input powered: USB gives it no power. Every
    esptool step runs with ``--after no-reset``, so the chip stays in the bootloader and
    the vendor firmware, which cycles the relays at start-up, is never restarted. The
    full ``read-flash`` runs straight after identification, before ``espefuse summary``,
    so the backup does not depend on what espefuse does to the chip afterwards.

    :param bin_path: Host file for the full flash backup.
    :returns: ``(tool, sub-command, args, after)`` steps.
    """
    return (
        ("esptool", "version", (), None),
        ("esptool", "chip-id", (), "no-reset"),
        ("esptool", "read-mac", (), "no-reset"),
        ("esptool", "flash-id", (), "no-reset"),
        ("esptool", "read-flash-status", (), "no-reset"),
        # No get-security-info: the classic ESP32 ROM does not implement it (bench
        # 2026-12-03, "FF00: Command not implemented"); espefuse summary covers it.
        (
            "esptool",
            "read-flash",
            ("0", hex(HKL_EA8_FLASH_SIZE), str(bin_path)),
            "no-reset",
        ),
        ("espefuse", "summary", (), None),
    )


def write_sha256(path: Path) -> Path:
    """Write ``<path>.sha256`` in ``sha256sum`` format and return its path.

    :param path: File to hash.
    :returns: Path of the written checksum file.
    """
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    sha_path = path.with_name(path.name + ".sha256")
    # newline="\n": sha256sum -c rejects a CRLF line (the file name would end in \r).
    sha_path.write_text(f"{digest.hexdigest()}  {path.name}\n", encoding="utf-8", newline="\n")
    return sha_path


def run_factory_backup(
    port: str,
    plan_for: Callable[[Path], Sequence[PlanStep]],
    *,
    chip: str,
    flash_size: int,
    prefix: str,
    log_dir: Path = DEFAULT_LOG_DIR,
    runner: Runner | None = None,
    executables: dict[str, str] | None = None,
) -> tuple[Path, Path, bool]:
    """Run a read-only pre-erase plan that includes a full factory-image backup.

    The backup counts as complete only if every step exited 0 and the image is exactly
    ``flash_size`` bytes; then ``<image>.sha256`` is written beside it. A failed or
    wrong-sized image is moved to ``<name>.bin.partial`` (never deleted) so it cannot be
    mistaken for the backup.

    :param port: Serial port.
    :param plan_for: Builds the plan from the image path.
    :param chip: ``--chip`` value from :data:`CHIPS_ALLOWED`.
    :param flash_size: Expected image size in bytes.
    :param prefix: File-name prefix: ``<prefix>-preerase-<ts>.log``,
        ``<prefix>-factory-<ts>.bin``.
    :param log_dir: Output directory (its path must not contain a forbidden fragment
        such as ``write`` or ``erase``: the backup path is an esptool argument).
    :param runner: Command runner (injected by tests); defaults to :mod:`subprocess`.
    :param executables: Optional ``{"esptool": path, "espefuse": path}`` overrides.
    :returns: ``(command log path, factory image path, backup complete)``.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    ts = timestamp()
    out = log_dir / f"{prefix}-preerase-{ts}.log"
    bin_path = log_dir / f"{prefix}-factory-{ts}.bin"
    plan = plan_for(bin_path)
    codes = _run_plan(port, plan, out, runner, executables, chip=chip)
    read_code = next(c for step, c in zip(plan, codes, strict=True) if step[1] == "read-flash")
    size = bin_path.stat().st_size if bin_path.is_file() else None
    image_ok = read_code == 0 and size == flash_size
    if not image_ok:
        logger.error(
            "factory backup INCOMPLETE (read-flash exit {}, {} of {} bytes): do NOT erase the board",
            read_code,
            size,
            flash_size,
        )
        if bin_path.exists():
            partial = bin_path.with_name(bin_path.name + ".partial")
            bin_path.rename(partial)
            logger.warning("moved incomplete image to {}", partial)
        return out, bin_path, False
    sha_path = write_sha256(bin_path)
    if any(codes):
        logger.error("a pre-erase step failed (see {}); backup image kept", out)
    else:
        logger.info("factory backup complete: {} ({} bytes), checksum {}", bin_path, size, sha_path)
    return out, bin_path, not any(codes)


def run_controller_pre_erase(
    port: str,
    log_dir: Path = DEFAULT_LOG_DIR,
    runner: Runner | None = None,
    executables: dict[str, str] | None = None,
) -> tuple[Path, Path, bool]:
    """Run the archived Waveshare controller's read-only pre-erase plan and backup.

    See :func:`run_factory_backup`; chip ``esp32s3``, files ``controller-*``.

    :param port: Serial port of the board's native USB port.
    :param log_dir: Output directory.
    :param runner: Command runner (injected by tests).
    :param executables: Optional executable overrides.
    :returns: ``(command log path, factory image path, backup complete)``.
    """
    return run_factory_backup(
        port,
        controller_pre_erase_plan,
        chip="esp32s3",
        flash_size=CONTROLLER_FLASH_SIZE,
        prefix="controller",
        log_dir=log_dir,
        runner=runner,
        executables=executables,
    )


def run_hkl_ea8_pre_erase(
    port: str,
    log_dir: Path = DEFAULT_LOG_DIR,
    runner: Runner | None = None,
    executables: dict[str, str] | None = None,
) -> tuple[Path, Path, bool]:
    """Run the HKL-EA8 controller's read-only pre-erase plan and factory backup.

    See :func:`hkl_ea8_pre_erase_plan` and :func:`run_factory_backup`; chip ``esp32``,
    files ``hkl-ea8-*``.

    :param port: Serial port of the board's CH340 (DC input powered, chip in download mode).
    :param log_dir: Output directory.
    :param runner: Command runner (injected by tests).
    :param executables: Optional executable overrides.
    :returns: ``(command log path, factory image path, backup complete)``.
    """
    return run_factory_backup(
        port,
        hkl_ea8_pre_erase_plan,
        chip="esp32",
        flash_size=HKL_EA8_FLASH_SIZE,
        prefix="hkl-ea8",
        log_dir=log_dir,
        runner=runner,
        executables=executables,
    )


def _run_plan(
    port: str,
    plan: Sequence[PlanStep],
    out: Path,
    runner: Runner | None,
    executables: dict[str, str] | None,
    chip: str = "esp32s3",
) -> list[int]:
    """Run every step of a read-only plan and write the combined output to ``out``.

    :param port: Serial port.
    :param plan: ``(tool, sub-command, args[, after])`` steps; each is allowlist-checked.
    :param out: Log file to write.
    :param runner: Command runner; defaults to :mod:`subprocess`.
    :param executables: Optional executable overrides.
    :param chip: ``--chip`` value from :data:`CHIPS_ALLOWED`.
    :returns: Exit code of each step, in plan order (``-1`` if it could not be run).
    """
    run = runner or _subprocess_runner
    exes = executables or {}
    chunks: list[str] = []
    codes: list[int] = []
    for step in plan:
        tool, sub, args = step[0], step[1], step[2]
        after = step[3] if len(step) > 3 else None
        exe = exes.get(tool) or shutil.which(tool) or tool
        argv = build_command(tool, port, sub, args, executable=exe, after=after, chip=chip)
        logger.info("running: {}", " ".join(argv))
        try:
            code, text = run(argv)
        except (OSError, subprocess.SubprocessError) as exc:
            code, text = -1, f"failed to run: {exc}\n"
        chunks.append(f"$ {' '.join(argv)}\n# exit {code}\n{text}\n")
        codes.append(code)
        if code != 0:
            logger.warning("{} {} exited {}", tool, sub, code)
    out.write_text("".join(chunks), encoding="utf-8")
    logger.info("wrote {}", out)
    return codes


@dataclass
class ProbeLog:
    """Parsed ``PROBE`` lines.

    Repeated keys (``report`` reruns, button events, walk events) keep every value in
    order; :meth:`last` gives the most recent one.
    """

    values: dict[str, list[str]] = field(default_factory=dict)

    def add(self, key: str, value: str) -> None:
        """Append one value.

        :param key: ``section.key``.
        :param value: Raw value text.
        """
        self.values.setdefault(key, []).append(value)

    def last(self, key: str) -> str | None:
        """Return the most recent value of a key.

        :param key: ``section.key``.
        :returns: Value, or ``None`` if never seen.
        """
        vals = self.values.get(key)
        return vals[-1] if vals else None

    @property
    def complete(self) -> bool:
        """True once at least one ``PROBE report.end`` was seen."""
        return END_KEY in self.values

    def to_json_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable summary.

        :returns: ``{"complete", "facts" (last value per key), "repeated" (keys seen
            more than once, all values)}``.
        """
        return {
            "complete": self.complete,
            "facts": {k: v[-1] for k, v in self.values.items()},
            "repeated": {k: v for k, v in self.values.items() if len(v) > 1},
        }


def parse_probe_line(line: str) -> tuple[str, str] | None:
    """Parse one ``PROBE <section>.<key>=<value>`` line.

    The value is everything after the first ``=``; ANSI codes and ``\\r`` are stripped.

    :param line: One line of console output.
    :returns: ``(key, value)`` or ``None`` if the line is not a probe line.
    """
    clean = _ANSI_RE.sub("", line).rstrip("\r\n")
    m = _PROBE_RE.search(clean)
    if m is None:
        return None
    return m.group("key"), m.group("value").rstrip()


def parse_probe_lines(lines: Iterable[str]) -> ProbeLog:
    """Parse many lines into a :class:`ProbeLog`.

    :param lines: Console output lines.
    :returns: Parsed log.
    """
    log = ProbeLog()
    for line in lines:
        parsed = parse_probe_line(line)
        if parsed is not None:
            log.add(*parsed)
    return log


def _reset_into_app(ser: Any) -> None:
    """Pulse EN through the CH343 auto-reset circuit with IO0 released.

    RTS asserted with DTR deasserted pulls EN low; DTR stays deasserted so GPIO0 is
    not held low and the chip boots the app, not the ROM download mode.

    Windows ``usbser.sys`` only sends an RTS change to the adapter when DTR is also
    written, so DTR is rewritten (still deasserted) after every RTS change, as
    esptool does.

    :param ser: Open :class:`serial.Serial`.
    """
    ser.dtr = False
    ser.rts = True
    ser.dtr = False
    time.sleep(0.1)
    ser.rts = False
    ser.dtr = False


def capture(
    port: str,
    log_dir: Path = DEFAULT_LOG_DIR,
    timeout_s: float = 120.0,
    reset: bool = True,
    request_report: bool = False,
    prefix: str = "bringup",
) -> tuple[Path, Path, ProbeLog]:
    """Read the probe's console until ``PROBE report.end`` or timeout and save it.

    :param port: Serial port: the sensor node's "COM" (CH343) port or the
        controller's native USB port.
    :param log_dir: Output directory.
    :param timeout_s: Give up after this many seconds.
    :param reset: Reset the board into the app on open (CH343 auto-reset lines; never
        for the controller, whose native USB port re-enumerates on reset).
    :param request_report: Send ``report`` after opening (use with ``reset=False``).
    :param prefix: Log file stem prefix (``<prefix>-<ts>.log/.json``).
    :returns: ``(raw log path, JSON path, parsed log)``.
    """
    import serial  # local import: tests of the pure functions need no serial port

    log_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{prefix}-{timestamp()}"
    raw_path = log_dir / f"{stem}.log"
    json_path = log_dir / f"{stem}.json"
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = BAUD
    ser.timeout = 0.2
    ser.dtr = False
    ser.rts = False
    ser.open()
    lines: list[str] = []
    try:
        if reset:
            _reset_into_app(ser)
        if request_report:
            ser.write(b"report\r\n")
        deadline = time.monotonic() + timeout_s
        buf = b""
        with raw_path.open("w", encoding="utf-8", newline="\n") as raw:
            while time.monotonic() < deadline:
                buf += ser.read(4096)
                while b"\n" in buf:
                    chunk, buf = buf.split(b"\n", 1)
                    text = chunk.decode("utf-8", errors="replace").rstrip("\r")
                    raw.write(text + "\n")
                    lines.append(text)
                    parsed = parse_probe_line(text)
                    if parsed and parsed[0] == END_KEY:
                        deadline = 0.0
                        break
            if buf:
                tail = buf.decode("utf-8", errors="replace")
                raw.write(tail)
                lines.append(tail)
    finally:
        ser.close()
    log = parse_probe_lines(lines)
    if not log.complete:
        logger.warning("no '{}' within {} s; saving partial capture", END_KEY, timeout_s)
    json_path.write_text(json.dumps(log.to_json_dict(), indent=2), encoding="utf-8")
    logger.info("wrote {} and {}", raw_path, json_path)
    return raw_path, json_path, log
