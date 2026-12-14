"""Carrier version 1 in KiCad: the netlist matches pinout.yaml and CARRIER_V1_PCB_SPEC.md, and the board passes DRC."""

import json
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
SENSOR_NODE = REPO / "hardware" / "sensor-node"
SCHEMATIC = SENSOR_NODE / "kicad" / "carrier-v1.kicad_sch"


def find_kicad_cli() -> str | None:
    """Return kicad-cli from PATH or a Windows per-user or system install."""
    if found := shutil.which("kicad-cli"):
        return found
    roots = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "KiCad", Path("C:/Program Files/KiCad")]
    hits = sorted(hit for root in roots if root.is_dir() for hit in root.glob("*/bin/kicad-cli.exe"))
    return str(hits[-1]) if hits else None


@pytest.fixture(scope="module")
def netlist(tmp_path_factory: pytest.TempPathFactory) -> ET.Element:
    """Export the schematic's netlist, or skip when KiCad is not installed."""
    cli = find_kicad_cli()
    if cli is None:
        pytest.skip("kicad-cli not installed")
    out = tmp_path_factory.mktemp("kicad") / "carrier.xml"
    command = [cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", str(out), str(SCHEMATIC)]
    subprocess.run(command, check=True, capture_output=True)
    return ET.parse(out).getroot()


@pytest.fixture(scope="module")
def nets(netlist: ET.Element) -> dict[str, set[str]]:
    """Map net name to its pins, written ``REF.pin``."""
    return {
        net.get("name", "").lstrip("/"): {f"{node.get('ref')}.{node.get('pin')}" for node in net.iter("node")}
        for net in netlist.iter("net")
    }


@pytest.fixture(scope="module")
def values(netlist: ET.Element) -> dict[str, str]:
    """Map reference to component value."""
    return {comp.get("ref", ""): comp.findtext("value", "") for comp in netlist.iter("comp")}


def net_of(nets: dict[str, set[str]], pin: str) -> str:
    """Return the name of the one net that holds ``pin``."""
    (name,) = [name for name, pins in nets.items() if pin in pins]
    return name


def between(nets: dict[str, set[str]], values: dict[str, str], a: str, b: str) -> list[str]:
    """Values of the two-pin parts that join nets ``a`` and ``b``."""
    refs = {pin.split(".")[0] for pin in nets[a]} & {pin.split(".")[0] for pin in nets[b]}
    return sorted(values[ref] for ref in refs if ref[0] in "RC" and ref[1:].isdigit())


def test_gpio_nets_match_pinout(netlist: ET.Element, nets: dict[str, set[str]]) -> None:
    pinout = yaml.safe_load((SENSOR_NODE / "pinout.yaml").read_text(encoding="utf-8"))["gpio"]
    seen = {}
    for net in netlist.iter("net"):
        for node in net.iter("node"):
            function = node.get("pinfunction", "")
            if node.get("ref") == "U1" and function.startswith("IO"):
                pin = f"U1.{node.get('pin')}"
                if len(nets[net_of(nets, pin)]) > 1:
                    seen[int(function.split("_")[0][2:])] = net_of(nets, pin)
    assert seen == {gpio: entry["signal"] for gpio, entry in pinout.items()}


def test_esp32_power_pins(nets: dict[str, set[str]]) -> None:
    assert {"U1.1", "U1.2"} <= nets["+3V3"]
    assert {"U1.22", "U1.23", "U1.43", "U1.44"} <= nets["GND"]
    assert nets["5V_ESP"] == {"U1.21", "JP1.2"}


def test_rails_reach_only_the_specified_pins(nets: dict[str, set[str]]) -> None:
    assert {p for p in nets["+24V"] if p[0] not in "T"} == {"F1.2", "J2.1", "J3.1", "J4.1", "J13.1", "U6.2", "U9.1", "C2.1"}
    ics_5v = {p for p in nets["+5V"] if p[0] in "UJ"}
    assert ics_5v == {"U6.4", "U5.9", "J5.1", "J8.1", "J9.1", "J14.2", "U8.5", "JP1.1"}
    assert {p for p in nets["+12V"] if p[0] in "UJ"} == {"U9.3", "J6.1", "J7.1"}
    ics_3v3 = {p for p in nets["+3V3"] if p[0] in "UJ"}
    assert ics_3v3 == {"U1.1", "U1.2", "U2.5", "U3.1", "U4.1", "U4.5", "U5.3", "U7.10", "J15.1"}


def test_trunk_and_rs485(nets: dict[str, set[str]], values: dict[str, str]) -> None:
    assert nets["RS485_A"] == {"U2.7", "J2.3", "J3.3", "R3.2"}
    assert nets["RS485_B"] == {"U2.6", "J2.4", "J3.4", "R4.1"}
    assert nets["SHIELD"] == {"J2.5", "J3.5"}
    assert between(nets, values, "RS485_A", "+3V3") == ["390"]
    assert between(nets, values, "RS485_B", "GND") == ["390"]
    assert between(nets, values, "RS485_DE_RE", "GND") == ["1k"]
    assert {"U2.2", "U2.3"} <= nets["RS485_DE_RE"]
    assert "U2.4" in nets["RS485_TX"]
    assert between(nets, values, "RS485_RX", "+3V3") == ["10k"]
    assert between(nets, values, "RS485_RX", net_of(nets, "U2.1")) == ["1k"]


def test_i2c_modules(nets: dict[str, set[str]], values: dict[str, str]) -> None:
    assert nets["I2C_SDA"] == {"U1.12", "U3.4", "U4.4", "U5.1", "R1.2"}
    assert nets["I2C_SCL"] == {"U1.15", "U3.3", "U4.3", "U5.2", "R2.2"}
    assert nets["LCD_SDA"] == {"U5.7", "J14.3"}
    assert nets["LCD_SCL"] == {"U5.8", "J14.4"}
    assert "U3.5" in nets["GND"]  # 0x48
    assert "U4.5" in nets["+3V3"]  # 0x49
    assert between(nets, values, "I2C_SDA", "+3V3") == between(nets, values, "I2C_SCL", "+3V3") == ["4.7k"]


@pytest.mark.parametrize(("signal", "jack"), [("PULSE_PERMEATE", "J6"), ("PULSE_CONCENTRATE", "J7")])
def test_pulse_dividers(nets: dict[str, set[str]], values: dict[str, str], signal: str, jack: str) -> None:
    field = net_of(nets, f"{jack}.2")
    assert between(nets, values, field, "+12V") == ["2.2k"]
    assert between(nets, values, field, signal) == ["10k"]
    assert between(nets, values, signal, "GND") == ["3.6k"]


def test_analog_inputs(nets: dict[str, set[str]], values: dict[str, str]) -> None:
    for signal, adc, jack in (("EC_FEED_ADC", "U3.7", "J8"), ("EC_PERMEATE_ADC", "U3.8", "J9")):
        assert adc in nets[signal]
        assert between(nets, values, net_of(nets, f"{jack}.2"), signal) == ["10k"]
        assert between(nets, values, signal, "GND") == ["10k"]
    thermistors = (("T_FEED_ADC", "U4.7", "J10"), ("T_PERMEATE_ADC", "U4.8", "J11"), ("T_CONCENTRATE_ADC", "U4.9", "J12"))
    for signal, adc, jack in thermistors:
        assert {adc, f"{jack}.1"} <= nets[signal]
        assert between(nets, values, signal, "+3V3") == ["TBD"]
    assert "U4.10" in nets["RAIL_3V3_ADC"]
    assert between(nets, values, "RAIL_3V3_ADC", "+3V3") == between(nets, values, "RAIL_3V3_ADC", "GND") == ["10k"]


def test_pressure_loop(nets: dict[str, set[str]], values: dict[str, str]) -> None:
    assert between(nets, values, net_of(nets, "J13.2"), "R_SENSE") == ["470 0.5W"]
    assert between(nets, values, "R_SENSE", "GND") == ["100 0.1%"]
    assert between(nets, values, "R_SENSE", "PRESSURE_ADC") == ["10k"]
    assert between(nets, values, "PRESSURE_ADC", "GND") == ["0.1uF 50V"]


def test_onewire_node_id_and_hx711(nets: dict[str, set[str]], values: dict[str, str]) -> None:
    assert "J15.2" in nets["ONEWIRE_DQ"]
    assert between(nets, values, "ONEWIRE_DQ", "+3V3") == ["4.7k"]
    for i in range(4):
        assert f"LK{i}.1" in nets[f"NODE_ID_{i}"] and f"LK{i}.2" in nets["GND"]
        assert between(nets, values, f"NODE_ID_{i}", "+3V3") == ["10k"]
    for i, net in enumerate(("LC_EXC_P", "LC_EXC_N", "LC_SIG_N", "LC_SIG_P")):  # E+, E-, A-, A+ (ADR-0003)
        assert nets[net] == {f"J17.{i + 1}", f"U7.{i + 1}"}
    assert not any(pin in pins for pins in nets.values() if len(pins) > 1 for pin in ("U7.5", "U7.6"))  # B-, B+ unused
    assert "U7.7" in nets["GND"]
    assert between(nets, values, net_of(nets, "U7.8"), "HX711_DOUT") == ["1k"]
    assert "U7.9" in nets["HX711_SCK"]


def test_presence_radar(nets: dict[str, set[str]], values: dict[str, str]) -> None:
    assert between(nets, values, net_of(nets, "U8.1"), "RADAR_RX") == ["1k"]  # radar TX
    assert "U8.2" in nets["RADAR_TX"]  # radar RX
    assert between(nets, values, net_of(nets, "U8.3"), "RADAR_OUT") == ["1k"]
    assert "U8.4" in nets["GND"]
    assert "TP6.1" in nets["RADAR_OUT"]


def test_resistor_counts_match_spec(values: dict[str, str]) -> None:
    counts = Counter(value for ref, value in values.items() if ref[0] == "R")
    expected = {"10k": 14, "4.7k": 3, "1k": 5, "2.2k": 2, "3.6k": 2, "390": 2, "470 0.5W": 1, "100 0.1%": 1, "TBD": 3}
    assert counts == expected


def test_board_passes_drc_and_matches_schematic(tmp_path: Path) -> None:
    cli = find_kicad_cli()
    if cli is None:
        pytest.skip("kicad-cli not installed")
    out = tmp_path / "drc.json"
    command = [cli, "pcb", "drc", "--schematic-parity", "--severity-error", "--format", "json", "-o", str(out)]
    subprocess.run([*command, str(SCHEMATIC.with_suffix(".kicad_pcb"))], check=True, capture_output=True)
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["violations"] == report["unconnected_items"] == report["schematic_parity"] == []
