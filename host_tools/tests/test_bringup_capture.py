"""Bring-up probe capture: PROBE-line parser, read-only esptool allowlist, CLI wiring."""

import hashlib
import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ro_tools import bringup_capture as bc
from ro_tools import cli

REPO = Path(__file__).resolve().parents[2]
FIRMWARE = REPO / "firmware" / "bringup"


# ------------------------------------------------------------------ parser


def test_parse_simple_line():
    assert bc.parse_probe_line("PROBE chip.revision=v0.2") == ("chip.revision", "v0.2")


def test_value_split_on_first_equals_only():
    line = "PROBE pin.4=pu:1,pd:0,verdict:floating"
    assert bc.parse_probe_line(line) == ("pin.4", "pu:1,pd:0,verdict:floating")
    assert bc.parse_probe_line("PROBE x.y=a=b=c") == ("x.y", "a=b=c")


def test_strips_cr_and_ansi():
    assert bc.parse_probe_line("\x1b[0;32mPROBE temp.internal_c=31.5\x1b[0m\r\n") == (
        "temp.internal_c",
        "31.5",
    )


def test_prompt_prefix_tolerated():
    assert bc.parse_probe_line("bringup> PROBE arm.state=armed") == ("arm.state", "armed")


@pytest.mark.parametrize(
    "line",
    [
        "",
        "I (123) boot: ESP-IDF v5.5.3",
        "PROBE nodot=1",
        "PROBE chip.model",
        "XPROBE chip.model=9",
        "probe chip.model=9",
    ],
)
def test_non_probe_lines_ignored(line):
    assert bc.parse_probe_line(line) is None


def test_mac_value_kept_raw():
    assert bc.parse_probe_line("PROBE mac.base=7c:df:a1:00:11:22") == (
        "mac.base",
        "7c:df:a1:00:11:22",
    )


def test_repeated_keys_keep_all_values_last_wins():
    log = bc.parse_probe_lines(
        [
            "PROBE report.begin=1",
            "PROBE boot_button.event=press",
            "PROBE boot_button.event=release",
            "PROBE temp.internal_c=30.0",
            "PROBE report.end=1",
            "PROBE report.begin=2",
            "PROBE temp.internal_c=31.0",
        ]
    )
    assert log.values["boot_button.event"] == ["press", "release"]
    assert log.last("temp.internal_c") == "31.0"
    assert log.complete
    d = log.to_json_dict()
    assert d["facts"]["temp.internal_c"] == "31.0"
    assert d["repeated"]["temp.internal_c"] == ["30.0", "31.0"]
    assert "chip.model" not in d["facts"]
    json.dumps(d)


def test_incomplete_without_end():
    log = bc.parse_probe_lines(["PROBE report.begin=1"])
    assert not log.complete
    assert log.last("missing.key") is None


_SEG = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_", min_size=1, max_size=12)
_VAL = st.text(
    alphabet=st.characters(min_codepoint=0x20, max_codepoint=0x7E), min_size=0, max_size=40
).map(str.rstrip)


@given(section=_SEG, key=_SEG, value=_VAL)
def test_roundtrip(section, key, value):
    assert bc.parse_probe_line(f"PROBE {section}.{key}={value}\r\n") == (f"{section}.{key}", value)


# --------------------------------------------------------------- allowlist


@pytest.mark.parametrize(
    "tool,sub",
    [
        ("esptool", "chip-id"),
        ("esptool", "chip_id"),
        ("esptool", "read-mac"),
        ("esptool", "flash-id"),
        ("esptool", "get-security-info"),
        ("esptool", "read-flash-sfdp"),
        ("esptool", "read-flash-status"),
        ("esptool", "read-flash"),
        ("esptool", "read_flash"),
        ("espefuse", "summary"),
        ("espefuse", "dump"),
    ],
)
def test_allowlist_accepts_read_only(tool, sub):
    bc.check_command(tool, sub)


