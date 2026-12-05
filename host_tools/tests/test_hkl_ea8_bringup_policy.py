"""HKL-EA8 bring-up probe (``firmware/hkl_ea8_bringup``): static safety policy.

The probe must never energize a relay or drive a GPIO (ADR-0014, reference README
safety finding 1). These tests read the firmware source and fail if:

- any source file configures or drives a GPIO;
- any file other than ``i2c_bus.cpp`` writes the I2C bus;
- ``i2c_bus.cpp`` writes anything but the relay all-off byte (0xFF to 0x24) or an
  ADS1115 pointer-register select;
- ``setup()`` does anything before the relay all-off write;
- the build targets anything but a classic ESP32 with 16 MB flash.
"""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
FIRMWARE = REPO / "firmware" / "hkl_ea8_bringup"
SRC = FIRMWARE / "src"
SOURCE_SUFFIXES = frozenset({".c", ".cpp", ".h", ".hpp"})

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
I2C_WRITE_CALLS = ("Wire.write(", "Wire.beginTransmission(", "i2cWrite")


def _sources() -> list[Path]:
    if not SRC.is_dir():
        pytest.skip(f"{SRC} does not exist yet")
    return sorted(p for p in SRC.rglob("*") if p.is_file() and p.suffix in SOURCE_SUFFIXES)


def _text(name: str) -> str:
    path = SRC / name
    assert path.is_file(), f"{path} missing"
    return path.read_text(encoding="utf-8")


def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", text)


def test_no_gpio_is_configured_or_driven():
    offenders = [
        f"{p.name}: {call}"
        for p in _sources()
        for call in GPIO_CALLS
        if call in _strip_comments(p.read_text(encoding="utf-8"))
    ]
    assert not offenders, "GPIO driven by the probe: " + "; ".join(offenders)


def test_i2c_writes_only_in_i2c_bus():
    offenders = [
        f"{p.name}: {call}"
        for p in _sources()
        if p.name != "i2c_bus.cpp"
        for call in I2C_WRITE_CALLS
        if call in _strip_comments(p.read_text(encoding="utf-8"))
    ]
    assert not offenders, "I2C written outside i2c_bus.cpp: " + "; ".join(offenders)


def test_relay_constants_are_all_off_at_0x24():
    header = _strip_comments(_text("i2c_bus.h"))
    assert re.search(r"kRelayAddr\s*=\s*0x24\b", header)
    assert re.search(r"kRelayAllOff\s*=\s*0xFF\b", header, flags=re.IGNORECASE)


def test_i2c_bus_writes_only_all_off_or_ads_pointer():
    body = _strip_comments(_text("i2c_bus.cpp"))
    written = set(re.findall(r"Wire\.write\(\s*([^)]*?)\s*\)", body))
    assert written == {"kRelayAllOff", "reg"}, written
    targets = set(re.findall(r"Wire\.beginTransmission\(\s*([^)]*?)\s*\)", body))
    assert targets == {"kRelayAddr", "kAdsAddr"}, targets
    # The pointer write is guarded to the ADS1115's four registers.
    assert re.search(r"reg\s*>\s*3", body)


def test_setup_writes_relays_off_before_anything_else():
    main = _strip_comments(_text("main.cpp"))
    m = re.search(r"void\s+setup\(\)\s*\{(.*?)\n\}", main, flags=re.DOTALL)
    assert m, "setup() not found"
    calls = re.findall(r"([A-Za-z_][\w:.]*)\s*\(", m.group(1))
    assert calls[:2] == ["i2c::begin", "i2c::relay_all_off"], calls[:4]


def test_platformio_targets_classic_esp32_16mb():
    ini = (FIRMWARE / "platformio.ini").read_text(encoding="utf-8")
    assert re.search(r"^board\s*=\s*esp32dev\s*$", ini, flags=re.MULTILINE)
    assert "esp32-s3" not in ini.split("[env:", 1)[1]
    assert re.search(r"^board_upload\.flash_size\s*=\s*16MB\s*$", ini, flags=re.MULTILINE)
    assert "55.03.313" in ini  # pinned pioarduino platform (ADR-0007)


