"""Headless Training: die KI trainiert ohne Grafik, so schnell es geht.

Starten:  train.bat   (fragt nach Stufe und Art des Trainings)
oder:     python -m server.trainer --stufe champion            (Champion neu trainieren)
          python -m server.trainer --stufe profi --weiter      (Profi weitertrainieren)
          python -m server.trainer --stufe alle                (alle drei nacheinander)

Jede Schwierigkeitsstufe ist ein EIGENES Modell mit eigenem Lehrplan ("Curriculum")
und wird mit ihrer eigenen Reaktionszeit trainiert (siehe config.TRAINING_PLANS):

    anfaenger – kurz, nur gegen leichte Bots
    profi     – mittel lang, gegen alle Bots außer dem Reaktiv-Bot
    champion  – sehr lang, gegen alle Bots gemischt ("adaptiv": schwere Gegner öfter);
                regelmäßige Prüfung, am Ende wird der beste Zwischenstand behalten

Die Bots im Lehrplan:
    zufall      – macht irgendwas
    aggressiv   – geht nach vorne und schlägt viel
    defensiv    – blockt, duckt und kontert
    dauerfeuer  – schlägt fast immer denselben Schlag
    ducker      – duckt sich ständig, schlägt mit dem Uppercut zurück
    reaktiv     – weicht aus und kontert wie ein geübter Mensch
    selbst      – Self-Play gegen eingefrorene frühere Versionen, gemischt mit allen Bots
    adaptiv     – alle Bots gemischt; gegen wen die KI zuletzt oft verloren hat, der kommt öfter

Pro Stufe entstehen: server/logs/training_<stufe>.csv (eine Zeile pro Kampf),
server/logs/lernkurve_<stufe>.png und ein Eintrag in server/logs/training_summary.json.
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
from shared.statistics import rolling_mean

EPSILON_START, EPSILON_END = 0.30, 0.05     # erst viel ausprobieren, später mehr ausnutzen
EPSILON_START_CONTINUE = 0.15                # beim Weitertrainieren weniger Zufall
CHECKPOINT_EVERY = 250                       # so oft wird eine Version für Self-Play eingefroren
POOL_SIZE = 5                                # so viele frühere Versionen sind mögliche Gegner
BOT_SHARE_IN_SELF_PLAY = 0.3                 # im Self-Play manchmal gegen Bots (nichts verlernen)
PRINT_EVERY = 100
ADAPTIVE_WINDOW = 80                         # so viele letzte Kämpfe pro Bot zählen für "adaptiv"
BEST_CHECK_EVERY = 1000                      # so oft wird bei "keep_best" geprüft
BEST_CHECK_MATCHES = 40                      # Kämpfe pro Bot bei dieser Prüfung (reproduzierbar)
STRENGTH_MEASURE = 2                         # Version des Messverfahrens (2 = feste Zufallsstarts)
BEST_CHECK_SEED = 50_000                     # andere Kämpfe als bei der Schlussprüfung
CSV_FIELDS = ["episode", "phase", "gegner", "ergebnis", "grund", "belohnung", "ticks", "epsilon",
              "zustaende"]
STUFEN = tuple(config.DIFFICULTIES)


def csv_path(stufe: str):
    return config.LOG_DIR / f"training_{stufe}.csv"


def curve_path(stufe: str):
    return config.LOG_DIR / f"lernkurve_{stufe}.png"


def summary_path():
    return config.LOG_DIR / "training_summary.json"


@dataclass
class Phase:
    name: str
    episodes: int


def plan_bots(stufe: str) -> list[str]:
    """Alle Bots, die im Lehrplan dieser Stufe vorkommen (für das Weitertrainieren)."""
    return [name for name, _ in config.TRAINING_PLANS[stufe]["curriculum"] if name in BOT_TYPES]


def build_phases(stufe: str, total: int, continue_training: bool) -> list[Phase]:
    """Teilt die Kämpfe nach dem Lehrplan der Stufe auf die Phasen auf."""
    curriculum = config.TRAINING_PLANS[stufe]["curriculum"]
    if continue_training:
        names = [name for name, _ in curriculum]
        if "adaptiv" in names:
            return [Phase("adaptiv", total)]
        return [Phase("selbst" if "selbst" in names else "gemischt", total)]
    phases = [Phase(name, max(1, round(total * share))) for name, share in curriculum]
    phases[-1].episodes = max(1, total - sum(p.episodes for p in phases[:-1]))
    return phases


class Trainer:
    def __init__(self, agent: QAgent, stufe: str, total: int, seed: int = 0,
                 epsilon_start: float = EPSILON_START):
        self.agent = agent
        self.stufe = stufe
        self.reaction_ticks = config.DIFFICULTIES[stufe]["reaction_ticks"]
        self.epsilon_start = epsilon_start
        self.total = total
        self.rng = random.Random(seed)
        self.pool: list[QAgent] = []     # eingefrorene frühere Versionen (Self-Play-Gegner)
        self.done = 0
        self.recent: list[tuple[str, float]] = []  # (Ergebnis, Belohnung) der letzten Kämpfe
        self.results_by_bot: dict[str, list[int]] = {}  # 1 = Sieg, 0 = sonst (für "adaptiv")
        self.started = time.perf_counter()

    def epsilon(self) -> float:
        progress = self.done / max(1, self.total - 1)
        return self.epsilon_start + (EPSILON_END - self.epsilon_start) * progress

    def freeze(self) -> None:
        """Speichert eine Kopie der aktuellen KI als künftigen Trainingsgegner."""
        frozen = QAgent.from_dict(json.loads(json.dumps(self.agent.to_dict())))
        self.pool = (self.pool + [frozen])[-POOL_SIZE:]
        checkpoint = (config.MODEL_DIR / "checkpoints" / self.stufe
                      / f"stand_{self.agent.episodes:05d}.json")
        frozen.save(checkpoint)

    def _bot(self, name: str):
        return name, BOT_TYPES[name](seed=self.rng.randrange(10**9))

    def win_rate(self, bot: str) -> float:
        results = self.results_by_bot.get(bot, [])
        return sum(results) / len(results) if results else 0.5

    def adaptive_bot(self):
        """Alle Bots gemischt – je öfter die KI zuletzt gegen einen verloren hat, desto öfter
        kommt er dran (aber jeder bleibt dabei, damit nichts verlernt wird)."""
        bots = list(BOT_TYPES)
        weights = [0.2 + (1.0 - self.win_rate(bot)) for bot in bots]
        return self._bot(self.rng.choices(bots, weights)[0])

    def opponent_for(self, phase: str):
        """Wählt den Gegner für die nächste Episode."""
        if phase in BOT_TYPES:
            return self._bot(phase)
        if phase == "adaptiv":
            return self.adaptive_bot()
        bots = plan_bots(self.stufe) or list(BOT_TYPES)
        if phase == "gemischt" or not self.pool or self.rng.random() < BOT_SHARE_IN_SELF_PLAY:
            return self._bot(self.rng.choice(bots))
        frozen = self.rng.choice(self.pool)
        return f"ki_{frozen.episodes}", Brain(frozen, epsilon=0.05, reaction_ticks=self.reaction_ticks,
                                              learning=False, me_index=0)

    def run_episode(self, phase: str, writer) -> None:
        opponent_name, opponent = self.opponent_for(phase)
        learner = Brain(self.agent, epsilon=self.epsilon(), reaction_ticks=self.reaction_ticks,
                        learning=True)
        engine = play_match(opponent, learner)
        outcome = outcome_for(engine, 1)
        if opponent_name in BOT_TYPES:
            results = self.results_by_bot.setdefault(opponent_name, [])
            results.append(int(outcome == "sieg"))
            del results[:-ADAPTIVE_WINDOW]
        self.done += 1
        self.recent = (self.recent + [(outcome, learner.match_reward)])[-PRINT_EVERY:]
        writer.writerow([self.agent.episodes, phase, opponent_name, outcome, engine.result_reason,
                         round(learner.match_reward, 2), engine.tick_count,
                         round(self.epsilon(), 3), len(self.agent.q)])
        if phase == "selbst" and self.agent.episodes % CHECKPOINT_EVERY == 0:
            self.freeze()
        if self.done % PRINT_EVERY == 0 or self.done == self.total:
            self.print_progress(phase)

    def print_progress(self, phase: str) -> None:
        wins = sum(o == "sieg" for o, _ in self.recent) / len(self.recent)
        reward = sum(r for _, r in self.recent) / len(self.recent)
        elapsed = time.perf_counter() - self.started
        eta = elapsed / self.done * (self.total - self.done)
        print(f"Episode {self.done:5d}/{self.total} | Phase {phase:<10} | "
              f"Siegquote {wins:4.0%} | Ø Belohnung {reward:7.1f} | "
              f"Zustände {len(self.agent.q):5d} | Zufall {self.epsilon():.2f} | "
              f"noch ca. {eta / 60:4.1f} min", flush=True)


def save_model(agent: QAgent, stufe: str) -> None:
    """Speichert das Modell als Schwierigkeitsstufe (mit deren Epsilon)."""
    snapshot = QAgent.from_dict(agent.to_dict())
    snapshot.epsilon = config.DIFFICULTIES[stufe]["epsilon"]
    snapshot.save(model_path(stufe))
    print(f"  >> Stufe '{stufe}' gespeichert ({agent.episodes} Trainingskämpfe)", flush=True)


def check_strength(agent: QAgent, reaction_ticks: int, matches: int = BEST_CHECK_MATCHES) -> float:
    """Wie gut ist die KI gerade? Mittel aus Durchschnitt und schwächstem Ergebnis gegen alle Bots
    (so zählt auch, dass sie gegen KEINEN Bot schlecht ist)."""
    rates = [evaluate(agent, bot, episodes=matches, seed=BEST_CHECK_SEED, reaction_ticks=reaction_ticks)
             for bot in BOT_TYPES]
    return (sum(rates) / len(rates) + min(rates)) / 2


def load_summaries() -> dict:
    try:
        data = json.loads(summary_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if all(k in STUFEN for k in data) else {}   # altes Format wird verworfen


def train(stufe: str, total: int | None = None, continue_training: bool = False, seed: int = 0,
          plot: bool = True, eval_matches: int = 30) -> dict:
    """Trainiert EINE Stufe (neu oder weiter) und gibt ihre Zusammenfassung zurück."""
    plan = config.TRAINING_PLANS[stufe]
    shared = None
    if stufe == "champion" and continue_training:
        # Mit Datenbank: mit dem gemeinsamen Champion weitermachen (lernt auch beim Spielen)
        from server import live_training
        shared = live_training.load_for_training()
        if shared is not None:
            print(f"Champion aus der Datenbank geladen: {shared.episodes} Kämpfe, {len(shared.q)} Zustände")
    fights_until = 0
    if shared is not None:
        agent = shared
        total = total or plan["continue_episodes"]
        # Erst aus den aufgezeichneten Kämpfen lernen (Menschen und KI), dann gegen die Bots
        learned, fights_until = live_training.learn_recorded_fights(agent)
        print(f"Aus {learned} aufgezeichneten Kämpfen gelernt (Duelle, Turniere, Kämpfe gegen die KI)")
    elif continue_training and model_path(stufe).exists():
        agent = QAgent.load(model_path(stufe))
        print(f"'{stufe}' geladen: {agent.episodes} Kämpfe, {len(agent.q)} Zustände")
        total = total or plan["continue_episodes"]
    else:
        continue_training = False
        agent = QAgent(seed=seed)
        total = total or plan["episodes"]
    agent.rng.seed(seed)
    trainer = Trainer(agent, stufe, total, seed,
                      EPSILON_START_CONTINUE if continue_training else EPSILON_START)
    phases = build_phases(stufe, total, continue_training)
    if continue_training and phases[0].name == "selbst":
        trainer.freeze()   # die geladene Version ist der erste Self-Play-Gegner

    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    mode = "a" if continue_training and csv_path(stufe).exists() else "w"
    with csv_path(stufe).open(mode, newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        if mode == "w":
            writer.writerow(CSV_FIELDS)
        best: tuple[float, dict] | None = None      # (Stärke, Modell) des besten Zwischenstands
        if plan.get("keep_best") and continue_training:
            # Beim Weitertrainieren zählt auch der Ausgangsstand: Training darf nie verschlechtern
            best = (check_strength(agent, trainer.reaction_ticks), agent.to_dict())
            print(f"  Ausgangsstand: Stärke {best[0]:.0%}", flush=True)
        for phase in phases:
            print(f"--- {stufe}: Phase '{phase.name}', {phase.episodes} Kämpfe ---", flush=True)
            for _ in range(phase.episodes):
                trainer.run_episode(phase.name, writer)
                if plan.get("keep_best") and (trainer.done % BEST_CHECK_EVERY == 0 or trainer.done == total):
                    strength = check_strength(agent, trainer.reaction_ticks)
                    marker = ""
                    if best is None or strength > best[0]:
                        best, marker = (strength, agent.to_dict()), "  <- bester Stand"
                    print(f"  Prüfung nach {trainer.done} Kämpfen: Stärke {strength:.0%}{marker}", flush=True)
            file.flush()
    if best is not None and best[1]["episodes"] != agent.episodes:
        print(f"Behalte den besten Zwischenstand ({best[1]['episodes']} Kämpfe, Stärke {best[0]:.0%})")
        agent = QAgent.from_dict(best[1])
    save_model(agent, stufe)

    print("Prüfe die fertige KI (ohne Zufall, ohne Lernen) ...", flush=True)
    evaluation = {bot: evaluate(agent, bot, episodes=eval_matches,
                                reaction_ticks=trainer.reaction_ticks) for bot in BOT_TYPES}
    summary = {
        "datum": datetime.datetime.now().isoformat(timespec="seconds"),
        "trainingskaempfe": agent.episodes,
        "neu_in_diesem_lauf": total,
        "dauer_sekunden": round(time.perf_counter() - trainer.started),
        "zustaende": len(agent.q),
        "reaktionszeit": trainer.reaction_ticks,
        "siegquote_gegen_bots": evaluation,
        "phasen": [{"name": p.name, "kaempfe": p.episodes} for p in phases],
    }
    summaries = load_summaries()
    summaries[stufe] = summary
    summary_path().write_text(json.dumps(summaries, indent=2, ensure_ascii=False), encoding="utf-8")
    for bot, rate in evaluation.items():
        print(f"  Siegquote gegen {bot:<10} {rate:4.0%}")
    if stufe == "champion":
        # Mit Datenbank: Ergebnis dort ablegen, wenn es nicht schlechter ist als der gemeinsame Champion
        from server import live_training
        message = live_training.publish_local(agent, fights_until=fights_until)
        if message:
            print(message)
            summary["datenbank"] = message
    if plot:
        plot_learning_curve(stufe)
        print(f"Lernkurve gespeichert: {curve_path(stufe)}")
    return summary


# ---------------------------------------------------------------------------
# Lernkurve
# ---------------------------------------------------------------------------
def read_log(stufe: str) -> list[dict]:
    with csv_path(stufe).open(encoding="utf-8") as file:
        return list(csv.DictReader(file))


def plot_learning_curve(stufe: str, window: int = 100) -> None:
    """Zeichnet Siegquote und Belohnung über die Trainingskämpfe (zwei Diagramme, eine x-Achse)."""
    import matplotlib
    matplotlib.use("Agg")  # ohne Fenster zeichnen
    import matplotlib.pyplot as plt
    from client.render import palette as pal

    rows = read_log(stufe)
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

    label = config.DIFFICULTIES[stufe]["label"]
    ax_win.plot(episodes, [w * 100 for w in rolling_mean(wins, window)], color=color(pal.YELLOW),
                linewidth=2)
    ax_win.set_ylim(0, 114)          # oben Platz für die Phasen-Namen
    ax_win.set_yticks([0, 20, 40, 60, 80, 100])
    ax_win.set_title(f"{label}: Siegquote in % (Durchschnitt der letzten {window} Kämpfe)",
                     color=ink, fontsize=11, loc="left")

    ax_reward.scatter(episodes, rewards, s=2, color=color(pal.SLATE), linewidths=0)
    ax_reward.plot(episodes, rolling_mean(rewards, window), color=color(pal.GREEN), linewidth=2)
    ax_reward.set_title("Belohnung pro Kampf (Punkte: einzelne Kämpfe, Linie: Durchschnitt)",
                        color=ink, fontsize=11, loc="left")
    ax_reward.set_xlabel("Trainingskämpfe", color=muted)

    # Phasengrenzen des Lehrplans markieren
    previous = None
    for episode, row in zip(episodes, rows):
        if row["phase"] != previous:
            for ax in (ax_win, ax_reward):
                ax.axvline(episode, color=color(pal.SLATE), linewidth=1, linestyle="--")
            ax_win.text(episode, 104, f" {row['phase']}", color=muted, fontsize=8, va="bottom")
            previous = row["phase"]
    fig.tight_layout()
    fig.savefig(curve_path(stufe), facecolor=surface)
    plt.close(fig)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Training der Boxer-KI ohne Grafik")
    parser.add_argument("--stufe", default="alle", choices=list(STUFEN) + ["alle"],
                        help="Welche Stufe trainiert wird (Standard: alle nacheinander)")
    parser.add_argument("--episoden", type=int, default=None,
                        help="Anzahl Trainingskämpfe (Standard: laut Lehrplan der Stufe)")
    parser.add_argument("--weiter", action="store_true",
                        help="vorhandenes Modell weitertrainieren statt neu anzufangen")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    stufen = STUFEN if args.stufe == "alle" else (args.stufe,)
    for stufe in stufen:
        print("=" * 70)
        art = "weitertrainieren" if args.weiter else "neu trainieren"
        print(f"  {config.GAME_TITLE} - {config.DIFFICULTIES[stufe]['label']} {art}")
        print("=" * 70)
        train(stufe, args.episoden, continue_training=args.weiter, seed=args.seed)
    print("Fertig! Die neuen Modelle werden beim nächsten Kampf benutzt.")


if __name__ == "__main__":
    main()
