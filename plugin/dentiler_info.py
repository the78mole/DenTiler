"""Aktion "DenTiler": zeigt die Versionen und die Bauteile der Platine.

Mit dieser Aktion lässt sich die Installation über den Plugin-Manager prüfen:
Sie startet den Platzierungs-Kern, liest die offene Platine und zählt ihre
Bauteile. KiCad zeigt die Ausgabe ab Version 10.0.1 in den Meldungen rechts
unten in der Statusleiste. Mit älteren Versionen, auch KiCad 9, zeigt die
Aktion sie in einem Fenster.

@relation(PCB-001, scope=file)
"""

from __future__ import annotations

import sys

from dentiler import __version__
from dentiler.core import CoreNotFoundError, core_version, find_core, platform_tag
from dentiler.wx_check import wx_problem, wx_summary


def kicad_version_text() -> str:
    try:
        from kipy import KiCad

        return str(KiCad().get_version())
    except Exception as error:  # noqa: BLE001 - jede Ursache wird gemeldet
        return f"nicht erreichbar ({error})"


def board_summary() -> str:
    """Liest die offene Platine und zählt ihre Bauteile."""
    try:
        from kipy import KiCad

        from dentiler.kicad_backend import footprint_summary

        counts = footprint_summary(list(KiCad().get_board().get_footprints()))
    except Exception as error:  # noqa: BLE001 - jede Ursache wird gemeldet
        return f"nicht lesbar ({error})"
    return f"{counts['total']} Bauteile, davon {counts['locked']} gesperrt"


def report(say) -> int:
    """Meldet Versionen und Bauteile Zeile für Zeile über ``say``."""
    say(f"DenTiler {__version__}")
    say(f"KiCad: {kicad_version_text()}")
    say(f"Plattform: {platform_tag()}")
    say(f"Python: {sys.version.split()[0]} ({sys.executable})")
    say(f"wxPython: {wx_summary()}")
    try:
        path = find_core()
        info = core_version(path)
    except CoreNotFoundError as error:
        say(f"Platzierungs-Kern: {error}")
        return 1
    except Exception as error:  # noqa: BLE001
        say(f"Platzierungs-Kern: Start fehlgeschlagen ({error})")
        return 1
    say(f"Platzierungs-Kern: {info['version']} ({info['os']}/{info['arch']})")
    if info["version"] != __version__:
        say("Warnung: Plugin und Platzierungs-Kern haben verschiedene Versionen.")
    say(f"Platine: {board_summary()}")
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
        # Vor KiCad 10.0.1 sähe der Nutzer die Ausgabe nicht (ARCH-006).
        import wx

        app = wx.App(False)
        wx.MessageBox("\n".join(lines), "DenTiler", wx.OK | (wx.ICON_ERROR if code else wx.ICON_INFORMATION))
        app.Destroy()
    return code


if __name__ == "__main__":
    sys.exit(main())
