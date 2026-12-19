"""Shared test setup.

kicad-python imports ``pynng`` (connection to KiCad) and ``zstandard``
(embedded files) when it is loaded. The tests only build KiCad objects and
never connect, so empty stand-ins are enough where these packages have no
wheel for the Python of the test run (see tests/requirements-kicad.txt).
"""

from __future__ import annotations

import importlib.util
import sys
import types

for _name in ("pynng", "zstandard"):
    if importlib.util.find_spec(_name) is None:
        sys.modules[_name] = types.ModuleType(_name)
