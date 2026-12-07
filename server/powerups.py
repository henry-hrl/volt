"""Power-ups auf dem Mehrspieler-Server: Kampf anhalten, Minispiel-Duell, Power-up verteilen.

Der Ablauf in einem Kampf mit Power-ups (Party-Option):

    Kampf läuft --(alle paar Sekunden Kampfzeit)--> PAUSE: Minispiel-Duell
        "challenge"         an beide Boxer (und Zuschauer): Aufgabe, Preis, Zeit
        "answer"            vom Spiel: Ergebnis / getippter Text / Tic-Tac-Toe-Feld
        "challenge_wrong"   falsche Antwort (kurz gesperrt, dann nochmal)
        "challenge_update"  Tic-Tac-Toe: neues Brett, wer ist dran
        "challenge_over"    wer gewonnen hat (oder niemand) – das Ergebnis steht kurz da
    --> Kampf geht genau dort weiter (die Uhr stand still)

Während der Pause rechnet der Server die Engine nicht weiter. Die Power-ups wirken über
engine.damage_factor (KRAFT) und engine.shield (SCHILD); HEILUNG und AUSDAUER sofort.
Kämpfe mit Power-ups gehen NICHT ans Champion-Training (sie lassen sich nicht nachspielen).
"""

from __future__ import annotations

import random

from shared import config
from shared import powerups as rules
from shared.engine import MatchPhase

TPS = config.TICKS_PER_SECOND


