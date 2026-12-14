"""Tests für den Start des Platzierungs-Kerns aus dem Plugin.

Die Tests starten den gebauten Kern aus ``target/debug``. Im Workflow muss er
vorhanden sein, lokal baut ihn ``cargo build``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin"))

from dentiler import core  # noqa: E402
from dentiler.kicad_backend import footprint_summary, shows_plugin_output  # noqa: E402

BUILT = ROOT / "target" / "debug" / core.executable_name()


@pytest.fixture
def built_core(monkeypatch) -> Path:
    if not BUILT.is_file():
        if os.environ.get("CI"):
            pytest.fail(f"Kern fehlt: {BUILT}. cargo build vergessen?")
        pytest.skip("Kern nicht gebaut (cargo build)")
    monkeypatch.setenv(core.ENV_OVERRIDE, str(BUILT))
    return BUILT


def test_kern_nennt_version_und_plattform(built_core):
    """@relation(ARCH-007, ARCH-009, scope=function)"""
    info = core.require_protocol()
    assert info["name"] == "dentiler-core"
    assert info["protocol"] >= core.REQUIRED_PROTOCOL


def test_kern_beantwortet_eine_anfrage(built_core):
    """@relation(ARCH-007, scope=function)"""
    assert core.ping()["protocol"] >= 1


def test_unbekanntes_kommando_wird_gemeldet(built_core):
    """@relation(ARCH-007, scope=function)"""
    with pytest.raises(core.CoreError) as error:
        core.run_core("fliegen")
    assert error.value.code == "unknown_command"


def test_aelterer_kern_wird_abgelehnt(built_core):
    """@relation(ARCH-009, scope=function)"""
    with pytest.raises(core.CoreError) as error:
        core.require_protocol(needed=999)
    assert error.value.code == "incompatible_core"


def test_ausgabe_erst_ab_kicad_10_0_1_sichtbar():
    """@relation(ARCH-006, scope=function)"""
    assert not shows_plugin_output(None)
    assert not shows_plugin_output((9, 0, 7))
    assert not shows_plugin_output((10, 0, 0))
    assert shows_plugin_output((10, 0, 1))


def test_bauteile_werden_gezaehlt():
    class Footprint:
        def __init__(self, locked: bool):
            self.locked = locked

    assert footprint_summary([Footprint(True), Footprint(False), Footprint(False)]) == {"total": 3, "locked": 1}


def test_info_meldet_den_kern(built_core, capsys):
    """@relation(PCB-001, scope=function)"""
    import dentiler_info

    lines: list[str] = []
    assert dentiler_info.report(lines.append) == 0
    assert any(line.startswith("Platzierungs-Kern: ") for line in lines)
    assert lines[0].startswith("DenTiler ")
