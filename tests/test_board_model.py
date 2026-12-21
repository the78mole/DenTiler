"""Tests for reading the board into the model of the placement core.

The tests build footprints, shapes and zones with kicad-python itself, so they
check the use of its API without a running KiCad.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin"))

pytest.importorskip("kipy")

from kipy.board_types import (  # noqa: E402
    BoardArc,
    BoardRectangle,
    BoardSegment,
    BoardText,
    Field,
    FootprintInstance,
    Net,
    Pad,
    Track,
    Zone,
)
from kipy.geometry import Angle, PolygonWithHoles, PolyLine, PolyLineNode, Vector2  # noqa: E402
from kipy.proto.board.board_types_pb2 import (  # noqa: E402
    BoardLayer,
    PadType,
    PlacementRuleSourceType,
    ZoneType,
)

from dentiler import board_model as bm  # noqa: E402
from dentiler import schematic, settings  # noqa: E402


def make_footprint(
    kiid: str,
    reference: str,
    x: float,
    y: float,
    rotation: float = 0.0,
    pads: list[tuple[float, float, str]] = (),
    courtyard: tuple[float, float, float, float] | None = (-2, -1, 2, 1),
    height: str | None = None,
    tht: bool = False,
    side: str | None = None,
) -> FootprintInstance:
    """Footprint built at the origin and then moved and rotated like KiCad does."""
    fp = FootprintInstance()
    fp.id.value = kiid
    fp.reference_field.text.value = reference
    fp.layer = BoardLayer.BL_F_Cu
    for number, (px, py, net) in enumerate(pads, start=1):
        pad = Pad()
        pad.id.value = f"{kiid}-{number}"
        pad.number = str(number)
        pad.position = Vector2.from_xy_mm(px, py)
        pad.net = Net(name=net)
        if tht:
            pad.pad_type = PadType.PT_PTH
        fp.definition.add_item(pad)
    if courtyard:
        rect = BoardRectangle()
        rect.layer = BoardLayer.BL_F_CrtYd
        rect.top_left = Vector2.from_xy_mm(courtyard[0], courtyard[1])
        rect.bottom_right = Vector2.from_xy_mm(courtyard[2], courtyard[3])
        fp.definition.add_item(rect)
    if height is not None:
        field = Field()
        field.name = bm.HEIGHT_FIELD
        field.text.value = height
        fp.definition.add_item(field)
    if side is not None:
        field = Field()
        field.name = bm.SIDE_FIELD
        field.text.value = side
        fp.definition.add_item(field)
    fp.position = Vector2.from_xy_mm(x, y)
    fp.orientation = Angle.from_degrees(rotation)
    return fp


def segment(x0, y0, x1, y1, layer=BoardLayer.BL_Edge_Cuts) -> BoardSegment:
    shape = BoardSegment()
    shape.layer = layer
    shape.start = Vector2.from_xy_mm(x0, y0)
    shape.end = Vector2.from_xy_mm(x1, y1)
    return shape


def polygon(points: list[tuple[float, float]]) -> PolygonWithHoles:
    line = PolyLine()
    for x, y in points:
        line.append(PolyLineNode.from_point(Vector2.from_xy_mm(x, y)))
    line.closed = True
    result = PolygonWithHoles()
    result.outline = line
    return result


def rule_area(points, **flags) -> Zone:
    zone = Zone()
    zone.type = ZoneType.ZT_RULE_AREA
    zone.layers = [BoardLayer.BL_F_Cu, BoardLayer.BL_B_Cu]
    zone.outline = polygon(points)
    zone.name = flags.pop("name", "")
    area = zone.rule_area_settings
    for key, value in flags.items():
        setattr(area, key, value)
    return zone


# --- plain helpers ----------------------------------------------------------


def test_rotation_matches_kicad():
    """@relation(ARCH-007, scope=function)"""
    for degrees in (0, 30, 90, 180, -90, 135):
        expected = Vector2.from_xy(1_000_000, 2_000_000).rotate(Angle.from_degrees(degrees), Vector2.from_xy(0, 0))
        x, y = bm.rotate(1_000_000, 2_000_000, degrees)
        # kicad-python truncates to whole nanometres.
        assert abs(x - expected.x) <= 2 and abs(y - expected.y) <= 2


def test_arc_points_follow_the_arc():
    points = bm.arc_points((10.0, 0.0), (0.0, 10.0), (-10.0, 0.0), segments=8)
    assert points[0] == (10.0, 0.0) and points[-1] == (-10.0, 0.0)
    assert all(abs(math.hypot(*p) - 10.0) < 1e-9 for p in points)
    assert all(p[1] > -1e-9 for p in points), "runs through the mid point, not the other way"
    other_way = bm.arc_points((10.0, 0.0), (0.0, -10.0), (-10.0, 0.0), segments=8)
    assert all(p[1] < 1e-9 for p in other_way)


def test_segments_are_chained_into_loops():
    m = 1_000_000
    square = [[(0, 0), (m, 0)], [(m, m), (m, 0)], [(m, m), (0, m)], [(0, 0), (0, m)]]
    loops = bm.chain_loops(square)
    assert len(loops) == 1
    assert sorted(loops[0]) == [(0, 0), (0, m), (m, 0), (m, m)]
    assert bm.chain_loops([[(0, 0), (m, 0)], [(m, 0), (m, m)]]) == []


@pytest.mark.parametrize(
    ("text", "value"),
    [("3mm", 3.0), ("3,2 mm", 3.2), ("4", 4.0), ("100mil", 2.54), ("0.5 in", 12.7), ("high", None), (None, None)],
)
def test_lengths(text, value):
    """@relation(PLA-025, PLA-026, scope=function)"""
    assert bm.parse_length(text) == value


def test_point_in_polygon():
    square = [(0, 0), (10, 0), (10, 10), (0, 10)]
    assert bm.point_in_polygon((5, 5), square)
    assert not bm.point_in_polygon((15, 5), square)


# --- kicad-python objects ---------------------------------------------------


def test_footprint_in_board_coordinates():
    """Courtyard and pads come in nanometres on the board, pads as digger-board names them;
    the core takes the rotation of the footprint out.

    @relation(ARCH-003, ARCH-007, PLA-026, scope=function)
    """
    fp = make_footprint("k1", "R1", 10, 20, rotation=90, pads=[(1, 0, "GND"), (-1, 0, "")], height="3 mm")
    model = bm.footprint_model(fp, "/Power/", ["grp"], routed=True)
    assert model["position"] == [10_000_000, 20_000_000]
    assert model["rotation"] == 90.0
    assert bm.bbox(model["courtyard"]) == {"min": [9_000_000, 18_000_000], "max": [11_000_000, 22_000_000]}
    assert model["pads"] == [
        {"id": "k1-1", "net": "GND", "component": "R1", "number": "1", "position": [10_000_000, 19_000_000], "drill": None},
        {"id": "k1-2", "net": "", "component": "R1", "number": "2", "position": [10_000_000, 21_000_000], "drill": None},
    ]
    assert model["height"] == 3_000_000
    assert model["sheet"] == "/Power/" and model["groups"] == ["grp"] and model["routed"] is True
    assert model["tht"] is False and model["side"] == "top"
    assert model["side_rule"] is None


@pytest.mark.parametrize(
    ("text", "rule"),
    [("top", "top"), (" Bottom ", "bottom"), ("B.Cu", "bottom"), ("both", "both"), ("beide", "both"), ("", None),
     ("sideways", None), (None, None)],
)
def test_side_field(text, rule):
    """@relation(PLA-027, scope=function)"""
    assert bm.parse_side(text) == rule


def test_side_field_in_model():
    """@relation(PLA-027, scope=function)"""
    fp = make_footprint("k9", "J9", 0, 0, side="bottom", tht=True, pads=[(0, 0, "A")])
    assert bm.footprint_model(fp, None, [], False)["side_rule"] == "bottom"


def test_through_hole_and_missing_courtyard():
    """@relation(PLA-013, scope=function)"""
    fp = make_footprint("k2", "J1", 0, 0, pads=[(0, 0, "A")], courtyard=None, tht=True)
    assert bm.is_through_hole(fp)
    assert bm.footprint_model(fp, None, [], False) is None
    box = type("Box", (), {"pos": Vector2.from_xy_mm(-1, -2), "size": Vector2.from_xy_mm(2, 4)})()
    model = bm.footprint_model(fp, None, [], False, fallback=box)
    assert model["courtyard"] == [[-1_000_000, -2_000_000], [1_000_000, -2_000_000], [1_000_000, 2_000_000], [-1_000_000, 2_000_000]]
    assert model["height"] is None


def test_board_outline_from_segments_and_arcs():
    arc = BoardArc()
    arc.layer = BoardLayer.BL_Edge_Cuts
    arc.start = Vector2.from_xy_mm(10, 10)
    arc.mid = Vector2.from_xy_mm(5, 15)
    arc.end = Vector2.from_xy_mm(0, 10)
    shapes = [segment(0, 0, 10, 0), segment(10, 0, 10, 10), arc, segment(0, 10, 0, 0), segment(0, 0, 3, 3, BoardLayer.BL_F_SilkS)]
    outlines = bm.board_outlines(shapes)
    assert len(outlines) == 1
    points = outlines[0]["points"]
    assert outlines[0]["width"] == 0 and points[0] == points[-1]  # closed polyline of digger-board
    assert all(isinstance(value, int) for point in points for value in point)
    assert max(y for _, y in points) == pytest.approx(15_000_000, abs=1_000)


def test_rule_areas():
    """@relation(PLA-012, PLA-020, scope=function)"""
    square = [(0, 0), (5, 0), (5, 5), (0, 5)]
    keepout = bm.rule_area_model(rule_area(square, keepout_footprints=True, name="no parts"))
    assert keepout["keepout_footprints"] is True and keepout["placement"] is None
    assert keepout["layers"] == ["F.Cu", "B.Cu"]
    assert keepout["polygon"] == [[0, 0], [5_000_000, 0], [5_000_000, 5_000_000], [0, 5_000_000]]
    area = bm.rule_area_model(
        rule_area(
            square,
            placement_enabled=True,
            placement_source_type=PlacementRuleSourceType.PRST_SHEET_NAME,
            placement_source="/Power/",
        )
    )
    assert area["placement"] == {"kind": "sheet", "source": "/Power/"}
    assert bm.rule_area_model(rule_area(square, keepout_tracks=True)) is None


def test_routed_footprints():
    """@relation(PLA-005, scope=function)"""
    fp = make_footprint("k3", "U1", 10, 10, pads=[(1, 0, "SIG")])
    free = make_footprint("k4", "U2", 20, 10, pads=[(1, 0, "SIG")])
    track = Track()
    track.start = Vector2.from_xy_mm(11, 10)
    track.end = Vector2.from_xy_mm(15, 10)
    track.net = Net(name="SIG")
    assert bm.routed_footprints([fp, free], [track], []) == {"k3"}
    # A track ending at the edge of a big pad, away from its centre.
    edge = Track()
    edge.start = Vector2.from_xy_mm(21.8, 10)
    edge.end = Vector2.from_xy_mm(25, 10)
    edge.net = Net(name="SIG")
    pad = free.definition.pads[0]
    box = type("Box", (), {"pos": Vector2.from_xy_mm(20, 9), "size": Vector2.from_xy_mm(2, 2)})()
    assert bm.routed_footprints([free], [edge], []) == set()
    assert bm.routed_footprints([free], [edge], [], {pad.id.value: box}) == {"k4"}


def test_bounding_boxes_survive_missing_items():
    """kicad-python drops items without a box from the list, so ask one by one."""

    class Board:
        def get_item_bounding_box(self, items):
            if isinstance(items, list):
                return ["box-b"]
            return None if items.id.value == "a" else "box-b"

    a = make_footprint("a", "A", 0, 0)
    b = make_footprint("b", "B", 0, 0)
    assert bm.bounding_boxes(Board(), [a, b]) == {"b": "box-b"}
    assert bm.bounding_boxes(Board(), []) == {}


def test_height_areas_from_shapes_and_texts():
    """@relation(PLA-025, scope=function)"""
    user = BoardLayer.BL_User_3

    class Board:
        def get_layer_by_name(self, name):
            return user if name == "DT.MaxH.Top" else BoardLayer.BL_UNDEFINED

    rect = BoardRectangle()
    rect.layer = user
    rect.top_left = Vector2.from_xy_mm(0, 0)
    rect.bottom_right = Vector2.from_xy_mm(10, 10)
    label = BoardText()
    label.layer = user
    label.position = Vector2.from_xy_mm(5, 5)
    label.value = "2.5mm"
    far_label = BoardText()
    far_label.layer = user
    far_label.position = Vector2.from_xy_mm(50, 50)
    far_label.value = "1mm"
    areas = bm.height_areas(Board(), [rect], [label, far_label], [])
    assert areas == [
        {"polygon": [[0, 0], [10_000_000, 0], [10_000_000, 10_000_000], [0, 10_000_000]], "side": "top", "max_height": 2_500_000}
    ]


class FakeBoard:
    """Records the commit calls of :func:`apply_placements`."""

    def __init__(self):
        self.calls = []

    def begin_commit(self):
        self.calls.append("begin")
        return "commit"

    def update_items(self, items):
        self.calls.append(("update", [item.id.value for item in items]))
        # What KiCad receives: the footprints as they are sent over the API.
        self.sent = [FootprintInstance(item.proto) for item in items]

    def flip_items(self, items):
        """Flips left/right at x = 0 and answers like kicad-python 0.9.3 does.

        It copies the new state into the item passed in and returns a fresh one.
        """
        self.calls.append(("flip", [item.id.value for item in items]))
        flipped = []
        for item in items:
            if item.id.value == "refuse":
                continue
            updated = FootprintInstance(item.proto)
            updated.layer = BoardLayer.BL_B_Cu if item.layer == BoardLayer.BL_F_Cu else BoardLayer.BL_F_Cu
            updated.proto.position.x_nm = -item.position.x
            for pad in updated.definition.pads:
                pad.position = Vector2.from_xy(-pad.position.x, pad.position.y)
            updated.proto.orientation.CopyFrom(Angle.from_degrees(180.0 - item.orientation.degrees).proto)
            item.proto.CopyFrom(updated.proto)
            flipped.append(FootprintInstance(updated.proto))
        return flipped

    def push_commit(self, commit, message):
        self.calls.append(("push", message))

    def drop_commit(self, commit):
        self.calls.append("drop")


def test_placements_are_one_commit():
    """@relation(PLA-040, PLA-003, scope=function)"""
    fp = make_footprint("k5", "R5", 0, 0, pads=[(1, 0, "A")])
    locked = make_footprint("k6", "R6", 0, 0)
    locked.locked = True
    board = FakeBoard()
    placements = [
        {"id": "k5", "position": [12.5, 7.0], "rotation": 90.0},
        {"id": "k6", "position": [1.0, 1.0], "rotation": 0.0},
        {"id": "gone", "position": [1.0, 1.0], "rotation": 0.0},
    ]
    count = bm.apply_placements(board, {"k5": fp, "k6": locked}, placements, "DenTiler")
    assert count == 1
    assert board.calls == ["begin", ("update", ["k5"]), ("push", "DenTiler")]
    assert (fp.position.x, fp.position.y) == (12_500_000, 7_000_000)
    assert fp.orientation.degrees == 90.0
    pad = fp.definition.pads[0].position
    assert (pad.x, pad.y) == (12_500_000, 6_000_000)
    assert bm.apply_placements(FakeBoard(), {}, [], "x") == 0


def test_flips_are_in_the_same_commit():
    """@relation(PLA-021, PLA-040, scope=function)"""
    stay = make_footprint("k7", "R7", 0, 0)
    flip = make_footprint("k8", "R8", 0, 0)
    board = FakeBoard()
    placements = [
        {"id": "k7", "position": [1.0, 1.0], "rotation": 0.0, "side": "top", "flipped": False},
        {"id": "k8", "position": [2.0, 2.0], "rotation": 180.0, "side": "bottom", "flipped": True},
    ]
    assert bm.apply_placements(board, {"k7": stay, "k8": flip}, placements, "DenTiler") == 2
    assert board.calls == ["begin", ("flip", ["k8"]), ("update", ["k7", "k8"]), ("push", "DenTiler")]
    sent = board.sent[1]
    assert sent.layer == BoardLayer.BL_B_Cu and sent.orientation.degrees == 180.0


def test_pads_of_a_flipped_footprint_move_with_it():
    """The pads go to the new position, not stay where the flip put them.

    @relation(PLA-021, scope=function)
    """
    fp = make_footprint("k12", "R12", 50, 10, pads=[(1, 0, "A")])
    board = FakeBoard()
    placements = [{"id": "k12", "position": [20.0, 5.0], "rotation": 0.0, "side": "bottom", "flipped": True}]
    assert bm.apply_placements(board, {"k12": fp}, placements, "DenTiler") == 1
    sent = board.sent[0]
    assert sent.layer == BoardLayer.BL_B_Cu
    assert (sent.position.x, sent.position.y) == (20_000_000, 5_000_000)
    pad = sent.definition.pads[0].position
    assert (pad.x, pad.y) == (21_000_000, 5_000_000)


def test_flip_follows_the_side_the_footprint_has_now():
    """The user flipped footprints in the editor while the core ran.

    @relation(PLA-021, scope=function)
    """
    moved_down = make_footprint("k10", "R10", 0, 0)
    moved_down.layer = BoardLayer.BL_B_Cu
    already = make_footprint("k11", "R11", 0, 0)
    already.layer = BoardLayer.BL_B_Cu
    board = FakeBoard()
    placements = [
        {"id": "k10", "position": [1.0, 1.0], "rotation": 0.0, "side": "top", "flipped": False},
        {"id": "k11", "position": [2.0, 2.0], "rotation": 0.0, "side": "bottom", "flipped": True},
    ]
    assert bm.apply_placements(board, {"k10": moved_down, "k11": already}, placements, "DenTiler") == 2
    assert board.calls[1] == ("flip", ["k10"])
    assert moved_down.layer == BoardLayer.BL_F_Cu and already.layer == BoardLayer.BL_B_Cu


def test_refused_flip_drops_the_commit():
    """@relation(PLA-040, scope=function)"""
    refuse = make_footprint("refuse", "R9", 0, 0)
    board = FakeBoard()
    placements = [{"id": "refuse", "position": [1.0, 1.0], "rotation": 0.0, "flipped": True}]
    with pytest.raises(RuntimeError, match="R9"):
        bm.apply_placements(board, {"refuse": refuse}, placements, "DenTiler")
    assert board.calls[-1] == "drop"


def test_can_flip_needs_kicad_10_0_6():
    """@relation(PLA-021, scope=function)"""
    assert bm.can_flip(FakeBoard(), (10, 0, 6))
    assert not bm.can_flip(FakeBoard(), (10, 0, 5))
    assert not bm.can_flip(FakeBoard(), None)
    assert not bm.can_flip(object(), (10, 0, 8))


# --- schematic ----------------------------------------------------------------


ROOT_SCH = """(kicad_sch (version 20250114) (uuid "root-uuid")
  (sheet (at 10 10) (uuid "s-power")
    (property "Sheetname" "Power") (property "Sheetfile" "power.kicad_sch"))
  (symbol (lib_id "Device:R") (uuid "sym-top")))
