"""Gemeinsame Hilfsfunktionen für die Tests."""

import pytest

from shared.actions import Action
from shared.engine import Engine


def make_engine(distance: float = 40.0) -> Engine:
    """Engine ohne Intro/Pause, Kämpfer stehen im gewünschten Abstand in Ringmitte."""
    engine = Engine(intro_ticks=0, break_ticks=0)
    engine.fighters[0].x = 140.0
    engine.fighters[1].x = 140.0 + distance
    return engine


def run(engine: Engine, left=Action.NONE, right=Action.NONE, ticks: int = 1) -> list:
    """Lässt die Engine mehrere Ticks mit festen Eingaben laufen, sammelt alle Ereignisse."""
    events = []
    for _ in range(ticks):
        events += engine.step(left, right)
    return events


def press(engine: Engine, left=Action.NONE, right=Action.NONE) -> list:
    """Ein Tick mit Eingabe, danach wird nichts mehr gedrückt (wie ein kurzer Tastendruck)."""
    return engine.step(left, right)


@pytest.fixture
def engine():
    return make_engine()
