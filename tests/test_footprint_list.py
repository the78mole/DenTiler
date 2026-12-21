"""Tests for the footprint list (PCB-003) without wxPython."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin"))

from dentiler import footprint_list as fl  # noqa: E402
from dentiler import i18n  # noqa: E402


@pytest.fixture(autouse=True)
def english():
    i18n.set_language("en")
    yield
    i18n.set_language("en")


def model_footprint(kiid, reference, side="top", **extra):
    return {"id": kiid, "reference": reference, "side": side, **extra}


class Value:
    def __init__(self, value):
        self.value_field = type("F", (), {"text": type("T", (), {"value": value})()})()


def test_rows_are_sorted_naturally_with_values():
    """@relation(PCB-003, scope=function)"""
    model = {"footprints": [model_footprint("a", "R10"), model_footprint("b", "R2"), model_footprint("c", "C1")]}
    rows = fl.rows_from_model(model, {"b": Value("10k")})
    assert [row.reference for row in rows] == ["C1", "R2", "R10"]
    assert rows[1].value == "10k" and rows[0].value == ""


@pytest.mark.parametrize(
    ("rule", "tht", "flip", "sides", "text"),
    [
        (None, False, False, ["top"], "Top (settings)"),
        (None, False, True, ["top", "bottom"], "Both sides (settings)"),
        (None, True, True, ["top"], "Top (settings)"),
        ("bottom", True, False, ["bottom"], "Bottom"),
        ("both", True, False, ["top", "bottom"], "Both sides"),
        ("top", False, True, ["top"], "Top"),
    ],
)
def test_allowed_sides(rule, tht, flip, sides, text):
    """The list shows the sides the placement will allow (PLA-021, PLA-027).

    @relation(PCB-003, PLA-021, PLA-027, scope=function)
    """
    row = fl.rows_from_model({"footprints": [model_footprint("a", "J1", tht=tht, side_rule=rule)]}, {})[0]
    assert row.allowed_sides(flip) == sides
    assert fl.allowed_text(row, flip) == text


def test_cells_and_highlight():
    """@relation(PCB-003, PLA-026, scope=function)"""
    row = fl.rows_from_model(
        {"footprints": [model_footprint("a", "U1", side="bottom", locked=True, height=None, sheet="/Power/")]}, {}
    )[0]
    cells = fl.cells(row, False)
    assert cells[2] == "Bottom" and cells[3] == "yes" and cells[6] == "missing" and cells[7] == "/Power/"
    assert not fl.needs_height(row, True)  # locked
    row.locked = False
    assert fl.needs_height(row, True) and not fl.needs_height(row, False)
    row.height = 2.5
    assert fl.height_text(row) == "2.5 mm" and not fl.needs_height(row, True)
    assert len(cells) == len(fl.COLUMNS) and all(fl.column_label(key) for key in fl.COLUMNS)


def test_filter():
    row = fl.rows_from_model({"footprints": [model_footprint("a", "R1", sheet="/Power/")]}, {"a": Value("10k")})[0]
    assert fl.matches(row, "") and fl.matches(row, "r1") and fl.matches(row, "POWER") and fl.matches(row, "10K")
    assert not fl.matches(row, "C1")


def test_side_rule_labels():
    assert [fl.side_rule_label(rule) for rule in fl.SIDE_RULES] == [
        "As in the settings", "Top only", "Bottom only", "Both sides"
    ]


def test_without_flipping_every_footprint_keeps_its_side():
    """KiCad before 10.0.6 cannot flip; the list shows what the core will do.

    @relation(PCB-003, PLA-021, PLA-027, scope=function)
    """
    rows = fl.rows_from_model(
        {"footprints": [model_footprint("a", "J1", tht=True, side_rule="bottom"), model_footprint("b", "R1")]}, {}
    )
    j1, r1 = rows
    assert j1.allowed_sides(True, can_flip=False) == ["top"]
    assert fl.allowed_text(j1, True, can_flip=False) == "Top (flipping needs KiCad 10.0.6)"
    assert fl.allowed_text(r1, True, can_flip=False) == "Top (settings)"


def test_fresh_footprints_come_from_the_board():
    """@relation(PCB-003, scope=function)"""

    class Kiid:
        def __init__(self, value):
            self.value = value

    class Footprint:
        def __init__(self, value):
            self.id = Kiid(value)

    class Board:
        def get_footprints(self):
            return [Footprint("a"), Footprint("b"), Footprint("c")]

    assert [fp.id.value for fp in fl.fresh_footprints(Board(), ["c", "a"])] == ["a", "c"]


def test_taking_over_the_editor_selection_clears_a_hiding_filter():
    """@relation(PCB-006, scope=function)"""
    rows = fl.rows_from_model({"footprints": [model_footprint("a", "R1"), model_footprint("b", "C1")]}, {})
    assert not fl.hidden_by_filter(rows, ["a"], "R")
    assert fl.hidden_by_filter(rows, ["a", "b"], "R")
    assert not fl.hidden_by_filter(rows, ["a", "b"], "")
    assert not fl.hidden_by_filter(rows, ["unknown"], "R")
    assert fl.after_take_over(rows, ["a", "b"], "R") == ("", {"a", "b"})
    assert fl.after_take_over(rows, ["a"], "R") == ("R", {"a"})


def test_editor_selection_keeps_only_footprints():
    """@relation(PCB-006, scope=function)"""
    FootprintInstance = pytest.importorskip("kipy.board_types").FootprintInstance

    class Kiid:
        def __init__(self, value):
            self.value = value

    class Track:
        id = Kiid("t")

    footprint = FootprintInstance()
    footprint.proto.id.value = "f"

    class Board:
        def get_selection(self):
            return [Track(), footprint]

    assert fl.editor_selection(Board()) == ["f"]
