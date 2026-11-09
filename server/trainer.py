"""Headless Self-Play-Training: die KI trainiert ohne Grafik, so schnell es geht.

Starten:  train.bat   (oder: python -m server.trainer --episoden 3000)

Curriculum ("Lehrplan") – erst leichte, dann schwere Gegner:
    1. zufall     – der Zufalls-Bot      (10 % der Kämpfe)
    2. aggressiv  – der Angriffs-Bot     (25 %)
    3. defensiv   – der Konter-Bot       (25 %)
    4. selbst     – frühere Versionen der KI selbst, gemischt mit den Bots (40 %)

Unterwegs werden automatisch die Schwierigkeitsstufen gespeichert:
    anfaenger.json – nach Phase 1 (wenig trainiert)
    profi.json     – nach Phase 2 (mittel trainiert)
    champion.json  – am Ende (lange trainiert)

Außerdem: jede Episode eine Zeile in server/logs/training.csv, am Ende die
Lernkurve server/logs/lernkurve.png und eine Zusammenfassung training_summary.json.

Weitertrainieren (nur den Champion, z. B. nachdem er gegen Menschen gelernt hat):
    python -m server.trainer --weiter --episoden 1000
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import random
import sys
import time
from dataclasses import dataclass

from ai.brain import Brain
from ai.q_agent import QAgent, model_path
from ai.reward import outcome_for
from ai.scripted_bots import BOT_TYPES
from ai.training import evaluate, play_match
from shared import config

CURRICULUM = (("zufall", 0.10), ("aggressiv", 0.25), ("defensiv", 0.25), ("selbst", 0.40))
SNAPSHOT_AFTER_PHASE = {"zufall": "anfaenger", "aggressiv": "profi"}
EPSILON_START, EPSILON_END = 0.30, 0.05     # erst viel ausprobieren, später mehr ausnutzen
EPSILON_START_CONTINUE = 0.15                # beim Weitertrainieren weniger Zufall
CHECKPOINT_EVERY = 250                       # so oft wird eine Version für Self-Play eingefroren
POOL_SIZE = 5                                # so viele frühere Versionen sind mögliche Gegner
BOT_SHARE_IN_SELF_PLAY = 0.3                 # auch in Phase 4 manchmal gegen Bots (nichts verlernen)
PRINT_EVERY = 100
CSV_FIELDS = ["episode", "phase", "gegner", "ergebnis", "grund", "belohnung", "ticks", "epsilon",
              "zustaende"]


def csv_path():
    return config.LOG_DIR / "training.csv"


def curve_path():
    return config.LOG_DIR / "lernkurve.png"


def summary_path():
    return config.LOG_DIR / "training_summary.json"


@dataclass
class Phase:
    name: str
    episodes: int


def build_phases(total: int, continue_training: bool) -> list[Phase]:
    if continue_training:
        return [Phase("selbst", total)]
    phases = [Phase(name, max(1, round(total * share))) for name, share in CURRICULUM]
    phases[-1].episodes = max(1, total - sum(p.episodes for p in phases[:-1]))
    return phases


class Trainer:
    def __init__(self, agent: QAgent, total: int, seed: int = 0,
                 epsilon_start: float = EPSILON_START):
        self.agent = agent
        self.epsilon_start = epsilon_start
        self.total = total
        self.rng = random.Random(seed)
        self.pool: list[QAgent] = []     # eingefrorene frühere Versionen (Self-Play-Gegner)
        self.done = 0
        self.recent: list[tuple[str, float]] = []  # (Ergebnis, Belohnung) der letzten Kämpfe
        self.started = time.perf_counter()

    def epsilon(self) -> float:
        progress = self.done / max(1, self.total - 1)
        return self.epsilon_start + (EPSILON_END - self.epsilon_start) * progress

    def freeze(self) -> None:
        """Speichert eine Kopie der aktuellen KI als künftigen Trainingsgegner."""
        frozen = QAgent.from_dict(json.loads(json.dumps(self.agent.to_dict())))
        self.pool = (self.pool + [frozen])[-POOL_SIZE:]
        checkpoint = config.MODEL_DIR / "checkpoints" / f"stand_{self.agent.episodes:05d}.json"
        frozen.save(checkpoint)

    def opponent_for(self, phase: str):
        """Wählt den Gegner für die nächste Episode."""
        if phase != "selbst":
            return phase, BOT_TYPES[phase](seed=self.rng.randrange(10**9))
        if not self.pool or self.rng.random() < BOT_SHARE_IN_SELF_PLAY:
            name = self.rng.choice(list(BOT_TYPES))
            return name, BOT_TYPES[name](seed=self.rng.randrange(10**9))
        frozen = self.rng.choice(self.pool)
        return f"ki_{frozen.episodes}", Brain(frozen, epsilon=0.05, reaction_ticks=10,
                                              learning=False, me_index=0)

    def run_episode(self, phase: str, writer) -> None:
        opponent_name, opponent = self.opponent_for(phase)
        learner = Brain(self.agent, epsilon=self.epsilon(), reaction_ticks=8, learning=True)
        engine = play_match(opponent, learner)
        outcome = outcome_for(engine, 1)
        self.done += 1
        self.recent = (self.recent + [(outcome, learner.match_reward)])[-PRINT_EVERY:]
        writer.writerow([self.agent.episodes, phase, opponent_name, outcome, engine.result_reason,
                         round(learner.match_reward, 2), engine.tick_count,
                         round(self.epsilon(), 3), len(self.agent.q)])
        if self.agent.episodes % CHECKPOINT_EVERY == 0:
            self.freeze()
        if self.done % PRINT_EVERY == 0 or self.done == self.total:
            self.print_progress(phase)

    def print_progress(self, phase: str) -> None:
        wins = sum(o == "sieg" for o, _ in self.recent) / len(self.recent)
        reward = sum(r for _, r in self.recent) / len(self.recent)
        elapsed = time.perf_counter() - self.started
        eta = elapsed / self.done * (self.total - self.done)
        print(f"Episode {self.done:5d}/{self.total} | Phase {phase:<9} | "
              f"Siegquote {wins:4.0%} | Ø Belohnung {reward:7.1f} | "
              f"Zustände {len(self.agent.q):5d} | Zufall {self.epsilon():.2f} | "
              f"noch ca. {eta / 60:4.1f} min", flush=True)


def save_snapshot(agent: QAgent, difficulty: str) -> None:
    """Speichert den aktuellen Stand als Schwierigkeitsstufe (mit deren Epsilon)."""
    snapshot = QAgent.from_dict(agent.to_dict())
    snapshot.epsilon = config.DIFFICULTIES[difficulty]["epsilon"]
    snapshot.save(model_path(difficulty))
    print(f"  >> Stufe '{difficulty}' gespeichert ({agent.episodes} Trainingskämpfe)", flush=True)


def train(total: int, continue_training: bool = False, seed: int = 0, plot: bool = True,
          eval_matches: int = 50) -> dict:
    """Führt das komplette Training aus und gibt die Zusammenfassung zurück."""
    if continue_training and model_path("champion").exists():
        agent = QAgent.load(model_path("champion"))
        print(f"Champion geladen: {agent.episodes} Kämpfe, {len(agent.q)} Zustände")
    else:
        continue_training = False
        agent = QAgent(seed=seed)
    agent.rng.seed(seed)
    trainer = Trainer(agent, total, seed,
                      EPSILON_START_CONTINUE if continue_training else EPSILON_START)
    if continue_training:
        trainer.freeze()   # die geladene Version ist der erste Self-Play-Gegner
    phases = build_phases(total, continue_training)

    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    mode = "a" if continue_training and csv_path().exists() else "w"
    with csv_path().open(mode, newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        if mode == "w":
            writer.writerow(CSV_FIELDS)
        for phase in phases:
            print(f"--- Phase '{phase.name}': {phase.episodes} Kämpfe ---", flush=True)
            for _ in range(phase.episodes):
                trainer.run_episode(phase.name, writer)
            file.flush()
            if not continue_training and phase.name in SNAPSHOT_AFTER_PHASE:
                save_snapshot(agent, SNAPSHOT_AFTER_PHASE[phase.name])
    save_snapshot(agent, "champion")

    print("Prüfe die fertige KI (ohne Zufall, ohne Lernen) ...", flush=True)
    evaluation = {bot: evaluate(agent, bot, episodes=eval_matches) for bot in BOT_TYPES}
    summary = {
        "datum": datetime.datetime.now().isoformat(timespec="seconds"),
        "trainingskaempfe": agent.episodes,
        "neu_in_diesem_lauf": total,
        "dauer_sekunden": round(time.perf_counter() - trainer.started),
        "zustaende": len(agent.q),
        "siegquote_gegen_bots": evaluation,
        "phasen": [{"name": p.name, "kaempfe": p.episodes} for p in phases],
    }
    summary_path().write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    for bot, rate in evaluation.items():
        print(f"  Siegquote gegen {bot:<10} {rate:4.0%}")
    if plot:
        plot_learning_curve()
        print(f"Lernkurve gespeichert: {curve_path()}")
    return summary


# ---------------------------------------------------------------------------
# Lernkurve
# ---------------------------------------------------------------------------
def rolling_mean(values, window: int):
    import numpy as np
    values = np.asarray(values, dtype=float)
    if len(values) == 0:
        return values
    cumulative = np.cumsum(np.insert(values, 0, 0.0))
    result = np.empty(len(values))
    for i in range(len(values)):
        start = max(0, i + 1 - window)
        result[i] = (cumulative[i + 1] - cumulative[start]) / (i + 1 - start)
    return result


def read_log() -> list[dict]:
    with csv_path().open(encoding="utf-8") as file:
        return list(csv.DictReader(file))


def plot_learning_curve(window: int = 100) -> None:
    """Zeichnet Siegquote und Belohnung über die Trainingskämpfe (zwei Diagramme, eine x-Achse)."""
    import matplotlib
    matplotlib.use("Agg")  # ohne Fenster zeichnen
    import matplotlib.pyplot as plt
    from client.render import palette as pal

    rows = read_log()
    if not rows:
        return
    episodes = [int(r["episode"]) for r in rows]
    wins = [1.0 if r["ergebnis"] == "sieg" else 0.0 for r in rows]
    rewards = [float(r["belohnung"]) for r in rows]

    def color(rgb):
        return tuple(c / 255 for c in rgb)

    ink, muted, surface = color(pal.WHITE), color(pal.GREY), color(pal.NIGHT)
    fig, (ax_win, ax_reward) = plt.subplots(2, 1, figsize=(8, 5.2), sharex=True, dpi=100)
    fig.patch.set_facecolor(surface)
    for ax in (ax_win, ax_reward):
        ax.set_facecolor(surface)
        ax.grid(True, color=color(pal.PURPLE), linewidth=0.8)
        ax.tick_params(colors=muted, labelsize=9)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(color(pal.SLATE))

    ax_win.plot(episodes, rolling_mean(wins, window) * 100, color=color(pal.YELLOW), linewidth=2)
    ax_win.set_ylim(0, 114)          # oben Platz für die Phasen-Namen
    ax_win.set_yticks([0, 20, 40, 60, 80, 100])
    ax_win.set_title(f"Siegquote in % (Durchschnitt der letzten {window} Kämpfe)", color=ink,
                     fontsize=11, loc="left")

    ax_reward.scatter(episodes, rewards, s=2, color=color(pal.SLATE), linewidths=0)
    ax_reward.plot(episodes, rolling_mean(rewards, window), color=color(pal.GREEN), linewidth=2)
    ax_reward.set_title("Belohnung pro Kampf (Punkte: einzelne Kämpfe, Linie: Durchschnitt)",
                        color=ink, fontsize=11, loc="left")
    ax_reward.set_xlabel("Trainingskämpfe", color=muted)

    # Phasengrenzen des Curriculums markieren
    previous = None
    for episode, row in zip(episodes, rows):
        if row["phase"] != previous:
            for ax in (ax_win, ax_reward):
                ax.axvline(episode, color=color(pal.SLATE), linewidth=1, linestyle="--")
            ax_win.text(episode, 104, f" {row['phase']}", color=muted, fontsize=8, va="bottom")
            previous = row["phase"]
    fig.tight_layout()
    fig.savefig(curve_path(), facecolor=surface)
    plt.close(fig)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Training der Boxer-KI ohne Grafik")
    parser.add_argument("--episoden", type=int, default=3000, help="Anzahl Trainingskämpfe")
    parser.add_argument("--weiter", action="store_true",
                        help="Champion weitertrainieren statt alle Stufen neu zu trainieren")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    print("=" * 70)
    print(f"  {config.GAME_TITLE} - Training ({'Champion weiter' if args.weiter else 'alle Stufen neu'})")
    print("=" * 70)
    train(args.episoden, continue_training=args.weiter, seed=args.seed)
    print("Fertig! Die neuen Modelle werden beim nächsten Kampf benutzt.")


if __name__ == "__main__":
    main()
