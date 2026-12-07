"""Die Versionsnummer des Spiels – an EINER Stelle.

Schema "HAUPT.NEBEN.FEHLER" (z. B. 1.2.0):
  * HAUPT  erhöhen bei großen Umbauen (alte Spielstände/Modelle passen nicht mehr)
  * NEBEN  erhöhen bei neuen Funktionen
  * FEHLER erhöhen bei reinen Fehlerkorrekturen

build_exe.bat fragt beim Bauen der EXE nach der neuen Nummer und schreibt sie hier hinein.
Das Spiel vergleicht seine Nummer mit der des Servers und bietet dann ein Update an.
"""

GAME_VERSION = "1.3.3"


def parse_version(text: str) -> tuple[int, ...]:
    """ "1.10.2" -> (1, 10, 2). Ungültiges wird zu (0,), damit Vergleiche nie abstürzen."""
    try:
        parts = tuple(int(part) for part in str(text).strip().lstrip("vV").split("."))
    except ValueError:
        return (0,)
    return parts if parts and all(p >= 0 for p in parts) else (0,)


def is_newer(candidate: str, current: str = GAME_VERSION) -> bool:
    """Ist 'candidate' neuer als 'current'? (1.10.0 ist neuer als 1.9.0)"""
    a, b = parse_version(candidate), parse_version(current)
    length = max(len(a), len(b))
    return a + (0,) * (length - len(a)) > b + (0,) * (length - len(b))


def is_valid(text: str) -> bool:
    parts = str(text).strip().split(".")
    return len(parts) == 3 and all(part.isdigit() for part in parts)