@pytest.mark.parametrize(
    "tool,sub",
    [
        ("esptool", "write_flash"),
        ("esptool", "write-flash"),
        ("esptool", "erase_flash"),
        ("esptool", "erase-flash"),
        ("esptool", "erase-region"),
        ("esptool", "erase_region"),
        ("esptool", "write-mem"),
        ("esptool", "write_mem"),
        ("esptool", "write-flash-status"),
        ("esptool", "load-ram"),
        ("esptool", "load_ram"),
        ("esptool", "run"),
        ("esptool", "merge-bin"),
        ("espefuse", "burn-efuse"),
        ("espefuse", "burn_efuse"),
        ("espefuse", "burn-key"),
        ("espefuse", "burn-bit"),
        ("espefuse", "write-protect-efuse"),
        ("espefuse", "read-protect-efuse"),
        ("esptool", "summary"),
        ("espefuse", "chip-id"),
        ("espsecure", "digest-sbv2-public-key"),
        ("sh", "chip-id"),
    ],
)
def test_allowlist_rejects(tool, sub):
    with pytest.raises(bc.ForbiddenCommandError):
        bc.check_command(tool, sub)


@pytest.mark.parametrize("arg", ["write-flash", "--do-not-confirm", "ERASE", "burn_efuse"])
def test_allowlist_rejects_forbidden_arguments(arg):
    with pytest.raises(bc.ForbiddenCommandError):
        bc.check_command("esptool", "read-mac", [arg])


def test_pre_erase_plan_is_all_allowlisted():
    for tool, sub, args in bc.PRE_ERASE_PLAN:
        bc.check_command(tool, sub, args)


def test_build_command_shape():
    argv = bc.build_command("esptool", "COM7", "read_flash_sfdp", ["0", "256"])
    assert argv == ["esptool", "--chip", "esp32s3", "--port", "COM7", "read-flash-sfdp", "0", "256"]
    with pytest.raises(bc.ForbiddenCommandError):
        bc.build_command("esptool", "COM7", "erase-flash")


def test_run_pre_erase_uses_only_plan(tmp_path):
    seen: list[list[str]] = []

    def runner(argv):
        seen.append(argv)
        return 0, f"ok {argv[-1]}\n"

    out = bc.run_pre_erase(
        "COM9", tmp_path, runner=runner, executables={"esptool": "E", "espefuse": "F"}
    )
    assert len(seen) == len(bc.PRE_ERASE_PLAN)
    for argv in seen:
        assert argv[0] in {"E", "F"}
        assert not any(f in " ".join(argv).lower() for f in ("write", "erase", "burn"))
    assert ":" not in out.name
    assert "# exit 0" in out.read_text(encoding="utf-8")


def test_default_log_dir_is_repo_logs():
    assert bc.DEFAULT_LOG_DIR == REPO / "logs"


# --------------------------------------------------------------------- CLI


def test_cli_bringup_parser():
    args = cli.build_parser().parse_args(["bringup", "--port", "COM5", "--pre-erase"])
    assert args.command == "bringup" and args.pre_erase and args.port == "COM5"


def test_cli_bringup_pre_erase_dispatch(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        bc, "run_pre_erase", lambda port, logs: calls.append((port, logs)) or tmp_path / "x"
    )
    assert cli.main(["bringup", "--port", "COM5", "--pre-erase", "--logs", str(tmp_path)]) == 0
    assert calls == [("COM5", tmp_path)]


# ------------------------------------------------------- firmware consistency


def test_firmware_not_covered_list_matches_readme():
    main_c = (FIRMWARE / "src" / "main.c").read_text(encoding="utf-8")
    readme = (FIRMWARE / "README.md").read_text(encoding="utf-8")
    block = main_c.split("#define NOT_COVERED", 1)[1].split("static int", 1)[0]
    items = "".join(part for part in block.split('"')[1::2]).split(",")
    assert len(items) >= 8
    for item in items:
        assert f"`{item}`" in readme, item


def test_firmware_gpio_calls_only_in_pin_policy():
    for path in (FIRMWARE / "src").glob("*.c"):
        if path.name == "pin_policy.c":
            continue
        text = path.read_text(encoding="utf-8")
        for name in (
            "gpio_config(",
            "gpio_set_direction(",
            "gpio_set_pull_mode(",
            "gpio_set_level(",
        ):
            assert name not in text, f"{path.name} calls {name}"


# ------------------------------------------------------------ CH343 reset


class _FakeSerial:
    """Records every DTR/RTS write in order."""

    def __init__(self) -> None:
        self.writes: list[tuple[str, bool]] = []
        self._dtr = False
        self._rts = False

    @property
    def dtr(self) -> bool:
        return self._dtr

    @dtr.setter
    def dtr(self, value: bool) -> None:
        self._dtr = value
        self.writes.append(("dtr", value))

    @property
    def rts(self) -> bool:
        return self._rts

    @rts.setter
    def rts(self, value: bool) -> None:
        self._rts = value
        self.writes.append(("rts", value))


