"""Tests: Power-ups im Mehrspieler – Kampf anhalten, Minispiel-Duelle, Wirkung der Power-ups."""

import random

import pytest

from server.multiplayer_rooms import PartyManager, Player
from server.powerups import PowerupDirector
from shared import config, powerups as rules
from shared.actions import Action
from shared.engine import Engine, MatchPhase
from tests.conftest import make_engine, run
from tests.test_multiplayer import server_address  # noqa: F401  (Fixture: echter Server)

TPS = config.TICKS_PER_SECOND


class FakePlayer(Player):
    def __init__(self):
        self.sent = []
        super().__init__(self.sent.append)

    def last(self, kind):
        return next((m for m in reversed(self.sent) if m.get("type") == kind), None)

    def all(self, kind):
        return [m for m in self.sent if m.get("type") == kind]


def duel(powerups=True):
    manager = PartyManager(seed=1)
    host, guest = FakePlayer(), FakePlayer()
    manager.handle(host, {"type": "create", "name": "HOST", "powerups": powerups})
    code = host.last("party")["code"]
    assert host.last("party")["powerups"] is powerups
    manager.handle(guest, {"type": "join", "code": code, "name": "GAST"})
    party = manager.parties[code]
    return manager, party, host, guest


def until_challenge(party, limit=60 * TPS):
    for _ in range(limit):
        party.match.tick()
        if party.match.powerups.challenge is not None:
            return party.match.powerups.challenge
    raise AssertionError("kein Minispiel")


# ------------------------------------------------------------------ Engine-Haken
def test_engine_hooks_are_neutral_by_default():
    a, b = make_engine(), make_engine()
    b.damage_factor, b.shield = [1.0, 1.0], [0.0, 0.0]
    for engine in (a, b):
        run(engine, Action.JAB, ticks=40)
    assert a.fighters[1].hp == b.fighters[1].hp < config.MAX_HP


def test_power_and_shield_change_the_damage():
    normal, strong, shielded = make_engine(), make_engine(), make_engine()
    strong.damage_factor[0] = 1.5
    shielded.shield[1] = 1000.0
    for engine in (normal, strong, shielded):
        run(engine, Action.JAB, ticks=40)
    lost = config.MAX_HP - normal.fighters[1].hp
    assert config.MAX_HP - strong.fighters[1].hp == pytest.approx(lost * 1.5)
    assert shielded.fighters[1].hp == config.MAX_HP and shielded.shield[1] == pytest.approx(1000 - lost)


# ------------------------------------------------------------------ Ablauf
def test_the_fight_pauses_for_a_minigame_and_continues():
    manager, party, host, guest = duel()
    assert host.last("start")["powerups"] is True
    challenge = until_challenge(party)
    engine = party.match.engine
    assert engine.phase is MatchPhase.FIGHTING
    message = host.last("challenge")
    assert message == guest.last("challenge") and message["prize"] in rules.POWERUPS
    if challenge.kind == "mathe":
        assert "answer" not in message and challenge.answer not in message.values()
    frozen = (engine.tick_count, engine.round_ticks_left)
    for _ in range(3 * TPS):
        party.match.tick()
    assert (engine.tick_count, engine.round_ticks_left) == frozen         # Uhr steht
    for _ in range((rules.SECONDS[challenge.kind] + 4) * TPS):
        party.match.tick()
    over = host.last("challenge_over")
    if challenge.kind != "tictactoe":                                     # (Zufallszüge können gewinnen)
        assert over["winner"] is None and over["reason"] == "ZEIT IST UM"   # niemand: Zeit um
    assert engine.tick_count > frozen[0]                                  # weiter geht's


def test_first_correct_answer_wins_the_powerup():
    manager, party, host, guest = duel()
    director = party.match.powerups
    until_challenge(party)
    director.challenge = None
    challenge = director.start("mathe", "heilung")
    party.match.engine.fighters[1].hp = 50.0
    number = challenge.number
    manager.handle(guest, {"type": "answer", "id": number, "text": "999999"})
    assert guest.last("challenge_wrong")
    manager.handle(guest, {"type": "answer", "id": number, "text": challenge.answer})   # noch gesperrt
    assert director.challenge is challenge
    for _ in range(TPS):
        party.match.tick()
    manager.handle(host, {"type": "answer", "id": number, "text": challenge.answer})
    assert host.last("challenge_over")["winner"] == 0 and director.challenge is None
    manager.handle(guest, {"type": "answer", "id": number, "text": challenge.answer})   # zu spät
    assert party.match.engine.fighters[1].hp == 50.0 and director.won == [["heilung"], []]


