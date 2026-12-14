"""Zugriff des Plugins auf KiCad über die IPC-API.

@relation(ARCH-001, ARCH-005, scope=file)
"""

from __future__ import annotations

from typing import Any

IDENTIFIER = "com.github.the78mole.dentiler"


def footprint_summary(footprints: list[Any]) -> dict[str, int]:
    """Zählt die Bauteile einer Platine, davon die gesperrten."""
    locked = sum(1 for footprint in footprints if getattr(footprint, "locked", False))
    return {"total": len(footprints), "locked": locked}


def shows_plugin_output(version: tuple[int, int, int] | None) -> bool:
    """Zeigt diese Version von KiCad, was eine Aktion ausgibt?

    Ab 10.0.1 stehen die Ausgaben in den Meldungen von KiCad. Davor sieht
    der Nutzer sie nicht, auch nicht mit KiCad 9. Ohne bekannte Version
    gilt das Alte: Ein Fenster zu viel schadet weniger als eine Meldung,
    die niemand sieht.

    @relation(ARCH-006, scope=function)
    """
    return version is not None and version >= (10, 0, 1)


def kicad_version() -> tuple[int, int, int] | None:
    """Version des laufenden KiCad oder ``None``, wenn sie nicht zu erfahren ist."""
    try:
        from kipy import KiCad

        version = KiCad(timeout_ms=3000).get_version()
        return int(version.major), int(version.minor), int(version.patch)
    except Exception:  # noqa: BLE001 - ohne Version gelten die Vorgaben
        return None
