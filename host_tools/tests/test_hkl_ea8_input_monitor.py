"""HKL-EA8 input monitor (``firmware/hkl_ea8_input_monitor``).

- Static safety policy: the firmware never energizes a relay or drives a GPIO; its
  only I2C write is the relay all-off byte, first thing in ``setup()``; UART1 opens
  once and is never closed (a released GPIO13 makes the transceiver drive the bus).
- The pure logic (``debounce.h``, ``input_frame.h``) built on the PC with g++ via
  ``host_test/logic_cli.cpp``: frames are compared byte for byte with
  :func:`ro_tools.rs485_monitor.encode_input_frame`, the debouncer with a Python
  model and with the timing rules it promises.
- :class:`ro_tools.rs485_monitor.MonitorStats` on input frames.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ro_tools import rs485_monitor as mon

REPO = Path(__file__).resolve().parents[2]
FIRMWARE = REPO / "firmware" / "hkl_ea8_input_monitor"
SRC = FIRMWARE / "src"
DEBOUNCE_MS = 20

GPIO_CALLS = (
    "pinMode(",
    "digitalWrite(",
    "analogWrite(",
    "dacWrite(",
    "ledcAttach",
    "ledcWrite",
    "tone(",
    "gpio_set_level(",
    "gpio_config(",
    "gpio_set_direction(",
)


def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", text)


def _sources() -> list[Path]:
    return sorted(p for p in SRC.iterdir() if p.suffix in {".cpp", ".h"})


def _code(name: str) -> str:
    return _strip_comments((SRC / name).read_text(encoding="utf-8"))


def _setup_body() -> str:
    m = re.search(r"void\s+setup\(\)\s*\{(.*?)\n\}", _code("main.cpp"), flags=re.DOTALL)
    assert m, "setup() not found"
    return m.group(1)


# --- static policy -------------------------------------------------------------


def test_no_gpio_is_configured_or_driven():
    offenders = [
        f"{p.name}: {call}"
        for p in _sources()
        for call in GPIO_CALLS
        if call in _strip_comments(p.read_text(encoding="utf-8"))
    ]
    assert not offenders, offenders


def test_only_i2c_write_is_relay_all_off():
    for p in _sources():
        if p.name != "i2c_bus.cpp":
            text = _strip_comments(p.read_text(encoding="utf-8"))
            assert "Wire." not in text, f"{p.name} uses Wire directly"
    body = _code("i2c_bus.cpp")
    assert set(re.findall(r"Wire\.write\(\s*([^)]*?)\s*\)", body)) == {"kRelayAllOff"}
    assert set(re.findall(r"Wire\.beginTransmission\(\s*([^)]*?)\s*\)", body)) == {"kRelayAddr"}
    header = _code("i2c_bus.h")
    assert re.search(r"kRelayAddr\s*=\s*0x24\b", header)
    assert re.search(r"kRelayAllOff\s*=\s*0xFF\b", header)
    assert re.search(r"kInputAddr\s*=\s*0x26\b", header)


def test_setup_writes_relays_off_first():
    calls = re.findall(r"([A-Za-z_][\w:.]*)\s*\(", _setup_body())
    assert calls[:2] == ["i2c::begin", "i2c::relay_all_off"], calls[:4]


def test_rs485_uart_opens_once_in_setup_and_never_closes():
    main = _code("main.cpp")
    assert "Serial1.end(" not in main
    assert main.count("Serial1.begin(") == 1
    assert "Serial1.begin(kRs485Baud, SERIAL_8E1, kRs485Rx, kRs485Tx)" in _setup_body()
    assert re.search(r"kRs485Rx\s*=\s*14\b", main)
    assert re.search(r"kRs485Tx\s*=\s*13\b", main)
    assert re.search(r"kRs485Baud\s*=\s*19200\b", main)
    assert re.search(rf"kDebounceMs\s*=\s*{DEBOUNCE_MS}\b", main)


def test_frame_constants_match_host_tool():
    text = _code("input_frame.h")

    def const(name: str) -> int:
        m = re.search(rf"\b{name}\s*=\s*(0x[0-9A-Fa-f]+|\d+)", text)
        assert m, name
        return int(m.group(1), 0)

    assert bytes([const("kMagic0"), const("kMagic1")]) == mon.INPUT_MAGIC
    assert const("kMagic0") >= 248  # reserved Modbus address: no node acts on it
    assert const("kVersion") == mon.INPUT_VERSION
    assert const("kBytes") == mon.INPUT_FRAME_LEN
    assert const("kFlagReadFailed") == mon.FLAG_READ_FAILED
    assert const("kFlagRelayOffNack") == mon.FLAG_RELAY_OFF_NACK


def test_platformio_targets_classic_esp32_16mb():
    ini = (FIRMWARE / "platformio.ini").read_text(encoding="utf-8")
    assert re.search(r"^board\s*=\s*esp32dev\s*$", ini, flags=re.MULTILINE)
    assert re.search(r"^board_upload\.flash_size\s*=\s*16MB\s*$", ini, flags=re.MULTILINE)
    assert "55.03.313" in ini


def test_readme_states_safety_and_usage():
    text = (FIRMWARE / "README.md").read_text(encoding="utf-8")
    for needle in ("0xFF", "never energizes", "ro-tools rs485-monitor", "19200 8E1"):
        assert needle in text, needle


# --- host build of the pure logic ----------------------------------------------


@pytest.fixture(scope="module")
def logic_cli(tmp_path_factory: pytest.TempPathFactory) -> Path:
    gxx = shutil.which("g++")
    if gxx is None:
        pytest.skip("g++ not on PATH")
    exe = tmp_path_factory.mktemp("logic") / "logic_cli.exe"
    subprocess.run(
        [gxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O1", "-o", str(exe),
         str(FIRMWARE / "host_test" / "logic_cli.cpp")],
        check=True,
    )  # fmt: skip
    return exe


def _firmware_frame(exe: Path, f: mon.InputFrame) -> bytes:
    args = [
        f.reason, f.seq, f.uptime_ms, f.active, f.changed, f.flags, f.reset_reason,
        f.change_count, f.period_ms, f.read_errors,
    ]  # fmt: skip
    out = subprocess.run(
        [str(exe), "frame", *map(str, args)], check=True, capture_output=True, text=True
    ).stdout
    return bytes.fromhex(out.strip())


input_frames = st.builds(
    mon.InputFrame,
    reason=st.integers(0, 3),
    seq=st.integers(0, 2**32 - 1),
    uptime_ms=st.integers(0, 2**32 - 1),
    active=st.integers(0, 255),
    changed=st.integers(0, 255),
    flags=st.integers(0, 3),
    reset_reason=st.integers(0, 15),
    change_count=st.integers(0, 2**32 - 1),
    period_ms=st.integers(0, 2**16 - 1),
    read_errors=st.integers(0, 2**16 - 1),
)


@settings(max_examples=40, deadline=None)
@given(f=input_frames)
def test_firmware_frame_matches_host_encoder_and_decodes(logic_cli, f):
    wire = _firmware_frame(logic_cli, f)
    assert wire == mon.encode_input_frame(f)
    assert mon.decode_input_frame(wire) == f


def _firmware_debounce(exe: Path, samples: list[tuple[int, int]]) -> list[tuple[int, int, int]]:
    stdin = "".join(f"{t} {raw}\n" for t, raw in samples)
    out = subprocess.run(
        [str(exe), "debounce", str(DEBOUNCE_MS)],
        input=stdin,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [tuple(map(int, line.split())) for line in out.splitlines()]


def _model_debounce(samples: list[tuple[int, int]]) -> list[tuple[int, int, int]]:
    """Python model of debounce.h: per input, accept a level held >= DEBOUNCE_MS."""
    t0, raw0 = samples[0]
    stable, last_raw, since = raw0, raw0, [t0] * 8
    out = []
    for t, raw in samples[1:]:
        changed = 0
        for i in range(8):
            if (raw ^ last_raw) >> i & 1:
                since[i] = t
            if (raw ^ stable) >> i & 1 and t - since[i] >= DEBOUNCE_MS:
                changed |= 1 << i
        last_raw = raw
        stable ^= changed
        if changed:
            out.append((t, stable, changed))
    return out


def test_debounce_rejects_short_pulse_and_accepts_held_level(logic_cli):
    samples = [(0, 0)]
    samples += [(t, 0x01) for t in range(5, 20, 5)]  # X1 for 15 ms: a glitch
    samples += [(t, 0x00) for t in range(20, 50, 5)]
    samples += [(t, 0x04) for t in range(50, 100, 5)]  # X3 held from 50 ms
    assert _firmware_debounce(logic_cli, samples) == [(70, 0x04, 0x04)]


def test_debounce_times_each_input_separately(logic_cli):
    # X1 rises at 5 ms and holds; X2 chatters until 40 ms, then holds high.
    samples = [(0, 0)]
    for t in range(5, 100, 5):
        x2 = (t // 5) % 2 if t < 40 else 1
        samples.append((t, 0x01 | (x2 << 1)))
    assert _firmware_debounce(logic_cli, samples) == [(25, 0x01, 0x01), (55, 0x03, 0x02)]


@settings(max_examples=30, deadline=None)
@given(
    steps=st.lists(st.tuples(st.integers(1, 15), st.integers(0, 255)), min_size=1, max_size=60),
    start=st.integers(0, 255),
    t0=st.integers(0, 2**32 - 1),
)
def test_debounce_matches_model(logic_cli, steps, start, t0):
    samples, t = [(t0, start)], t0
    for dt, raw in steps:
        t += dt
        samples.append((t, raw))
    # The firmware's clock wraps at 2**32; the model's comparisons are on differences.
    wrapped = [(t % 2**32, raw) for t, raw in samples]
    got = [(t, s, c) for t, s, c in _firmware_debounce(logic_cli, wrapped)]
    want = [(t % 2**32, s, c) for t, s, c in _model_debounce(samples)]
    assert got == want


# --- monitor statistics on input frames ----------------------------------------


def _frame(seq: int, **kw) -> mon.InputFrame:
    fields = {"reason": 0, "seq": seq, "uptime_ms": 1000 * seq, "active": 0, "changed": 0}
    fields |= {"flags": 0, "reset_reason": 1, "change_count": 0, "period_ms": 1000}
    fields |= {"read_errors": 0}
    return mon.InputFrame(**(fields | kw))


def _notes(frames: list[mon.InputFrame]) -> tuple[mon.MonitorStats, list[mon.Note]]:
    stats = mon.MonitorStats()
    notes: list[mon.Note] = []
    for i, f in enumerate(frames):
        notes += stats.update(mon.FrameEvent(i * 0.5, f))
    return stats, notes


def test_change_frames_are_logged_and_counted():
    stats, notes = _notes(
        [
            _frame(0, reason=2),
            _frame(1, reason=1, active=0x05, changed=0x05, change_count=2),
            _frame(2, active=0x05, change_count=2),
            _frame(3, reason=1, active=0x04, changed=0x01, change_count=3),
        ]
    )
    assert stats.clean and stats.input_changes == 3 and stats.missed_changes == 0
    info = [n.text for n in notes if n.level == "INFO"]
    assert any("X1 on, X3 on" in t for t in info)
    assert any("X1 off" in t for t in info)
    assert not [n for n in notes if n.level == "WARNING"]


def test_lost_change_frame_is_detected_by_counter_and_state():
    stats, notes = _notes(
        [
            _frame(0, reason=2),
            # seq 1 (X2 on) lost on the wire; the heartbeat shows it.
            _frame(2, active=0x02, change_count=1),
        ]
    )
    assert stats.missed == 1 and stats.missed_changes == 1 and not stats.clean
    assert any("missed 1 input change" in n.text for n in notes)


def test_read_fault_and_recovery():
    stats, notes = _notes(
        [
            _frame(0, reason=2),
            _frame(1, reason=3, flags=mon.FLAG_READ_FAILED, read_errors=1),
            _frame(2, reason=3, flags=0, read_errors=7),
        ]
    )
    assert stats.read_faults == 1 and not stats.clean
    assert any(n.level == "WARNING" and "failed input reads" in n.text for n in notes)
    assert any(n.level == "INFO" and "recovered (7 failed)" in n.text for n in notes)


def test_reset_starts_a_new_input_history():
    stats, notes = _notes(
        [
            _frame(5, active=0x01, change_count=4),
            _frame(0, reason=2, active=0x00, change_count=0, reset_reason=2),
        ]
    )
    assert stats.resets == 1 and stats.missed_changes == 0
    assert any("board reset" in n.text and "2:ext" in n.text for n in notes)
    assert any("inputs (boot)" in n.text for n in notes)


def test_parser_handles_beacons_and_input_frames_together():
    stream = (
        mon.encode_input_frame(_frame(0, reason=2))
        + b"\x00"
        + mon.encode_beacon(mon.Beacon(1, 0, 0, 1000, 1000))
        + mon.encode_input_frame(_frame(1))
    )
    events = mon.FrameParser().feed(stream, 0.0)
    kinds = [type(e.frame).__name__ if isinstance(e, mon.FrameEvent) else "junk" for e in events]
    assert kinds == ["InputFrame", "junk", "Beacon", "InputFrame"]
