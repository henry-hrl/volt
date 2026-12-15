"""Die Logik des Mehrspieler-Servers – komplett ohne Netzwerk (und deshalb gut testbar).

Begriffe:
  Player      ein verbundenes Spiel (mit Namen)
  Match       EIN Kampf: zwei Spieler und eine Engine, die der Server rechnet
  Party       ein Duell: zwei Spieler, beliebig viele Revanchen
  Tournament  ein K.-o.-Turnier mit bis zu 4, 8 oder 16 Spielern (viele Matches nacheinander)
  PartyManager verwaltet alles, verarbeitet die Nachrichten und zählt die Statistik

Partys und Turniere haben einen 4-stelligen Code und sind entweder
  privat      – beitreten nur mit dem Code, oder
  öffentlich  – sie stehen zusätzlich in der Liste, die das Spiel und die Webseite zeigen.

Auch ein Turnier ist ein Automat:  WARTEN -> LÄUFT (Runde 1, 2, ...) -> BEENDET
"""

from __future__ import annotations

import datetime
import itertools
import json
import random
import time
from dataclasses import dataclass

from ai.replay import Recorder
from shared.engine import EventKind
from shared import config, netplay, player_colors
from shared.actions import Action
from shared.engine import Engine
from shared.netplay import clean_name
from shared.player_input import PlayerInput

ROUND_NAMES = {1: "FINALE", 2: "HALBFINALE", 4: "VIERTELFINALE", 8: "ACHTELFINALE"}
# Diese Ereignisse gehen sofort raus (nicht erst mit dem nächsten Zustand)
URGENT_EVENTS = {EventKind.KO, EventKind.ROUND_START, EventKind.ROUND_END, EventKind.MATCH_END}
HISTORY_SIZE = 40          # so viele vergangene Kämpfe zeigt die Webseite im Verlauf
TIMELINE_EVERY = 30        # Sekunden zwischen zwei Messpunkten für die Aktivitäts-Grafik
TIMELINE_SIZE = 120        # 120 Punkte x 30 s = die letzte Stunde
LEADERS = 5                # so viele Namen zeigt die Siegerliste
TOURNAMENT_HISTORY_SIZE = 10


def log(text: str) -> None:
    stamp = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] {text}", flush=True)


class TickTiming:
    """Misst, ob der Server seinen 60-Hz-Takt schafft: Wie viel zu spät kam ein Tick, wie lange
    dauerte er? Alle 10 Sekunden ein Zwischenstand (Webseite), Warnung im Protokoll bei Rucklern."""

    WINDOW = 10.0
    WARN = 0.050          # mehr als 50 ms zu spät spürt man im Kampf

    def __init__(self):
        self.started = time.monotonic()
        self.cpu_started = time.process_time()
        self.count = 0
        self.late_max = self.late_sum = self.work_max = 0.0
        self.last = {"late_max_ms": 0.0, "late_avg_ms": 0.0, "work_max_ms": 0.0, "ticks": 0, "cpu_percent": 0}

    def record(self, late: float, work: float) -> None:
        self.count += 1
        self.late_max, self.late_sum = max(self.late_max, late), self.late_sum + max(0.0, late)
        self.work_max = max(self.work_max, work)
        now = time.monotonic()
        if now - self.started >= self.WINDOW:
            cpu = time.process_time()
            self.last = {"late_max_ms": round(self.late_max * 1000, 1),
                         "late_avg_ms": round(self.late_sum / max(1, self.count) * 1000, 2),
                         "work_max_ms": round(self.work_max * 1000, 1), "ticks": self.count,
                         # Anteil eines Prozessorkerns, den der Server-Prozess gebraucht hat
                         "cpu_percent": round(100 * (cpu - self.cpu_started) / (now - self.started))}
            self.cpu_started = cpu
            if self.late_max > self.WARN:
                log(f"Server-Takt verzögert: bis zu {self.last['late_max_ms']} ms zu spät "
                    f"(längster Tick {self.last['work_max_ms']} ms)")
            self.started, self.count = now, 0
            self.late_max = self.late_sum = self.work_max = 0.0


class Player:
    """Ein verbundenes Spiel. 'send' legt eine Nachricht für diesen Spieler bereit."""

    _ids = itertools.count(1)

    def __init__(self, send):
        self.send = send
        self.id = next(Player._ids)                       # Nummer der Verbindung (Admin-Bereich)
        self.close = None                                 # trennt die Verbindung (setzt der Server)
        self.name = "SPIELER"
        self.color = player_colors.DEFAULT                 # Spielerfarbe: vergibt der Server zufällig
        self.room: Party | Tournament | None = None   # Party oder Turnier, in dem er gerade ist
        self.match: Match | None = None                # der Kampf, in dem er gerade boxt
        self.watching: Match | None = None             # der Kampf, bei dem er zuschaut (Turnier)
        self.role = 0                                  # 0 = links, 1 = rechts
        self.account: dict | None = None               # angemeldetes Konto (server/accounts.py)

    @property
    def outfit(self) -> list[str]:
        """Was der Boxer trägt (Accessoires aus dem Spind, Krone für den Kronenträger)."""
        from server.accounts import public
        return public(self.account)["outfit"] if self.account else []

    @property
    def party(self):
        return self.room

    def send_state(self, message: dict, text: str) -> None:
        """Kampfzustand senden. 'text' ist schon fertig als JSON (einmal pro Tick für alle
        Empfänger umgewandelt). Die Netzwerk-Verbindung nutzt den Text direkt."""
        self.send(message)