def test_readme_states_safety_preconditions():
    text = (FIRMWARE / "README.md").read_text(encoding="utf-8")
    for needle in ("0xFF", "factory", "DL", "never energizes"):
        assert needle in text, needle


def test_rs485_uart_only_in_rs485_module():
    # RS485 transmits only from the on-command tests in rs485.cpp (GPIO13 TX, GPIO14 RX).
    offenders = [
        p.name
        for p in _sources()
        if p.name != "rs485.cpp" and "Serial1" in _strip_comments(p.read_text(encoding="utf-8"))
    ]
    assert not offenders, "Serial1 used outside rs485.cpp: " + ", ".join(offenders)
    body = _strip_comments(_text("rs485.cpp"))
    assert re.search(r"kRs485Rx\s*=\s*14\b", body)
    assert re.search(r"kRs485Tx\s*=\s*13\b", body)


def test_rs485_echo_contract_matches_host_tool():
    # ro-tools rs485-echo assumes the probe echoes after 5 ms of line idle.
    from ro_tools import rs485_echo

    body = _strip_comments(_text("rs485.cpp"))
    m = re.search(r"kEchoIdleUs\s*=\s*(\d+)", body)
    assert m and int(m.group(1)) == round(rs485_echo.PROBE_IDLE_S * 1e6)
    assert set(re.findall(r'"(8[NE]1)"', body)) == set(rs485_echo.FORMATS)


def test_readme_names_rs485_echo_test_points():
    text = (FIRMWARE / "README.md").read_text(encoding="utf-8")
    assert "9600 8N1" in text and "19200 8E1" in text
    assert "ro-tools rs485-echo" in text


def test_rs485_uart_opened_at_boot_and_never_closed_after_a_test():
    # Releasing GPIO13 makes the auto-direction transceiver drive the bus (one 0x00 seen
    # at every Serial1.end/begin and during reset, bench 2026-12-04), so UART1 opens in
    # setup() and is ended only to change settings.
    body = _strip_comments(_text("rs485.cpp"))
    assert body.count("Serial1.end(") == 1
    m = re.search(r"void\s+start_uart\([^)]*\)\s*\{(.*?)\n\}", body, flags=re.DOTALL)
    assert m and "Serial1.end(" in m.group(1)
    main = _strip_comments(_text("main.cpp"))
    setup = re.search(r"void\s+setup\(\)\s*\{(.*?)\n\}", main, flags=re.DOTALL)
    assert setup and "rs485_idle_begin(" in setup.group(1)


def test_rs485_beacon_matches_monitor_and_pauses_for_tests():
    # ro-tools rs485-monitor decodes the beacon; layout constants must agree.
    from ro_tools import rs485_monitor

    body = _strip_comments(_text("rs485.cpp"))

    def const(name: str) -> int:
        m = re.search(rf"\b{name}\s*=\s*(0x[0-9A-Fa-f]+|\d+)", body)
        assert m, name
        return int(m.group(1), 0)

    assert bytes([const("kBeaconMagic0"), const("kBeaconMagic1")]) == rs485_monitor.MAGIC
    assert const("kBeaconMagic0") >= 248  # reserved Modbus address: no node acts on it
    assert const("kBeaconVersion") == rs485_monitor.VERSION
    assert const("kBeaconBytes") == rs485_monitor.FRAME_LEN
    assert const("kBeaconBaud") == rs485_monitor.DEFAULT_BAUD
    assert re.search(r"kBeaconConfig\s*=\s*SERIAL_8E1\b", body)
    m = re.search(r"kBeaconPattern\[4\]\s*=\s*\{([^}]*)\}", body)
    assert m and bytes(int(x, 0) for x in m.group(1).split(",")) == rs485_monitor.PATTERN
    # The beacon waits while rs485 tx/echo owns UART1.
    svc = re.search(r"void\s+rs485_service\(\)\s*\{(.*?)\n\}", body, flags=re.DOTALL)
    assert svc and "s_test_running" in svc.group(1)
    for fn in ("rs485_echo", "rs485_tx"):
        f = re.search(rf"void\s+{fn}\([^)]*\)\s*\{{(.*?)\n\}}", body, flags=re.DOTALL)
        assert f, fn
        text = f.group(1)
        assert text.index("s_test_running = true") < text.index("open_uart(")
        assert "s_test_running = false" in text
