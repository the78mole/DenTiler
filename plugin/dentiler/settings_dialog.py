"""Settings window of DenTiler.

Edits the placement settings and the language of the user interface and
writes them to ``dentiler.json`` (ARCH-012). The window opens from the action
"DenTiler settings" and from the button "Settings..." in the window of the
action "Place footprints".

The fields are described in ``FIELDS`` so that converting between the
settings and the values of the window can be tested without wxPython.

@relation(ARCH-010, ARCH-012, PLA-021, PLA-022, PLA-023, PLA-026, PLA-029, PLA-032, PLA-036, PLA-037, scope=file)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from . import i18n, settings
from .i18n import _


@dataclass(frozen=True)
class Field:
    """One number in the settings window."""

    #: Path in the section ``placement``, e.g. ``("weights", "grouping")``.
    path: tuple[str, ...]
    minimum: float
    maximum: float
    increment: float
    #: Decimal places, 0 for whole numbers.
    digits: int

    @property
    def key(self) -> str:
        return ".".join(self.path)


#: Fields of the window in the order they appear.
FIELDS = [
    Field(("grid",), 0.001, 100.0, 0.05, 3),
    Field(("rotation_step",), 0.0, 360.0, 15.0, 1),
    Field(("spacing",), 0.0, 50.0, 0.1, 3),
    Field(("time_limit",), 0.5, 3600.0, 1.0, 1),
    Field(("seed",), 0, 2**31 - 1, 1, 0),
    Field(("lead_length",), 0.0, 20.0, 0.1, 2),
    Field(("weights", "wirelength"), 0.0, 100.0, 0.1, 2),
    Field(("weights", "grouping"), 0.0, 100.0, 0.1, 2),
    Field(("weights", "side"), 0.0, 1000.0, 1.0, 1),
    Field(("zone_net_weight",), 0.0, 10.0, 0.05, 2),
]

#: Fields shown under "Weights", the others under "Placement".
WEIGHT_KEYS = {"weights.wirelength", "weights.grouping", "weights.side", "zone_net_weight"}

#: Settings of the window that are no numbers: the switch for flipping and
#: the preferred side (PLA-021, PLA-029).
CHOICE_KEYS = ("flip", "preferred_side")


def field_label(key: str) -> str:
    return {
        "grid": _("Grid"),
        "rotation_step": _("Rotation step"),
        "spacing": _("Spacing between courtyards"),
        "time_limit": _("Time limit"),
        "seed": _("Random seed"),
        "lead_length": _("Lead length of through-hole parts"),
        "weights.side": _("Footprint on the other side"),
        "weights.wirelength": _("Wire length"),
        "weights.grouping": _("Grouping by sheet and group"),
        "zone_net_weight": _("Nets on copper zones"),
    }[key]


def field_unit(key: str) -> str:
    return {
        "grid": "mm",
        "rotation_step": "°",
        "spacing": "mm",
        "time_limit": "s",
        "lead_length": "mm",
        "weights.side": "mm",
    }.get(key, "")


def field_help(key: str) -> str:
    return {
        "grid": _("Footprint origins snap to this grid."),
        "rotation_step": _("Allowed rotations in steps of this angle; 0 forbids rotating."),
        "spacing": _("Free distance kept between the courtyards of two footprints."),
        "time_limit": _("The placement stops after this time and reports the footprints it could not place."),
        "seed": _("The same seed on the same board gives the same result."),
        "lead_length": _(
            "How far the leads of through-hole footprints stick out on the other side. "
            "They must fit under the height areas there."
        ),
        "weights.side": _(
            "Cost of one footprint on the side that is not preferred, as wire length. "
            "Only counts if flipping is allowed."
        ),
        "weights.wirelength": _("How much a short ratsnest counts."),
        "weights.grouping": _("How much it counts that footprints of one sheet or group stay together."),
        "zone_net_weight": _("Weight of nets connected through a copper zone, such as GND, relative to other nets."),
    }[key]


def side_label(code: str) -> str:
    return {"top": _("Top"), "bottom": _("Bottom"), "none": _("No preference")}[code]


def language_label(code: str) -> str:
    # Language names are written in their own language, as in KiCad.
    return {"auto": _("Automatic (as in KiCad)"), "en": "English", "de": "Deutsch"}[code]


def form_values(placement: dict) -> dict[str, float]:
    """Values of the window for the given placement settings."""
    values = {}
    for field in FIELDS:
        value = placement
        for part in field.path:
            value = value[part]
        values[field.key] = value
    return values


def form_choices(placement: dict) -> dict:
    """Switch for flipping and preferred side for the window."""
    return {key: placement[key] for key in CHOICE_KEYS}


def placement_from_form(values: dict[str, float], choices: dict | None = None) -> dict:
    """Placement settings from the values of the window."""
    placement: dict = dict(choices or {})
    for field in FIELDS:
        value = values[field.key]
        value = int(round(value)) if field.digits == 0 else float(value)
        target = placement
        for part in field.path[:-1]:
            target = target.setdefault(part, {})
        target[field.path[-1]] = value
    return placement


def keep_untouched(original: dict[str, float], shown: dict[str, float], edited: dict[str, float]) -> dict[str, float]:
    """Values to save: the original value wherever the user left a field alone.

    A field may show a value other than the setting, because it rounds to its
    decimal places or keeps to its range. Saving such a field unchanged must
    not change the setting.
    """
    return {key: original[key] if edited[key] == shown[key] else edited[key] for key in edited}


def environment_note() -> str | None:
    """Hint if ``DENTILER_LANGUAGE`` overrides the choice in the window."""
    value = os.environ.get(i18n.ENV_LANGUAGE)
    if not i18n.normalize(value):
        return None
    return _("The environment variable {variable}={value} takes precedence over this choice.").format(
        variable=i18n.ENV_LANGUAGE, value=value
    )


def show_settings(parent=None, config_dir: Path | None = None) -> bool:
    """Shows the settings window; ``True`` if the user saved.

    A ``wx.App`` must exist.

    @relation(ARCH-012, scope=function)
    """
    import wx

    data = settings.read_settings(config_dir)
    current = settings.placement_settings(data=data)
    language = settings.language_setting(data)
    path = settings.settings_file(config_dir)

    dialog = wx.Dialog(parent, title=_("DenTiler settings"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    controls: dict[str, wx.Control] = {}
    labels: list[wx.StaticText] = []
    outer = wx.BoxSizer(wx.VERTICAL)

    def group(title: str, keys: list[str]) -> wx.Sizer:
        box = wx.StaticBoxSizer(wx.VERTICAL, dialog, title)
        grid = wx.FlexGridSizer(cols=3, vgap=6, hgap=8)
        grid.AddGrowableCol(1)
        for field in FIELDS:
            if field.key not in keys:
                continue
            label = wx.StaticText(box.GetStaticBox(), label=field_label(field.key))
            # SpinCtrlDouble also for whole numbers, so all fields have the same width.
            control = wx.SpinCtrlDouble(
                box.GetStaticBox(), min=field.minimum, max=field.maximum, inc=field.increment, size=(170, -1)
            )
            control.SetDigits(field.digits)
            labels.append(label)
            tip = field_help(field.key)
            label.SetToolTip(tip)
            control.SetToolTip(tip)
            controls[field.key] = control
            grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
            grid.Add(control, 1, wx.EXPAND)
            grid.Add(wx.StaticText(box.GetStaticBox(), label=field_unit(field.key)), 0, wx.ALIGN_CENTER_VERTICAL)
        box.Add(grid, 1, wx.EXPAND | wx.ALL, 6)
        return box

    placement_keys = [field.key for field in FIELDS if field.key not in WEIGHT_KEYS]
    weight_keys = [field.key for field in FIELDS if field.key in WEIGHT_KEYS]
    outer.Add(group(_("Placement"), placement_keys), 0, wx.EXPAND | wx.ALL, 8)
    outer.Add(group(_("Weights"), weight_keys), 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

    sides_box = wx.StaticBoxSizer(wx.VERTICAL, dialog, _("Sides"))
    flip_box = wx.CheckBox(sides_box.GetStaticBox(), label=_("Allow flipping SMD footprints to the other side"))
    flip_box.SetToolTip(
        _(
            "Through-hole footprints change sides only if their field DT_Side allows it. "
            "Flipping needs KiCad 10.0.6 or later."
        )
    )
    sides_box.Add(flip_box, 0, wx.ALL, 6)
    side_row = wx.BoxSizer(wx.HORIZONTAL)
    side_text = wx.StaticText(sides_box.GetStaticBox(), label=_("Preferred side"))
    side_choice = wx.Choice(sides_box.GetStaticBox(), choices=[side_label(code) for code in settings.SIDE_CHOICES])
    side_choice.SetToolTip(_("Footprints that may lie on both sides go here unless the other side is much better."))
    side_row.Add(side_text, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
    side_row.Add(side_choice, 1, wx.EXPAND)
    sides_box.Add(side_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
    outer.Add(sides_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

    # Both groups get the same label column, so the fields line up.
    widest = max(label.GetBestSize().width for label in labels)
    for label in labels:
        label.SetMinSize((widest, -1))
    broadest = max(control.GetBestSize().width for control in controls.values())
    for control in controls.values():
        control.SetMinSize((broadest, -1))

    language_box = wx.StaticBoxSizer(wx.VERTICAL, dialog, _("Language"))
    language_choice = wx.Choice(
        language_box.GetStaticBox(), choices=[language_label(code) for code in settings.LANGUAGE_CHOICES]
    )
    language_choice.SetSelection(settings.LANGUAGE_CHOICES.index(language))
    language_box.Add(language_choice, 0, wx.EXPAND | wx.ALL, 6)
    hints = [_("A new language applies the next time a DenTiler action starts.")]
    note = environment_note()
    if note:
        hints.append(note)
    for hint in hints:
        text = wx.StaticText(language_box.GetStaticBox(), label=hint)
        text.Wrap(380)
        language_box.Add(text, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
    outer.Add(language_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

    if path is not None:
        location = wx.StaticText(dialog, label=_("Saved in: {path}").format(path=path))
        location.SetForegroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))
        outer.Add(location, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

    def fill(placement: dict) -> None:
        for key, value in form_values(placement).items():
            controls[key].SetValue(value)
        choices = form_choices(placement)
        flip_box.SetValue(bool(choices["flip"]))
        side_choice.SetSelection(settings.SIDE_CHOICES.index(choices["preferred_side"]))

    fill(current)
    original = form_values(current)
    shown = {key: control.GetValue() for key, control in controls.items()}

    buttons = wx.BoxSizer(wx.HORIZONTAL)
    defaults = wx.Button(dialog, label=_("Restore defaults"))
    defaults.Bind(wx.EVT_BUTTON, lambda _event: fill(settings.DEFAULTS))
    buttons.Add(defaults, 0, wx.ALIGN_CENTER_VERTICAL)
    buttons.AddStretchSpacer()
    standard = wx.StdDialogButtonSizer()
    standard.AddButton(wx.Button(dialog, wx.ID_OK))
    standard.AddButton(wx.Button(dialog, wx.ID_CANCEL, _("Cancel")))
    standard.Realize()
    buttons.Add(standard, 0)
    outer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)

    dialog.SetSizerAndFit(outer)
    dialog.CentreOnScreen()
    saved = False
    try:
        while dialog.ShowModal() == wx.ID_OK:
            edited = {key: control.GetValue() for key, control in controls.items()}
            values = keep_untouched(original, shown, edited)
            chosen = settings.LANGUAGE_CHOICES[language_choice.GetSelection()]
            try:
                choices = {
                    "flip": flip_box.GetValue(),
                    "preferred_side": settings.SIDE_CHOICES[side_choice.GetSelection()],
                }
                settings.save_settings(placement_from_form(values, choices), chosen, config_dir)
            except settings.SettingsError as error:
                wx.MessageBox(str(error), "DenTiler", wx.OK | wx.ICON_ERROR, dialog)
                continue
            saved = True
            break
    finally:
        dialog.Destroy()
    return saved