def test_reset_into_app_never_asserts_dtr(monkeypatch):
    monkeypatch.setattr(bc.time, "sleep", lambda _s: None)
    ser = _FakeSerial()
    bc._reset_into_app(ser)
    assert ("dtr", True) not in ser.writes
    assert ("rts", True) in ser.writes
    assert ser.rts is False and ser.dtr is False
    # usbser.sys workaround: every RTS write is followed by a DTR write
    for i, (line, _value) in enumerate(ser.writes):
        if line == "rts":
            assert ser.writes[i + 1][0] == "dtr"


# ------------------------------------------------- main-controller board


CONTROLLER_REPORT = [
    "controller_bringup: free text, ignored",
    "PROBE report.begin=1",
    "PROBE boot.tca9554_in=0xff",
    "PROBE boot.tca9554_out=0x00",
    "PROBE boot.tca9554_cfg=0xff",
    "PROBE boot.reset_reason=POWERON",
    "PROBE chip.model=ESP32-S3",
    "PROBE flash.jedec_id=0x204018",
    "PROBE psram.size=8388608",
    "PROBE i2c.scan=0x20,0x51",
    "PROBE tca9554.init_out_readback=0x00",
    "PROBE rtc.os_flag=1",
    "PROBE di.4=1",
    "PROBE report.not_covered=relay_leds,relay_clicks,di_wetting_voltage",
    "PROBE report.end=1",
]


def test_parse_controller_report():
    log = bc.parse_probe_lines(CONTROLLER_REPORT)
    assert log.complete
    assert log.last("boot.tca9554_out") == "0x00"
    assert log.last("i2c.scan") == "0x20,0x51"
    assert log.last("report.not_covered").split(",")[0] == "relay_leds"
    assert "controller_bringup:" not in json.dumps(log.to_json_dict())


def test_controller_factory_backup_plan_reads_full_flash(tmp_path):
    bin_path = tmp_path / "controller-factory-x.bin"
    plan = bc.controller_pre_erase_plan(bin_path)
    for tool, sub, args, after in plan:
        bc.build_command(tool, "COM1", sub, args, after=after)
    subs = [(step[0], step[1]) for step in plan]
    assert ("esptool", "flash-id") in subs
    assert ("espefuse", "summary") in subs
    (read,) = [step[2] for step in plan if step[1] == "read-flash"]
    assert read == ("0", "0x1000000", str(bin_path))


def test_controller_plan_stays_in_bootloader_until_last_esptool_step(tmp_path):
    """--after no-reset on every connecting esptool step but the last (hard-reset)."""
    plan = bc.controller_pre_erase_plan(tmp_path / "f.bin")
    connecting = [step for step in plan if step[0] == "esptool" and step[1] != "version"]
    assert [step[3] for step in connecting[:-1]] == ["no-reset"] * (len(connecting) - 1)
    assert connecting[-1][3] == "hard-reset"
    assert connecting[-1][1] == "read-flash"
    # the last esptool step is the final step: nothing reconnects after the reset
    assert plan[-1] is connecting[-1]
    assert all(step[3] is None for step in plan if step[0] == "espefuse" or step[1] == "version")
    argvs = {
        step[1]: bc.build_command(step[0], "COM1", step[1], step[2], after=step[3]) for step in plan
    }
    assert argvs["chip-id"] == [
        "esptool",
        "--chip",
        "esp32s3",
        "--port",
        "COM1",
        "--after",
        "no-reset",
        "chip-id",
    ]
    assert argvs["read-flash"][5:8] == ["--after", "hard-reset", "read-flash"]
    assert "--after" not in argvs["summary"] and "--after" not in argvs["version"]


@pytest.mark.parametrize(
    "tool,sub,after",
    [
        ("esptool", "chip-id", "watchdog-reset"),
        ("esptool", "chip-id", "soft-reset"),
        ("esptool", "chip-id", "no-reset-stub"),
        ("esptool", "chip-id", "write"),
        ("esptool", "version", "no-reset"),
        ("espefuse", "summary", "no-reset"),
    ],
)
def test_after_option_is_allowlisted(tool, sub, after):
    with pytest.raises(bc.ForbiddenCommandError):
        bc.build_command(tool, "COM1", sub, after=after)


