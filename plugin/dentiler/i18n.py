"""Language of the user interface (ARCH-012).

The source code contains the English texts. ``_()`` looks a text up in the
catalog of the chosen language (``locale/<code>.json``) and falls back to
English if the catalog or the text is missing.

The plugin runs as a separate process and does not inherit the language of
KiCad, so it reads the KiCad setting itself. The language is chosen in this
order:

1. the environment variable ``DENTILER_LANGUAGE``,
2. ``language`` in ``dentiler.json`` in the KiCad configuration directory,
3. ``system.language`` in ``kicad_common.json`` of KiCad,
4. the language of the operating system if KiCad uses its default.

``auto`` or an empty value skips a step.

@relation(ARCH-012, scope=file)
"""

from __future__ import annotations

import json
import locale
import os
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

#: Environment variable that overrides every other setting.
ENV_LANGUAGE = "DENTILER_LANGUAGE"
#: DenTiler settings file of the user, in the KiCad configuration directory.
SETTINGS_FILE = "dentiler.json"
#: Language of the texts in the source code.
DEFAULT_LANGUAGE = "en"

LOCALE_DIR = Path(__file__).resolve().parent / "locale"

#: Names KiCad stores in ``system.language`` (``LanguagesList`` in
#: ``common/pgm_base.cpp``), mapped to ISO 639-1 codes.
KICAD_LANGUAGES = {
    "العربية": "ar",
    "فارسی": "fa",
    "Bahasa Indonesia": "id",
    "Български": "bg",
    "Català": "ca",
    "Čeština": "cs",
    "Dansk": "da",
    "Deutsch": "de",
    "Ελληνικά": "el",
    "Eesti": "et",
    "English": "en",
    "Español": "es",
    "Español (Latinoamericano)": "es",
    "Français": "fr",
    "עברית": "he",
    "हिन्दी": "hi",
    "Hrvatski": "hr",
    "한국어": "ko",
    "Italiano": "it",
    "ພາສາລາວ": "lo",
    "Latviešu": "lv",
    "Lietuvių": "lt",
    "Magyar": "hu",
    "Nederlands": "nl",
    "Norsk Bokmål": "nb",
    "日本語": "ja",
    "ქართული": "ka",
    "ภาษาไทย": "th",
    "Polski": "pl",
    "Português": "pt",
    "Português (Brasil)": "pt",
    "Română": "ro",
    "Русский": "ru",
    "Српски": "sr",
    "Slovenčina": "sk",
    "Slovenščina": "sl",
    "Suomi": "fi",
    "Svenska": "sv",
    "Tiếng Việt": "vi",
    "தமிழ்": "ta",
    "తెలుగు": "te",
    "Türkçe": "tr",
    "Українська": "uk",
    "简体中文": "zh",
    "繁體中文": "zh",
}

_CODE = re.compile(r"^([a-zA-Z]{2,3})(?:[_\-.@].*)?$")


def normalize(value: str | None) -> str | None:
    """ISO 639-1 code of a language name or locale such as ``de_DE.UTF-8``.

    Returns ``None`` for ``auto``, empty values and ``C``/``POSIX``.
    """
    if not value:
        return None
    value = value.strip()
    if not value or value.lower() in ("auto", "default", "c", "posix"):
        return None
    if value in KICAD_LANGUAGES:
        return KICAD_LANGUAGES[value]
    match = _CODE.match(value)
    return match.group(1).lower() if match else None


def available_languages() -> list[str]:
    """Languages with a catalog, plus English."""
    codes = {DEFAULT_LANGUAGE}
    if LOCALE_DIR.is_dir():
        codes.update(path.stem for path in LOCALE_DIR.glob("*.json"))
    return sorted(codes)


# ---------------------------------------------------------------------------
# Where KiCad keeps its settings


def kicad_config_roots(environ: dict | None = None, platform: str | None = None) -> list[Path]:
    """Candidate base directories of the KiCad configuration, most likely first."""
    environ = os.environ if environ is None else environ
    platform = platform or sys.platform
    home = Path(environ.get("HOME") or environ.get("USERPROFILE") or Path.home())
    roots: list[Path] = []
    if environ.get("KICAD_CONFIG_HOME"):
        # Already contains the version, e.g. ~/.config/kicad/10.0.
        roots.append(Path(environ["KICAD_CONFIG_HOME"]))
    if platform.startswith("win"):
        if environ.get("APPDATA"):
            roots.append(Path(environ["APPDATA"]) / "kicad")
    elif platform == "darwin":
        roots.append(home / "Library" / "Preferences" / "kicad")
    else:
        if environ.get("XDG_CONFIG_HOME"):
            roots.append(Path(environ["XDG_CONFIG_HOME"]) / "kicad")
        roots.append(home / ".config" / "kicad")
        # KiCad as Flatpak, seen from outside the sandbox.
        roots.append(home / ".var" / "app" / "org.kicad.KiCad" / "config" / "kicad")
    return roots


