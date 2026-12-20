"""Action "DenTiler settings": edits the settings of the placement and the language.

@relation(ARCH-010, ARCH-011, ARCH-012, scope=file)
"""

from __future__ import annotations

import sys

from dentiler.i18n import _


def main() -> int:
    from dentiler.wx_check import explain_missing_wx, wx_problem

    problem = wx_problem()
    if problem:
        explain_missing_wx(problem)
        return 1
    import wx

    from dentiler.settings_dialog import show_settings

    app = wx.App(False)
    try:
        saved = show_settings()
    finally:
        app.Destroy()
    print(_("Settings saved.") if saved else _("Settings not changed."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
