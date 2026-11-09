"""Einstiegspunkt des Spiels.

Starten (im Projektordner):   python -m client.main
Smoke-Test (KI gegen KI):     python -m client.main --smoke

Die Hauptschleife trennt LOGIK und GRAFIK:
  * Die Logik läuft mit festen 60 Ticks pro Sekunde ("fixed timestep").
    Auch wenn der PC kurz ruckelt, läuft das Spiel gleich schnell.
  * Gezeichnet wird zuerst auf eine kleine 320x180-Fläche, die dann
    pixelgenau (ohne Weichzeichnen) auf 1280x720 hochskaliert wird -> Retro-Look.
"""

from __future__ import annotations

import argparse
import sys
import time

import pygame

from client.render.hud import Hud
from client.scenes.fight_scene import FightScene, make_smoke_scene
from shared import config

MAX_TICKS_PER_FRAME = 5  # Schutz, falls der PC lange hängt: nicht unendlich nachholen


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=config.GAME_TITLE)
    parser.add_argument("--smoke", action="store_true",
                        help="Automatischer Test: Bot gegen Bot, beendet sich selbst")
    parser.add_argument("--seconds", type=float, default=5.0, help="Dauer des Smoke-Tests")
    parser.add_argument("--speed", type=int, default=6, help="Logik-Ticks pro Bild im Smoke-Test")
    parser.add_argument("--bot", default="aggressiv", choices=["zufall", "aggressiv", "defensiv"],
                        help="Gegner-Typ")
    parser.add_argument("--screenshot", help="Am Ende ein Bildschirmfoto in diese Datei speichern")
    return parser.parse_args(argv)


def create_window() -> pygame.Surface:
    size = (config.INTERNAL_WIDTH * config.WINDOW_SCALE, config.INTERNAL_HEIGHT * config.WINDOW_SCALE)
    pygame.display.set_caption(config.GAME_TITLE)
    try:
        # SCALED: Vollbild per F11 skaliert sauber mit
        return pygame.display.set_mode(size, pygame.SCALED)
    except pygame.error:
        return pygame.display.set_mode(size)


def run(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    pygame.init()
    screen = create_window()
    world = pygame.Surface((config.INTERNAL_WIDTH, config.INTERNAL_HEIGHT))
    hud = Hud(config.WINDOW_SCALE)
    scene = make_smoke_scene(hud) if args.smoke else FightScene(hud, bot_name=args.bot)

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
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_F11:
                pygame.display.toggle_fullscreen()
            else:
                scene.handle_event(event)

        # Logik in festen Schritten
        if args.smoke:
            for _ in range(args.speed):
                scene.update()
        else:
            steps = 0
            while accumulator >= tick_seconds and steps < MAX_TICKS_PER_FRAME:
                scene.update()
                accumulator -= tick_seconds
                steps += 1
            accumulator = min(accumulator, tick_seconds)

        # Zeichnen: klein zeichnen, groß skalieren, dann scharfe Texte darüber
        scene.draw_world(world)
        pygame.transform.scale(world, screen.get_size(), screen)
        scene.draw_overlay(screen)
        pygame.display.flip()

        if scene.next_scene is not None:
            scene = scene.next_scene
        if scene.quit_requested:
            running = False
        if args.smoke and time.perf_counter() - started >= args.seconds:
            running = False

    if args.screenshot:
        pygame.image.save(screen, args.screenshot)
    if args.smoke:
        _print_smoke_summary(scene)
    pygame.quit()
    return 0


def _print_smoke_summary(scene: FightScene) -> None:
    engine = scene.engine
    left, right = engine.fighters
    print(f"Smoke-Test OK: {engine.tick_count} Ticks, Runde {engine.round}, "
          f"Phase {engine.phase.value}, HP {left.hp:.0f} / {right.hp:.0f}, "
          f"Treffer {left.stats.punches_landed} / {right.stats.punches_landed}")


if __name__ == "__main__":
    sys.exit(run())
