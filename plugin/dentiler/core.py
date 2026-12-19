"""Finds and starts the placement core for the running platform.

The core is a standalone program written in Rust. The PCM package contains it
for every supported platform under ``bin/<platform>/``. The plugin picks the
matching program at start.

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

from .i18n import _

#: Protocol version, must match ``SCHEMA`` in the core.
SCHEMA = 1

#: Directory with the core programs, one subdirectory per platform.
BIN_DIR = Path(__file__).resolve().parent.parent / "bin"

#: Environment variable with which developers select a core they built themselves.
ENV_OVERRIDE = "DENTILER_CORE"

_ARCH_ALIASES = {
    "amd64": "x86_64",
    "x86_64": "x86_64",
    "x64": "x86_64",
    "arm64": "aarch64",
    "aarch64": "aarch64",
}


class CoreNotFoundError(RuntimeError):
    """The package contains no placement core for the running platform."""


def platform_tag(system: str | None = None, machine: str | None = None) -> str:
    """Name of the subdirectory in ``bin/`` for a platform (ARCH-008).

    @relation(ARCH-008, scope=function)
    """
    system = (system or sys.platform).lower()
    machine = (machine or platform.machine()).lower()
    arch = _ARCH_ALIASES.get(machine, machine)
    if system.startswith("darwin") or system == "macos":
        # One program for Intel and Apple Silicon at once.
        return "macos-universal"
    if system.startswith("win"):
        # Windows on ARM runs the x86_64 program through emulation.
        return "windows-x86_64"
    if system.startswith("linux"):
        return f"linux-{arch}"
    return f"{system}-{arch}"


def executable_name(system: str | None = None) -> str:
    system = (system or sys.platform).lower()
    return "dentiler-core.exe" if system.startswith("win") else "dentiler-core"


def find_core(bin_dir: Path | None = None) -> Path:
    """Path of the placement core for the running platform (ARCH-008).

    @relation(ARCH-008, scope=function)
    """
    override = os.environ.get(ENV_OVERRIDE)
    if override:
        path = Path(override)
        if not path.is_file():
            raise CoreNotFoundError(_("{variable} does not point to a file: {path}").format(variable=ENV_OVERRIDE, path=path))
        return check_core_path(path)

    bin_dir = bin_dir or BIN_DIR
    path = bin_dir / platform_tag() / executable_name()
    if not path.is_file():
        available = (
            sorted(p.name for p in bin_dir.iterdir() if p.is_dir())
            if bin_dir.is_dir()
            else []
        )
        raise CoreNotFoundError(
            _("No placement core found for the platform {platform}. Available in the package: {available}.").format(
                platform=platform_tag(), available=", ".join(available) or _("none")
            )
        )
    _ensure_executable(path)
    return check_core_path(path)


def check_core_path(path: Path) -> Path:
    """Absolute path of a placement core, after checking that it is one.

    The core is started without a shell and with fixed arguments, so only the
    program itself is variable. This check makes sure it is an existing,
    executable file named ``dentiler-core`` (``dentiler-core.exe`` on
    Windows), also when ``DENTILER_CORE`` points elsewhere.

    @relation(ARCH-008, scope=function)
    """
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise CoreNotFoundError(_("The placement core is not a file: {path}").format(path=resolved))
    if resolved.name.lower() != executable_name():
        raise CoreNotFoundError(
            _("The placement core must be named {name}: {path}").format(name=executable_name(), path=resolved)
        )
    if os.name != "nt" and not os.access(resolved, os.X_OK):
        raise CoreNotFoundError(_("The placement core is not executable: {path}").format(path=resolved))
    return resolved


def _ensure_executable(path: Path) -> None:
    """Sets the execute permission. The KiCad Plugin Manager unpacks without it."""
    if os.name == "nt":
        return
    mode = path.stat().st_mode
    wanted = mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    if mode != wanted:
        path.chmod(wanted)


def _popen_kwargs() -> dict:
    """Starts the core without the user seeing a window (ARCH-004).

    @relation(ARCH-004, scope=function)
    """
    if os.name == "nt":
        # Do not flash a console window.
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def core_version(path: Path | None = None, timeout: float = 10.0) -> dict:
    """Asks the core for its version."""
    path = check_core_path(path) if path else find_core()
    # No shell, fixed arguments, and the program is checked by
    # check_core_path(), so nothing can be injected here.
    result = subprocess.run(  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
        [str(path), "--version"],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=True,
        **_popen_kwargs(),
    )
    return json.loads(result.stdout)


class CoreError(RuntimeError):
    """The core rejected a request or crashed."""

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
    """Sends a request to the core and returns the result.

    The protocol is described in ``core/src/protocol.rs``: one request as JSON
    on standard input, one response as JSON on standard output.
    """
    path = check_core_path(path) if path else find_core()
    request = {"schema": SCHEMA, "command": command, **(payload or {})}
    # No shell, fixed arguments, the request goes through standard input, and
    # the program is checked by check_core_path(), so nothing can be injected.
    result = subprocess.run(  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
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
        # Skip progress messages before the response.
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(message, dict) and "event" not in message:
            response = message
    if response is None:
        detail = result.stderr.strip() or _("exit code {code}").format(code=result.returncode)
        raise CoreError("no_response", _("The placement core did not respond: {detail}").format(detail=detail))
    if not response.get("ok"):
        error = response.get("error") or {}
        raise CoreError(error.get("code", "unknown"), error.get("message", _("Unknown error")))
    return response["result"]


#: From this protocol level (``protocol`` in ``--version``) on, the core knows
#: everything this plugin asks of it.
REQUIRED_PROTOCOL = 2


def require_protocol(path: Path | None = None, needed: int = REQUIRED_PROTOCOL) -> dict:
    """Rejects a core that is older than the plugin (ARCH-009).

    @relation(ARCH-009, scope=function)
    """
    path = path or find_core()
    try:
        info = core_version(path)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise CoreError(
            "no_response", _("The placement core does not report its version: {error}").format(error=error)
        ) from error
    protocol = info.get("protocol", 0)
    if not isinstance(protocol, int) or protocol < needed:
        raise CoreError(
            "incompatible_core",
            _("The placement core {path} is older than the plugin. Please reinstall the plugin.").format(path=path),
        )
    return info


def ping(**kwargs) -> dict:
    """Checks whether the core answers requests."""
    return run_core("ping", **kwargs)