def test_sensor_node_plan_has_no_after_option():
    for tool, sub, args in bc.PRE_ERASE_PLAN:
        assert "--after" not in bc.build_command(tool, "COM1", sub, args)


def test_run_controller_factory_backup(tmp_path):
    seen: list[list[str]] = []

    def runner(argv):
        seen.append(argv)
        if "read-flash" in argv:
            with open(argv[-1], "wb") as f:
                f.truncate(bc.CONTROLLER_FLASH_SIZE)
        return 0, "ok\n"

    out, bin_path, ok = bc.run_controller_pre_erase(
        "COM11", tmp_path, runner=runner, executables={"esptool": "E", "espefuse": "F"}
    )
    assert out.name.startswith("controller-preerase-") and out.suffix == ".log"
    assert bin_path.name.startswith("controller-factory-") and bin_path.suffix == ".bin"
    assert bin_path.parent == tmp_path
    assert ok and bin_path.stat().st_size == bc.CONTROLLER_FLASH_SIZE
    assert ":" not in out.name and ":" not in bin_path.name
    joined = [" ".join(a).lower() for a in seen]
    assert any("read-flash 0 0x1000000" in j for j in joined)
    assert any(" flash-id" in j for j in joined)
    assert any(a[0] == "F" and "summary" in a for a in seen)
    assert seen[-1][seen[-1].index("--after") + 1] == "hard-reset"
    for argv in seen:
        subs = [t for t in argv if t in bc.ESPTOOL_ALLOWED | bc.ESPEFUSE_ALLOWED]
        assert len(subs) == 1
        assert not any(f in subs[0] for f in ("write", "erase", "burn", "load"))


def test_read_flash_gets_a_long_timeout():
    assert bc.command_timeout_s(["esptool", "--port", "X", "read-flash", "0", "1", "f"]) >= 1800
    assert bc.command_timeout_s(["esptool", "--port", "X", "chip-id"]) == 120


def test_capture_file_prefix_default_unchanged():
    import inspect

    assert inspect.signature(bc.capture).parameters["prefix"].default == "bringup"


def test_cli_bringup_board_default_is_sensor_node():
    args = cli.build_parser().parse_args(["bringup", "--port", "COM5"])
    assert args.board == "sensor-node"


def test_cli_bringup_sensor_node_capture_unchanged(monkeypatch, tmp_path):
    calls = []

    class _Log:
        complete = True

    def fake_capture(port, logs, **kw):
        calls.append((port, logs, kw))
        return tmp_path / "a", tmp_path / "b", _Log()

    monkeypatch.setattr(bc, "capture", fake_capture)
    assert cli.main(["bringup", "--port", "COM5", "--logs", str(tmp_path)]) == 0
    assert calls[-1][2]["reset"] is True and calls[-1][2]["request_report"] is False
    assert calls[-1][2].get("prefix", "bringup") == "bringup"
    assert cli.main(["bringup", "--port", "COM5", "--no-reset", "--logs", str(tmp_path)]) == 0
    assert calls[-1][2]["reset"] is False and calls[-1][2]["request_report"] is True


@pytest.mark.parametrize("extra", [[], ["--no-reset"]])
def test_cli_bringup_controller_never_resets(monkeypatch, tmp_path, extra):
    calls = []

    class _Log:
        complete = False

    def fake_capture(port, logs, **kw):
        calls.append((port, logs, kw))
        return tmp_path / "a", tmp_path / "b", _Log()

    monkeypatch.setattr(bc, "capture", fake_capture)
    argv = ["bringup", "--board", "controller", "--port", "COM12", "--logs", str(tmp_path)]
    assert cli.main(argv + extra) == 1  # incomplete report
    (port, logs, kw) = calls[0]
    assert (port, logs) == ("COM12", tmp_path)
    assert kw["reset"] is False and kw["request_report"] is True
    assert kw["prefix"] == "controller-bringup"


def test_cli_bringup_controller_backup_dispatch(monkeypatch, tmp_path):
    calls = []

    def fake(port, logs):
        calls.append((port, logs))
        return tmp_path / "x.log", tmp_path / "x.bin", True

    monkeypatch.setattr(bc, "run_controller_pre_erase", fake)
    monkeypatch.setattr(
        bc, "run_pre_erase", lambda *a, **k: pytest.fail("sensor-node plan used for controller")
    )
    argv = ["bringup", "--board", "controller", "--port", "COM12", "--pre-erase"]
    assert cli.main(argv + ["--logs", str(tmp_path)]) == 0
    assert calls == [("COM12", tmp_path)]


