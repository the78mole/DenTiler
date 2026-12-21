"""Action "Footprint list": the list of all footprints of the board (PCB-003).

From the list the user sets the allowed side per footprint (PLA-027), places
one footprint by hand (PCB-004) or places the selected footprints with the
same placement as "Place footprints". The list opens with the footprints
selected in the PCB editor and stays open while it places (PCB-006).

@relation(PCB-003, PCB-004, PCB-006, scope=file)
"""

from __future__ import annotations

import sys

from dentiler.errors import error_text
from dentiler.i18n import _


def footprint_list(say) -> int:
    from dentiler.wx_check import explain_missing_wx, wx_problem

    problem = wx_problem()
    if problem:
        explain_missing_wx(problem)
        return 1
    import wx
    from kipy import KiCad

    import dentiler_place
    from dentiler.board_model import can_flip, read_board
    from dentiler.footprint_list import editor_selection, show_footprint_list
    from dentiler.kicad_backend import kicad_version
    from dentiler.settings import placement_settings

    def read():
        placement = placement_settings()
        return read_board(board, zone_net_weight=placement["zone_net_weight"])

    try:
        board = KiCad().get_board()
        model, footprints = read()
    except Exception as error:  # noqa: BLE001 - every cause is reported
        say(_("The board cannot be read: {error}").format(error=error_text(error)))
        return 1
    try:
        selected = editor_selection(board)
    except Exception:  # noqa: BLE001 - the list opens without a preselection then
        selected = []

    def place_selected(ids: list[str]):
        """Places the footprints while the list stays open (PCB-003, PCB-006)."""
        lines: list[str] = []
        code = dentiler_place.run_placement(board, "selection", ids, lines.append)
        try:
            fresh = read()
        except Exception as error:  # noqa: BLE001
            lines.append(_("The board cannot be read: {error}").format(error=error_text(error)))
            fresh = None
        return code, lines, fresh

    app = wx.App(False)
    try:
        outcome = show_footprint_list(
            board,
            model,
            footprints,
            placement_settings()["flip"],
            bool(model["height_areas"]),
            can_flip(board, kicad_version()),
            selected=selected,
            editor_selection=lambda: editor_selection(board),
            place_selected=place_selected,
        )
    finally:
        app.Destroy()
    if outcome is None:
        return 0
    what, target = outcome
    if what == "move":
        footprint = footprints[target]
        try:
            # KiCad hangs the footprint at the mouse pointer: click to drop, Escape to cancel (PCB-004).
            board.interactive_move(footprint.id)
        except Exception as error:  # noqa: BLE001
            say(_("The footprint cannot be moved by hand: {error}").format(error=error_text(error)))
            return 1
    return 0


def main() -> int:
    import dentiler_place

    return dentiler_place.report(footprint_list)


if __name__ == "__main__":
    sys.exit(main())
