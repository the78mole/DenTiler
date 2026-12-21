"""Action "Place footprints": places footprints of the open board.

The action asks which footprints to place (PLA-001) and offers the settings
window (ARCH-012), reads the board through
the IPC API, lets the placement core compute the positions and moves the
footprints in one commit, so a single undo step reverts the placement
(PLA-040). Afterwards it reports what it did, which footprints found no place
and the figures before and after (PLA-042, PLA-043).

@relation(PCB-002, ARCH-012, PLA-001, PLA-021, PLA-027, PLA-040, PLA-042, PLA-043, scope=file)
"""

from __future__ import annotations

import subprocess
import sys

from dentiler.i18n import _

#: Order of the scopes in the dialog (PLA-001).
SCOPES = ["selection", "unplaced", "unlocked", "unlocked_own_board"]


def scope_label(scope: str) -> str:
    return {
        "selection": _("Selected footprints"),
        "unplaced": _("Footprints not yet placed"),
        "unlocked": _("All unlocked footprints"),
        "unlocked_own_board": _("All unlocked footprints, each on its own board"),
    }[scope]


def default_scope(selected: int) -> str:
    return "selection" if selected else "unplaced"


def ask_scope(selected: int) -> str | None:
    """Asks for the scope in a window, ``None`` if the user cancels.

    Without wxPython the default applies: the selection if there is one,
    otherwise the footprints not yet placed.
    """
    from dentiler.wx_check import wx_problem

    default = default_scope(selected)
    if wx_problem():
        return default
    import wx

    app = wx.App(False)
    try:
        return _scope_dialog(wx, default)
    finally:
        app.Destroy()


def _scope_dialog(wx, default: str) -> str | None:
    """Window with the scopes and a button to the settings (ARCH-012)."""
    from dentiler.settings_dialog import show_settings

    dialog = wx.Dialog(None, title="DenTiler")
    sizer = wx.BoxSizer(wx.VERTICAL)
    choices = [scope_label(scope) for scope in SCOPES]
    box = wx.RadioBox(
        dialog, label=_("Which footprints should DenTiler place?"), choices=choices, majorDimension=1,
        style=wx.RA_SPECIFY_COLS,
    )
    box.SetSelection(SCOPES.index(default))
    sizer.Add(box, 0, wx.EXPAND | wx.ALL, 8)
    buttons = wx.BoxSizer(wx.HORIZONTAL)
    settings_button = wx.Button(dialog, label=_("Settings..."))
    settings_button.Bind(wx.EVT_BUTTON, lambda _event: show_settings(dialog))
    buttons.Add(settings_button, 0, wx.ALIGN_CENTER_VERTICAL)
    buttons.AddStretchSpacer()
    standard = wx.StdDialogButtonSizer()
    ok = wx.Button(dialog, wx.ID_OK, _("Place"))
    ok.SetDefault()
    standard.AddButton(ok)
    standard.AddButton(wx.Button(dialog, wx.ID_CANCEL, _("Cancel")))
    standard.Realize()
    buttons.Add(standard, 0)
    sizer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
    dialog.SetSizerAndFit(sizer)
    dialog.CentreOnScreen()
    try:
        return SCOPES[box.GetSelection()] if dialog.ShowModal() == wx.ID_OK else None
    finally:
        dialog.Destroy()


def note_text(note: dict) -> str:
    code, detail = note.get("code"), note.get("detail", "")
    if code == "routing_trial_skipped":
        return _("Placed without a trial run of DiggerRouter; the room for tracks is estimated.")
    if code == "unsupported_area_source":
        return _("Rule area {area}: component classes and design blocks are not supported yet.").format(area=detail)
    if code == "flip_unavailable":
        return _(
            "These footprints belong on the other side by their field DT_Side, but flipping needs "
            "KiCad 10.0.6 or later: {references}"
        ).format(references=detail)
    if code == "nothing_to_place":
        return _("There are no footprints to place in this scope.")
    return f"{code} {detail}".strip()


