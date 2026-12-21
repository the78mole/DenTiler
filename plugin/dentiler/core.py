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
import queue
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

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
    return _result(result.stdout.splitlines(), result.stderr, result.returncode)


def _result(lines, stderr: str, returncode: int | None) -> dict:
    """The result of the response line; progress lines are skipped."""
    response = None
    for line in lines:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(message, dict) and "event" not in message:
            response = message
    if response is None:
        detail = (stderr or "").strip() or _("exit code {code}").format(code=returncode)
        raise CoreError("no_response", _("The placement core did not respond: {detail}").format(detail=detail))
    if not response.get("ok"):
        error = response.get("error") or {}
        raise CoreError(error.get("code", "unknown"), error.get("message", _("Unknown error")))
    return response["result"]


class Cancelled(Exception):
    """The user cancelled the run of the core (PLA-041)."""


def run_core_with_progress(
    command: str,
    payload: dict | None,
    on_progress: Callable[[dict | None], bool],
    *,
    path: Path | None = None,
    timeout: float | None = 120.0,
    poll: float = 0.05,
) -> dict:
    """Like :func:`run_core`, but reports progress and can be cancelled.

    ``on_progress`` gets every progress event of the core and, about every
    ``poll`` seconds, ``None`` so a window can stay responsive. If it returns
    ``False``, the core is stopped and :class:`Cancelled` is raised; the
    board is left untouched (PLA-041, PLA-044).

    @relation(PLA-041, PLA-044, scope=function)
    """
    path = check_core_path(path) if path else find_core()
    request = {"schema": SCHEMA, "command": command, **(payload or {})}
    # Serialised before the core starts, so a payload that is not JSON
    # cannot leave a core behind that waits for its input.
    text = json.dumps(request, separators=(",", ":"))
    # Same safety as run_core(): no shell, fixed arguments, checked program.
    process = subprocess.Popen(  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
        [str(path), "run"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        **_popen_kwargs(),
    )
    lines: queue.Queue = queue.Queue()
    errors: list[str] = []

    def read_stdout() -> None:
        for line in process.stdout:
            lines.put(line)
        lines.put(None)

    def read_stderr() -> None:
        errors.append(process.stderr.read())

    readers = [threading.Thread(target=read_stdout, daemon=True), threading.Thread(target=read_stderr, daemon=True)]
    for reader in readers:
        reader.start()
    try:
        process.stdin.write(text)
        process.stdin.close()
    except OSError:
        pass  # the core ended early; its output tells why
    started = time.monotonic()
    received: list[str] = []
    finished = False
    try:
        while not finished:
            try:
                line = lines.get(timeout=poll)
            except queue.Empty:
                line = ""
            if line is None:
                finished = True
                continue
            event = None
            if line:
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    message = None
                if isinstance(message, dict) and message.get("event") == "progress":
                    event = message
                else:
                    received.append(line)
            if not on_progress(event):
                raise Cancelled()
            if timeout is not None and time.monotonic() - started > timeout:
                raise subprocess.TimeoutExpired([str(path), "run"], timeout)
    except BaseException:
        process.kill()
        process.wait()
        raise
    returncode = process.wait()
    for reader in readers:
        reader.join(timeout=1.0)
    return _result(received, "".join(errors), returncode)


def progress_fraction(event: dict, time_limit: float) -> float:
    """Share of the work done, 0 to 1, from a progress event.

    The start placement counts for the first fifth. The optimisation ends at
    its last step or at the time limit, whichever comes first.

    @relation(PLA-044, scope=function)
    """
    done, total = event.get("done", 0), event.get("total", 0)
    share = done / total if total else 0.0
    if event.get("phase") == "start":
        return max(0.0, min(0.2, 0.2 * share))
    if time_limit > 0:
        share = max(share, event.get("seconds", 0.0) / time_limit)
    return max(0.2, min(1.0, 0.2 + 0.8 * share))


#: From this protocol level (``protocol`` in ``--version``) on, the core knows
#: everything this plugin asks of it.
REQUIRED_PROTOCOL = 4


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
