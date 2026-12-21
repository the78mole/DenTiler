"""Tests for writing the settings and for the values of the settings window (ARCH-012)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin"))

from dentiler import i18n, settings, settings_dialog  # noqa: E402


@pytest.fixture(autouse=True)
def english():
    i18n.set_language("en")
    yield
    i18n.set_language("en")


def versioned_dir(root: Path) -> Path:
    directory = root / "kicad" / "10.0"
    directory.mkdir(parents=True)
    (directory / "kicad_common.json").write_text("{}", encoding="utf-8")
    return directory


def test_new_file_goes_next_to_the_version_folder(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    directory = versioned_dir(tmp_path)
    path = settings.save_settings(settings.DEFAULTS, "de", directory)
    assert path == directory.parent / "dentiler.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["language"] == "de"
    assert data["placement"] == settings.DEFAULTS
    # The language is read back from the same file.
    assert i18n.settings_language(directory) == "de"
    assert settings.placement_settings(config_dir=directory) == settings.DEFAULTS


def test_existing_file_is_kept_with_unknown_entries(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    directory = versioned_dir(tmp_path)
    existing = directory / "dentiler.json"
    existing.write_text(
        json.dumps({"other": 1, "language": "en", "placement": {"grid": 1.0, "future": "x"}}), encoding="utf-8"
    )
    changed = dict(settings.DEFAULTS, grid=0.25, seed=42)
    path = settings.save_settings(changed, "auto", directory)
    assert path == existing
    assert not (directory.parent / "dentiler.json").exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["other"] == 1
    assert data["language"] == "auto"
    assert data["placement"]["future"] == "x"
    assert data["placement"]["grid"] == 0.25 and data["placement"]["seed"] == 42
    assert i18n.settings_language(directory) is None
    assert not list(directory.glob(".dentiler-*"))


def test_unusable_values_are_not_written(tmp_path):
    """@relation(ARCH-012, PLA-023, scope=function)"""
    directory = versioned_dir(tmp_path)
    path = settings.save_settings({"grid": -1, "rotation_step": 400}, "xx", directory)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["placement"]["grid"] == settings.DEFAULTS["grid"]
    assert data["placement"]["rotation_step"] == settings.DEFAULTS["rotation_step"]
    assert data["language"] == "auto"


def test_config_dir_without_version_is_used_directly(tmp_path):
    """KICAD_CONFIG_HOME may point at a directory without version number."""
    directory = tmp_path / "custom"
    directory.mkdir()
    assert settings.settings_file(directory) == directory / "dentiler.json"


def test_no_config_dir_is_an_error(monkeypatch):
    monkeypatch.setattr(i18n, "kicad_config_dir", lambda *args, **kwargs: None)
    with pytest.raises(settings.SettingsError):
        settings.save_settings(settings.DEFAULTS, "auto")


def test_write_error_is_reported(tmp_path, monkeypatch):
    directory = versioned_dir(tmp_path)

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(settings.os, "replace", fail)
    with pytest.raises(settings.SettingsError, match="disk full"):
        settings.save_settings(settings.DEFAULTS, "auto", directory)
    assert not list(directory.parent.glob(".dentiler-*"))


@pytest.mark.parametrize(("value", "choice"), [("de", "de"), ("Deutsch", "de"), ("auto", "auto"), ("fr", "auto"), (None, "auto")])
def test_language_setting(value, choice):
    """@relation(ARCH-012, scope=function)"""
    assert settings.language_setting({"language": value}) == choice


def test_form_round_trip():
    """The window shows every setting and gives back the same settings.

    @relation(ARCH-012, PLA-022, PLA-023, PLA-032, PLA-036, PLA-037, scope=function)
    """
    values = settings_dialog.form_values(settings.DEFAULTS)
    choices = settings_dialog.form_choices(settings.DEFAULTS)
    assert set(values) == {field.key for field in settings_dialog.FIELDS}
    assert settings_dialog.placement_from_form(values, choices) == settings.DEFAULTS
    values["seed"] = 7.0
    assert settings_dialog.placement_from_form(values)["seed"] == 7
    assert isinstance(settings_dialog.placement_from_form(values)["seed"], int)


def test_every_setting_has_a_field():
    """No setting of the placement is missing in the window."""
    keys = set()
    for name, value in settings.DEFAULTS.items():
        keys.update(f"{name}.{sub}" for sub in value) if isinstance(value, dict) else keys.add(name)
    assert keys == {field.key for field in settings_dialog.FIELDS} | set(settings_dialog.CHOICE_KEYS)
    for field in settings_dialog.FIELDS:
        default = settings_dialog.form_values(settings.DEFAULTS)[field.key]
        assert field.minimum <= default <= field.maximum, field.key
        assert settings_dialog.field_label(field.key) and settings_dialog.field_help(field.key)


def test_language_labels():
    assert [settings_dialog.language_label(code) for code in settings.LANGUAGE_CHOICES] == [
        "Automatic (as in KiCad)", "English", "Deutsch"
    ]
    i18n.set_language("de")
    assert settings_dialog.language_label("auto") == "Automatisch (wie in KiCad)"
    assert settings_dialog.language_label("de") == "Deutsch"


def test_environment_note(monkeypatch):
    monkeypatch.delenv(i18n.ENV_LANGUAGE, raising=False)
    assert settings_dialog.environment_note() is None
    monkeypatch.setenv(i18n.ENV_LANGUAGE, "auto")
    assert settings_dialog.environment_note() is None
    monkeypatch.setenv(i18n.ENV_LANGUAGE, "de")
    assert "DENTILER_LANGUAGE=de" in settings_dialog.environment_note()


def test_unknown_weights_are_kept(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    directory = versioned_dir(tmp_path)
    (directory / "dentiler.json").write_text(
        json.dumps({"placement": {"weights": {"future_weight": 5, "grouping": 1}}}), encoding="utf-8"
    )
    path = settings.save_settings(settings.DEFAULTS, "auto", directory)
    weights = json.loads(path.read_text(encoding="utf-8"))["placement"]["weights"]
    assert weights == {"future_weight": 5, "wirelength": 1.0, "grouping": 0.3, "side": 10.0}


def test_untouched_fields_keep_their_setting():
    """A field that rounds or clamps the setting must not change it unless edited.

    @relation(ARCH-012, scope=function)
    """
    original = {"grid": 0.0001, "seed": 3_000_000_000, "time_limit": 0.1}
    shown = {"grid": 0.001, "seed": 2**31 - 1, "time_limit": 0.5}
    edited = dict(shown, time_limit=2.0)
    assert settings_dialog.keep_untouched(original, shown, edited) == {
        "grid": 0.0001, "seed": 3_000_000_000, "time_limit": 2.0
    }


def test_flip_is_off_and_top_preferred_by_default(tmp_path):
    """@relation(PLA-021, PLA-029, scope=function)"""
    placement = settings.placement_settings(data={})
    assert placement["flip"] is False
    assert placement["preferred_side"] == "top"
    core = settings.core_settings(placement)
    assert core["zone_net_weight"] == 0.2  # the core finds the zone nets itself
    assert core["preferred_side"] == "top"


@pytest.mark.parametrize(
    ("section", "flip", "side", "core_side"),
    [
        ({"flip": True, "preferred_side": "bottom"}, True, "bottom", "bottom"),
        ({"flip": "yes", "preferred_side": "none"}, False, "none", None),
        ({"flip": 1, "preferred_side": "left"}, False, "top", "top"),
    ],
)
def test_side_settings(section, flip, side, core_side):
    """@relation(PLA-021, PLA-029, scope=function)"""
    placement = settings.placement_settings(data={"placement": section})
    assert placement["flip"] is flip
    assert placement["preferred_side"] == side
    assert settings.core_settings(placement)["preferred_side"] == core_side


def test_side_labels():
    assert [settings_dialog.side_label(code) for code in settings.SIDE_CHOICES] == ["Top", "Bottom", "No preference"]