class Challenge:
    """Ein laufendes Minispiel-Duell."""

    def __init__(self, number: int, kind: str, prize: str, rng: random.Random):
        self.number, self.kind, self.prize = number, kind, prize
        self.ticks_left = rules.SECONDS[kind] * TPS
        self.locked = [0, 0]                    # Sperre nach falscher Antwort (Ticks)
        self.question, self.answer = "", ""
        self.board, self.turn, self.turn_ticks = "", 0, 0
        if kind == "mathe":
            self.question, self.answer = rules.math_task(rng)
        elif kind == "tippen":
            self.question = self.answer = rng.choice(rules.PHRASES)
        else:
            self.board, self.turn = rules.EMPTY * 9, rng.randrange(2)
            self.turn_ticks = rules.TURN_SECONDS * TPS

    def message(self) -> dict:
        """Was die Spiele bekommen (die Lösung der Rechenaufgabe natürlich nicht)."""
        message = {"type": "challenge", "id": self.number, "kind": self.kind, "prize": self.prize,
                   "seconds": self.ticks_left // TPS}
        if self.kind == "tictactoe":
            message.update(board=self.board, turn=self.turn, turn_seconds=rules.TURN_SECONDS)
        else:
            message["question"] = self.question
        return message


class PowerupDirector:
    """Hängt an einem Match (match.powerups) und entscheidet, wann pausiert wird."""

    def __init__(self, match, rng: random.Random | None = None):
        self.match = match
        self.rng = rng or random.Random()
        self.fight_ticks = 0                       # Kampfzeit (ohne Pausen, Intro, Rundenpause)
        self.next_at = config.POWERUP_FIRST_SECONDS * TPS
        self.challenge: Challenge | None = None
        self.result_ticks = 0                      # Ergebnis steht noch da (Kampf weiter angehalten)
        self.count = 0
        self.power_ticks = [0, 0]                  # KRAFT läuft noch so viele Ticks
        self.shield_ticks = [0, 0]                 # SCHILD läuft noch so viele Ticks
        self.won: list[list[str]] = [[], []]       # wer welche Power-ups bekommen hat

    @property
    def paused(self) -> bool:
        return self.challenge is not None or self.result_ticks > 0

    # ------------------------------------------------------------------ Takt
    def before_step(self) -> bool:
        """Vor jedem Server-Tick. False = Kampf ist angehalten, Engine diesen Tick nicht rechnen."""
        challenge = self.challenge
        if challenge is not None:
            challenge.ticks_left -= 1
            challenge.locked = [max(0, t - 1) for t in challenge.locked]
            if challenge.kind == "tictactoe":
                challenge.turn_ticks -= 1
                if challenge.turn_ticks <= 0:                    # zu lange gewartet: Zufallszug
                    free = [i for i, c in enumerate(challenge.board) if c == rules.EMPTY]
                    self._place(challenge.turn, self.rng.choice(free))
                    return False
            if challenge.ticks_left <= 0:
                self._finish(None, "ZEIT IST UM")
            return False
        if self.result_ticks > 0:
            self.result_ticks -= 1
            if self.result_ticks == 0:
                self.match.reset_inputs()          # Tasten aus dem Minispiel nicht in den Kampf tragen
            return self.result_ticks == 0
        engine = self.match.engine
        if engine.phase is not MatchPhase.FIGHTING or engine.is_over:
            return True
        self.fight_ticks += 1
        if self.fight_ticks >= self.next_at and engine.round_ticks_left > 5 * TPS:
            self.start()
            return False
        return True

    def after_step(self) -> None:
        """Nach jedem gerechneten Tick: KRAFT und SCHILD laufen in Kampfzeit ab."""
        engine = self.match.engine
        if engine.phase is not MatchPhase.FIGHTING:
            return
        for role in (0, 1):
            if self.power_ticks[role] > 0:
                self.power_ticks[role] -= 1
                if self.power_ticks[role] == 0:
                    engine.damage_factor[role] = 1.0
            if self.shield_ticks[role] > 0:
                self.shield_ticks[role] -= 1
                if self.shield_ticks[role] == 0 or engine.shield[role] <= 0:
                    engine.shield[role], self.shield_ticks[role] = 0.0, 0

    # ------------------------------------------------------------------ Minispiel
    def start(self, kind: str | None = None, prize: str | None = None) -> Challenge:
        self.count += 1
        kind = kind or self.rng.choice(tuple(rules.GAMES))
        prize = prize or self.rng.choice(tuple(rules.POWERUPS))
        self.challenge = Challenge(self.count, kind, prize, self.rng)
        self.next_at = self.fight_ticks + config.POWERUP_EVERY_SECONDS * TPS
        self.match.reset_inputs()
        self._send(self.challenge.message())
        return self.challenge

    def answer(self, role: int, message: dict) -> None:
        """Antwort eines Boxers (Zuschauer können nicht mitspielen)."""
        challenge = self.challenge
        if challenge is None or message.get("id") != challenge.number or role not in (0, 1):
            return
        if challenge.kind == "tictactoe":
            cell = message.get("cell")
            if challenge.turn == role and isinstance(cell, int) and 0 <= cell < 9 \
                    and challenge.board[cell] == rules.EMPTY:
                self._place(role, cell)
            return
        if challenge.locked[role]:
            return
        text = str(message.get("text", ""))[:60]
        right = text.strip() == challenge.answer if challenge.kind == "mathe" \
            else rules.same_text(text, challenge.answer)
        if right:
            self._finish(role, "")
        else:
            challenge.locked[role] = int(rules.WRONG_LOCK_SECONDS * TPS)
            self._send_to(role, {"type": "challenge_wrong", "id": challenge.number})

    def _place(self, role: int, cell: int) -> None:
        challenge = self.challenge
        board = challenge.board
        challenge.board = board[:cell] + rules.MARKS[role] + board[cell + 1:]
        result = rules.ttt_winner(challenge.board)
        if result == "draw":
            self._finish(None, "UNENTSCHIEDEN")
        elif result is not None:
            self._finish(rules.MARKS.index(result), "")
        else:
            challenge.turn, challenge.turn_ticks = 1 - role, rules.TURN_SECONDS * TPS
            self._send({"type": "challenge_update", "id": challenge.number, "board": challenge.board,
                        "turn": challenge.turn})

    def _finish(self, winner: int | None, reason: str) -> None:
        challenge = self.challenge
        self.challenge = None
        self.result_ticks = int(config.POWERUP_RESULT_SECONDS * TPS)
        if winner is not None:
            self.give(winner, challenge.prize)
        message = {"type": "challenge_over", "id": challenge.number, "winner": winner,
                   "prize": challenge.prize, "reason": reason, "answer": challenge.answer,
                   "seconds": config.POWERUP_RESULT_SECONDS}
        if challenge.kind == "tictactoe":
            message["board"] = challenge.board
        self._send(message)

    def give(self, role: int, prize: str) -> None:
        """Das Power-up wirkt sofort."""
        engine = self.match.engine
        fighter = engine.fighters[role]
        self.won[role].append(prize)
        if prize == "kraft":
            engine.damage_factor[role] = config.POWERUP_POWER_FACTOR
            self.power_ticks[role] = config.POWERUP_POWER_SECONDS * TPS
        elif prize == "schild":
            engine.shield[role] = config.POWERUP_SHIELD_HP
            self.shield_ticks[role] = config.POWERUP_SHIELD_SECONDS * TPS
        elif prize == "heilung":
            fighter.hp = min(config.MAX_HP, fighter.hp + config.POWERUP_HEAL_HP)
        elif prize == "ausdauer":
            fighter.stamina = config.MAX_STAMINA

    # ------------------------------------------------------------------ Anzeige
    def buffs(self) -> list[dict]:
        """Für den Kampfzustand: was gerade wirkt (Sekunden bzw. Schild-Punkte)."""
        engine = self.match.engine
        view = []
        for role in (0, 1):
            active = {}
            if self.power_ticks[role] > 0:
                active["kraft"] = -(-self.power_ticks[role] // TPS)
            if self.shield_ticks[role] > 0 and engine.shield[role] > 0:
                active["schild"] = round(engine.shield[role])
            view.append(active)
        return view

    def _send(self, message: dict) -> None:
        for role in (0, 1):
            self._send_to(role, message)
        for spectator in self.match.spectators:
            if spectator.watching is self.match:
                spectator.send(message)

    def _send_to(self, role: int, message: dict) -> None:
        player = self.match.players[role]
        if player.match is self.match:
            player.send(message)
