"""Checks whether wxPython is available before opening a window.

On Windows and macOS, KiCad installs wxPython together with the plugin. For
Linux there is no ready-made package on PyPI. There the plugin uses the
wxPython of the distribution, which KiCad's plugin environment sees as long as
KiCad uses the Python of the distribution. If that is not the case, the plugin
explains what to do.

@relation(ARCH-011, scope=file)
"""

from __future__ import annotations

import sys

from .i18n import _


def wx_problem() -> str | None:
    """Error message if wxPython cannot be loaded, otherwise ``None``."""
    try:
        import wx  # noqa: F401
        import wx.dataview  # noqa: F401
    except Exception as error:  # noqa: BLE001 - also library load errors
        return f"{type(error).__name__}: {error}"
    return None


def wx_summary() -> str:
    """One line for the version report."""
    problem = wx_problem()
    if problem:
        return _("missing ({problem})").format(problem=problem)
    import wx

    return wx.version()


def missing_wx_text(problem: str) -> str:
    version = ".".join(str(part) for part in sys.version_info[:3])
    lines = [
        _("DenTiler cannot open a window: wxPython is missing."),
        _("Python in use: {executable} (version {version}).").format(executable=sys.executable, version=version),
        _("Error: {problem}").format(problem=problem),
    ]
    if sys.platform.startswith("linux"):
        lines += [
            _("How to fix it:"),
            _("1. Install the wxPython of the distribution, on Debian, Ubuntu and Mint: sudo apt install python3-wxgtk4.0"),
            _("2. In KiCad under Preferences > Plugins, enter the Python of the distribution as Python interpreter, usually /usr/bin/python3."),
            _('3. There, right-click an action of DenTiler, choose "Recreate Plugin Environment" and restart KiCad.'),
        ]
    else:
        lines += [
            _('In KiCad under Preferences > Plugins, right-click an action of DenTiler, choose "Recreate Plugin Environment" and restart KiCad.'),
        ]
    return "\n".join(lines)


def explain_missing_wx(problem: str) -> None:
    """Reports the problem in the KiCad status bar and, if possible, in a window."""
    text = missing_wx_text(problem)
    print(text, file=sys.stderr)
    try:
        # Without wxPython, only Tk is left for a window of our own, if present.
        import tkinter
        from tkinter import messagebox

        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror("DenTiler", text)
        root.destroy()
    except Exception:  # noqa: BLE001 - the message is already in the status bar
        pass
