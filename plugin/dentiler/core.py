"""Findet und startet den Platzierungs-Kern für die laufende Plattform.

Der Kern ist ein eigenständiges Programm in Rust. Das PCM-Paket enthält ihn für
jede unterstützte Plattform unter ``bin/<plattform>/``. Das Plugin wählt beim
Start das passende Programm aus.

@relation(ARCH-003, ARCH-007, scope=file)
"""

from __future__ import annotations

import json
import os
import platform
import stat
import subprocess
import sys
from pathlib import Path

#: Version des Protokolls, muss zu ``SCHEMA`` im Kern passen.
SCHEMA = 1

#: Verzeichnis mit den Programmen des Kerns, je Plattform ein Unterverzeichnis.
BIN_DIR = Path(__file__).resolve().parent.parent / "bin"

#: Umgebungsvariable, mit der Entwickler einen selbst gebauten Kern vorgeben.
ENV_OVERRIDE = "DENTILER_CORE"

_ARCH_ALIASES = {
    "amd64": "x86_64",
    "x86_64": "x86_64",
    "x64": "x86_64",
    "arm64": "aarch64",
    "aarch64": "aarch64",
}


class CoreNotFoundError(RuntimeError):
    """Für die laufende Plattform liegt kein Platzierungs-Kern im Paket."""


def platform_tag(system: str | None = None, machine: str | None = None) -> str:
    """Name des Unterverzeichnisses in ``bin/`` für eine Plattform (ARCH-008).

    @relation(ARCH-008, scope=function)
    """
    system = (system or sys.platform).lower()
    machine = (machine or platform.machine()).lower()
    arch = _ARCH_ALIASES.get(machine, machine)
    if system.startswith("darwin") or system == "macos":
        # Ein Programm für Intel und Apple Silicon zugleich.
        return "macos-universal"
    if system.startswith("win"):
        # Windows auf ARM führt das x86_64-Programm über die Emulation aus.
        return "windows-x86_64"
    if system.startswith("linux"):
        return f"linux-{arch}"
    return f"{system}-{arch}"


def executable_name(system: str | None = None) -> str:
    system = (system or sys.platform).lower()
    return "dentiler-core.exe" if system.startswith("win") else "dentiler-core"


def find_core(bin_dir: Path | None = None) -> Path:
    """Pfad zum Platzierungs-Kern für die laufende Plattform (ARCH-008).

    @relation(ARCH-008, scope=function)
    """
    override = os.environ.get(ENV_OVERRIDE)
    if override:
        path = Path(override)
        if not path.is_file():
            raise CoreNotFoundError(f"{ENV_OVERRIDE} zeigt auf keine Datei: {path}")
        return path

    bin_dir = bin_dir or BIN_DIR
    path = bin_dir / platform_tag() / executable_name()
    if not path.is_file():
        available = (
            sorted(p.name for p in bin_dir.iterdir() if p.is_dir())
            if bin_dir.is_dir()
            else []
        )
        raise CoreNotFoundError(
            f"Kein Platzierungs-Kern für die Plattform {platform_tag()} gefunden. "
            f"Im Paket vorhanden: {', '.join(available) or 'keine'}."
        )
    _ensure_executable(path)
    return path


def _ensure_executable(path: Path) -> None:
    """Setzt das Ausführungsrecht. Der Plugin-Manager von KiCad entpackt ohne."""
    if os.name == "nt":
        return
    mode = path.stat().st_mode
    wanted = mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    if mode != wanted:
        path.chmod(wanted)


def _popen_kwargs() -> dict:
    """Startet den Kern, ohne dass der Nutzer ein Fenster sieht (ARCH-004).

    @relation(ARCH-004, scope=function)
    """
    if os.name == "nt":
        # Kein Konsolenfenster aufblitzen lassen.
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def core_version(path: Path | None = None, timeout: float = 10.0) -> dict:
    """Fragt den Kern nach seiner Version."""
    path = path or find_core()
    result = subprocess.run(
        [str(path), "--version"],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=True,
        **_popen_kwargs(),
    )
    return json.loads(result.stdout)


class CoreError(RuntimeError):
    """Der Kern hat eine Anfrage abgelehnt oder ist abgestürzt."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{message} ({code})")
        self.code = code
        self.message = message


def run_core(
    command: str,
    payload: dict | None = None,
    *,
    path: Path | None = None,
    timeout: float | None = 120.0,
) -> dict:
    """Schickt eine Anfrage an den Kern und gibt das Ergebnis zurück.

    Das Protokoll steht in ``core/src/protocol.rs``: eine Anfrage als JSON auf
    der Standardeingabe, eine Antwort als JSON auf der Standardausgabe.
    """
    path = path or find_core()
    request = {"schema": SCHEMA, "command": command, **(payload or {})}
    result = subprocess.run(
        [str(path), "run"],
        input=json.dumps(request, separators=(",", ":")),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        **_popen_kwargs(),
    )
    response = None
    for line in result.stdout.splitlines():
        # Meldungen zum Stand vor der Antwort überspringen.
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(message, dict) and "event" not in message:
            response = message
    if response is None:
        detail = result.stderr.strip() or f"Rückgabewert {result.returncode}"
        raise CoreError("no_response", f"Der Platzierungs-Kern hat nicht geantwortet: {detail}")
    if not response.get("ok"):
        error = response.get("error") or {}
        raise CoreError(error.get("code", "unknown"), error.get("message", "Unbekannter Fehler"))
    return response["result"]


#: Ab diesem Stand des Ablaufs (``protocol`` in ``--version``) kennt der Kern
#: alles, was dieses Plugin von ihm verlangt.
REQUIRED_PROTOCOL = 1


def require_protocol(path: Path | None = None, needed: int = REQUIRED_PROTOCOL) -> dict:
    """Lehnt einen Kern ab, der älter ist als das Plugin (ARCH-009).

    @relation(ARCH-009, scope=function)
    """
    path = path or find_core()
    try:
        info = core_version(path)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise CoreError("no_response", f"Der Platzierungs-Kern nennt seine Version nicht: {error}") from error
    protocol = info.get("protocol", 0)
    if not isinstance(protocol, int) or protocol < needed:
        raise CoreError(
            "incompatible_core",
            f"Der Platzierungs-Kern {path} ist älter als das Plugin. Bitte das Plugin neu installieren.",
        )
    return info


def ping(**kwargs) -> dict:
    """Prüft, ob der Kern Anfragen beantwortet."""
    return run_core("ping", **kwargs)