class Match:
    """Ein Kampf: Der Server rechnet die Engine und schickt beiden jeden Tick den Zustand."""

    def __init__(self, players: list[Player], info: dict, code: str = ""):
        self.players = players
        self.code = code                  # Party- oder Turnier-Code (für die Webseite)
        self.pending_events: list = []    # Ereignisse seit dem letzten verschickten Zustand
        self.info = dict(info)            # z. B. {"mode": "tournament", "round": "FINALE"}
        self.names = [p.name for p in players]   # bleiben stehen, auch wenn jemand geht
        self.recorder = Recorder()        # Eingaben beider Boxer (für das Champion-Training)
        self.colors = list(player_colors.resolve(players[0].color, players[1].color))
        self.outfits = [players[0].outfit, players[1].outfit]   # Accessoires beider Boxer
        self.spectators: list[Player] = []        # Zuschauer (z. B. Ausgeschiedene im Turnier)
        self.engine = Engine()
        self.inputs = [PlayerInput(), PlayerInput()]
        # Power-ups (Party-Option): hält den Kampf ab und zu für ein Minispiel-Duell an
        from server.powerups import PowerupDirector
        self.powerups = PowerupDirector(self) if self.info.get("powerups") else None
        self.finished = False             # letzter Zustand (mit Statistik) ist verschickt
        self.forfeit_winner: int | None = None   # gesetzt, wenn einer aufgegeben hat
        for role, player in enumerate(players):
            stop_watching(player)                 # wer selbst boxt, schaut nicht mehr zu
            player.match, player.role = self, role
            player.send({"type": "start", "role": role, "opponent": players[1 - role].name,
                         "colors": self.colors, "outfits": self.outfits, **info})

    def reset_inputs(self) -> None:
        """Alle gehaltenen Tasten vergessen (z. B. wenn ein Minispiel beginnt oder endet)."""
        self.inputs = [PlayerInput(), PlayerInput()]

    def tick(self) -> None:
        if self.finished:
            return
        director = self.powerups
        if director is not None and not director.before_step():
            return                       # Pause für ein Minispiel: Kampf und Uhr stehen
        engine = self.engine
        actions = [self.inputs[i].next_action(engine.fighters[i].can_act) for i in (0, 1)]
        self.recorder.add(*actions)
        events = engine.step(*actions)
        if director is not None:
            director.after_step()
        self.pending_events.extend(events)
        urgent = engine.is_over or any(e.kind in URGENT_EVENTS for e in events)
        if not urgent and engine.tick_count % config.SNAPSHOT_EVERY:
            return                       # diesen Zustand nicht schicken (Ereignisse kommen mit dem nächsten)
        over = engine.is_over            # genau DIESER Zustand ist der letzte -> erst dann "fertig"
        message = netplay.snapshot(engine, self.pending_events)
        if director is not None:
            message["pu"] = director.buffs()      # was gerade wirkt (KRAFT, SCHILD)
        self.pending_events = []
        text = json.dumps(message, separators=(",", ":"))     # einmal umwandeln, an alle schicken
        for player in self.players:
            if player.match is self:
                player.send_state(message, text)
        for spectator in self.spectators:
            if spectator.watching is self:
                spectator.send_state(message, text)
        if over and "stats" in message:  # fertig erst, wenn der Endzustand wirklich raus ist
            self.finished = True

    def forfeit(self, loser_role: int) -> None:
        """Ein Spieler ist gegangen: Der andere gewinnt kampflos."""
        if not self.finished:
            self.finished = True
            self.forfeit_winner = 1 - loser_role

    def winner_role(self, rng: random.Random) -> int:
        """Wer weiterkommt. Bei Unentschieden: mehr Lebenspunkte, sonst das Los."""
        if self.forfeit_winner is not None:
            return self.forfeit_winner
        if self.engine.winner is not None:
            return self.engine.winner
        left, right = (f.hp for f in self.engine.fighters)
        if left != right:
            return 0 if left > right else 1
        return rng.randrange(2)

    def live_view(self) -> dict:
        """Der laufende Kampf für die Webseite: Namen, Farben, Lebenspunkte, Runde, Uhr."""
        engine = self.engine
        return {"mode": self.info.get("mode", "duel"), "code": self.code,
                "round_name": self.info.get("round", ""), "names": self.names, "colors": self.colors,
                "hp": [round(f.hp, 1) for f in engine.fighters],
                "stamina": [round(f.stamina, 1) for f in engine.fighters],
                "max_hp": config.MAX_HP, "max_stamina": config.MAX_STAMINA,
                "round": engine.round, "rounds": config.ROUNDS, "seconds_left": engine.seconds_left,
                "phase": engine.phase.value,
                "hits": [f.stats.punches_landed for f in engine.fighters],
                "minigame": bool(self.powerups and self.powerups.paused),
                "spectators": sum(s.watching is self for s in self.spectators)}

    def summary(self) -> dict:
        """Der fertige Kampf für den Verlauf auf der Webseite."""
        engine = self.engine
        if self.forfeit_winner is not None:
            winner, reason = self.forfeit_winner, "AUFGABE"
        else:
            winner, reason = engine.winner, engine.result_reason or "-"

        def stats(fighter) -> dict:
            s = fighter.stats
            return {"landed": s.punches_landed, "thrown": s.punches_thrown,
                    "accuracy": round(100 * s.punches_landed / s.punches_thrown) if s.punches_thrown else 0,
                    "damage": round(s.damage_dealt), "counters": s.counters, "blocks": s.blocks,
                    "dodges": s.dodges, "hp": round(fighter.hp)}

        return {"time": datetime.datetime.now().strftime("%H:%M"), "mode": self.info.get("mode", "duel"),
                "code": self.code, "round_name": self.info.get("round", ""), "names": self.names,
                "colors": self.colors, "winner": winner, "reason": reason, "round": engine.round,
                "seconds": round(engine.tick_count / config.TICKS_PER_SECOND),
                "stats": [stats(f) for f in engine.fighters]}

    def release(self) -> None:
        """Der Kampf ist vorbei: Die Spieler gehören keinem Match mehr an."""
        for player in self.players:
            if player.match is self:
                player.match = None
        for spectator in self.spectators:
            if spectator.watching is self:
                spectator.watching = None
        self.spectators = []