def test_typing_ignores_case_and_spaces():
    manager, party, host, guest = duel()
    director = party.match.powerups
    challenge = director.start("tippen", "ausdauer")
    party.match.engine.fighters[1].stamina = 3.0
    manager.handle(guest, {"type": "answer", "id": challenge.number, "text": "  " + challenge.answer.lower()})
    assert guest.last("challenge_over")["winner"] == 1
    assert party.match.engine.fighters[1].stamina == config.MAX_STAMINA


def test_tictactoe_against_each_other():
    manager, party, host, guest = duel()
    director = party.match.powerups
    challenge = director.start("tictactoe", "kraft")
    challenge.turn = 0
    players = (host, guest)
    for role, cell in ((0, 0), (1, 3), (0, 1), (1, 4)):
        manager.handle(players[1 - role], {"type": "answer", "id": challenge.number, "cell": 8})  # nicht dran
        manager.handle(players[role], {"type": "answer", "id": challenge.number, "cell": cell})
    assert host.last("challenge_update")["board"] == "XX.OO...."
    manager.handle(host, {"type": "answer", "id": challenge.number, "cell": 2})                  # Reihe!
    over = guest.last("challenge_over")
    assert over["winner"] == 0 and over["board"] == "XXXOO...."
    engine = party.match.engine
    assert engine.damage_factor[0] == config.POWERUP_POWER_FACTOR
    assert party.match.powerups.buffs()[0] == {"kraft": config.POWERUP_POWER_SECONDS}


def test_tictactoe_moves_for_a_sleeping_player():
    manager, party, host, guest = duel()
    director = party.match.powerups
    challenge = director.start("tictactoe", "schild")
    for _ in range(rules.TURN_SECONDS * TPS + 1):
        party.match.tick()
    assert challenge.board.count(rules.EMPTY) == 8


def test_tictactoe_draw_gives_nothing():
    manager, party, host, guest = duel()
    director = party.match.powerups
    challenge = director.start("tictactoe", "schild")
    challenge.turn = 0
    players = (host, guest)
    role = 0
    for cell in (0, 1, 2, 4, 3, 5, 7, 6, 8):            # X O X / X O O / O X X
        manager.handle(players[role], {"type": "answer", "id": challenge.number, "cell": cell})
        role = 1 - role
    over = host.last("challenge_over")
    assert over["winner"] is None and over["reason"] == "UNENTSCHIEDEN"


def test_power_and_shield_run_out_in_fight_time():
    manager, party, host, guest = duel()
    director = party.match.powerups
    engine = party.match.engine
    director.give(0, "kraft")
    director.give(1, "schild")
    director.next_at = 10 ** 9                          # kein weiteres Minispiel
    for _ in range(int((config.POWERUP_SHIELD_SECONDS + 5) * TPS)):
        party.match.tick()
    assert engine.damage_factor == [1.0, 1.0] and engine.shield == [0.0, 0.0]
    assert director.buffs() == [{}, {}]


def test_snapshots_carry_the_buffs():
    manager, party, host, guest = duel()
    director = party.match.powerups
    director.give(1, "schild")
    director.next_at = 10 ** 9
    for _ in range(4):
        party.match.tick()
    assert host.last("state")["pu"][1]["schild"] == config.POWERUP_SHIELD_HP


def test_without_the_option_nothing_happens():
    manager, party, host, guest = duel(powerups=False)
    assert party.match.powerups is None
    for _ in range(40 * TPS):
        party.match.tick()
    assert not host.all("challenge") and "pu" not in host.last("state")


def test_powerup_fights_are_not_used_for_training(monkeypatch):
    from server import live_training
    submitted = []
    monkeypatch.setattr(live_training, "submit", submitted.append)
    manager, party, host, guest = duel()
    manager.training = True
    engine = party.match.engine
    engine.phase, engine.winner, engine.result_reason = MatchPhase.MATCH_OVER, 0, "KO"
    manager.remember(party.match)
    assert submitted == []


def test_tournament_option_reaches_the_matches():
    manager = PartyManager(seed=2)
    players = [FakePlayer() for _ in range(4)]
    manager.handle(players[0], {"type": "create", "name": "P0", "mode": "tournament", "size": 4,
                                "powerups": True})
    code = players[0].last("tournament")["code"]
    assert players[0].last("tournament")["powerups"] is True
    for index, player in enumerate(players[1:], 1):
        manager.handle(player, {"type": "join", "code": code, "name": f"P{index}"})
    tournament = manager.tournaments[code]
    matches = [f.match for f in tournament.rounds[0] if f.match]
    assert matches and all(m.powerups is not None for m in matches)
    assert players[0].last("start")["powerups"] is True


