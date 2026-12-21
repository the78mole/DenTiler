"""Window with the list of all footprints of the board (PCB-003).

The list shows per footprint the reference, value, side, whether it is
locked, whether it is a through-hole footprint, the allowed side (field
``DT_Side``, PLA-027), the height (field ``DT_Height``, PLA-026) and the
schematic sheet. In the list the user sets the allowed side of the selected
footprints, places one footprint by hand (PCB-004) or starts the placement
of the selected footprints. The list opens with the selection of the PCB
editor, can take it over again later and stays open while it places
(PCB-006).

The rows are built by plain functions that can be tested without wxPython;
:func:`show_footprint_list` draws them.

@relation(PCB-003, PCB-004, PCB-006, PLA-026, PLA-027, scope=file)
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import board_model
from .errors import error_text
from .i18n import _

#: Choices for the allowed side in the order of the window; ``None`` removes
#: the field so the settings decide (PLA-021).
SIDE_RULES: list[str | None] = [None, "top", "bottom", "both"]


@dataclass
class Row:
    """One footprint in the list."""

    id: str
    reference: str
    value: str
    side: str
    locked: bool
    tht: bool
    side_rule: str | None
    height: float | None
    sheet: str | None

    def allowed_sides(self, flip: bool, can_flip: bool = True) -> list[str]:
        """Sides the placement may put the footprint on (PLA-021, PLA-027).

        Without ``can_flip`` (KiCad before 10.0.6) every footprint stays on
        its side, as in the core.
        """
        if not can_flip:
            return [self.side]
        if self.side_rule in ("top", "bottom"):
            return [self.side_rule]
        if self.side_rule == "both" or (flip and not self.tht):
            return ["top", "bottom"]
        return [self.side]


def side_rule_label(rule: str | None) -> str:
    return {
        None: _("As in the settings"),
        "top": _("Top only"),
        "bottom": _("Bottom only"),
        "both": _("Both sides"),
    }[rule]


def side_label(side: str) -> str:
    return {"top": _("Top"), "bottom": _("Bottom")}[side]


def allowed_text(row: Row, flip: bool, can_flip: bool = True) -> str:
    """Column "Allowed side": the field if set, otherwise what the settings give."""
    sides = row.allowed_sides(flip, can_flip)
    text = _("Both sides") if len(sides) == 2 else side_label(sides[0])
    if not can_flip and row.side_rule not in (None, row.side):
        return _("{sides} (flipping needs KiCad 10.0.6)").format(sides=text)
    if row.side_rule is None:
        return _("{sides} (settings)").format(sides=text)
    return text


def height_text(row: Row) -> str:
    if row.height is None:
        return _("missing")
    return f"{row.height:g} mm"


def rows_from_model(model: dict, footprints: dict[str, Any]) -> list[Row]:
    """Rows for the footprints of a board model (see :func:`board_model.read_board`), sorted by reference."""
    rows = []
    for item in model["footprints"]:
        footprint = footprints.get(item["id"])
        value = ""
        if footprint is not None:
            try:
                value = footprint.value_field.text.value
            except AttributeError:
                value = ""
        rows.append(
            Row(
                id=item["id"],
                reference=item.get("reference") or "",
                value=value,
                side=item["side"],
                locked=bool(item.get("locked")),
                tht=bool(item.get("tht")),
                side_rule=item.get("side_rule"),
                height=item["height"] / board_model.NM if item.get("height") is not None else None,
                sheet=item.get("sheet"),
            )
        )
    rows.sort(key=lambda row: reference_key(row.reference))
    return rows


def reference_key(reference: str) -> tuple:
    """Sorts R2 before R10."""
    prefix = reference.rstrip("0123456789")
    number = reference[len(prefix):]
    return (prefix, int(number) if number else -1, reference)


def matches(row: Row, text: str) -> bool:
    """Filter of the list: the text in reference, value or sheet, case ignored."""
    text = text.strip().lower()
    if not text:
        return True
    return any(text in (part or "").lower() for part in (row.reference, row.value, row.sheet))


def needs_height(row: Row, has_height_areas: bool) -> bool:
    """Should the row be highlighted for a missing height (PLA-026)?

    Only boards with height areas need heights, so other boards show no
    red rows. Locked footprints are never placed and need none either.
    """
    return has_height_areas and row.height is None and not row.locked


def hidden_by_filter(rows: list[Row], ids: list[str], text: str) -> bool:
    """Does the filter hide one of the footprints with these KIIDs?

    Taking over the selection of the PCB editor clears the filter then, so
    every selected footprint is shown and selected (PCB-006).
    """
    wanted = set(ids)
    return any(row.id in wanted and not matches(row, text) for row in rows)


def after_take_over(rows: list[Row], ids: list[str], text: str) -> tuple[str, set[str]]:
    """Filter text and selected KIIDs after taking over the editor selection (PCB-006)."""
    return ("" if hidden_by_filter(rows, ids, text) else text), set(ids)


# --- kicad-python -----------------------------------------------------------


def editor_selection(board: Any) -> list[str]:
    """KIIDs of the footprints selected in the PCB editor (PCB-006).

    ``Board.get_selection()`` of kicad-python fails with an empty
    ``AssertionError`` as soon as the selection holds a field, e.g. a
    reference text clicked on the board, since kicad-python does not count
    fields as board items. So the selection is asked for directly and
    every item KiCad sends is unpacked on its own; items that kicad-python
    cannot unpack are skipped.
    """
    from kipy.proto.common.commands import editor_commands_pb2
    from kipy.util.proto import unpack_any

    command = editor_commands_pb2.GetSelection()
    command.header.document.CopyFrom(board.document)
    response = board._kicad.send(command, editor_commands_pb2.SelectionResponse)
    messages = []
    for item in response.items:
        try:
            messages.append(unpack_any(item))
        except (NotImplementedError, ValueError):
            continue
    return selected_footprints(messages, board.get_footprints)


def _kiid(message: Any, name: str) -> str | None:
    try:
        if not message.HasField(name):
            return None
        return getattr(message, name).value or None
    except (AttributeError, ValueError):  # no such field, or not a KIID
        return None


def _part_kiid(item: Any) -> str:
    proto = item.proto
    if proto.DESCRIPTOR.name == "Field":
        return proto.text.id.value
    return proto.id.value


def selected_footprints(messages: list[Any], footprints: Callable[[], list[Any]]) -> list[str]:
    """KIIDs of the footprints that the selected items belong to (PCB-006).

    ``messages`` are the protobuf messages of the selection. A selected
    footprint counts itself; a selected pad, field or text counts the
    footprint it belongs to. ``footprints`` returns the footprints of the
    board and is only called if such items are selected.
    """
    from kipy.proto.board import board_types_pb2

    result: list[str] = []
    others: set[str] = set()
    for message in messages:
        if isinstance(message, board_types_pb2.Field):
            # The id of a field only counts within its footprint; its text carries the KIID.
            message = message.text
        kiid = _kiid(message, "id")
        if isinstance(message, board_types_pb2.FootprintInstance):
            if kiid and kiid not in result:
                result.append(kiid)
            continue
        others.update(value for value in (kiid, _kiid(message, "parent")) if value)
    if not others:
        return result
    for footprint in footprints():
        kiid = footprint.id.value
        if kiid in result:
            continue
        parts = {kiid}
        parts.update(_part_kiid(item) for item in footprint.texts_and_fields)
        parts.update(pad.id.value for pad in footprint.definition.pads)
        if parts & others:
            result.append(kiid)
    return result


def set_side_field(footprint: Any, rule: str | None) -> None:
    """Writes ``DT_Side`` into a footprint; ``None`` removes the field."""
    from kipy.board_types import Field
    from kipy.proto.board.board_types_pb2 import BoardLayer

    definition = footprint.definition
    fields = [item for item in definition.items if isinstance(item, Field) and item.name == board_model.SIDE_FIELD]
    if rule is None:
        definition.items = [item for item in definition.items if not any(item is field for field in fields)]
        return
    if fields:
        for field in fields:
            field.text.value = rule
        return
    field = Field()
    field.name = board_model.SIDE_FIELD
    field.text.value = rule
    field.visible = False
    field.layer = BoardLayer.BL_B_Fab if footprint.layer == BoardLayer.BL_B_Cu else BoardLayer.BL_F_Fab
    field.text.position = footprint.position
    definition.add_item(field)


def fresh_footprints(board: Any, ids: list[str]) -> list[Any]:
    """The footprints with these KIIDs as the board has them now.

    The list stays open while the user works in KiCad; writing an older copy
    back would undo moves or edits made meanwhile.
    """
    wanted = set(ids)
    return [footprint for footprint in board.get_footprints() if footprint.id.value in wanted]


def write_side_rules(board: Any, footprints: list[Any], rule: str | None, message: str) -> int:
    """Sets ``DT_Side`` of footprints in one commit, so one undo step reverts it (PLA-027)."""
    if not footprints:
        return 0
    commit = board.begin_commit()
    try:
        for footprint in footprints:
            set_side_field(footprint, rule)
        board.update_items(footprints)
    except Exception:
        board.drop_commit(commit)
        raise
    board.push_commit(commit, message)
    return len(footprints)


# --- window -------------------------------------------------------------------


COLUMNS = ["reference", "value", "side", "locked", "tht", "allowed", "height", "sheet"]


def column_label(key: str) -> str:
    return {
        "reference": _("Reference"),
        "value": _("Value"),
        "side": _("Side"),
        "locked": _("Locked"),
        "tht": _("Through-hole"),
        "allowed": _("Allowed side"),
        "height": _("Height"),
        "sheet": _("Sheet"),
    }[key]


def cells(row: Row, flip: bool, can_flip: bool = True) -> list[str]:
    yes, no = _("yes"), ""
    return [
        row.reference,
        row.value,
        side_label(row.side),
        yes if row.locked else no,
        yes if row.tht else no,
        allowed_text(row, flip, can_flip),
        height_text(row),
        row.sheet or "",
    ]


def show_footprint_list(
    board: Any,
    model: dict,
    footprints: dict[str, Any],
    flip: bool,
    has_height_areas: bool,
    can_flip: bool = True,
    *,
    selected: list[str] | None = None,
    editor_selection: Callable[[], list[str]] | None = None,
    place_selected: Callable[[list[str]], tuple[int, list[str], tuple[dict, dict[str, Any]] | None]] | None = None,
):
    """Shows the list. Returns what the user chose to do next.

    ``("move", kiid)`` to place one footprint by hand, ``None`` to close.
    A ``wx.App`` must exist.

    ``selected`` are the KIIDs selected when the window opens,
    ``editor_selection`` reads the selection of the PCB editor again.
    ``place_selected`` places footprints while the window stays open; it
    returns the exit code, the lines of the report and the board read
    afresh as ``(model, footprints)`` or ``None``. ``footprints`` is updated
    in place then (PCB-006).

    @relation(PCB-003, PCB-004, PCB-006, scope=function)
    """
    import wx

    from .settings_dialog import show_settings

    from . import settings

    rows = rows_from_model(model, footprints)
    shown: list[Row] = []
    # The settings window may switch flipping on or off.
    flipping = [flip]
    outcome: list = [None]

    dialog = wx.Dialog(
        None,
        title=_("DenTiler footprint list"),
        style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX,
    )
    outer = wx.BoxSizer(wx.VERTICAL)

    search = wx.SearchCtrl(dialog)
    search.SetDescriptiveText(_("Filter by reference, value or sheet"))
    outer.Add(search, 0, wx.EXPAND | wx.ALL, 8)

    pick_row = wx.BoxSizer(wx.HORIZONTAL)
    editor_button = wx.Button(dialog, label=_("Take over editor selection"))
    all_button = wx.Button(dialog, label=_("Select all"))
    none_button = wx.Button(dialog, label=_("Select none"))
    pick_row.Add(editor_button, 0, wx.RIGHT, 8)
    pick_row.Add(all_button, 0, wx.RIGHT, 8)
    pick_row.Add(none_button, 0)
    outer.Add(pick_row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

    table = wx.ListCtrl(dialog, style=wx.LC_REPORT | wx.BORDER_SUNKEN)
    for index, key in enumerate(COLUMNS):
        table.InsertColumn(index, column_label(key))
    outer.Add(table, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

    status = wx.StaticText(dialog)
    outer.Add(status, 0, wx.EXPAND | wx.ALL, 8)

    side_row = wx.BoxSizer(wx.HORIZONTAL)
    side_row.Add(wx.StaticText(dialog, label=_("Allowed side of the selected footprints:")), 0,
                 wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
    side_choice = wx.Choice(dialog, choices=[side_rule_label(rule) for rule in SIDE_RULES])
    side_choice.SetSelection(0)
    side_row.Add(side_choice, 0, wx.RIGHT, 8)
    apply_button = wx.Button(dialog, label=_("Apply"))
    side_row.Add(apply_button, 0)
    outer.Add(side_row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

    buttons = wx.BoxSizer(wx.HORIZONTAL)
    settings_button = wx.Button(dialog, label=_("Settings..."))
    move_button = wx.Button(dialog, label=_("Place by hand"))
    place_button = wx.Button(dialog, label=_("Place selected"))
    close_button = wx.Button(dialog, wx.ID_CANCEL, _("Close"))
    buttons.Add(settings_button, 0, wx.RIGHT, 8)
    buttons.AddStretchSpacer()
    buttons.Add(move_button, 0, wx.RIGHT, 8)
    buttons.Add(place_button, 0, wx.RIGHT, 8)
    buttons.Add(close_button, 0)
    outer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)

    highlight = wx.Colour(255, 205, 205)

    def selected_rows() -> list[Row]:
        result = []
        index = table.GetFirstSelected()
        while index != -1:
            result.append(shown[index])
            index = table.GetNextSelected(index)
        return result

    def fill(keep: set[str] | None = None) -> None:
        if keep is None:
            keep = {row.id for row in selected_rows()}
        shown[:] = [row for row in rows if matches(row, search.GetValue())]
        table.Freeze()
        table.DeleteAllItems()
        for index, row in enumerate(shown):
            values = cells(row, flipping[0], can_flip)
            table.InsertItem(index, values[0])
            for column, text in enumerate(values[1:], start=1):
                table.SetItem(index, column, text)
            if needs_height(row, has_height_areas):
                table.SetItemBackgroundColour(index, highlight)
            if row.id in keep:
                table.Select(index)
        for column in range(len(COLUMNS)):
            table.SetColumnWidth(column, wx.LIST_AUTOSIZE_USEHEADER)
        first = table.GetFirstSelected()
        if first != -1:
            table.EnsureVisible(first)
        table.Thaw()
        missing = sum(1 for row in rows if needs_height(row, has_height_areas))
        text = _("{shown} of {total} footprints").format(shown=len(shown), total=len(rows))
        if missing:
            text += " · " + _("{count} without DT_Height (red), kept out of height areas").format(count=missing)
        status.SetLabel(text)
        update_buttons()

    def select(ids: list[str]) -> None:
        """Selects exactly these footprints; clears the filter if it hides one (PCB-006)."""
        text, keep = after_take_over(rows, ids, search.GetValue())
        if text != search.GetValue():
            search.ChangeValue(text)
        fill(keep)

    def take_over(_event=None) -> None:
        try:
            ids = editor_selection() if editor_selection else []
        except Exception as error:  # noqa: BLE001 - every cause is reported
            wx.MessageBox(_("The selection of the PCB editor cannot be read: {error}").format(error=error_text(error)),
                          "DenTiler", wx.OK | wx.ICON_ERROR, dialog)
            return
        select(ids)

    def select_all(_event=None) -> None:
        fill({row.id for row in shown})

    def select_none(_event=None) -> None:
        fill(set())

    def update_buttons(_event=None) -> None:
        chosen = selected_rows()
        editor_button.Enable(editor_selection is not None)
        apply_button.Enable(bool(chosen))
        place_button.Enable(any(not row.locked for row in chosen))
        move_button.Enable(len(chosen) == 1 and not chosen[0].locked)

    def apply(_event=None) -> None:
        chosen = selected_rows()
        rule = SIDE_RULES[side_choice.GetSelection()]
        try:
            items = fresh_footprints(board, [row.id for row in chosen])
            write_side_rules(board, items, rule, _("DenTiler: set allowed side"))
            footprints.update({item.id.value: item for item in items})
        except Exception as error:  # noqa: BLE001 - every cause is reported
            wx.MessageBox(_("The field DT_Side cannot be written: {error}").format(error=error_text(error)), "DenTiler",
                          wx.OK | wx.ICON_ERROR, dialog)
            return
        for row in chosen:
            row.side_rule = rule
        fill()

    def place(_event=None) -> None:
        """Places the selected footprints; the window stays open (PCB-006)."""
        chosen = {row.id for row in selected_rows()}
        ids = [row.id for row in selected_rows() if not row.locked]
        if not ids or place_selected is None:
            return
        # The progress window runs its own event loop; the list must not take clicks meanwhile.
        dialog.Disable()
        try:
            code, lines, fresh = place_selected(ids)
        finally:
            dialog.Enable()
            dialog.Raise()
        if fresh is not None:
            new_model, new_footprints = fresh
            footprints.clear()
            footprints.update(new_footprints)
            rows[:] = rows_from_model(new_model, footprints)
        fill(chosen)
        if lines:
            wx.MessageBox("\n".join(lines), "DenTiler", wx.OK | (wx.ICON_ERROR if code else wx.ICON_INFORMATION), dialog)

    def move(_event=None) -> None:
        chosen = selected_rows()
        if len(chosen) == 1 and not chosen[0].locked:
            outcome[0] = ("move", chosen[0].id)
            dialog.EndModal(wx.ID_OK)

    def context_menu(event) -> None:
        menu = wx.Menu()
        entries = [(_("Place by hand"), move, move_button), (_("Place selected"), place, place_button)]
        entries += [(_("Allowed side: {side}").format(side=side_rule_label(rule)), None, apply_button)
                    for rule in SIDE_RULES]
        for index, (label, handler, button) in enumerate(entries):
            item = menu.Append(wx.ID_ANY, label)
            item.Enable(button.IsEnabled())
            if handler is None:
                rule_index = index - 2

                def on_rule(_event, rule_index=rule_index):
                    side_choice.SetSelection(rule_index)
                    apply()

                dialog.Bind(wx.EVT_MENU, on_rule, item)
            else:
                dialog.Bind(wx.EVT_MENU, handler, item)
        table.PopupMenu(menu)
        menu.Destroy()

    search.Bind(wx.EVT_TEXT, lambda _event: fill())
    table.Bind(wx.EVT_LIST_ITEM_SELECTED, update_buttons)
    table.Bind(wx.EVT_LIST_ITEM_DESELECTED, update_buttons)
    table.Bind(wx.EVT_LIST_ITEM_ACTIVATED, move)
    table.Bind(wx.EVT_CONTEXT_MENU, context_menu)
    apply_button.Bind(wx.EVT_BUTTON, apply)
    place_button.Bind(wx.EVT_BUTTON, place)
    move_button.Bind(wx.EVT_BUTTON, move)
    editor_button.Bind(wx.EVT_BUTTON, take_over)
    all_button.Bind(wx.EVT_BUTTON, select_all)
    none_button.Bind(wx.EVT_BUTTON, select_none)
    def edit_settings(_event=None) -> None:
        if show_settings(dialog):
            flipping[0] = settings.placement_settings()["flip"]
            fill()

    settings_button.Bind(wx.EVT_BUTTON, edit_settings)

    fill(set(selected or []))
    dialog.SetSizer(outer)
    dialog.SetSize((900, 600))
    dialog.CentreOnScreen()
    try:
        dialog.ShowModal()
    finally:
        dialog.Destroy()
    return outcome[0]
