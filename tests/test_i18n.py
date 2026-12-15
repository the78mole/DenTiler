"""Tests for the choice of the user interface language (ARCH-012)."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugin"))

from dentiler import i18n  # noqa: E402


@pytest.fixture(autouse=True)
def reset_language():
    yield
    i18n.set_language("en")


def kicad_config(root: Path, language: str, version: str = "10.0") -> Path:
    directory = root / "kicad" / version
    directory.mkdir(parents=True)
    (directory / "kicad_common.json").write_text(
        json.dumps({"system": {"language": language}}), encoding="utf-8"
    )
    return directory


def linux_env(home: Path, **extra: str) -> dict:
    return {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"), **extra}


@pytest.mark.parametrize(
    ("value", "code"),
    [
        ("Deutsch", "de"),
        ("English", "en"),
        ("Français", "fr"),
        ("de_DE.UTF-8", "de"),
        ("en-US", "en"),
        ("DE", "de"),
        ("Default", None),
        ("auto", None),
        ("C", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize(value, code):
    """@relation(ARCH-012, scope=function)"""
    assert i18n.normalize(value) == code


def test_kicad_language_is_used(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    kicad_config(tmp_path / ".config", "Deutsch")
    env = linux_env(tmp_path, LANG="en_US.UTF-8")
    assert i18n.detect_language(environ=env, platform="linux") == "de"


def test_newest_kicad_version_wins(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    kicad_config(tmp_path / ".config", "English", "9.0")
    kicad_config(tmp_path / ".config", "Deutsch", "10.0")
    assert i18n.detect_language(environ=linux_env(tmp_path), platform="linux") == "de"


def test_running_kicad_version_wins(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    kicad_config(tmp_path / ".config", "Deutsch", "9.0")
    kicad_config(tmp_path / ".config", "English", "10.0")
    env = linux_env(tmp_path)
    assert i18n.detect_language(environ=env, platform="linux", kicad_version=(9, 0, 7)) == "de"


def test_flatpak_config_is_found(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    kicad_config(tmp_path / ".var" / "app" / "org.kicad.KiCad" / "config", "Deutsch")
    assert i18n.detect_language(environ={"HOME": str(tmp_path)}, platform="linux") == "de"


def test_windows_and_macos_config(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    kicad_config(tmp_path / "AppData", "Deutsch")
    env = {"APPDATA": str(tmp_path / "AppData"), "USERPROFILE": str(tmp_path)}
    assert i18n.detect_language(environ=env, platform="win32") == "de"
    kicad_config(tmp_path / "Library" / "Preferences", "Deutsch")
    assert i18n.detect_language(environ={"HOME": str(tmp_path), "LANG": "en_US"}, platform="darwin") == "de"


def test_kicad_default_falls_back_to_system(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    kicad_config(tmp_path / ".config", "Default")
    env = linux_env(tmp_path, LANG="de_DE.UTF-8")
    assert i18n.detect_language(environ=env, platform="linux") == "de"
    env = linux_env(tmp_path, LANGUAGE="de:en", LANG="en_US.UTF-8")
    assert i18n.detect_language(environ=env, platform="linux") == "de"


def test_settings_file_overrides_kicad(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    directory = kicad_config(tmp_path / ".config", "Deutsch")
    (directory.parent / i18n.SETTINGS_FILE).write_text('{"language": "en"}', encoding="utf-8")
    assert i18n.detect_language(environ=linux_env(tmp_path), platform="linux") == "en"
    (directory.parent / i18n.SETTINGS_FILE).write_text('{"language": "auto"}', encoding="utf-8")
    assert i18n.detect_language(environ=linux_env(tmp_path), platform="linux") == "de"


def test_environment_overrides_everything(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    directory = kicad_config(tmp_path / ".config", "English")
    (directory / i18n.SETTINGS_FILE).write_text('{"language": "en"}', encoding="utf-8")
    env = linux_env(tmp_path, DENTILER_LANGUAGE="de")
    assert i18n.detect_language(environ=env, platform="linux") == "de"


def test_language_without_catalog_falls_back_to_english(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    kicad_config(tmp_path / ".config", "Français")
    env = linux_env(tmp_path, LANG="de_DE.UTF-8")
    assert i18n.detect_language(environ=env, platform="linux") == "en"


def test_nothing_known_means_english(tmp_path):
    """@relation(ARCH-012, scope=function)"""
    assert i18n.detect_language(environ={"HOME": str(tmp_path), "LANG": "C"}, platform="linux") in (
        i18n.available_languages()
    )


def test_translation_and_fallback():
    """@relation(ARCH-012, scope=function)"""
    assert i18n.set_language("de") == "de"
    assert i18n._("Unknown error") == "Unbekannter Fehler"
    assert i18n._("Text without translation") == "Text without translation"
    assert i18n.set_language("fr") == "en"
    assert i18n._("Unknown error") == "Unknown error"


def _translated_texts() -> set[str]:
    """All literal texts passed to ``_()`` in the plugin."""
    texts = set()
    for path in (ROOT / "plugin").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "_"
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                texts.add(node.args[0].value)
    return texts


@pytest.mark.parametrize("language", [code for code in i18n.available_languages() if code != "en"])
def test_catalogs_are_complete(language):
    """Every text has a translation with the same placeholders, and no entry is stale.

    @relation(ARCH-012, scope=function)
    """
    import string

    catalog = i18n.load_catalog(language)
    texts = _translated_texts()
    assert texts, "no translatable texts found"
    assert sorted(texts - catalog.keys()) == []
    assert sorted(catalog.keys() - texts) == []

    def fields(text: str) -> set[str]:
        return {name for _, name, _, _ in string.Formatter().parse(text) if name}

    for text in texts:
        assert fields(catalog[text]) == fields(text), text