def test_spectators_see_the_minigame():
    manager, party, host, guest = duel()
    watcher = FakePlayer()
    party.match.spectators.append(watcher)
    watcher.watching = party.match
    party.match.powerups.start("mathe", "kraft")
    assert watcher.last("challenge")
    manager.handle(watcher, {"type": "answer", "id": 1, "text": "1"})   # Zuschauer spielen nicht mit
    assert party.match.powerups.challenge is not None


def test_math_tasks_are_solvable():
    rng = random.Random(4)
    for _ in range(200):
        question, answer = rules.math_task(rng)
        a, op, b = question.split()
        assert str(eval(f"{a}{'*' if op == 'x' else op}{b}")) == answer and int(answer) > 0
    assert rules.ttt_winner("XXX......") == "X" and rules.ttt_winner("XOXXOOOXX") == "draw"
    assert rules.ttt_winner("XO.......") is None and rules.ttt_line("..O.O.O..") == (2, 4, 6)


# ------------------------------------------------------------------ im Spiel
@pytest.fixture
def app(monkeypatch):
    import os
    import pygame
    from client.app import App
    monkeypatch.setitem(os.environ, "SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((320, 180))
    return App()


def online_pair(app, manager, code, host, guest):
    """Zwei Spiel-Szenen, die direkt am PartyManager hängen (wie über das Netz)."""
    from client.scenes.online_scenes import OnlineFightScene
    from tests.test_locker import ServerClient
    scenes = []
    for role, player in enumerate((host, guest)):
        client = ServerClient(manager)
        client.player = player                       # die Szene spricht als dieser Spieler
        player.send = client.inbox.append
        scenes.append(OnlineFightScene(app, client, role, code, opponent="X"))
    return scenes


def typing_key(scene, char="", key=None):
    import pygame
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key or pygame.K_UNKNOWN, unicode=char, mod=0))


def test_the_game_shows_the_minigame_and_sends_the_answer(app):
    import pygame
    from tests.test_online_ui import render
    manager, party, host, guest = duel()
    left, right = online_pair(app, manager, party.code, host, guest)
    challenge = party.match.powerups.start("mathe", "kraft")
    for scene in (left, right):
        scene.update()
        assert scene.minigame is not None and scene.playing_minigame
        assert scene.captures_keys and scene.mouse_enabled
    render(left, ticks=2)
    typing_key(left, "9")
    typing_key(left, "9")
    typing_key(left, key=pygame.K_RETURN)
    left.update()
    assert left.minigame.wrong_ticks and left.minigame.typed == ""
    for char in challenge.answer:
        typing_key(right, char)
    typing_key(right, "x")                               # Buchstaben zählen bei MATHE nicht
    typing_key(right, key=pygame.K_RETURN)
    right.update()
    assert right.minigame.result["winner"] == 1 and not right.playing_minigame
    render(right, ticks=2)
    for _ in range(int(config.POWERUP_RESULT_SECONDS * TPS) + 4):
        party.match.tick()
    left.update()
    right.update()
    assert left.minigame is None and right.buffs[1] == {"kraft": config.POWERUP_POWER_SECONDS}
    render(right)


def test_typing_minigame_colors_and_keys(app):
    import pygame
    from tests.test_online_ui import render
    manager, party, host, guest = duel()
    left, right = online_pair(app, manager, party.code, host, guest)
    challenge = party.match.powerups.start("tippen", "schild")
    left.update()
    typing_key(left, challenge.answer[:3].lower())
    typing_key(left, "!")
    assert left.minigame.typed == challenge.answer[:3]
    typing_key(left, "m")                                # "M" wäre sonst "Ton aus" – hier: Buchstabe
    render(left, ticks=2)
    typing_key(left, key=pygame.K_BACKSPACE)
    typing_key(left, challenge.answer[3:])
    typing_key(left, key=pygame.K_RETURN)
    left.update()
    assert left.minigame.result["winner"] == 0