def summary(result: dict) -> list[str]:
    """Lines of the report after a placement."""
    lines = [_("Moved footprints: {count}").format(count=len(result["placements"]))]
    flipped = [item for item in result["placements"] if item.get("flipped")]
    if flipped:
        references = ", ".join(item["reference"] or item["id"] for item in flipped)
        lines.append(_("Flipped to the other side: {references}").format(references=references))
    no_room = [item for item in result["unplaced"] if item.get("reason") != "time_limit"]
    late = [item for item in result["unplaced"] if item.get("reason") == "time_limit"]
    if no_room:
        references = ", ".join(item["reference"] or item["id"] for item in no_room)
        lines.append(_("Found no room for: {references}").format(references=references))
    if late:
        references = ", ".join(item["reference"] or item["id"] for item in late)
        lines.append(_("Time limit reached before these were placed: {references}").format(references=references))
    if result["kept"]:
        references = ", ".join(item["reference"] or item["id"] for item in result["kept"])
        lines.append(_("Left in place because tracks end at their pads: {references}").format(references=references))
    before, after = result["before"], result["after"]
    lines.append(
        _("Wire length: {before:.1f} mm before, {after:.1f} mm after").format(
            before=before["wirelength"], after=after["wirelength"]
        )
    )
    lines.append(
        _("Ratsnest crossings: {before} before, {after} after").format(
            before=before["crossings"], after=after["crossings"]
        )
    )
    lines.extend(note_text(note) for note in result.get("notes", []))
    return lines


def place(say, scope: str | None = None, selection: list[str] | None = None) -> int:
    """Places footprints; asks for the scope unless ``scope`` is given.

    With ``scope="selection"`` and ``selection`` the given footprints are
    placed, e.g. those selected in the footprint list (PCB-003).
    """
    from kipy import KiCad
    from kipy.board_types import FootprintInstance

    from dentiler.board_model import apply_placements, can_flip, read_board
    from dentiler.core import CoreError, CoreNotFoundError, require_protocol, run_core
    from dentiler.kicad_backend import kicad_version
    from dentiler.settings import core_settings, placement_settings

    try:
        board = KiCad().get_board()
        if selection is None:
            selection = [item.id.value for item in board.get_selection() if isinstance(item, FootprintInstance)]
    except Exception as error:  # noqa: BLE001 - every cause is reported
        say(_("The board cannot be read: {error}").format(error=error))
        return 1
    selected = selection
    if scope is None:
        scope = ask_scope(len(selected))
    if scope is None:
        say(_("Placement cancelled."))
        return 0
    say(_("Placing: {scope}").format(scope=scope_label(scope)))
    placement = placement_settings()
    settings = core_settings(placement)
    try:
        model, footprints = read_board(board, zone_net_weight=placement["zone_net_weight"])
    except Exception as error:  # noqa: BLE001
        say(_("The board cannot be read: {error}").format(error=error))
        return 1
    settings.update(scope=scope, selection=selected, can_flip=can_flip(board, kicad_version()))
    if placement["flip"] and not settings["can_flip"]:
        say(_("Flipping footprints needs KiCad 10.0.6 or later; all footprints stay on their side."))
    try:
        require_protocol()
        result = run_core(
            "place",
            {"board": model, "settings": settings},
            timeout=settings["time_limit"] + 60.0,
        )
    except (CoreError, CoreNotFoundError, OSError, ValueError, subprocess.SubprocessError) as error:
        say(_("Placement failed: {error}").format(error=error))
        return 1
    try:
        apply_placements(board, footprints, result["placements"], _("DenTiler: place footprints"))
    except Exception as error:  # noqa: BLE001
        say(_("The footprints cannot be moved: {error}").format(error=error))
        return 1
    for line in summary(result):
        say(line)
    return 0


def main() -> int:
    """@relation(ARCH-006, scope=function)"""
    return report(place)


def report(action) -> int:
    """Runs ``action(say)`` and shows its lines where the user sees them (ARCH-006).

    @relation(ARCH-006, scope=function)
    """
    lines: list[str] = []

    def say(line: str) -> None:
        print(line)
        lines.append(line)

    code = action(say)
    from dentiler.kicad_backend import kicad_version, shows_plugin_output
    from dentiler.wx_check import wx_problem

    if lines and not shows_plugin_output(kicad_version()) and not wx_problem():
        # Before KiCad 10.0.1 the user would not see the output (ARCH-006).
        import wx

        app = wx.App(False)
        wx.MessageBox("\n".join(lines), "DenTiler", wx.OK | (wx.ICON_ERROR if code else wx.ICON_INFORMATION))
        app.Destroy()
    return code


if __name__ == "__main__":
    sys.exit(main())