def _backup_runner(code: int, size: int | None):
    def runner(argv):
        if "read-flash" in argv:
            if size is not None:
                with open(argv[-1], "wb") as f:
                    f.truncate(size)
            return code, "read\n"
        return 0, "ok\n"

    return runner


@pytest.mark.parametrize(
    "code,size",
    [(1, bc.CONTROLLER_FLASH_SIZE), (0, None), (0, 4096), (2, 4096), (0, 0x1000001)],
)
def test_controller_factory_backup_incomplete_is_not_ok(tmp_path, code, size):
    _, bin_path, ok = bc.run_controller_pre_erase(
        "COM11", tmp_path, runner=_backup_runner(code, size), executables={"esptool": "E"}
    )
    assert not ok
    assert not bin_path.exists()  # a partial image never sits under the backup name
    if size is not None:
        assert bin_path.with_name(bin_path.name + ".partial").exists()


def test_controller_backup_step_failure_is_not_ok(tmp_path):
    def runner(argv):
        if "read-flash" in argv:
            with open(argv[-1], "wb") as f:
                f.truncate(bc.CONTROLLER_FLASH_SIZE)
            return 0, ""
        return (1, "fail\n") if "flash-id" in argv else (0, "ok\n")

    _, _, ok = bc.run_controller_pre_erase("COM11", tmp_path, runner=runner)
    assert not ok


def test_cli_controller_backup_incomplete_exits_1(monkeypatch, tmp_path):
    monkeypatch.setattr(
        bc, "run_controller_pre_erase", lambda port, logs: (tmp_path / "x", tmp_path / "y", False)
    )
    argv = ["bringup", "--board", "controller", "--port", "COM12", "--pre-erase"]
    assert cli.main(argv + ["--logs", str(tmp_path)]) == 1


# ------------------------------------------------- HKL-EA8 main controller (ADR-0014)


def _fake_flash_runner(seen: list[list[str]], size: int = bc.HKL_EA8_FLASH_SIZE, code: int = 0):
    def runner(argv):
        seen.append(argv)
        if "read-flash" in argv:
            with open(argv[-1], "wb") as f:
                f.write(b"\xa5" * 16)
                f.truncate(size)
            return code, "read\n"
        return 0, "ok\n"

    return runner


def test_build_command_chip_defaults_to_esp32s3_and_accepts_esp32():
    assert bc.build_command("esptool", "COM1", "chip-id")[1:3] == ["--chip", "esp32s3"]
    assert bc.build_command("esptool", "COM1", "chip-id", chip="esp32")[1:3] == ["--chip", "esp32"]


@pytest.mark.parametrize("chip", ["esp32c3", "auto", "", "esp32s3 --baud"])
def test_build_command_rejects_unknown_chip(chip):
    with pytest.raises(bc.ForbiddenCommandError):
        bc.build_command("esptool", "COM1", "chip-id", chip=chip)


def test_hkl_ea8_plan_is_allowlisted_and_reads_full_flash(tmp_path):
    bin_path = tmp_path / "hkl-ea8-factory-x.bin"
    plan = bc.hkl_ea8_pre_erase_plan(bin_path)
    for tool, sub, args, after in plan:
        bc.build_command(tool, "COM8", sub, args, after=after, chip="esp32")
    reads = [s for s in plan if s[1] == "read-flash"]
    assert reads == [("esptool", "read-flash", ("0", "0x1000000", str(bin_path)), "no-reset")]
    assert bc.HKL_EA8_FLASH_SIZE == 0x1000000


def test_hkl_ea8_plan_backs_up_before_efuse_and_never_resets_into_the_app(tmp_path):
    plan = bc.hkl_ea8_pre_erase_plan(tmp_path / "f.bin")
    subs = [s[1] for s in plan]
    assert subs.index("chip-id") < subs.index("read-flash") < subs.index("summary")
    for tool, sub, _args, after in plan:
        if tool == "esptool" and sub != "version":
            assert after == "no-reset", sub