def test_tictactoe_in_the_game(app):
    import pygame
    from client import mouse
    from tests.test_online_ui import render
    manager, party, host, guest = duel()
    left, right = online_pair(app, manager, party.code, host, guest)
    challenge = party.match.powerups.start("tictactoe", "heilung")
    challenge.turn = 0
    left.update(), right.update()
    left.minigame.turn = right.minigame.turn = 0
    typing_key(right, key=pygame.K_5)                     # nicht dran: nichts passiert
    assert challenge.board == rules.EMPTY * 9
    typing_key(left, key=pygame.K_5)                      # Mitte
    assert challenge.board[4] == "X"
    right.update()
    assert right.minigame.my_turn and right.minigame.board[4] == "X"
    mouse.begin_frame(right)
    render(right, ticks=1)
    spots = [s for s in mouse.spots() if s.action is not None]
    assert len(spots) == 8                                # alle freien Felder anklickbar
    spots[0].action()
    assert challenge.board[0] == "O"
    left.update()
    typing_key(left, key=pygame.K_RIGHT)
    typing_key(left, key=pygame.K_RETURN)                 # Cursor 4 -> 5
    assert challenge.board[5] == "X"


def test_spectators_only_watch_the_minigame(app):
    import pygame
    from client.scenes.minigame import MinigameOverlay
    from tests.test_online_ui import render
    sent = []
    overlay = MinigameOverlay({"type": "challenge", "id": 1, "kind": "mathe", "prize": "kraft",
                               "question": "3 x 4", "seconds": 12}, None, sent.append)
    overlay.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_1, unicode="1"))
    overlay.handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode=""))
    assert sent == [] and overlay.typed == ""
    ui = pygame.Surface((640, 360), pygame.SRCALPHA)
    overlay.draw(ui, app.font, ("A", "B"), ((255, 0, 0), (0, 0, 255)))
    overlay.on_message({"type": "challenge_over", "id": 1, "winner": None, "reason": "ZEIT IST UM",
                        "prize": "kraft", "answer": "12", "seconds": 0.1})
    overlay.draw(ui, app.font, ("A", "B"), ((255, 0, 0), (0, 0, 255)))
    for _ in range(10):
        overlay.update()
    assert overlay.finished


def test_buffs_are_drawn_under_the_bars(app):
    import pygame
    from client.scenes.minigame import draw_buffs
    ui = pygame.Surface((640, 360), pygame.SRCALPHA)
    draw_buffs(ui, app.font, [{"kraft": 2, "schild": 15}, {"schild": 3}], tick=11)
    draw_buffs(ui, app.font, [{}, {}], tick=0)
    draw_buffs(ui, app.font, [], tick=0)
    assert ui.get_bounding_rect().width > 0


# ------------------------------------------------------------------ echter Server
@pytest.mark.parametrize("kind", list(rules.GAMES))
def test_end_to_end_over_the_network(server_address, monkeypatch, kind):
    """Zwei echte Verbindungen: Konto anlegen, Party mit Power-ups, Minispiel lösen, Power-up wirkt."""
    from client.multiplayer import MultiplayerClient
    from tests.test_multiplayer import wait_for_message
    monkeypatch.setattr(config, "POWERUP_FIRST_SECONDS", 1)
    monkeypatch.setattr(rules, "GAMES", {kind: rules.GAMES[kind]})     # genau dieses Minispiel
    host, guest = MultiplayerClient(server_address), MultiplayerClient(server_address)
    try:
        host.send({"type": "register", "name": f"HOST {kind[:4]}"})
        assert wait_for_message(host, "account")["token"]
        host.send({"type": "create", "name": "egal", "powerups": True})
        code = wait_for_message(host, "party")["code"]
        guest.send({"type": "join", "code": code, "name": "NETZ GAST"})
        start = wait_for_message(host, "start")
        assert start["powerups"] is True and start["opponent"] == "NETZ GAST"
        challenge = wait_for_message(guest, "challenge", seconds=15)
        assert challenge["kind"] == kind
        if challenge["kind"] == "tictactoe":
            board, turn = challenge["board"], challenge["turn"]
            clients = (host, guest)
            for cell in (0, 3, 1, 4, 2, 5, 6):      # wer anfängt, gewinnt mit der oberen Reihe
                clients[turn].send({"type": "answer", "id": challenge["id"], "cell": cell})
                message = wait_for_message(guest, "challenge_update", seconds=3) if cell != 2 else None
                if message is None:
                    break
                turn = message["turn"]
            winner = challenge["turn"]
        else:
            assert "answer" not in challenge
            if challenge["kind"] == "mathe":
                a, op, b = challenge["question"].split()
                answer = str(eval(f"{a}{'*' if op == 'x' else op}{b}"))
            else:
                answer = challenge["question"]
            guest.send({"type": "answer", "id": challenge["id"], "text": answer})
            winner = 1
        over = wait_for_message(host, "challenge_over", seconds=5)
        assert over["winner"] == winner and over["prize"] in rules.POWERUPS
        state = wait_for_message(host, "state", seconds=6)
        assert "pu" in state
    finally:
        host.close()
        guest.close()
