"""Tests for starting the placement core from the plugin.

The tests start the built core from ``target/debug``. In the workflow it must
be present; locally ``cargo build`` builds it.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin"))

from dentiler import core, i18n  # noqa: E402
from dentiler.kicad_backend import footprint_summary, shows_plugin_output  # noqa: E402

BUILT = ROOT / "target" / "debug" / core.executable_name()


@pytest.fixture(autouse=True)
def english():
    """Messages in English, whatever the machine running the tests uses."""
    i18n.set_language("en")
    yield
    i18n.set_language("en")


@pytest.fixture
def built_core(monkeypatch) -> Path:
    if not BUILT.is_file():
        if os.environ.get("CI"):
            pytest.fail(f"Core missing: {BUILT}. Forgot cargo build?")
        pytest.skip("Core not built (cargo build)")
    monkeypatch.setenv(core.ENV_OVERRIDE, str(BUILT))
    return BUILT


def test_core_reports_version_and_platform(built_core):
    """@relation(ARCH-007, ARCH-009, scope=function)"""
    info = core.require_protocol()
    assert info["name"] == "dentiler-core"
    assert info["protocol"] >= core.REQUIRED_PROTOCOL


def test_core_answers_a_request(built_core):
    """@relation(ARCH-007, scope=function)"""
    assert core.ping()["protocol"] >= 1


def test_unknown_command_is_reported(built_core):
    """@relation(ARCH-007, scope=function)"""
    with pytest.raises(core.CoreError) as error:
        core.run_core("fly")
    assert error.value.code == "unknown_command"


def test_older_core_is_rejected(built_core):
    """@relation(ARCH-009, scope=function)"""
    with pytest.raises(core.CoreError) as error:
        core.require_protocol(needed=999)
    assert error.value.code == "incompatible_core"


def test_missing_core_names_the_platform(tmp_path, monkeypatch):
    """@relation(ARCH-008, scope=function)"""
    monkeypatch.delenv(core.ENV_OVERRIDE, raising=False)
    with pytest.raises(core.CoreNotFoundError) as error:
        core.find_core(tmp_path)
    assert core.platform_tag() in str(error.value)
    i18n.set_language("de")
    with pytest.raises(core.CoreNotFoundError) as error:
        core.find_core(tmp_path)
    assert str(error.value).startswith("Kein Platzierungs-Kern für die Plattform")


def test_output_visible_from_kicad_10_0_1():
    """@relation(ARCH-006, scope=function)"""
    assert not shows_plugin_output(None)
    assert not shows_plugin_output((9, 0, 7))
    assert not shows_plugin_output((10, 0, 0))
    assert shows_plugin_output((10, 0, 1))


def test_footprints_are_counted():
    class Footprint:
        def __init__(self, locked: bool):
            self.locked = locked

    assert footprint_summary([Footprint(True), Footprint(False), Footprint(False)]) == {"total": 3, "locked": 1}


def test_info_reports_the_core(built_core, capsys):
    """@relation(PCB-001, scope=function)"""
    import dentiler_info

    lines: list[str] = []
    assert dentiler_info.report(lines.append) == 0
    assert any(line.startswith("Placement core: ") for line in lines)
    assert lines[0].startswith("DenTiler ")


def test_info_speaks_german(built_core):
    """@relation(PCB-001, ARCH-012, scope=function)"""
    import dentiler_info

    i18n.set_language("de")
    lines: list[str] = []
    assert dentiler_info.report(lines.append) == 0
    assert any(line.startswith("Platzierungs-Kern: ") for line in lines)
    assert "Sprache: de" in lines


def test_override_must_be_an_executable_core(tmp_path, monkeypatch):
    """Only an executable file named dentiler-core is started (ARCH-008).

    @relation(ARCH-008, scope=function)
    """
    other = tmp_path / ("sh.exe" if os.name == "nt" else "sh")
    other.write_text("#!/bin/sh\n")
    other.chmod(0o755)
    monkeypatch.setenv(core.ENV_OVERRIDE, str(other))
    with pytest.raises(core.CoreNotFoundError, match="must be named"):
        core.find_core()

    folder = tmp_path / core.executable_name()
    folder.mkdir()
    monkeypatch.setenv(core.ENV_OVERRIDE, str(folder))
    with pytest.raises(core.CoreNotFoundError, match="does not point to a file"):
        core.find_core()

    with pytest.raises(core.CoreNotFoundError, match="not a file"):
        core.run_core("ping", path=tmp_path / "missing" / core.executable_name())

    if os.name != "nt":
        named = tmp_path / "bin" / core.executable_name()
        named.parent.mkdir()
        named.write_text("#!/bin/sh\n")
        named.chmod(0o644)
        with pytest.raises(core.CoreNotFoundError, match="not executable"):
            core.check_core_path(named)
        named.chmod(0o755)
        assert core.check_core_path(named) == named.resolve()
