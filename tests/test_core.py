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


MM = 1_000_000


def board_with_outline(size):
    """A board in the format of digger-board, square with ``size`` mm or without an edge."""
    points = [[0, 0], [size * MM, 0], [size * MM, size * MM], [0, size * MM], [0, 0]] if size else []
    return {"layers": [{"name": "F.Cu"}, {"name": "B.Cu"}], "outline": [{"points": points, "width": 0}] if size else []}


def pad(kiid, x, net):
    """The pad of footprint ``kiid`` at its origin (x mm, 50 mm)."""
    return {"id": f"{kiid}-1", "net": net, "component": kiid.upper(), "position": [x * MM, 50 * MM]}


def footprint(kiid, x, half=1):
    """A footprint at (x mm, 50 mm) with a square courtyard; its pad comes from :func:`pad`."""
    x0, x1, y0, y1 = (x - half) * MM, (x + half) * MM, (50 - half) * MM, (50 + half) * MM
    return {
        "id": kiid,
        "reference": kiid.upper(),
        "position": [x * MM, 50 * MM],
        "side": "top",
        "courtyard": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
        "pads": [f"{kiid}-1"],
    }


def test_core_places_a_board(built_core):
    """The plugin sends a board and gets placements and figures back.

    @relation(ARCH-007, PLA-001, PLA-042, PLA-043, scope=function)
    """
    import dentiler_place

    board = {
        **board_with_outline(20),
        "pads": [pad("r1", 30, "A"), pad("r2", 35, "A"), pad("r3", 40, "A")],
        # r3 is far too big for the board.
        "footprints": [footprint("r1", 30), footprint("r2", 35), footprint("r3", 40, half=30)],
    }
    result = core.run_core("place", {"board": board, "settings": {"scope": "unplaced", "time_limit": 5}})
    assert sorted(p["id"] for p in result["placements"]) == ["r1", "r2"]
    assert [item["reference"] for item in result["unplaced"]] == ["R3"]
    lines = dentiler_place.summary(result)
    assert lines[0] == "Moved footprints: 2"
    assert "Found no room for: R3" in lines
    assert any(line.startswith("Wire length:") for line in lines)


def test_place_without_outline_is_reported(built_core):
    with pytest.raises(core.CoreError) as error:
        core.run_core("place", {"board": board_with_outline(None)})
    assert error.value.code == "no_board_outline"


def test_flipped_footprints_are_reported(built_core):
    """A footprint that may only lie on the bottom side is flipped (PLA-027).

    @relation(PLA-021, PLA-027, scope=function)
    """
    import dentiler_place

    board = {**board_with_outline(20), "footprints": [{**footprint("j1", 40), "pads": [], "tht": True, "side_rule": "bottom"}]}
    result = core.run_core("place", {"board": board, "settings": {"scope": "unplaced"}})
    assert result["placements"][0]["side"] == "bottom" and result["placements"][0]["flipped"] is True
    assert "Flipped to the other side: J1" in dentiler_place.summary(result)
    result = core.run_core("place", {"board": board, "settings": {"scope": "unplaced", "can_flip": False}})
    assert result["placements"][0]["flipped"] is False
    lines = dentiler_place.summary(result)
    assert any("10.0.6" in line and "J1" in line for line in lines)


def progress_board(count=6):
    return {
        **board_with_outline(30),
        "pads": [pad(f"r{k}", 40 + 3 * k, "A") for k in range(count)],
        "footprints": [footprint(f"r{k}", 40 + 3 * k) for k in range(count)],
    }


def test_progress_is_reported(built_core):
    """@relation(PLA-044, scope=function)"""
    events = []

    def on_progress(event):
        if event is not None:
            events.append(event)
        return True

    result = core.run_core_with_progress(
        "place", {"board": progress_board(), "settings": {"scope": "unplaced"}}, on_progress
    )
    assert len(result["placements"]) == 6
    assert events and events[0]["phase"] == "start" and events[0]["total"] == 6


def test_cancel_stops_the_core(built_core):
    """Cancelling ends the core and returns nothing to apply.

    @relation(PLA-041, scope=function)
    """
    calls = []

    def on_progress(event):
        calls.append(event)
        return False

    with pytest.raises(core.Cancelled):
        core.run_core_with_progress(
            "place",
            {"board": progress_board(), "settings": {"scope": "unplaced", "iterations": 50_000_000, "time_limit": 60}},
            on_progress,
        )
    assert len(calls) == 1


def test_errors_come_through_with_progress(built_core):
    with pytest.raises(core.CoreError) as error:
        core.run_core_with_progress("place", {"board": board_with_outline(None)}, lambda event: True)
    assert error.value.code == "no_board_outline"


@pytest.mark.parametrize(
    ("event", "fraction"),
    [
        ({"phase": "start", "done": 0, "total": 10}, 0.0),
        ({"phase": "start", "done": 5, "total": 10}, 0.1),
        ({"phase": "optimise", "done": 0, "total": 100, "seconds": 0}, 0.2),
        ({"phase": "optimise", "done": 50, "total": 100, "seconds": 1}, 0.6),
        ({"phase": "optimise", "done": 10, "total": 100, "seconds": 9}, 0.92),
        ({"phase": "optimise", "done": 10, "total": 100, "seconds": 20}, 1.0),
    ],
)
def test_progress_fraction(event, fraction):
    """@relation(PLA-044, scope=function)"""
    assert core.progress_fraction(event, 10.0) == pytest.approx(fraction)


def test_progress_text():
    import dentiler_place

    assert dentiler_place.progress_text({"phase": "start", "done": 2, "total": 7}) == (
        "Finding a first place: 2 of 7 footprints"
    )
    assert dentiler_place.progress_text({"phase": "optimise"}) == "Optimising the placement..."


def test_empty_report_shows_no_window(monkeypatch):
    """Closing the footprint list says nothing, so no empty window appears.

    @relation(ARCH-006, scope=function)
    """
    import dentiler_place
    from dentiler import kicad_backend, wx_check

    asked = []
    monkeypatch.setattr(kicad_backend, "kicad_version", lambda: asked.append("version") or (9, 0, 0))
    monkeypatch.setattr(wx_check, "wx_problem", lambda: asked.append("wx") or "no wx")
    assert dentiler_place.report(lambda say: 0) == 0
    assert asked == []


def test_payload_that_is_not_json_starts_no_core(built_core, monkeypatch):
    """@relation(PLA-041, scope=function)"""
    started = []
    monkeypatch.setattr(core.subprocess, "Popen", lambda *args, **kwargs: started.append(args))
    with pytest.raises(TypeError):
        core.run_core_with_progress("place", {"board": object()}, lambda event: True)
    assert started == []
