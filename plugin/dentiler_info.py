"""Action "DenTiler": shows the versions and the footprints of the board.

This action checks the installation via the Plugin Manager: it starts the
placement core, reads the open board and counts its footprints. From version
10.0.1 on, KiCad shows the output in the messages at the bottom right of the
status bar. With older versions, including KiCad 9, the action shows it in a
window.

The output follows the language of KiCad or of the system (ARCH-012).

@relation(PCB-001, scope=file)
"""

from __future__ import annotations

import sys

from dentiler import __version__
from dentiler.core import CoreNotFoundError, core_version, find_core, platform_tag
from dentiler.i18n import _, current_language
from dentiler.wx_check import wx_problem, wx_summary


def kicad_version_text() -> str:
    try:
        from kipy import KiCad

        return str(KiCad().get_version())
    except Exception as error:  # noqa: BLE001 - every cause is reported
        return _("not reachable ({error})").format(error=error)


def board_summary() -> str:
    """Reads the open board and counts its footprints."""
    try:
        from kipy import KiCad

        from dentiler.kicad_backend import footprint_summary

        counts = footprint_summary(list(KiCad().get_board().get_footprints()))
    except Exception as error:  # noqa: BLE001 - every cause is reported
        return _("not readable ({error})").format(error=error)
    return _("{total} footprints, {locked} of them locked").format(**counts)


def report(say) -> int:
    """Reports versions and footprints line by line via ``say``."""
    say(f"DenTiler {__version__}")
    say(f"KiCad: {kicad_version_text()}")
    say(_("Platform: {platform}").format(platform=platform_tag()))
    say(f"Python: {sys.version.split()[0]} ({sys.executable})")
    say(f"wxPython: {wx_summary()}")
    say(_("Language: {language}").format(language=current_language()))
    try:
        path = find_core()
        info = core_version(path)
    except CoreNotFoundError as error:
        say(_("Placement core: {detail}").format(detail=error))
        return 1
    except Exception as error:  # noqa: BLE001
        say(_("Placement core: {detail}").format(detail=_("start failed ({error})").format(error=error)))
        return 1
    say(_("Placement core: {detail}").format(detail=f"{info['version']} ({info['os']}/{info['arch']})"))
    if info["version"] != __version__:
        say(_("Warning: plugin and placement core have different versions."))
    say(_("Board: {summary}").format(summary=board_summary()))
    return 0


def main() -> int:
    """@relation(ARCH-006, scope=function)"""
    lines: list[str] = []

    def say(line: str) -> None:
        print(line)
        lines.append(line)

    code = report(say)
    from dentiler.kicad_backend import kicad_version, shows_plugin_output

    if not shows_plugin_output(kicad_version()) and not wx_problem():
        # Before KiCad 10.0.1 the user would not see the output (ARCH-006).
        import wx

        app = wx.App(False)
        wx.MessageBox("\n".join(lines), "DenTiler", wx.OK | (wx.ICON_ERROR if code else wx.ICON_INFORMATION))
        app.Destroy()
    return code


if __name__ == "__main__":
    sys.exit(main())
