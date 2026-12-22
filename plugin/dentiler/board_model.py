"""Reads the board through the KiCad IPC API for the placement core.

The core reads the board in the format of the shared board model
digger-board of DiggerRouter (ARCH-003): nanometres, board coordinates,
layers named as in KiCad, pads, copper zones and the board edge. Footprints,
placement rule areas and height areas, which digger-board does not describe,
travel in the same object (see ``core/src/input.rs``).
The helpers at the top work on plain numbers and can be tested without KiCad;
:func:`read_board` connects them to kicad-python.

@relation(ARCH-001, ARCH-003, ARCH-007, PLA-002, PLA-005, PLA-012, PLA-013, PLA-020, PLA-021, PLA-025, PLA-026, PLA-027, PLA-033, scope=file)
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Iterable

from . import schematic

#: Nanometres per millimetre, the unit of the IPC API.
NM = 1_000_000

#: Name of the footprint field with the height (PLA-026).
HEIGHT_FIELD = "DT_Height"

#: Name of the footprint field with the allowed sides (PLA-027).
SIDE_FIELD = "DT_Side"

#: Values of ``DT_Side`` and what they mean. Case does not matter.
_SIDE_WORDS = {
    "top": "top", "front": "top", "f": "top", "f.cu": "top", "oben": "top", "oberseite": "top",
    "bottom": "bottom", "back": "bottom", "b": "bottom", "b.cu": "bottom", "unten": "bottom",
    "unterseite": "bottom",
    "both": "both", "any": "both", "beide": "both",
}

#: Names of the user layers with height areas (PLA-025).
HEIGHT_LAYERS = {"top": "DT.MaxH.Top", "bottom": "DT.MaxH.Bot"}

#: Track ends closer to a pad centre than this count as connected (nm).
TRACK_TOLERANCE = 10_000

Point = tuple[float, float]


def nm(value: float) -> int:
    """A length in nanometres as the whole number digger-board expects."""
    return int(round(value))


def nm_points(points: Iterable[Point]) -> list[list[int]]:
    return [[nm(x), nm(y)] for x, y in points]


def close_ring(points: list[list[int]]) -> list[list[int]]:
    """A loop as a closed polyline: the first point repeated at the end."""
    return points + points[:1] if points and points[0] != points[-1] else points


def rotate(x: float, y: float, degrees: float) -> Point:
    """Rotates around the origin like KiCad (``VECTOR2::Rotate``)."""
    exact = {0: (0.0, 1.0), 90: (1.0, 0.0), 180: (0.0, -1.0), 270: (-1.0, 0.0)}
    normalized = degrees % 360
    if normalized in exact:
        sin, cos = exact[normalized]
    else:
        angle = math.radians(degrees)
        sin, cos = math.sin(angle), math.cos(angle)
    return y * sin + x * cos, y * cos - x * sin


def arc_points(start: Point, mid: Point, end: Point, segments: int = 16) -> list[Point]:
    """Points along an arc through three points, start and end included."""
    (ax, ay), (bx, by), (cx, cy) = start, mid, end
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return [start, end]
    ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay) + (cx**2 + cy**2) * (ay - by)) / d
    uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx) + (cx**2 + cy**2) * (bx - ax)) / d
    radius = math.hypot(ax - ux, ay - uy)
    a0 = math.atan2(ay - uy, ax - ux)
    a1 = math.atan2(by - uy, bx - ux)
    a2 = math.atan2(cy - uy, cx - ux)

    def ccw(a: float, b: float) -> float:
        return (b - a) % (2 * math.pi)

    sweep = ccw(a0, a2)
    if ccw(a0, a1) > sweep:
        # The arc runs the other way round.
        sweep -= 2 * math.pi
    points = [start]
    for k in range(1, segments):
        angle = a0 + sweep * k / segments
        points.append((ux + radius * math.cos(angle), uy + radius * math.sin(angle)))
    points.append(end)
    return points


def circle_points(center: Point, radius: float, segments: int = 32) -> list[Point]:
    return [
        (center[0] + radius * math.cos(2 * math.pi * k / segments), center[1] + radius * math.sin(2 * math.pi * k / segments))
        for k in range(segments)
    ]


def chain_loops(paths: Iterable[list[Point]], tolerance: float = 1000.0) -> list[list[Point]]:
    """Joins open paths (segments, arcs) at their end points into closed loops.

    Paths that do not close are dropped. Coordinates in nm.
    """
    pending = [list(path) for path in paths if len(path) >= 2]
    loops: list[list[Point]] = []

    def close(a: Point, b: Point) -> bool:
        return math.hypot(a[0] - b[0], a[1] - b[1]) <= tolerance

    while pending:
        chain = pending.pop()
        changed = True
        while changed and not close(chain[0], chain[-1]):
            changed = False
            for index, path in enumerate(pending):
                if close(chain[-1], path[0]):
                    chain.extend(path[1:])
                elif close(chain[-1], path[-1]):
                    chain.extend(reversed(path[:-1]))
                elif close(chain[0], path[-1]):
                    chain[:0] = path[:-1]
                elif close(chain[0], path[0]):
                    chain[:0] = list(reversed(path[1:]))
                else:
                    continue
                pending.pop(index)
                changed = True
                break
        if len(chain) >= 4 and close(chain[0], chain[-1]):
            loops.append(chain[:-1])
    return loops


def point_in_polygon(point: Point, polygon: list[Point]) -> bool:
    x, y = point
    inside = False
    for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


_LENGTH = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*(mm|mil|mils|in|inch|\")?\s*$", re.IGNORECASE)
_UNITS = {None: 1.0, "mm": 1.0, "mil": 0.0254, "mils": 0.0254, "in": 25.4, "inch": 25.4, '"': 25.4}


def parse_length(text: str | None) -> float | None:
    """Reads a length such as ``3mm``, ``3,2 mm``, ``120mil`` or ``4`` (mm)."""
    if text is None:
        return None
    match = _LENGTH.match(str(text))
    if not match:
        return None
    value = float(match.group(1).replace(",", "."))
    return round(value * _UNITS[match.group(2).lower() if match.group(2) else None], 6)


def parse_side(text: str | None) -> str | None:
    """Reads ``DT_Side``: ``top``, ``bottom`` or ``both``; ``None`` if empty or unknown."""
    if text is None:
        return None
    return _SIDE_WORDS.get(str(text).strip().lower())


def bbox(points: Iterable[Point]) -> dict | None:
    points = list(points)
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return {"min": [min(xs), min(ys)], "max": [max(xs), max(ys)]}


# --- kicad-python -----------------------------------------------------------


def _xy(vector: Any) -> Point:
    return float(vector.x), float(vector.y)


def shape_outline(shape: Any) -> tuple[list[Point], bool]:
    """Points of a board shape in nm and whether they form a closed loop."""
    from kipy.board_types import BoardArc, BoardCircle, BoardPolygon, BoardRectangle, BoardSegment

    if isinstance(shape, BoardSegment):
        return [_xy(shape.start), _xy(shape.end)], False
    if isinstance(shape, BoardArc):
        return arc_points(_xy(shape.start), _xy(shape.mid), _xy(shape.end)), False
    if isinstance(shape, BoardCircle):
        center = _xy(shape.center)
        radius = math.hypot(shape.radius_point.x - center[0], shape.radius_point.y - center[1])
        return circle_points(center, radius), True
    if isinstance(shape, BoardRectangle):
        (x0, y0), (x1, y1) = _xy(shape.top_left), _xy(shape.bottom_right)
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], True
    if isinstance(shape, BoardPolygon):
        points: list[Point] = []
        for polygon in shape.polygons:
            points.extend(polyline_points(polygon.outline))
        return points, True
    return [], False


def polyline_points(polyline: Any) -> list[Point]:
    points: list[Point] = []
    for node in polyline.nodes:
        if node.has_point:
            points.append(_xy(node.point))
        elif node.has_arc:
            points.extend(arc_points(_xy(node.arc.start), _xy(node.arc.mid), _xy(node.arc.end))[:-1])
    return points


def board_outlines(shapes: Iterable[Any]) -> list[dict]:
    """Closed loops of the shapes on Edge.Cuts as closed polylines of digger-board (nm)."""
    from kipy.proto.board.board_types_pb2 import BoardLayer

    paths, loops = [], []
    for shape in shapes:
        if shape.layer != BoardLayer.BL_Edge_Cuts:
            continue
        points, closed = shape_outline(shape)
        (loops if closed else paths).append(points)
    loops.extend(chain_loops(paths))
    return [{"points": close_ring(nm_points(loop)), "width": 0} for loop in loops if len(loop) >= 3]


def field_value(footprint: Any, name: str) -> str | None:
    from kipy.board_types import Field

    for item in footprint.texts_and_fields:
        if isinstance(item, Field) and item.name == name:
            return item.text.value
    return None


def is_through_hole(footprint: Any) -> bool:
    from kipy.proto.board.board_types_pb2 import FootprintMountingStyle, PadType

    if footprint.attributes.mounting_style == FootprintMountingStyle.FMS_THROUGH_HOLE:
        return True
    return any(pad.pad_type in (PadType.PT_PTH, PadType.PT_NPTH) for pad in footprint.definition.pads)


def courtyard(footprint: Any, fallback: Any = None) -> list[list[int]] | None:
    """Points of the courtyard on the board (nm); the core takes their bounding
    box in the coordinates of the footprint.

    Without a courtyard, the bounding box KiCad reports for the footprint
    (``fallback``, without texts) is used instead.
    """
    from kipy.proto.board.board_types_pb2 import BoardLayer

    points: list[Point] = []
    for shape in footprint.definition.shapes:
        if shape.layer in (BoardLayer.BL_F_CrtYd, BoardLayer.BL_B_CrtYd):
            points.extend(shape_outline(shape)[0])
    if not points and fallback is not None:
        x, y = _xy(fallback.pos)
        w, h = _xy(fallback.size)
        points = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    if not points:
        return None
    return nm_points(points)


def pad_model(pad: Any, reference: str) -> dict:
    """A pad as digger-board describes it, without its copper shapes."""
    drill = getattr(getattr(pad, "padstack", None), "drill", None)
    size = getattr(drill, "diameter", None)
    has_drill = size is not None and size.x > 0 and size.y > 0
    return {
        "id": pad.id.value,
        "net": pad.net.name if pad.net is not None else "",
        "component": reference,
        "number": str(getattr(pad, "number", "")),
        "position": nm_points([_xy(pad.position)])[0],
        "drill": nm_points([_xy(size)])[0] if has_drill else None,
    }


def footprint_model(footprint: Any, sheet: str | None, groups: list[str], routed: bool, fallback: Any = None) -> dict | None:
    """The footprint for the core with its pads; :func:`read_board` moves the pads to the board."""
    from kipy.proto.board.board_types_pb2 import BoardLayer

    points = courtyard(footprint, fallback)
    if points is None:
        return None
    reference = footprint.reference_field.text.value
    height = parse_length(field_value(footprint, HEIGHT_FIELD))
    return {
        "id": footprint.id.value,
        "reference": reference,
        "position": nm_points([_xy(footprint.position)])[0],
        "rotation": footprint.orientation.degrees,
        "side": "bottom" if footprint.layer == BoardLayer.BL_B_Cu else "top",
        "locked": bool(footprint.locked),
        "tht": is_through_hole(footprint),
        "courtyard": points,
        "pads": [pad_model(pad, reference) for pad in footprint.definition.pads],
        "sheet": sheet,
        "groups": groups,
        "height": nm(height * NM) if height is not None else None,
        "routed": routed,
        "side_rule": parse_side(field_value(footprint, SIDE_FIELD)),
    }


def zone_layers(layers: Iterable[int]) -> list[str]:
    """The outer copper layers of a zone by name; the core reads them as sides."""
    from kipy.proto.board.board_types_pb2 import BoardLayer

    layers = set(layers)
    names = []
    if BoardLayer.BL_F_Cu in layers:
        names.append("F.Cu")
    if BoardLayer.BL_B_Cu in layers:
        names.append("B.Cu")
    return names


def copper_layers(board: Any) -> list[dict]:
    """Copper layers of the stackup, top first, as digger-board names them."""
    try:
        count = int(board.get_copper_layer_count())
    except Exception:  # noqa: BLE001 - the core only needs the outer layers
        count = 2
    return [{"name": "F.Cu"}, *({"name": f"In{k}.Cu"} for k in range(1, count - 1)), {"name": "B.Cu"}]


_SOURCE_KINDS = {
    "PRST_SHEET_NAME": "sheet",
    "PRST_GROUP": "group",
    "PRST_COMPONENT_CLASS": "component_class",
    "PRST_DESIGN_BLOCK": "design_block",
}


def rule_area_model(zone: Any) -> dict | None:
    from kipy.proto.board.board_types_pb2 import PlacementRuleSourceType

    settings = zone.rule_area_settings
    if settings is None:
        return None
    polygon = nm_points(polyline_points(zone.outline.outline))
    if len(polygon) < 3:
        return None
    placement = None
    if settings.placement_enabled:
        kind = _SOURCE_KINDS.get(PlacementRuleSourceType.Name(settings.placement_source_type))
        if kind and settings.placement_source:
            placement = {"kind": kind, "source": settings.placement_source}
    if not settings.keepout_footprints and placement is None:
        return None
    return {
        "name": zone.name,
        "polygon": polygon,
        "layers": zone_layers(zone.layers),
        "keepout_footprints": bool(settings.keepout_footprints),
        "placement": placement,
    }


def height_areas(board: Any, shapes: Iterable[Any], texts: Iterable[Any], zones: Iterable[Any]) -> list[dict]:
    """Height areas on the layers ``DT.MaxH.Top`` and ``DT.MaxH.Bot`` (PLA-025).

    A closed shape on such a layer is an area; its height comes from a text on
    the same layer inside the shape. A rule area on such a layer may also
    carry the height as its name.
    """
    from kipy.board_types import BoardText

    layers = {}
    for side, name in HEIGHT_LAYERS.items():
        layer = layer_by_name(board, name)
        if layer is not None:
            layers[layer] = side
    if not layers:
        return []
    labels: dict[int, list[tuple[Point, float]]] = {}
    for text in texts:
        if isinstance(text, BoardText) and text.layer in layers:
            height = parse_length(text.value)
            if height is not None:
                labels.setdefault(text.layer, []).append((_xy(text.position), height))
    areas = []
    for shape in shapes:
        if shape.layer not in layers:
            continue
        points, closed = shape_outline(shape)
        if not closed or len(points) < 3:
            continue
        heights = [h for position, h in labels.get(shape.layer, []) if point_in_polygon(position, points)]
        if heights:
            areas.append({"polygon": nm_points(points), "side": layers[shape.layer], "max_height": nm(min(heights) * NM)})
    for zone in zones:
        layer = next((layer for layer in zone.layers if layer in layers), None)
        height = parse_length(zone.name)
        if layer is not None and height is not None:
            points = polyline_points(zone.outline.outline)
            if len(points) >= 3:
                areas.append({"polygon": nm_points(points), "side": layers[layer], "max_height": nm(height * NM)})
    return areas


def layer_by_name(board: Any, name: str) -> int | None:
    """Layer with a user-defined name, ``None`` if the board has none."""
    from kipy.proto.board.board_types_pb2 import BoardLayer

    try:
        layer = board.get_layer_by_name(name)
        return None if layer == BoardLayer.BL_UNDEFINED else layer
    except Exception:  # noqa: BLE001 - before KiCad 10.0.6: ask every user layer
        pass
    for key in BoardLayer.keys():
        if key.startswith("BL_User_"):
            layer = BoardLayer.Value(key)
            try:
                if board.get_layer_name(layer) == name:
                    return layer
            except Exception:  # noqa: BLE001
                return None
    return None


def routed_footprints(
    footprints: Iterable[Any], tracks: Iterable[Any], vias: Iterable[Any], pad_boxes: dict[str, Any] | None = None
) -> set[str]:
    """KIIDs of footprints at whose pads tracks or vias end (PLA-005).

    A track or via counts if its end lies on the copper of a pad of the same
    net: inside the bounding box KiCad reports for the pad (``pad_boxes`` by
    pad KIID), grown by half the track width. Without a box only the pad
    centre counts. On which copper layer the track runs is not checked, so a
    footprint is rather kept once too often than torn off its tracks.
    """
    pad_boxes = pad_boxes or {}
    ends: dict[str, list[tuple[Point, float]]] = {}
    for track in tracks:
        name = track.net.name if track.net is not None else ""
        half = float(getattr(track, "width", 0) or 0) / 2
        ends.setdefault(name, []).extend([(_xy(track.start), half), (_xy(track.end), half)])
    for via in vias:
        name = via.net.name if via.net is not None else ""
        ends.setdefault(name, []).append((_xy(via.position), 0.0))
    routed = set()
    for footprint in footprints:
        for pad in footprint.definition.pads:
            name = pad.net.name if pad.net is not None else ""
            if not name or name not in ends:
                continue
            box = pad_boxes.get(pad.id.value)
            if box is not None:
                (x0, y0), (w, h) = _xy(box.pos), _xy(box.size)
                hit = any(
                    x0 - grow - TRACK_TOLERANCE <= ex <= x0 + w + grow + TRACK_TOLERANCE
                    and y0 - grow - TRACK_TOLERANCE <= ey <= y0 + h + grow + TRACK_TOLERANCE
                    for (ex, ey), grow in ends[name]
                )
            else:
                x, y = _xy(pad.position)
                hit = any(math.hypot(x - ex, y - ey) <= TRACK_TOLERANCE for (ex, ey), _ in ends[name])
            if hit:
                routed.add(footprint.id.value)
                break
    return routed


def bounding_boxes(board: Any, items: list[Any]) -> dict[str, Any]:
    """Bounding boxes KiCad reports for items, by KIID.

    kicad-python leaves out items without a box, so the list it returns may
    be shorter than the request. Then every item is asked on its own.
    """
    if not items:
        return {}
    boxes = list(board.get_item_bounding_box(items))
    if len(boxes) == len(items):
        return {item.id.value: box for item, box in zip(items, boxes)}
    result = {}
    for item in items:
        box = board.get_item_bounding_box(item)
        if box is not None:
            result[item.id.value] = box
    return result


def sheet_resolver(board: Any):
    """Function that returns the readable sheet path of a footprint."""
    paths: dict = {}
    root = None
    try:
        project = board.get_project()
        file = Path(project.path) / (Path(board.name).stem + ".kicad_sch")
        if file.is_file():
            paths = schematic.sheet_paths(file)
            root = schematic.root_uuid(file)
    except Exception:  # noqa: BLE001 - without schematic the sheets stay unknown
        paths = {}

    def resolve(footprint: Any) -> str | None:
        sheet_path = footprint.sheet_path
        uuids = [kiid.value for kiid in sheet_path.path]
        found = schematic.sheet_of(uuids, paths, root) if uuids else None
        if found:
            return found
        readable = sheet_path.path_human_readable or footprint.symbol_sheet_name
        return readable or None

    return resolve


def read_board(board: Any) -> tuple[dict, dict[str, Any]]:
    """Board for the core and the footprints by KIID.

    The pads of all footprints are in ``pads``, the footprints name theirs by ID.
    """
    footprints = list(board.get_footprints())
    shapes = list(board.get_shapes())
    zones = list(board.get_zones())
    try:
        groups = list(board.get_groups())
    except Exception:  # noqa: BLE001 - KiCad 9 knows no groups in the API
        groups = []
    group_names: dict[str, list[str]] = {}
    for group in groups:
        for item in group.items:
            if group.name:
                group_names.setdefault(item.id.value, []).append(group.name)
    tracks, vias = list(board.get_tracks()), list(board.get_vias())
    pad_boxes = {}
    if tracks or vias:
        pads = [pad for fp in footprints for pad in fp.definition.pads if pad.net is not None and pad.net.name]
        pad_boxes = bounding_boxes(board, pads)
    routed = routed_footprints(footprints, tracks, vias, pad_boxes)
    resolve = sheet_resolver(board)
    boxes = bounding_boxes(board, [fp for fp in footprints if courtyard(fp) is None])

    models = []
    by_id = {}
    for fp in footprints:
        key = fp.id.value
        model = footprint_model(fp, resolve(fp), group_names.get(key, []), key in routed, boxes.get(key))
        if model is not None:
            models.append(model)
            by_id[key] = fp

    rule_areas = []
    copper_zones = []
    for zone in zones:
        if zone.is_rule_area():
            area = rule_area_model(zone)
            if area is not None:
                rule_areas.append(area)
        elif zone.net is not None and zone.net.name:
            copper_zones.append({"id": zone.id.value, "net": zone.net.name, "name": zone.name})

    pads = [pad for fp in models for pad in fp["pads"]]
    for fp in models:
        fp["pads"] = [pad["id"] for pad in fp["pads"]]
    model = {
        "layers": copper_layers(board),
        "outline": board_outlines(shapes),
        "pads": pads,
        "zones": copper_zones,
        "footprints": models,
        "rule_areas": rule_areas,
        "height_areas": height_areas(board, shapes, board.get_text(), [z for z in zones if z.is_rule_area()]),
    }
    return model, by_id



def can_flip(board: Any, version: tuple[int, int, int] | None) -> bool:
    """Can the plugin flip footprints? The API offers it from KiCad 10.0.6 on (PLA-021)."""
    return hasattr(board, "flip_items") and version is not None and version >= (10, 0, 6)


def needs_flip(footprint: Any, placement: dict) -> bool:
    """Must the footprint change sides to reach its placement (PLA-021)?"""
    from kipy.proto.board.board_types_pb2 import BoardLayer

    side = placement.get("side")
    if side not in ("top", "bottom"):
        return bool(placement.get("flipped"))
    return side != ("bottom" if footprint.layer == BoardLayer.BL_B_Cu else "top")


def apply_placements(board: Any, footprints: dict[str, Any], placements: list[dict], message: str) -> int:
    """Flips and moves the footprints in one commit, so one undo step reverts all (PLA-040).

    Footprints that change sides are flipped left/right by KiCad first; that
    mirrors their pads and graphics. Position and orientation are set
    afterwards, so the flip direction does not matter.

    If a placement names its target ``side``, the flip follows the side the
    footprint has now, not ``flipped``: the user may have flipped it in the
    editor while the core ran.

    Returns the number of footprints moved.
    """
    from kipy.geometry import Angle, Vector2

    chosen = []
    for placement in placements:
        footprint = footprints.get(placement["id"])
        if footprint is not None and not footprint.locked:
            chosen.append((footprint, placement))
    if not chosen:
        return 0
    commit = board.begin_commit()
    try:
        to_flip = [footprint for footprint, placement in chosen if needs_flip(footprint, placement)]
        if to_flip:
            flipped = {item.id.value: item for item in board.flip_items(to_flip)}
            missing = [footprint.reference_field.text.value for footprint in to_flip if footprint.id.value not in flipped]
            if missing:
                raise RuntimeError("KiCad did not flip: " + ", ".join(missing))
            # Move the footprints KiCad returns, not the ones passed in: kicad-python copies
            # the flipped state into those, but their pads and graphics keep a stale copy and
            # would stay where the flip put them while only the anchor moves.
            chosen = [(flipped.get(footprint.id.value, footprint), placement) for footprint, placement in chosen]
        for footprint, placement in chosen:
            x, y = placement["position"]
            footprint.position = Vector2.from_xy(round(x * NM), round(y * NM))
            footprint.orientation = Angle.from_degrees(placement["rotation"])
        board.update_items([footprint for footprint, _ in chosen])
    except Exception:
        board.drop_commit(commit)
        raise
    board.push_commit(commit, message)
    return len(chosen)