def stop_watching(player: Player) -> None:
    """Der Spieler schaut bei keinem Kampf mehr zu."""
    match = player.watching
    if match is not None and player in match.spectators:
        match.spectators.remove(player)
    player.watching = None


# ---------------------------------------------------------------------------
class Party:
    """Ein Duell: zwei Spieler, ein Code. Nach dem Kampf ist eine Revanche möglich."""

    mode = "duel"
    size = 2

    def __init__(self, code: str, host: Player, public: bool = False, powerups: bool = False):
        self.code = code
        self.public = public
        self.powerups = powerups          # Minispiel-Duelle um Power-ups (server/powerups.py)
        self.players: list[Player | None] = [host, None]
        self.match: Match | None = None
        self.rematch = [False, False]
        self.created = time.monotonic()
        self.counted = False     # wurde der aktuelle Kampf schon in der Statistik gezählt?
        self.banned: set[str] = set()   # Namen, die der Ersteller entfernt hat

    @property
    def full(self) -> bool:
        return all(self.players)

    @property
    def engine(self) -> Engine | None:
        return self.match.engine if self.match else None

    @property
    def inputs(self) -> list[PlayerInput]:
        return self.match.inputs

    @property
    def waiting(self) -> bool:
        return not self.full

    def describe(self) -> dict:
        """Eintrag für die Liste der öffentlichen Partys."""
        return {"code": self.code, "mode": self.mode, "host": self.players[0].name,
                "players": sum(p is not None for p in self.players), "size": self.size,
                "powerups": self.powerups}

    def start(self) -> None:
        self.rematch = [False, False]
        self.counted = False
        self.match = Match(list(self.players), {"mode": self.mode, "powerups": self.powerups}, self.code)

    def tick(self, manager: "PartyManager") -> None:
        if self.match is None:
            return
        self.match.tick()
        if self.match.finished and not self.counted:
            self.counted = True
            manager.record_match(self.match)


# ---------------------------------------------------------------------------
@dataclass
class Entrant:
    """Ein Teilnehmer im Turnierbaum. Der Name bleibt stehen, auch wenn der Spieler geht."""

    name: str
    player: Player | None
    color: str = player_colors.DEFAULT


@dataclass
class Fixture:
    """Eine Paarung im Turnierbaum."""

    a: Entrant | None = None
    b: Entrant | None = None
    winner: Entrant | None = None
    decided: bool = False
    match: Match | None = None
    note: str = ""            # z. B. "K.O.", "PUNKTE", "FREILOS", "AUFGABE"