"""
POWER_SCH = """(kicad_sch (uuid "power-uuid")
  (sheet (uuid "s-charger") (property "Sheetname" "Charger \\"A\\"") (property "Sheetfile" "charger.kicad_sch")))
"""


def test_sheet_paths_from_schematic(tmp_path):
    """@relation(PLA-020, PLA-034, scope=function)"""
    (tmp_path / "board.kicad_sch").write_text(ROOT_SCH, encoding="utf-8")
    (tmp_path / "power.kicad_sch").write_text(POWER_SCH, encoding="utf-8")
    paths = schematic.sheet_paths(tmp_path / "board.kicad_sch")
    assert paths == {(): "/", ("s-power",): "/Power/", ("s-power", "s-charger"): '/Power/Charger "A"/'}
    assert schematic.sheet_of(["s-power", "sym"], paths) == "/Power/"
    assert schematic.sheet_of(["root-uuid", "s-power", "sym"], paths, "root-uuid") == "/Power/"
    assert schematic.sheet_of(["sym-top"], paths) == "/"
    assert schematic.sheet_of(["unknown", "sym"], paths) is None
    assert schematic.root_uuid(tmp_path / "board.kicad_sch") == "root-uuid"
    assert schematic.sheet_paths(tmp_path / "missing.kicad_sch") == {(): "/"}


def test_broken_sexpr():
    with pytest.raises(ValueError):
        schematic.parse_sexpr("(a (b)")


# --- settings -----------------------------------------------------------------


def test_settings_defaults_and_overrides(tmp_path):
    """@relation(PLA-022, PLA-023, PLA-036, scope=function)"""
    assert settings.placement_settings(data={}) == settings.DEFAULTS
    custom = settings.placement_settings(
        data={"placement": {"grid": 0.25, "rotation_step": 0, "weights": {"grouping": 2}, "seed": 7}}
    )
    assert custom["grid"] == 0.25 and custom["rotation_step"] == 0.0 and custom["seed"] == 7
    assert custom["weights"] == {"wirelength": 1.0, "grouping": 2.0, "side": 10.0}
    broken = settings.placement_settings(data={"placement": {"grid": -1, "rotation_step": 400, "seed": True, "spacing": "x"}})
    assert broken["grid"] == 0.5 and broken["rotation_step"] == 90.0 and broken["seed"] == 1 and broken["spacing"] == 0.5
    (tmp_path / "dentiler.json").write_text('{"placement": {"grid": 1.27}}', encoding="utf-8")
    versioned = tmp_path / "10.0"
    versioned.mkdir()
    assert settings.placement_settings(config_dir=versioned)["grid"] == 1.27


# --- footprint list -----------------------------------------------------------


def test_side_field_is_written_and_removed():
    """@relation(PCB-003, PLA-027, scope=function)"""
    from dentiler import footprint_list as fl

    fp = make_footprint("k10", "J10", 3, 4)
    fl.set_side_field(fp, "bottom")
    assert bm.field_value(fp, bm.SIDE_FIELD) == "bottom"
    field = next(item for item in fp.texts_and_fields if isinstance(item, Field) and item.name == bm.SIDE_FIELD)
    assert field.visible is False and field.layer == BoardLayer.BL_F_Fab
    fl.set_side_field(fp, "both")
    assert bm.field_value(fp, bm.SIDE_FIELD) == "both"
    assert sum(1 for item in fp.texts_and_fields if isinstance(item, Field) and item.name == bm.SIDE_FIELD) == 1
    fl.set_side_field(fp, None)
    assert bm.field_value(fp, bm.SIDE_FIELD) is None
    # The model reads what was written.
    fl.set_side_field(fp, "top")
    assert bm.footprint_model(fp, None, [], False)["side_rule"] == "top"


def test_side_fields_are_one_commit():
    """@relation(PCB-003, PLA-027, scope=function)"""
    from dentiler import footprint_list as fl

    a, b = make_footprint("k11", "R11", 0, 0), make_footprint("k12", "R12", 0, 0)
    board = FakeBoard()
    assert fl.write_side_rules(board, [a, b], "both", "DenTiler") == 2
    assert board.calls == ["begin", ("update", ["k11", "k12"]), ("push", "DenTiler")]
    assert fl.write_side_rules(FakeBoard(), [], "both", "x") == 0


def test_copper_layers_as_digger_board_names_them():
    """@relation(ARCH-003, scope=function)"""

    class Board:
        def __init__(self, count):
            self.count = count

        def get_copper_layer_count(self):
            if self.count is None:
                raise RuntimeError("no API")
            return self.count

    assert bm.copper_layers(Board(4)) == [{"name": "F.Cu"}, {"name": "In1.Cu"}, {"name": "In2.Cu"}, {"name": "B.Cu"}]
    assert bm.copper_layers(Board(None)) == [{"name": "F.Cu"}, {"name": "B.Cu"}]
    assert bm.zone_layers([BoardLayer.BL_B_Cu, BoardLayer.BL_In1_Cu]) == ["B.Cu"]


def test_read_board_output_is_placed_by_the_core(monkeypatch):
    """What :func:`read_board` writes is what the built core reads (ARCH-003): the pads of all
    footprints move to the board, the footprints name them by ID, copper zones carry their net.

    @relation(ARCH-003, ARCH-007, PLA-033, scope=function)
    """
    import os

    from dentiler import core

    built = ROOT / "target" / "debug" / core.executable_name()
    if not built.is_file():
        if os.environ.get("CI"):
            pytest.fail(f"Core missing: {built}. Forgot cargo build?")
        pytest.skip("Core not built (cargo build)")
    monkeypatch.setenv(core.ENV_OVERRIDE, str(built))

    gnd = Zone()
    gnd.type = ZoneType.ZT_COPPER
    gnd.id.value = "z1"
    gnd.layers = [BoardLayer.BL_B_Cu]
    gnd.outline = polygon([(0, 0), (30, 0), (30, 30), (0, 30)])
    gnd.net = Net(name="GND")

    class Board:
        name = "test.kicad_pcb"

        def __init__(self):
            self.footprints = [
                make_footprint("u1", "U1", 50, 50, rotation=180, pads=[(1, 0, "GND"), (-1, 0, "SIG")]),
                make_footprint("r1", "R1", 60, 50, rotation=90, pads=[(1, 0, "SIG"), (-1, 0, "GND")]),
            ]

        def get_footprints(self):
            return self.footprints

        def get_shapes(self):
            return [segment(0, 0, 30, 0), segment(30, 0, 30, 30), segment(30, 30, 0, 30), segment(0, 30, 0, 0)]

        def get_zones(self):
            return [gnd]

        def get_groups(self):
            return []

        def get_tracks(self):
            return []

        def get_vias(self):
            return []

        def get_text(self):
            return []

        def get_project(self):
            raise RuntimeError("no project in the test")

        def get_copper_layer_count(self):
            return 2

        def get_layer_by_name(self, name):
            return BoardLayer.BL_UNDEFINED

        def get_item_bounding_box(self, items):
            return [] if isinstance(items, list) else None

    model, by_id = bm.read_board(Board())
    assert sorted(by_id) == ["r1", "u1"]
    assert [pad["id"] for pad in model["pads"]] == ["u1-1", "u1-2", "r1-1", "r1-2"]
    assert model["footprints"][0]["pads"] == ["u1-1", "u1-2"]
    assert model["zones"] == [{"id": "z1", "net": "GND", "name": ""}]
    assert model["layers"] == [{"name": "F.Cu"}, {"name": "B.Cu"}]

    result = core.run_core("place", {"board": model, "settings": {"scope": "unplaced", "seed": 1, "iterations": 2000}})
    assert sorted(p["id"] for p in result["placements"]) == ["r1", "u1"]
    # Both nets connect the two footprints: the pads were found by ID and lie in the right place.
    assert result["after"]["wirelength"] < result["before"]["wirelength"]
