"""Kämpfe ohne Grafik austragen – Grundlage für das Training.

Ein "Controller" ist alles, was jeden Tick eine Aktion liefert: ein Scripted Bot oder
ein Brain. Beide haben dieselben Methoden, deshalb funktioniert play_match mit allem.

Schneller Test in der Konsole:
    python -m ai.training --episodes 200 --gegner zufall
"""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass

from ai.brain import Brain
from ai.q_agent import QAgent
from ai.scripted_bots import BOT_TYPES
from shared.engine import Engine


@dataclass
class MatchResult:
    winner: int | None
    reason: str
    ticks: int
    reward: float          # Summe der Belohnungen des Brains auf Position 1 (falls vorhanden)


def play_match(left, right) -> Engine:
    """Ein kompletter Kampf ohne Intro und Pausen (so schnell wie möglich)."""
    engine = Engine(intro_ticks=0, break_ticks=0)
    for controller in (left, right):
        if hasattr(controller, "reset_match"):
            controller.reset_match()
    while not engine.is_over:
        actions = (left.choose_action(engine, 0), right.choose_action(engine, 1))
        events = engine.step(*actions)
        left.on_events(events, engine)
        right.on_events(events, engine)
    left.end_match(engine)
    right.end_match(engine)
    return engine


def train_against(agent: QAgent, opponent_name: str, episodes: int, epsilon: float = 0.2,
                  reaction_ticks: int = 8, seed: int = 0) -> list[MatchResult]:
    """Das Brain (rechts) kämpft immer wieder gegen einen Bot (links) und lernt dabei."""
    brain = Brain(agent, epsilon=epsilon, reaction_ticks=reaction_ticks, learning=True)
    results = []
    for episode in range(episodes):
        bot = BOT_TYPES[opponent_name](seed=seed + episode)
        engine = play_match(bot, brain)
        results.append(MatchResult(engine.winner, engine.result_reason, engine.tick_count,
                                   brain.match_reward))
    return results


def evaluate(agent: QAgent, opponent_name: str, episodes: int = 50, seed: int = 10_000,
             reaction_ticks: int = 8) -> float:
    """Siegquote OHNE Lernen und OHNE Zufall (epsilon = 0) – wie gut ist die KI wirklich?

    Reproduzierbar: Jeder Prüfkampf bekommt einen festen Zufallsstart (die Reaktionszeit der KI
    schwankt sonst zufällig). Dasselbe Modell bekommt so immer dasselbe Ergebnis – nur dann kann
    man zwei Modelle fair vergleichen."""
    saved = agent.rng.getstate()
    brain = Brain(agent, epsilon=0.0, reaction_ticks=reaction_ticks, learning=False)
    wins = 0
    for episode in range(episodes):
        agent.rng.seed(seed + episode)
        engine = play_match(BOT_TYPES[opponent_name](seed=seed + episode), brain)
        wins += engine.winner == 1
    agent.rng.setstate(saved)            # das Training danach läuft unverändert weiter
    return wins / episodes


def main() -> None:
    parser = argparse.ArgumentParser(description="Kurzes Probetraining gegen einen Bot")
    parser.add_argument("--episodes", type=int, default=200)
    parser.add_argument("--gegner", default="zufall", choices=list(BOT_TYPES))
    args = parser.parse_args()
    agent = QAgent(seed=1)
    print(f"Vor dem Training: Siegquote {evaluate(agent, args.gegner):.0%}")
    start = time.perf_counter()
    results = train_against(agent, args.gegner, args.episodes)
    wins = sum(r.winner == 1 for r in results[-50:])
    print(f"{args.episodes} Trainingskämpfe in {time.perf_counter() - start:.0f} s, "
          f"Siege in den letzten 50: {wins}, Zustände in der Q-Tabelle: {len(agent.q)}")
    print(f"Nach dem Training: Siegquote {evaluate(agent, args.gegner):.0%}")


if __name__ == "__main__":
    main()
