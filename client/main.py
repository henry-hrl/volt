"""Einstiegspunkt des Spiels.

Starten (im Projektordner):   python -m client.main
Smoke-Test (KI gegen KI):     python -m client.main --smoke

Die Hauptschleife trennt LOGIK und GRAFIK:
  * Die Logik läuft mit festen 60 Ticks pro Sekunde ("fixed timestep").
    Auch wenn der PC kurz ruckelt, läuft das Spiel gleich schnell.
  * Gezeichnet wird auf zwei kleine Ebenen, die pixelgenau (ohne Weichzeichnen)
    auf das 1280x720-Fenster hochskaliert werden -> Retro-Look:
      - Spielwelt 320x180 (4-fach vergrößert): Ring, Boxer, Funken
      - UI-Ebene  640x360 (2-fach vergrößert): HUD, Texte, Menüs
"""

from __future__ import annotations

import argparse
import sys
import time

import pygame

from client import audio, mouse
from client.app import App
from client.render import palette as pal
from shared import config

MAX_TICKS_PER_FRAME = 5  # Schutz, falls der PC lange hängt: nicht unendlich nachholen
START_SCENES = ("title", "fight", "stats", "settings", "multiplayer", "tutorial")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=config.GAME_TITLE)
    parser.add_argument("--smoke", action="store_true",
                        help="Automatischer Test: Bot gegen Bot, beendet sich selbst")
    parser.add_argument("--seconds", type=float, default=5.0, help="Dauer des Smoke-Tests")
    parser.add_argument("--speed", type=int, default=6, help="Logik-Ticks pro Bild im Smoke-Test")
    parser.add_argument("--scene", default="title", choices=START_SCENES,
                        help="Mit welchem Bildschirm das Spiel startet")
    parser.add_argument("--difficulty", default="profi", choices=list(config.DIFFICULTIES))
    parser.add_argument("--screenshot", help="Am Ende ein Bildschirmfoto in diese Datei speichern")
    parser.add_argument("--offline", action="store_true", help="KI-Server nicht benutzen")
    parser.add_argument("--server", action="store_true",
                        help="Im Smoke-Test trotzdem den KI-Server benutzen")
    return parser.parse_args(argv)


def window_icon() -> pygame.Surface:
    """Kleiner roter Boxhandschuh als Fenster-Symbol."""
    icon = pygame.Surface((32, 32), pygame.SRCALPHA)
    pygame.draw.circle(icon, pal.BLACK, (16, 14), 12)
    pygame.draw.circle(icon, pal.RED, (16, 14), 10)
    pygame.draw.rect(icon, pal.BLACK, (8, 22, 16, 9))
    pygame.draw.rect(icon, pal.WHITE, (10, 23, 12, 6))
    pygame.draw.circle(icon, pal.WHITE, (12, 9), 2)
    return icon


def create_window() -> pygame.Surface:
    size = (config.INTERNAL_WIDTH * config.WINDOW_SCALE, config.INTERNAL_HEIGHT * config.WINDOW_SCALE)
    pygame.display.set_caption(config.GAME_TITLE)
    pygame.display.set_icon(window_icon())
    if pygame.display.get_driver() == "dummy":
        return pygame.display.set_mode(size)
    return pygame.display.set_mode(size, pygame.SCALED)  # SCALED: Vollbild per F11


def _tutorial(app: App):
    from client.scenes.tutorial_scene import TutorialScene
    return TutorialScene(app)


def first_scene(app: App, args: argparse.Namespace):
    from client.scenes.fight_scene import FightScene, make_smoke_scene
    from client.scenes.menus import TitleScene
    from client.scenes.online_scenes import MultiplayerMenuScene
    from client.scenes.settings_scene import SettingsScene
    from client.scenes.stats_scene import StatsScene
    if args.smoke:
        return make_smoke_scene(app)
    if args.scene == "title" and not app.settings.tutorial_done:
        from client.scenes.tutorial_scene import TutorialScene
        return TutorialScene(app)        # allererster Start: erst die Steuerung kennenlernen
    return {"title": TitleScene, "fight": FightScene, "settings": SettingsScene,
            "multiplayer": MultiplayerMenuScene, "tutorial": _tutorial,
            "stats": StatsScene}[args.scene](app)


