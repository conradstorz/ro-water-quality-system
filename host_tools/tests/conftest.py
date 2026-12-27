"""Build the host sensor node once per session and run instances of it."""

import contextlib
import os
import queue
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path

import pytest

SENSOR_NODE_DIR = Path(__file__).resolve().parents[2] / "firmware" / "sensor_node"
_STARTUP_TIMEOUT_S = 10.0


@pytest.fixture(scope="session")
def node_program(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the PlatformIO ``native`` environment into a temporary directory.

    A missing toolchain fails the tests: skipping would hide every node check.

    :returns: Path of the built program.
    """
    pio = shutil.which("pio")
    if pio is None:
        pytest.fail("PlatformIO ('pio') is not on PATH; it is needed to build the sensor node")
    build_dir = tmp_path_factory.mktemp("node_build")
    env = dict(os.environ, PLATFORMIO_BUILD_DIR=str(build_dir))
    result = subprocess.run(
        [pio, "run", "--project-dir", str(SENSOR_NODE_DIR), "--environment", "native"],
        env=env,
        check=False,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=600,
    )
    if result.returncode != 0:
        pytest.fail(f"sensor node build failed:\n{result.stdout}\n{result.stderr}")
    program = build_dir / "native" / ("program.exe" if os.name == "nt" else "program")
    assert program.is_file(), f"build produced no {program}"
    return program


def _read_line(proc: subprocess.Popen[str]) -> str:
    """Read one line of the program's output without hanging on a silent program."""
    lines: queue.Queue[str] = queue.Queue()
    assert proc.stdout is not None
    threading.Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True).start()
    try:
        return lines.get(timeout=_STARTUP_TIMEOUT_S)
    except queue.Empty:
        return ""


@dataclass(frozen=True)
class NodeProcess:
    """A running node: its TCP port and its fake 1-Wire bus."""

    port: int
    proc: subprocess.Popen[str]

    def set_probe(self, rom: int, scratchpad: bytes) -> None:
        """Attach a fake probe, or change what an attached one converts next.

        Returns once the node program has applied it.

        :param rom: 64-bit ROM ID, family code in the low byte.
        :param scratchpad: The 9 bytes the probe holds after its next conversion.
        """
        self._command(f"probe {probe_text(rom, scratchpad)}")

    def remove_probe(self, rom: int) -> None:
        """Unplug the fake probe with this ROM ID."""
        self._command(f"remove {_rom_text(rom)}")

    def set_bus_fault(self, name: str) -> None:
        """Break the fake bus, or repair it with ``none``."""
        self._command(f"bus-fault {name}")

    def set_probe_fault(self, rom: int, name: str) -> None:
        """Make one fake probe ``deaf`` to converts, or ``brownout`` during them."""
        self._command(f"probe-fault {_rom_text(rom)} {name}")

    def advance_clock(self, ms: int) -> None:
        """Jump the node's 1-Wire clock ahead by ``ms`` milliseconds."""
        self._command(f"advance {ms}")

    def _command(self, text: str) -> None:
        """Send one command and wait until the node program has applied it."""
        assert self.proc.stdin is not None
        self.proc.stdin.write(text + "\n")
        self.proc.stdin.flush()
        assert _read_line(self.proc) == "OK\n", text


def _rom_text(rom: int) -> str:
    """:returns: A ROM ID as the node program takes it, in wire order."""
    return rom.to_bytes(8, "little").hex()


def probe_text(rom: int, scratchpad: bytes) -> str:
    """:returns: A probe as the node program takes it, both parts in wire order."""
    return f"{_rom_text(rom)}:{scratchpad.hex()}"


NodeRunner = Callable[..., AbstractContextManager[int]]
OneWireNodeRunner = Callable[..., AbstractContextManager[NodeProcess]]


@contextlib.contextmanager
def _running(node_program: Path, *args: str) -> Iterator[NodeProcess]:
    proc = subprocess.Popen(
        [str(node_program), *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    try:
        line = _read_line(proc)
        assert line.startswith("PORT "), f"node did not start: {line!r}, exit {proc.poll()}"
        yield NodeProcess(int(line.split()[1]), proc)
    finally:
        proc.kill()
        proc.wait(timeout=10)
        for pipe in (proc.stdin, proc.stdout):
            if pipe is not None:
                pipe.close()


@pytest.fixture(scope="session")
def run_node(node_program: Path) -> NodeRunner:
    """Return a context manager that runs one node and yields its TCP port.

    Positional arguments are passed to the host program.
    """

    @contextlib.contextmanager
    def run(*args: str) -> Iterator[int]:
        with _running(node_program, *args) as node:
            yield node.port

    return run


@pytest.fixture(scope="session")
def run_onewire_node(node_program: Path) -> OneWireNodeRunner:
    """Return a context manager that runs unit 1 with a fake 1-Wire bus.

    Positional arguments are ``(rom, scratchpad)`` pairs, one per probe.
    ``time_scale`` speeds up 1-Wire time only; Modbus timing stays real.
    ``bus_fault`` breaks the bus from the start.
    """

    def run(
        *probes: tuple[int, bytes], time_scale: int = 50, bus_fault: str | None = None
    ) -> AbstractContextManager[NodeProcess]:
        args = [arg for probe in probes for arg in ("--probe", probe_text(*probe))]
        if bus_fault is not None:
            args += ["--bus-fault", bus_fault]
        return _running(
            node_program, "--id-jumpers", "1", "--onewire",
            "--time-scale", str(time_scale), *args,
        )  # fmt: skip

    return run