def test_run_hkl_ea8_backup(tmp_path):
    seen: list[list[str]] = []
    out, bin_path, ok = bc.run_hkl_ea8_pre_erase(
        "COM8",
        tmp_path,
        runner=_fake_flash_runner(seen),
        executables={"esptool": "E", "espefuse": "F"},
    )
    assert ok
    assert out.name.startswith("hkl-ea8-preerase-") and out.suffix == ".log"
    assert bin_path.name.startswith("hkl-ea8-factory-") and bin_path.suffix == ".bin"
    assert bin_path.stat().st_size == bc.HKL_EA8_FLASH_SIZE
    for argv in seen:
        if "version" not in argv:
            assert argv[argv.index("--chip") + 1] == "esp32"
        assert "hard-reset" not in argv
    digest = hashlib.sha256(bin_path.read_bytes()).hexdigest()
    sha_file = bin_path.with_name(bin_path.name + ".sha256")
    assert sha_file.read_text(encoding="utf-8") == f"{digest}  {bin_path.name}\n"


@pytest.mark.parametrize(("code", "size"), [(2, bc.HKL_EA8_FLASH_SIZE), (0, 4096)])
def test_hkl_ea8_backup_incomplete_is_not_ok(tmp_path, code, size):
    _, bin_path, ok = bc.run_hkl_ea8_pre_erase(
        "COM8", tmp_path, runner=_fake_flash_runner([], size=size, code=code)
    )
    assert not ok
    assert not bin_path.exists()
    assert bin_path.with_name(bin_path.name + ".partial").exists()
    assert not bin_path.with_name(bin_path.name + ".sha256").exists()


def test_controller_backup_also_writes_sha256(tmp_path):
    _, bin_path, ok = bc.run_controller_pre_erase(
        "COM11", tmp_path, runner=_fake_flash_runner([], size=bc.CONTROLLER_FLASH_SIZE)
    )
    assert ok
    assert bin_path.with_name(bin_path.name + ".sha256").is_file()


def test_cli_bringup_hkl_ea8_backup_dispatch(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        bc,
        "run_hkl_ea8_pre_erase",
        lambda port, logs: calls.append((port, logs)) or (tmp_path / "x", tmp_path / "y", True),
    )
    monkeypatch.setattr(bc, "run_controller_pre_erase", lambda *a, **k: pytest.fail("S3 plan used"))
    monkeypatch.setattr(bc, "run_pre_erase", lambda *a, **k: pytest.fail("sensor plan used"))
    argv = [
        "bringup",
        "--board",
        "hkl-ea8",
        "--port",
        "COM8",
        "--pre-erase",
        "--logs",
        str(tmp_path),
    ]
    assert cli.main(argv) == 0
    assert calls == [("COM8", tmp_path)]


def test_cli_bringup_hkl_ea8_incomplete_backup_exits_1(monkeypatch, tmp_path):
    monkeypatch.setattr(
        bc, "run_hkl_ea8_pre_erase", lambda port, logs: (tmp_path / "x", tmp_path / "y", False)
    )
    assert cli.main(["bringup", "--board", "hkl-ea8", "--port", "COM8", "--pre-erase"]) == 1


@pytest.mark.parametrize("extra", [[], ["--no-reset"]])
def test_cli_bringup_hkl_ea8_captures_without_reset(monkeypatch, tmp_path, extra):
    calls = []

    class _Log:
        complete = True

    def fake_capture(port, logs, **kw):
        calls.append((port, logs, kw))
        return tmp_path / "a", tmp_path / "b", _Log()

    monkeypatch.setattr(bc, "capture", fake_capture)
    argv = ["bringup", "--board", "hkl-ea8", "--port", "COM8", "--logs", str(tmp_path)]
    assert cli.main(argv + extra) == 0
    (port, logs, kw) = calls[0]
    assert (port, logs) == ("COM8", tmp_path)
    # CH340 auto-reset wiring is unverified: never pulse DTR/RTS, ask for a report.
    assert kw["reset"] is False and kw["request_report"] is True
    assert kw["prefix"] == "hkl-ea8-bringup"


def test_hkl_ea8_plan_skips_commands_the_esp32_rom_lacks(tmp_path):
    # Bench 2026-12-03: the classic ESP32 ROM answers get-security-info with
    # "FF00: Command not implemented", which failed the first backup run.
    subs = [s[1] for s in bc.hkl_ea8_pre_erase_plan(tmp_path / "f.bin")]
    assert "get-security-info" not in subs


def test_write_sha256_uses_lf_so_sha256sum_can_check_it(tmp_path):
    f = tmp_path / "img.bin"
    f.write_bytes(b"abc")
    raw = bc.write_sha256(f).read_bytes()
    assert raw == f"{hashlib.sha256(b'abc').hexdigest()}  img.bin\n".encode()
