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
    assert fl.rows_from_model({"footprints": [model_footprint("h", "R1", height=2_500_000)]}, {})[0].height == 2.5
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


def test_editor_selection_counts_footprints_and_their_parts():
    """A selected reference text or pad stands for its footprint; other items are left out.

    kicad-python's own ``get_selection()`` fails with an empty AssertionError
    on fields, which KiCad 10.0.9 users saw as an empty error message.

    @relation(PCB-006, scope=function)
    """
    bt = pytest.importorskip("kipy.board_types")
    pb = pytest.importorskip("kipy.proto.board.board_types_pb2")

    def footprint(kiid, field_id, pad_id):
        item = bt.FootprintInstance()
        item.proto.id.value = kiid
        item.proto.reference_field.text.id.value = field_id
        pad = pb.Pad()
        pad.id.value = pad_id
        item.definition.add_item(bt.Pad(pad))
        return item

    selected_fp = pb.FootprintInstance()
    selected_fp.id.value = "f1"
    field = pb.Field()
    field.id.id = 0
    field.text.id.value = "ref2"
    pad = pb.Pad()
    pad.id.value = "pad3"
    track = pb.Track()
    track.id.value = "t"
    board_fps = [footprint("f1", "ref1", "pad1"), footprint("f2", "ref2", "pad2"), footprint("f3", "ref3", "pad3")]

    assert fl.selected_footprints([selected_fp, field, pad, track], lambda: board_fps) == ["f1", "f2", "f3"]
    assert fl.selected_footprints([track], lambda: board_fps) == []

    def never():
        raise AssertionError("footprints only needed for parts")

    assert fl.selected_footprints([selected_fp, selected_fp], never) == ["f1"]


def test_error_text_never_ends_after_the_colon():
    """@relation(PCB-006, scope=function)"""
    from dentiler.errors import error_text

    assert error_text(AssertionError()) == "AssertionError"
    assert error_text(ValueError("bad")) == "bad"
    assert error_text(AssertionError("x")) == "AssertionError: x"


def test_editor_selection_skips_items_kicad_python_cannot_unpack():
    """@relation(PCB-006, scope=function)"""
    pytest.importorskip("kipy.board_types")
    from google.protobuf.any_pb2 import Any as AnyMessage
    from kipy.proto.board import board_types_pb2 as pb
    from kipy.proto.common.commands import editor_commands_pb2

    footprint = pb.FootprintInstance()
    footprint.id.value = "f1"
    field = pb.Field()
    field.text.id.value = "nowhere"
    unknown = AnyMessage(type_url="type.googleapis.com/kiapi.board.types.SomethingNew", value=b"")

    class Client:
        def send(self, command, response_type):
            assert isinstance(command, editor_commands_pb2.GetSelection)
            response = response_type()
            for message in (footprint, field):
                response.items.add().Pack(message)
            response.items.append(unknown)
            return response

    class Board:
        document = editor_commands_pb2.GetSelection().header.document
        _kicad = Client()

        def get_footprints(self):
            return []

    assert fl.editor_selection(Board()) == ["f1"]