def compose(screen: pygame.Surface, world: pygame.Surface, ui: pygame.Surface, offset) -> None:
    """Setzt Spielwelt und UI-Ebene vergrößert im Fenster zusammen."""
    screen.fill(pal.BLACK)
    scale = config.WINDOW_SCALE
    screen.blit(pygame.transform.scale(world, screen.get_size()), (offset[0] * scale, offset[1] * scale))
    screen.blit(pygame.transform.scale(ui, screen.get_size()), (0, 0))


def run(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    from client import userdata
    userdata.prepare()          # EXE: mitgelieferte Modelle in den Benutzerordner kopieren
    pygame.init()
    screen = create_window()
    world = pygame.Surface((config.INTERNAL_WIDTH, config.INTERNAL_HEIGHT))
    ui = pygame.Surface((config.INTERNAL_WIDTH * config.UI_SCALE,
                         config.INTERNAL_HEIGHT * config.UI_SCALE), pygame.SRCALPHA)
    app = App(smoke=args.smoke)
    app.audio = audio.init()
    app.difficulty = args.difficulty
    # Lokalen KI-Server nur aus dem Quellcode suchen (start_server.bat) – die EXE hat keinen
    app.use_server = not args.offline and not config.FROZEN and (args.server or not args.smoke)
    app.share_matches = not args.smoke and not args.offline   # Kämpfe fürs Champion-Training
    if not args.smoke and not args.offline:
        from client.updater import UpdateCheck
        app.update_check = UpdateCheck()     # fragt im Hintergrund nach einer neueren Version
        if config.FROZEN:                    # EXE: neuesten Champion vom Server holen
            from client.champion_sync import ChampionSync
            app.champion_sync = ChampionSync()
    scene = first_scene(app, args)
    app.audio.set_music(scene.music)

    clock = pygame.time.Clock()
    tick_seconds = 1.0 / config.TICKS_PER_SECOND
    accumulator = 0.0
    started = time.perf_counter()
    running = True

    while running:
        accumulator += clock.tick(60) / 1000.0
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type in mouse.MOUSE_EVENTS:
                # Maus -> dieselben Tastendrücke wie mit der Tastatur (siehe client/mouse.py)
                if scene.mouse_enabled:
                    for key_event in mouse.translate(event, scene, screen.get_size()):
                        scene.handle_event(key_event)
            elif getattr(scene, "captures_keys", False):
                scene.handle_event(event)   # z. B. Tastenbelegung: jede Taste geht an die Szene
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_F11:
                pygame.display.toggle_fullscreen()
            elif event.type == pygame.KEYDOWN and event.key == pygame.key.key_code(config.CONTROLS["MUTE"]):
                app.audio.toggle_mute()
            else:
                scene.handle_event(event)

        # Logik in festen Schritten
        steps = args.speed if args.smoke else 0
        if not args.smoke:
            while accumulator >= tick_seconds and steps < MAX_TICKS_PER_FRAME:
                accumulator -= tick_seconds
                steps += 1
            accumulator = min(accumulator, tick_seconds)
        for _ in range(steps):
            scene.update()
            if scene.next_scene is not None:
                scene = scene.next_scene
                app.audio.set_music(scene.music)
        if scene.quit_requested:
            running = False

        # Zeichnen: klein zeichnen, groß skalieren
        ui.fill((0, 0, 0, 0))
        mouse.begin_frame(scene)           # die Szene meldet beim Zeichnen ihre Klickflächen an
        pygame.mouse.set_visible(scene.mouse_enabled)
        scene.draw_world(world)
        scene.draw_ui(ui)
        compose(screen, world, ui, scene.world_offset())
        scene.draw_screen(screen)   # Extras in voller Auflösung (z. B. die DEBUG-Ansicht)
        pygame.display.flip()

        if scene.next_scene is not None:   # Szenenwechsel durch Tastendruck
            scene = scene.next_scene
            app.audio.set_music(scene.music)
        if args.smoke and time.perf_counter() - started >= args.seconds:
            running = False

    if args.screenshot:
        pygame.image.save(screen, args.screenshot)
    if args.smoke:
        _print_smoke_summary(app, scene)
    pygame.quit()
    return 0


def _print_smoke_summary(app: App, scene) -> None:
    engine = getattr(scene, "engine", None) or app.last_engine
    left, right = engine.fighters
    print(f"Smoke-Test OK: Szene {type(scene).__name__}, {engine.tick_count} Ticks, "
          f"Runde {engine.round}, Phase {engine.phase.value}, HP {left.hp:.0f} / {right.hp:.0f}, "
          f"Treffer {left.stats.punches_landed} / {right.stats.punches_landed}")


if __name__ == "__main__":
    sys.exit(run())
