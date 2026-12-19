"""Settings of the placement.

The settings live in the section ``placement`` of the file ``dentiler.json``
in the KiCad configuration directory, next to the language (ARCH-012). Values
that are missing or unusable get their default. A settings window follows
with the footprint list (PCB-003).

Example::

    {"placement": {"grid": 0.25, "rotation_step": 90, "spacing": 0.5}}

@relation(PLA-022, PLA-023, PLA-032, PLA-036, PLA-037, scope=file)
"""

from __future__ import annotations

from pathlib import Path

from . import i18n

#: Defaults. ``grid`` and ``spacing`` in mm, ``rotation_step`` in degrees
#: (0 forbids rotating), ``time_limit`` in seconds.
DEFAULTS: dict = {
    "grid": 0.5,
    "rotation_step": 90.0,
    "spacing": 0.5,
    "time_limit": 10.0,
    "seed": 1,
    "weights": {"wirelength": 1.0, "grouping": 0.3},
    # Weight of nets connected via a copper zone (PLA-033).
    "zone_net_weight": 0.2,
}


def _number(value, default: float, minimum: float, maximum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    if value < minimum or (maximum is not None and value > maximum):
        return default
    return float(value)


def placement_settings(config_dir: Path | None = None, data: dict | None = None) -> dict:
    """Settings of the placement with defaults for missing values."""
    if data is None:
        directory = config_dir if config_dir is not None else i18n.kicad_config_dir()
        data = {}
        if directory is not None:
            # The file may lie in the versioned directory or one level above.
            for candidate in (directory / i18n.SETTINGS_FILE, directory.parent / i18n.SETTINGS_FILE):
                if candidate.is_file():
                    data = i18n._read_json(candidate)
                    break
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
    }