def _version_key(name: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in name.split("."))
    except ValueError:
        return ()


def kicad_config_dir(
    version: tuple[int, ...] | None = None,
    environ: dict | None = None,
    platform: str | None = None,
) -> Path | None:
    """Directory with ``kicad_common.json`` of the running (or newest) KiCad."""
    for root in kicad_config_roots(environ, platform):
        if (root / "kicad_common.json").is_file():
            return root
        if not root.is_dir():
            continue
        if version:
            wanted = root / f"{version[0]}.{version[1] if len(version) > 1 else 0}"
            if (wanted / "kicad_common.json").is_file():
                return wanted
        versions = sorted(
            (p for p in root.iterdir() if p.is_dir() and _version_key(p.name)),
            key=lambda p: _version_key(p.name),
            reverse=True,
        )
        for candidate in versions:
            if (candidate / "kicad_common.json").is_file():
                return candidate
    return None


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def settings_language(config_dir: Path | None) -> str | None:
    """``language`` from ``dentiler.json`` next to or above the KiCad settings."""
    if config_dir is None:
        return None
    for directory in (config_dir, config_dir.parent):
        path = directory / SETTINGS_FILE
        if path.is_file():
            return normalize(str(_read_json(path).get("language") or ""))
    return None


def kicad_language(config_dir: Path | None) -> str | None:
    """Language set in KiCad, ``None`` for its default."""
    if config_dir is None:
        return None
    system = _read_json(config_dir / "kicad_common.json").get("system")
    if not isinstance(system, dict):
        return None
    return normalize(str(system.get("language") or ""))


# ---------------------------------------------------------------------------
# Language of the operating system


def system_language(environ: dict | None = None, platform: str | None = None) -> str | None:
    """Language of the operating system or ``None`` if it cannot be found."""
    environ = os.environ if environ is None else environ
    platform = platform or sys.platform
    # LANGUAGE may hold a list such as "de:en".
    for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        for value in (environ.get(name) or "").split(":"):
            code = normalize(value)
            if code:
                return code
    if platform.startswith("win"):
        try:
            import ctypes

            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()  # type: ignore[attr-defined]
            return normalize(locale.windows_locale.get(lcid))
        except Exception:  # noqa: BLE001 - fall back to English
            return None
    if platform == "darwin":
        try:
            result = subprocess.run(
                ["defaults", "read", "-g", "AppleLocale"],
                capture_output=True, text=True, timeout=2, check=False,
            )
            return normalize(result.stdout)
        except (OSError, subprocess.SubprocessError):
            return None
    try:
        return normalize(locale.getlocale()[0])
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Choice and lookup


def detect_language(
    environ: dict | None = None,
    config_dir: Path | None = None,
    platform: str | None = None,
    kicad_version: tuple[int, ...] | None = None,
) -> str:
    """Language to use, following the order in the module description (ARCH-012).

    @relation(ARCH-012, scope=function)
    """
    environ = os.environ if environ is None else environ
    if config_dir is None:
        config_dir = kicad_config_dir(kicad_version, environ, platform)
    for code in (
        normalize(environ.get(ENV_LANGUAGE)),
        settings_language(config_dir),
        kicad_language(config_dir),
        system_language(environ, platform),
    ):
        if code:
            return code if code in available_languages() else DEFAULT_LANGUAGE
    return DEFAULT_LANGUAGE


@lru_cache(maxsize=None)
def load_catalog(language: str) -> dict[str, str]:
    """Translations of one language, English text to translated text."""
    path = LOCALE_DIR / f"{language}.json"
    if language == DEFAULT_LANGUAGE or not path.is_file():
        return {}
    data = _read_json(path)
    return {str(key): str(value) for key, value in data.items() if not str(key).startswith("_")}


_language: str | None = None


def set_language(language: str | None) -> str:
    """Selects the language; ``None`` detects it again. Returns the language in use."""
    global _language
    code = normalize(language) if language else detect_language()
    _language = code if code in available_languages() else DEFAULT_LANGUAGE
    return _language


def current_language() -> str:
    return _language or set_language(None)


def _(text: str) -> str:
    """Translates an English text into the current language.

    @relation(ARCH-012, scope=function)
    """
    return load_catalog(current_language()).get(text, text)
