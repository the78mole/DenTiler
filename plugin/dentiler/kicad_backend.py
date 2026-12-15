"""Access of the plugin to KiCad via the IPC API.

@relation(ARCH-001, ARCH-005, scope=file)
"""

from __future__ import annotations

from typing import Any

IDENTIFIER = "com.github.the78mole.dentiler"


def footprint_summary(footprints: list[Any]) -> dict[str, int]:
    """Counts the footprints of a board and how many of them are locked."""
    locked = sum(1 for footprint in footprints if getattr(footprint, "locked", False))
    return {"total": len(footprints), "locked": locked}


def shows_plugin_output(version: tuple[int, int, int] | None) -> bool:
    """Does this version of KiCad show the output of an action?

    From 10.0.1 on, the output appears in the KiCad messages. Before that the
    user does not see it, not even with KiCad 9. Without a known version the
    old behaviour applies: one window too many does less harm than a message
    nobody sees.

    @relation(ARCH-006, scope=function)
    """
    return version is not None and version >= (10, 0, 1)


def kicad_version() -> tuple[int, int, int] | None:
    """Version of the running KiCad or ``None`` if it cannot be determined."""
    try:
        from kipy import KiCad

        version = KiCad(timeout_ms=3000).get_version()
        return int(version.major), int(version.minor), int(version.patch)
    except Exception:  # noqa: BLE001 - without a version the defaults apply
        return None
