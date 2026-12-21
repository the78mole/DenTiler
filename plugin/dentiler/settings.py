"""Settings of the placement.

The settings live in the section ``placement`` of the file ``dentiler.json``
in the KiCad configuration directory, next to the language (ARCH-012). Values
that are missing or unusable get their default. The settings window
(``settings_dialog.py``) edits both and writes them back with
``save_settings``; other entries of the file stay as they are.

Example::

    {"placement": {"grid": 0.25, "rotation_step": 90, "spacing": 0.5}}

@relation(ARCH-012, PLA-021, PLA-022, PLA-023, PLA-026, PLA-029, PLA-032, PLA-036, PLA-037, scope=file)
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from . import i18n
from .i18n import _

#: Defaults. ``grid`` and ``spacing`` in mm, ``rotation_step`` in degrees
#: (0 forbids rotating), ``time_limit`` in seconds.
DEFAULTS: dict = {
    "grid": 0.5,
    "rotation_step": 90.0,
    "spacing": 0.5,
    "time_limit": 10.0,
    "seed": 1,
    # ``side``: cost of one footprint on the side that is not preferred, in mm (PLA-029).
    "weights": {"wirelength": 1.0, "grouping": 0.3, "side": 10.0},
    # Weight of nets connected via a copper zone (PLA-033).
    "zone_net_weight": 0.2,
    # SMD footprints may go to the other side (PLA-021); off by default.
    "flip": False,
    # ``top``, ``bottom`` or ``none`` (PLA-029).
    "preferred_side": "top",
    # Leads of through-hole footprints on the other side, in mm (PLA-026).
    "lead_length": 1.5,
}

#: Values of ``preferred_side``.
SIDE_CHOICES = ["top", "bottom", "none"]


def _number(value, default: float, minimum: float, maximum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    if value < minimum or (maximum is not None and value > maximum):
        return default
    return float(value)


#: Values of ``language`` the settings window offers; ``auto`` follows KiCad.
LANGUAGE_CHOICES = ["auto", "en", "de"]


class SettingsError(Exception):
    """The settings file cannot be written."""


def _config_dir(config_dir: Path | None) -> Path | None:
    return config_dir if config_dir is not None else i18n.kicad_config_dir()


def existing_settings_file(config_dir: Path | None = None) -> Path | None:
    """The settings file in use: in the versioned directory or one level above."""
    directory = _config_dir(config_dir)
    if directory is None:
        return None
    for candidate in (directory / i18n.SETTINGS_FILE, directory.parent / i18n.SETTINGS_FILE):
        if candidate.is_file():
            return candidate
    return None


def settings_file(config_dir: Path | None = None) -> Path | None:
    """File the settings are written to.

    An existing file is kept where it is. A new one goes next to the version
    folder (``~/.config/kicad/dentiler.json``), so that it survives an update
    of KiCad.
    """
    existing = existing_settings_file(config_dir)
    if existing is not None:
        return existing
    directory = _config_dir(config_dir)
    if directory is None:
        return None
    if i18n._version_key(directory.name):
        return directory.parent / i18n.SETTINGS_FILE
    return directory / i18n.SETTINGS_FILE


def read_settings(config_dir: Path | None = None) -> dict:
    """Whole content of the settings file, empty if there is none."""
    path = existing_settings_file(config_dir)
    return i18n._read_json(path) if path is not None else {}


def language_setting(data: dict) -> str:
    """Entry ``language`` of the file as one of ``LANGUAGE_CHOICES``."""
    code = i18n.normalize(str(data.get("language") or "")) if isinstance(data, dict) else None
    return code if code in LANGUAGE_CHOICES else "auto"


def save_settings(
    placement: dict,
    language: str,
    config_dir: Path | None = None,
) -> Path:
    """Writes the placement settings and the language into ``dentiler.json``.

    Entries the window does not know stay as they are. The file is replaced
    in one step, so an interrupted write never leaves half a file.

    @relation(ARCH-012, scope=function)
    """
    path = settings_file(config_dir)
    if path is None:
        raise SettingsError(_("The KiCad configuration directory was not found."))
    data = read_settings(config_dir)
    section = data.get("placement") if isinstance(data.get("placement"), dict) else {}
    clean = placement_settings(data={"placement": placement})
    weights = section.get("weights") if isinstance(section.get("weights"), dict) else {}
    # Merge the weights too, so unknown weights stay.
    clean["weights"] = {**weights, **clean["weights"]}
    section.update(clean)
    data["placement"] = section
    data["language"] = language if language in LANGUAGE_CHOICES else "auto"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(prefix=".dentiler-", suffix=".json", dir=path.parent)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2, ensure_ascii=False)
                stream.write("\n")
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    except OSError as error:
        raise SettingsError(
            _("The settings cannot be saved to {path}: {error}").format(path=path, error=error)
        ) from error
    return path


def placement_settings(config_dir: Path | None = None, data: dict | None = None) -> dict:
    """Settings of the placement with defaults for missing values."""
    if data is None:
        data = read_settings(config_dir)
    section = data.get("placement") if isinstance(data, dict) else None
    section = section if isinstance(section, dict) else {}
    weights = section.get("weights") if isinstance(section.get("weights"), dict) else {}
    seed = section.get("seed", DEFAULTS["seed"])
    return {
        "grid": _number(section.get("grid"), DEFAULTS["grid"], 1e-6),
        "rotation_step": _number(section.get("rotation_step"), DEFAULTS["rotation_step"], 0.0, 360.0),
        "spacing": _number(section.get("spacing"), DEFAULTS["spacing"], 0.0),
        "time_limit": _number(section.get("time_limit"), DEFAULTS["time_limit"], 0.0),
        "seed": seed if isinstance(seed, int) and not isinstance(seed, bool) and seed >= 0 else DEFAULTS["seed"],
        "weights": {
            name: _number(weights.get(name), default, 0.0) for name, default in DEFAULTS["weights"].items()
        },
        "zone_net_weight": _number(section.get("zone_net_weight"), DEFAULTS["zone_net_weight"], 0.0),
        "flip": section["flip"] if isinstance(section.get("flip"), bool) else DEFAULTS["flip"],
        "preferred_side": (
            section["preferred_side"] if section.get("preferred_side") in SIDE_CHOICES else DEFAULTS["preferred_side"]
        ),
        "lead_length": _number(section.get("lead_length"), DEFAULTS["lead_length"], 0.0),
    }


def core_settings(placement: dict) -> dict:
    """The placement settings as the core expects them (``none`` becomes ``null``)."""
    result = {key: value for key, value in placement.items() if key != "zone_net_weight"}
    side = result.get("preferred_side")
    result["preferred_side"] = side if side in ("top", "bottom") else None
    return result
