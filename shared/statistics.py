"""Kleine Statistik-Helfer, die Trainer (Lernkurve als PNG) und Spiel (Statistik-Bildschirm)
gemeinsam benutzen."""

from __future__ import annotations


def rolling_mean(values, window: int) -> list[float]:
    """Gleitender Durchschnitt: jeder Wert ist der Mittelwert der letzten 'window' Werte.
    So wird aus einer zappeligen Kurve (0, 1, 0, 0, 1 ...) eine gut lesbare Linie."""
    result = []
    total = 0.0
    values = list(values)
    for i, value in enumerate(values):
        total += value
        if i >= window:
            total -= values[i - window]
        result.append(total / min(i + 1, window))
    return result
