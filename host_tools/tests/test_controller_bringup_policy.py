"""Archived Waveshare controller bring-up probe (``archive/waveshare-esp32-s3-eth-8di-8ro/firmware/controller_bringup``): pin policy and README.

Only ``pin_policy.cpp`` / ``pin_policy.h`` may drive GPIO (plan: "Pin policy"). The
README must name the RS485 echo test points from the shared contract.
"""

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
FIRMWARE = REPO / "archive" / "waveshare-esp32-s3-eth-8di-8ro" / "firmware" / "controller_bringup"
SRC = FIRMWARE / "src"

#: Files allowed to configure or drive GPIO.
POLICY_FILES = frozenset({"pin_policy.cpp", "pin_policy.h"})
#: Calls that configure or drive a GPIO (or the LEDC / RGB drivers on a GPIO).
GPIO_CALLS = (
    "pinMode(",
    "digitalWrite(",
    "ledcAttach",
    "ledcWrite",
    "rgbLedWrite(",
    "gpio_set_level(",
    "gpio_config(",
)
SOURCE_SUFFIXES = frozenset({".c", ".cpp", ".h", ".hpp"})


def _sources() -> list[Path]:
    if not SRC.is_dir():
        pytest.skip(f"{SRC} does not exist yet")
    return sorted(p for p in SRC.rglob("*") if p.is_file() and p.suffix in SOURCE_SUFFIXES)


def test_gpio_calls_only_in_pin_policy():
    offenders: list[str] = []
    for path in _sources():
        if path.name in POLICY_FILES:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for call in GPIO_CALLS:
            if call in text:
                offenders.append(f"{path.relative_to(SRC).as_posix()}: {call}")
    assert not offenders, "GPIO driven outside pin_policy: " + "; ".join(offenders)


def test_readme_names_rs485_echo_test_points():
    readme = FIRMWARE / "README.md"
    if not readme.is_file():
        pytest.skip(f"{readme} does not exist yet")
    text = readme.read_text(encoding="utf-8")
    assert "9600 8N1" in text
    assert "19200 8E1" in text