class Tournament:
    """K.-o.-Turnier: Wer verliert, scheidet aus; die Sieger treffen in der nächsten Runde aufeinander."""

    mode = "tournament"

    def __init__(self, code: str, host: Player, public: bool, size: int, rng: random.Random,
                 powerups: bool = False):
        self.code = code
        self.public = public
        self.powerups = powerups
        self.size = size
        self.rng = rng
        self.entrants: list[Entrant] = []
        self.state = "waiting"            # waiting -> running -> finished
        self.rounds: list[list[Fixture]] = []
        self.round_index = 0
        self.countdown = 0                # Ticks bis zur nächsten Runde
        self.champion: Entrant | None = None
        self.created = time.monotonic()
        self.finished_at = 0.0
        self.banned: set[str] = set()   # Namen, die der Ersteller entfernt hat
        self.add(host)

    # --------------------------------------------------------------- Teilnehmer
    @property
    def connected(self) -> list[Player]:
        return [e.player for e in self.entrants if e.player is not None]

    @property
    def host(self) -> Player | None:
        return self.connected[0] if self.connected else None

    @property
    def full(self) -> bool:
        return len(self.entrants) >= self.size

    @property
    def waiting(self) -> bool:
        return self.state == "waiting" and not self.full

    def add(self, player: Player) -> None:
        # zufällige Farbe, die im Turnier noch niemand hat (ab 9 Spielern gibt es Farben doppelt)
        player.color = player_colors.pick(self.rng, {e.color for e in self.entrants})
        taken = {e.name for e in self.entrants}
        name, number = player.name, 2
        while name in taken:               # gleiche Namen unterscheidbar machen
            name = f"{player.name[:config.PLAYER_NAME_LENGTH - 2]} {number}"
            number += 1
        player.name = name
        self.entrants.append(Entrant(name, player, player.color))
        player.room = self

    def describe(self) -> dict:
        host = self.host
        return {"code": self.code, "mode": self.mode, "host": host.name if host else "?",
                "players": len(self.entrants), "size": self.size, "powerups": self.powerups}

    # ---------------------------------------------------------------- Ablauf
    def start(self) -> None:
        """Lost die Paarungen aus und beginnt die erste Runde."""
        self.rng.shuffle(self.entrants)
        slots = 2
        while slots < len(self.entrants):
            slots *= 2
        byes = slots - len(self.entrants)      # freie Plätze = Freilose
        first, queue = [], list(self.entrants)
        for index in range(slots // 2):
            if index < byes:
                first.append(Fixture(queue.pop(0), None))
            else:
                first.append(Fixture(queue.pop(0), queue.pop(0)))
        self.rounds = [first]
        while len(self.rounds[-1]) > 1:
            self.rounds.append([Fixture() for _ in range(len(self.rounds[-1]) // 2)])
        self.state = "running"
        self.round_index = 0
        log(f"Turnier {self.code} startet mit {len(self.entrants)} Spielern")
        self._begin_round()

    def _begin_round(self) -> None:
        fixtures = self.rounds[self.round_index]
        name = ROUND_NAMES.get(len(fixtures), f"RUNDE {self.round_index + 1}")
        for fixture in fixtures:
            a_here = fixture.a is not None and fixture.a.player is not None
            b_here = fixture.b is not None and fixture.b.player is not None
            if a_here and b_here:
                fixture.match = Match([fixture.a.player, fixture.b.player],
                                      {"mode": self.mode, "round": name, "powerups": self.powerups},
                                      self.code)
            else:   # einer fehlt: der andere kommt kampflos weiter
                fixture.winner = fixture.a if a_here else fixture.b if b_here else None
                fixture.decided = True
                fixture.note = "FREILOS" if fixture.a is None or fixture.b is None else "AUFGABE"
        self.broadcast()

    def tick(self, manager: "PartyManager") -> None:
        if self.state != "running":
            return
        if self.countdown > 0:
            self.countdown -= 1
            if self.countdown == 0:
                self.round_index += 1
                self._begin_round()
            return
        fixtures = self.rounds[self.round_index]
        changed = False
        for fixture in fixtures:
            if fixture.decided or fixture.match is None:
                continue
            fixture.match.tick()
            if fixture.match.finished:
                self._decide(fixture, manager)
                changed = True
        if all(f.decided for f in fixtures):
            self._round_finished(manager)
        elif changed:
            self.broadcast()

    def _decide(self, fixture: Fixture, manager: "PartyManager") -> None:
        match = fixture.match
        winner_role = match.winner_role(self.rng)
        fixture.winner = (fixture.a, fixture.b)[winner_role]
        fixture.decided = True
        if match.forfeit_winner is not None:
            fixture.note = "AUFGABE"
            manager.remember(match)
        else:
            fixture.note = {"KO": "K.O.", "PUNKTE": "PUNKTE"}.get(match.engine.result_reason, "LOS")
            manager.record_match(match)
        match.release()

    def _round_finished(self, manager: "PartyManager") -> None:
        fixtures = self.rounds[self.round_index]
        if len(fixtures) == 1:                       # das war das Finale
            self.champion = fixtures[0].winner
            self.state = "finished"
            self.finished_at = time.monotonic()
            manager.stats["tournaments_finished"] += 1
            manager.remember_tournament(self)
            # Krone: Sieger bekommt sie, alle anderen Teilnehmer geben sie ab
            for entrant in self.entrants:
                if entrant.player is not None and entrant.player.account:
                    manager.background(manager.tournament_result, entrant.player, entrant is self.champion)
            log(f"Turnier {self.code} beendet, Sieger: {self.champion.name if self.champion else '-'}")
        else:
            following = self.rounds[self.round_index + 1]
            for index, fixture in enumerate(fixtures):
                target = following[index // 2]
                if index % 2 == 0:
                    target.a = fixture.winner
                else:
                    target.b = fixture.winner
            self.countdown = max(1, config.TOURNAMENT_BREAK_SECONDS * config.TICKS_PER_SECOND)
        self.broadcast()

    def leave(self, player: Player) -> None:
        """Ein Spieler geht. Vor dem Start wird sein Platz frei, danach gilt es als Aufgabe."""
        entrant = next((e for e in self.entrants if e.player is player), None)
        if entrant is None:
            return
        if player.match is not None:
            match = player.match
            match.forfeit(player.role)
            other = match.players[1 - player.role]
            other.send({"type": "forfeit_win"})
            player.match = None
        if self.state == "waiting":
            self.entrants.remove(entrant)
        else:
            entrant.player = None
        player.room = None
        self.broadcast()

    # ------------------------------------------------------------ Nachrichten
    def snapshot(self) -> dict:
        def fixture_view(fixture: Fixture) -> dict:
            winner = None
            if fixture.decided and fixture.winner is not None:
                winner = "a" if fixture.winner is fixture.a else "b"
            return {"a": fixture.a.name if fixture.a else None,
                    "b": fixture.b.name if fixture.b else None,
                    "winner": winner, "decided": fixture.decided,
                    "live": fixture.match is not None and not fixture.decided, "note": fixture.note}

        host = self.host
        return {"type": "tournament", "code": self.code, "size": self.size, "public": self.public,
                "powerups": self.powerups,
                "state": self.state, "host": host.name if host else None,
                "players": [e.name for e in self.entrants],
                "colors": {e.name: e.color for e in self.entrants},
                "rounds": [[fixture_view(f) for f in fixtures] for fixtures in self.rounds],
                "round": self.round_index,
                "next_in": round(self.countdown / config.TICKS_PER_SECOND),
                "champion": self.champion.name if self.champion else None}

    def broadcast(self) -> None:
        message = self.snapshot()
        for entrant in self.entrants:
            if entrant.player is not None:
                entrant.player.send({**message, "you": entrant.name})


# ---------------------------------------------------------------------------
class PartyManager:
    """Verwaltet alle Partys und Turniere und verarbeitet die Nachrichten der Spieler."""

    def __init__(self, seed: int | None = None, training: bool = False, accounts=None):
        self.training = training      # Kämpfe für das Champion-Training sammeln?
        self._accounts = accounts     # Konten (Tests geben eigene; sonst server/accounts.py)
        self.parties: dict[str, Party] = {}
        self.tournaments: dict[str, Tournament] = {}
        self.connected: set[Player] = set()
        self.rng = random.Random(seed)
        self.started = time.monotonic()
        self.stats = {"matches_played": 0, "knockouts": 0, "tournaments_finished": 0,
                      "peak_players": 0}
        self.history: list[dict] = []              # vergangene Kämpfe, neueste zuerst
        self.timing = TickTiming()                 # schafft der Server seinen Takt?
        self.timeline: list[dict] = []             # Messpunkte für die Aktivitäts-Grafik
        self.next_sample = 0.0
        self.outcomes = {"KO": 0, "PUNKTE": 0, "AUFGABE": 0}   # wie Kämpfe enden (seit Start)
        self.wins: dict[str, list] = {}            # Name -> [Siege, Kämpfe, Farbe]
        self.tournament_history: list[dict] = []   # beendete Turniere (Turnierbaum), neueste zuerst

    # ------------------------------------------------------------ Verbindungen
    def connect(self, player: Player) -> None:
        self.connected.add(player)
        self.stats["peak_players"] = max(self.stats["peak_players"], len(self.connected))

    def record_match(self, match: Match) -> None:
        self.stats["matches_played"] += 1
        if match.engine.result_reason == "KO":
            self.stats["knockouts"] += 1
        self.remember(match)

    def remember(self, match: Match) -> None:
        """Kampf in den Verlauf der Webseite schreiben (und für die Grafiken mitzählen).
        Zu Ende geboxte Kämpfe gehen außerdem an das Champion-Training, der Sieger bekommt
        eine Krone (nur angemeldete Spieler, nicht bei Aufgabe). Wer den Kronenträger besiegt,
        übernimmt dessen Krone."""
        winner = match.engine.winner
        if match.forfeit_winner is None and match.engine.is_over and winner is not None:
            player, loser = match.players[winner], match.players[1 - winner]
            if player.account:
                self.background(self.match_result, player, loser)
        # Kämpfe mit Power-ups lassen sich nicht exakt nachspielen -> nicht fürs Training
        if self.training and match.forfeit_winner is None and match.engine.is_over and match.powerups is None:
            from server import live_training
            live_training.submit(match.recorder.record(match.engine, match.info.get("mode", "duel")))
        summary = match.summary()
        self.history = ([summary] + self.history)[:HISTORY_SIZE]
        reason = "KO" if summary["reason"] in ("KO", "DOPPEL-KO") else summary["reason"]
        if reason in self.outcomes:
            self.outcomes[reason] += 1
        for index, (name, color) in enumerate(zip(summary["names"], summary["colors"])):
            record = self.wins.setdefault(name, [0, 0, color])
            record[1] += 1
            record[2] = color
            if summary["winner"] == index:
                record[0] += 1

    def leaders(self) -> list[dict]:
        """Die Spieler mit den meisten Siegen seit dem Start des Servers."""
        ranked = sorted(self.wins.items(), key=lambda item: (-item[1][0], item[1][1], item[0]))
        return [{"name": name, "wins": wins, "fights": fights, "color": color}
                for name, (wins, fights, color) in ranked if wins > 0][:LEADERS]

    def sample(self, now: float | None = None) -> None:
        """Alle 30 Sekunden ein Messpunkt: Spieler online und laufende Kämpfe."""
        now = time.monotonic() if now is None else now
        if now < self.next_sample:
            return
        self.next_sample = now + TIMELINE_EVERY
        self.timeline = (self.timeline + [{
            "time": datetime.datetime.now().strftime("%H:%M"),
            "players": len(self.connected), "fights": len(self.live_matches())}])[-TIMELINE_SIZE:]

    def remember_tournament(self, tournament: "Tournament") -> None:
        view = tournament.snapshot()
        view.pop("type", None)
        view["time"] = datetime.datetime.now().strftime("%H:%M")
        self.tournament_history = ([view] + self.tournament_history)[:TOURNAMENT_HISTORY_SIZE]

    # ------------------------------------------------------------ Nachrichten
    # ------------------------------------------------------------ Konten
    ACCOUNT_MESSAGES = ("register", "login", "account", "buy", "equip")

    def accounts(self):
        if self._accounts is None:
            from server.accounts import get_accounts
            self._accounts = get_accounts()
        return self._accounts

    @staticmethod
    def background(function, *args) -> None:
        """Datenbank-Arbeit im eigenen Thread – der Kampf-Takt wartet nie darauf."""
        import threading
        threading.Thread(target=function, args=args, daemon=True).start()

    def match_result(self, winner: Player, loser: Player) -> None:
        """Kronen nach einem Kampf speichern und den Stand der beiden Spieler sofort
        mitziehen (sonst trägt im nächsten Kampf noch der alte Kronenträger die Krone)."""
        won, lost = self.accounts().match_result(winner.account["name"],
                                                 loser.account["name"] if loser.account else None)
        if won is not None and winner.account is not None:
            winner.account.update(won)
        if lost is not None and loser.account is not None:
            loser.account.update(lost)

    def tournament_result(self, player: Player, won: bool) -> None:
        account = self.accounts().tournament_result(player.account["name"], won)
        if account is not None and player.account is not None:
            player.account.update(account)

    def account_request(self, player: Player, message: dict) -> dict:
        """Konto-Nachrichten (laufen beim echten Server in einem eigenen Thread).
        Gibt die Antwort zurück; der Aufrufer schickt sie."""
        from server.accounts import BAD_LOGIN, BANNED, public
        kind, accounts = message.get("type"), self.accounts()
        if kind == "register":
            account, error = accounts.register(message.get("name", ""))
            if account is None:
                return {"type": "account_error", "message": error}
            player.account = accounts.load(account["name"])
            player.name = account["name"]
            return {"type": "account", "new": True, **account}
        if kind == "login":
            account = accounts.login(message.get("name", ""), message.get("token", ""))
            if account is None:
                return {"type": "account_error", "message": BAD_LOGIN}
            if account.get("banned"):
                return {"type": "account_error", "message": BANNED}
            player.account, player.name = account, account["name"]
            return {"type": "account", **public(account)}
        if player.account is None:
            return {"type": "account_error", "message": "Bitte zuerst anmelden"}
        if kind == "buy":
            error = accounts.buy(player.account, str(message.get("item", "")))
            if error:
                return {"type": "account_error", "message": error, **public(player.account)}
            return {"type": "account", "bought": message.get("item"), **public(player.account)}
        if kind == "equip":
            accounts.equip(player.account, message.get("outfit", []))
            return {"type": "account", **public(player.account)}
        player.account.update(accounts.load(player.account["name"]) or {})   # "account": neu laden
        return {"type": "account", **public(player.account)}

    def handle(self, player: Player, message: dict) -> None:
        kind = message.get("type") if isinstance(message, dict) else None
        if kind in self.ACCOUNT_MESSAGES:
            player.send(self.account_request(player, message))
            return
        handler = {
            "hello": self._hello, "create": self._create, "join": self._join, "list": self._list,
            "start_tournament": self._start_tournament, "press": self._press,
            "release": self._release, "release_all": self._release_all,
            "rematch": self._rematch, "leave": self._leave, "kick": self._kick,
            "watch": self._watch, "unwatch": self._unwatch, "match_record": self._match_record,
            "ping": self._ping, "answer": self._answer,
        }.get(kind)
        if handler is None:
            player.send({"type": "error", "message": "Unbekannte Nachricht"})
        else:
            handler(player, message)

    def _ping(self, player: Player, message: dict) -> None:
        """Sofort zurück: Das Spiel misst daran seinen Ping (Weg zum Server und zurück)."""
        player.send({"type": "pong", "t": message.get("t")})

    def running_matches(self) -> int:
        """Wie viele Kämpfe laufen gerade? (billig – wird oft gefragt)"""
        count = sum(1 for p in self.parties.values() if p.match is not None and not p.match.finished)
        for tournament in self.tournaments.values():
            if tournament.state == "running" and tournament.rounds:
                count += sum(1 for f in tournament.rounds[tournament.round_index]
                             if f.match is not None and not f.decided)
        return count

    def _hello(self, player: Player, message: dict) -> None:
        """Das Spiel prüft, ob hier wirklich ein passender Server läuft."""
        player.send({"type": "welcome", "game": netplay.GAME_ID,
                     "version": netplay.PROTOCOL_VERSION,
                     "parties": len(self.parties) + len(self.tournaments)})

    def _new_code(self) -> str:
        while True:
            code = "".join(self.rng.choice("0123456789") for _ in range(netplay.CODE_LENGTH))
            if code not in self.parties and code not in self.tournaments:
                return code

    def _set_name(self, player: Player, message: dict) -> None:
        if player.account:
            player.name = player.account["name"]       # einmaliger, geschützter Name
        elif "name" in message:
            player.name = clean_name(message.get("name"))


    def _answer(self, player: Player, message: dict) -> None:
        """Antwort im Minispiel-Duell (Power-ups)."""
        match = player.match
        if match is not None and match.powerups is not None:
            match.powerups.answer(player.role, message)

    def _create(self, player: Player, message: dict) -> None:
        if player.room is not None:
            self.disconnect(player)
        if len(self.parties) + len(self.tournaments) >= config.MULTIPLAYER_MAX_PARTIES:
            player.send({"type": "error", "message": "Server ist voll"})
            return
        self._set_name(player, message)
        public = bool(message.get("public", False))
        powerups = bool(message.get("powerups", False))
        code = self._new_code()
        visibility = "öffentlich" if public else "privat"
        if message.get("mode") == "tournament":
            size = message.get("size")
            size = size if size in config.TOURNAMENT_SIZES else config.TOURNAMENT_SIZES[0]
            tournament = Tournament(code, player, public, size, self.rng, powerups)
            self.tournaments[code] = tournament
            log(f"Turnier {code} erstellt ({visibility}, {size} Plätze)")
            tournament.broadcast()
            return
        party = Party(code, player, public, powerups)
        self.parties[code] = party
        player.room, player.role = party, 0
        player.color = player_colors.pick(self.rng)          # zufällige Farbe
        player.send({"type": "party", "code": code, "role": 0, "mode": "duel", "public": public,
                     "color": player.color, "powerups": powerups})
        log(f"Party {code} erstellt ({visibility}, {len(self.parties)} aktiv)")

    def _join(self, player: Player, message: dict) -> None:
        code = str(message.get("code", ""))
        party, tournament = self.parties.get(code), self.tournaments.get(code)
        if party is None and tournament is None:
            player.send({"type": "error", "message": "Party nicht gefunden"})
        elif party is not None and party.full:
            player.send({"type": "error", "message": "Party ist schon voll"})
        elif tournament is not None and tournament.state != "waiting":
            player.send({"type": "error", "message": "Turnier läuft schon"})
        elif tournament is not None and tournament.full:
            player.send({"type": "error", "message": "Turnier ist schon voll"})
        elif clean_name(message.get("name", player.name)) in (party or tournament).banned:
            player.send({"type": "error", "message": "Du wurdest aus dieser Party entfernt"})
        else:
            if player.room is not None:
                self.disconnect(player)
            self._set_name(player, message)
            if tournament is not None:
                tournament.add(player)
                tournament.broadcast()
                if tournament.full:
                    tournament.start()
                return
            party.players[1] = player
            player.room, player.role = party, 1
            player.color = player_colors.pick(self.rng, {party.players[0].color})   # nie dieselbe
            player.send({"type": "party", "code": code, "role": 1, "mode": "duel",
                         "public": party.public, "color": player.color, "powerups": party.powerups})
            log(f"Party {code}: zweiter Spieler ist da, der Kampf beginnt")
            party.start()

    def public_rooms(self) -> list[dict]:
        """Alle öffentlichen Partys und Turniere, denen man noch beitreten kann."""
        rooms = [r for r in list(self.parties.values()) + list(self.tournaments.values())
                 if r.public and r.waiting]
        return [room.describe() for room in sorted(rooms, key=lambda r: r.created)]

    def _list(self, player: Player, message: dict) -> None:
        player.send({"type": "list", "rooms": self.public_rooms()})

    def _start_tournament(self, player: Player, message: dict) -> None:
        tournament = player.room
        if not isinstance(tournament, Tournament) or tournament.state != "waiting":
            return
        if tournament.host is not player:
            player.send({"type": "error", "message": "Nur der Ersteller kann starten"})
        elif len(tournament.entrants) < 2:
            player.send({"type": "error", "message": "Mindestens 2 Spieler nötig"})
        else:
            tournament.start()

    def _action(self, message: dict) -> Action | None:
        try:
            return Action(message.get("action"))
        except ValueError:
            return None

    def _press(self, player: Player, message: dict) -> None:
        action = self._action(message)
        if player.match and action and action is not Action.NONE:
            player.match.inputs[player.role].press(action)

    def _release(self, player: Player, message: dict) -> None:
        action = self._action(message)
        if player.match and action:
            player.match.inputs[player.role].release(action)

    def _release_all(self, player: Player, message: dict) -> None:
        if player.match:
            player.match.inputs[player.role].clear()

    def _rematch(self, player: Player, message: dict) -> None:
        party = player.room
        if not isinstance(party, Party) or not party.full or party.match is None \
                or not party.match.finished:
            return
        party.rematch[player.role] = True
        if all(party.rematch):
            log(f"Party {party.code}: Revanche")
            party.start()
        else:
            party.players[1 - player.role].send({"type": "rematch_request"})

    def _leave(self, player: Player, message: dict) -> None:
        self.disconnect(player)

    def _watch(self, player: Player, message: dict) -> None:
        """Im Turnier bei einem laufenden Kampf zuschauen (wer gerade nicht selbst boxt)."""
        room = player.room
        if not isinstance(room, Tournament) or room.state != "running" or player.match is not None \
                or room.countdown > 0:
            player.send({"type": "error", "message": "Gerade läuft kein Kampf zum Zuschauen"})
            return
        fixtures = room.rounds[room.round_index]
        index = message.get("fixture")
        fixture = fixtures[index] if isinstance(index, int) and 0 <= index < len(fixtures) else None
        if fixture is None or fixture.decided or fixture.match is None:
            player.send({"type": "error", "message": "Dieser Kampf ist schon vorbei"})
            return
        stop_watching(player)
        match = fixture.match
        player.watching = match
        match.spectators.append(player)
        player.send({"type": "watching", "fixture": index, "names": [fixture.a.name, fixture.b.name],
                     "colors": match.colors, "outfits": match.outfits,
                     "round": ROUND_NAMES.get(len(fixtures), f"RUNDE {room.round_index + 1}")})

    def _unwatch(self, player: Player, message: dict) -> None:
        stop_watching(player)

    def _match_record(self, player: Player, message: dict) -> None:
        """Ein Spiel schickt einen Kampf gegen die KI fürs Champion-Training.
        Geprüft wird er erst beim Nachspielen im Lern-Prozess (ai/replay.verify)."""
        record = message.get("record")
        sent = getattr(player, "records_sent", 0)
        accepted = (self.training and isinstance(record, dict) and sent < 5
                    and str(record.get("source", "")).startswith("ki:"))
        if accepted:
            from server import live_training
            accepted = live_training.submit(record)
            player.records_sent = sent + 1
        player.send({"type": "match_saved", "ok": bool(accepted)})

    def _kick(self, player: Player, message: dict) -> None:
        """Der Ersteller entfernt jemanden: im Turnier vor dem Start, im Duell nach dem Kampf.
        Der Name kommt auf eine Sperrliste, damit er nicht sofort wieder beitritt."""
        room = player.room
        if isinstance(room, Tournament):
            if room.host is not player or room.state != "waiting":
                return
            name = message.get("name")
            target = next((e.player for e in room.entrants
                           if e.name == name and e.player not in (None, player)), None)
            if target is None:
                return
            room.banned.add(target.name)
            target.send({"type": "kicked"})
            room.leave(target)                # Platz wird frei, alle bekommen den neuen Stand
            log(f"Turnier {room.code}: {target.name} wurde entfernt")
        elif isinstance(room, Party):
            guest = room.players[1]
            if room.players[0] is not player or guest is None:
                return
            if room.match is not None and not room.match.finished:
                return                        # nicht mitten im Kampf
            room.banned.add(guest.name)
            guest.room = guest.match = None
            guest.send({"type": "kicked"})
            room.players[1] = None
            room.match, player.match = None, None
            room.rematch = [False, False]
            room.created = time.monotonic()   # die Party wartet wieder auf einen Mitspieler
            player.send({"type": "party", "code": room.code, "role": 0, "mode": "duel",
                         "public": room.public, "color": player.color, "powerups": room.powerups})
            log(f"Party {room.code}: {guest.name} wurde entfernt, warte auf neuen Mitspieler")

    def disconnect(self, player: Player) -> None:
        """Ein Spieler verlässt seine Party / sein Turnier (oder die Verbindung ist weg)."""
        stop_watching(player)
        room = player.room
        if isinstance(room, Tournament):
            room.leave(player)
            if not room.connected:
                self.tournaments.pop(room.code, None)
                log(f"Turnier {room.code} aufgelöst")
        elif isinstance(room, Party):
            player.room = player.match = None
            other = room.players[1 - player.role]
            if other is not None:
                other.room = other.match = None
                other.send({"type": "opponent_left"})
            if self.parties.pop(room.code, None) is not None:
                log(f"Party {room.code} aufgelöst ({len(self.parties)} aktiv)")

    def drop(self, player: Player) -> None:
        """Die Verbindung eines Spielers ist ganz weg."""
        self.disconnect(player)
        self.connected.discard(player)

    # ------------------------------------------------------------------ Takt
    def tick_all(self) -> None:
        now = time.monotonic()
        self.sample(now)
        for party in list(self.parties.values()):
            if party.full:
                party.tick(self)
            elif now - party.created > config.MULTIPLAYER_WAIT_SECONDS:
                party.players[0].send({"type": "error", "message": "Niemand ist beigetreten"})
                self.disconnect(party.players[0])
        for tournament in list(self.tournaments.values()):
            tournament.tick(self)
            expired = (tournament.state == "waiting"
                       and now - tournament.created > config.MULTIPLAYER_WAIT_SECONDS) or (
                tournament.state == "finished"
                and now - tournament.finished_at > config.TOURNAMENT_KEEP_SECONDS)
            if expired:
                for player in tournament.connected:
                    player.send({"type": "error", "message": "Das Turnier wurde geschlossen"})
                    self.disconnect(player)
                self.tournaments.pop(tournament.code, None)

    # ------------------------------------------------------------- Statistik
    def live_stats(self) -> dict:
        """Zahlen für die Webseite des Servers."""
        duels = list(self.parties.values())
        tournaments = list(self.tournaments.values())
        running = sum(1 for p in duels if p.match and not p.match.finished)
        running += sum(1 for t in tournaments if t.state == "running" and t.rounds
                       for f in t.rounds[t.round_index] if f.match and not f.decided)
        return {
            "game": netplay.GAME_ID, "version": netplay.PROTOCOL_VERSION,
            "players_online": len(self.connected),
            "peak_players": self.stats["peak_players"],
            "duels": len(duels),
            "tournaments": len(tournaments),
            "tournaments_running": sum(t.state == "running" for t in tournaments),
            "matches_running": running,
            "matches_played": self.stats["matches_played"],
            "knockouts": self.stats["knockouts"],
            "tournaments_finished": self.stats["tournaments_finished"],
            "uptime_seconds": int(time.monotonic() - self.started),
            "public_rooms": self.public_rooms(),
            "live_matches": self.live_matches(),
            "live_tournaments": [self._tournament_view(t) for t in tournaments if t.state != "waiting"],
            "history": self.history,
            "tournament_history": self.tournament_history,
            "timeline": self.timeline,
            "champion": self._champion(),
            "server_timing": self.timing.last,
            "outcomes": self.outcomes,
            "leaders": self.leaders(),
        }

    def _champion(self) -> dict:
        from server import live_training
        info = live_training.champion_info()
        return {key: info.get(key) for key in ("version", "learned", "strength", "sources", "waiting",
                                               "updated")} | {"training": self.training}

    def live_matches(self) -> list[dict]:
        """Alle Kämpfe, die gerade laufen (Duelle und Turnierkämpfe)."""
        matches = [p.match for p in self.parties.values() if p.match and not p.match.finished]
        for tournament in self.tournaments.values():
            if tournament.state == "running" and tournament.rounds:
                matches += [f.match for f in tournament.rounds[tournament.round_index]
                            if f.match is not None and not f.decided and not f.match.finished]
        return [match.live_view() for match in matches]

    @staticmethod
    def _tournament_view(tournament: "Tournament") -> dict:
        view = tournament.snapshot()
        view.pop("type", None)
        return view
