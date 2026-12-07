"""Pixel-Sprites der Boxer, komplett per Code gezeichnet.

Idee: Jede Animationsphase ist eine "Pose" (wo sind die Handschuhe, wie weit lehnt
der Oberkörper nach vorn, wie tief geht der Boxer in die Knie ...). Eine Zeichenfunktion
malt aus der Pose Pixel für Pixel einen Boxer auf eine kleine Fläche (97x72 Pixel).
Weil wir in der winzigen Originalauflösung zeichnen, entsteht automatisch Pixel-Look.

Austauschbar: Liegt eine PNG-Datei unter client/assets/sprites/<skin>/<frame>.png,
wird sie statt der gezeichneten Pose benutzt (gleiche Größe, Boxer schaut nach rechts,
Füße unten in der Mitte). So kann man die Grafik später ersetzen, ohne Code zu ändern.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import pygame

from client.render import palette as pal
from shared.fighter import FighterState

SPRITE_WIDTH = 97
SPRITE_HEIGHT = 72
ANCHOR_X = 48          # Fußmitte (Ankerpunkt) innerhalb der Sprite-Fläche
ANCHOR_Y = 70
DEFAULT_ASSET_DIR = Path(__file__).resolve().parent.parent / "assets" / "sprites"


@dataclass(frozen=True)
class Pose:
    """Beschreibt eine Körperhaltung. Alle Werte in Pixeln, Boxer schaut nach rechts.

    lean    : Oberkörper nach vorn (+) oder hinten (-)
    crouch  : wie tief der Boxer in die Knie geht (+ = tiefer)
    head_x  : Kopf zusätzlich verschieben (z. B. nach hinten bei Treffern)
    front   : vorderer Handschuh relativ zur vorderen Schulter (x, y)
    back    : hinterer Handschuh relativ zur hinteren Schulter (x, y)
    stance  : x-Position von hinterem und vorderem Fuß
    back_arm_front : hinterer Arm wird VOR dem Körper gezeichnet (Haken, Uppercut)
    """

    lean: int = 1
    crouch: int = 0
    head_x: int = 0
    front: tuple[int, int] = (9, -3)
    back: tuple[int, int] = (12, 0)
    stance: tuple[int, int] = (-7, 7)
    back_arm_front: bool = False


POSES = {
    "idle_0": Pose(),
    "idle_1": Pose(crouch=1, front=(9, -2), back=(12, 1)),
    "walk_0": Pose(lean=2, stance=(-9, 5)),
    "walk_1": Pose(lean=2, crouch=1, stance=(-5, 9)),
    "block": Pose(lean=-1, front=(7, -9), back=(10, -6)),
    "duck": Pose(lean=7, crouch=12, front=(8, -4), back=(11, -1), stance=(-9, 8)),
    "jab_startup": Pose(lean=0, front=(5, -1)),
    "jab_active": Pose(lean=4, front=(29, -2), stance=(-9, 8)),
    "jab_recovery": Pose(lean=2, front=(17, -2)),
    "hook_startup": Pose(lean=-2, back=(-6, -3)),
    "hook_active": Pose(lean=5, front=(6, 2), back=(31, -4), back_arm_front=True, stance=(-9, 8)),
    "hook_recovery": Pose(lean=3, front=(7, 0), back=(18, -2), back_arm_front=True),
    "uppercut_startup": Pose(lean=2, crouch=6, back=(8, 14), stance=(-9, 8)),
    "uppercut_active": Pose(lean=4, crouch=-2, back=(22, -16), back_arm_front=True),
    "uppercut_recovery": Pose(lean=3, back=(15, -8), back_arm_front=True),
    "hit": Pose(lean=-6, crouch=2, head_x=-3, front=(5, 7), back=(3, 9), stance=(-8, 6)),
}
ALL_FRAMES = tuple(POSES) + ("ko",)


@dataclass(frozen=True)
class Skin:
    """Farben (und Kopfform) eines Boxers."""

    name: str
    body: tuple
    body_shade: tuple
    trunks: tuple
    trunks_shade: tuple
    gloves: tuple
    gloves_shade: tuple
    shoes: tuple
    eye: tuple
    hair: tuple | None = None
    robot: bool = False
    outfit: tuple = ()        # Accessoires aus dem Spind (shared/accessories.py), z. B. ("krone",)


PLAYER_SKIN = Skin("player", body=pal.SKIN, body_shade=pal.SKIN_DARK, trunks=pal.BLUE,
                   trunks_shade=pal.DARK_BLUE, gloves=pal.RED, gloves_shade=pal.DARK_RED,
                   shoes=pal.WHITE, eye=pal.BLACK, hair=pal.BROWN)
AI_SKIN = Skin("ai", body=pal.GREY, body_shade=pal.SLATE, trunks=pal.RED,
               trunks_shade=pal.DARK_RED, gloves=pal.YELLOW, gloves_shade=pal.ORANGE,
               shoes=pal.DARK_BLUE, eye=pal.GREEN, robot=True)
# Zweiter menschlicher Boxer (Mehrspieler): blonde Haare, rote Hose, blaue Handschuhe
PLAYER2_SKIN = Skin("player2", body=pal.SKIN, body_shade=pal.SKIN_DARK, trunks=pal.RED,
                    trunks_shade=pal.DARK_RED, gloves=pal.BLUE, gloves_shade=pal.DARK_BLUE,
                    shoes=pal.WHITE, eye=pal.BLACK, hair=pal.YELLOW)
SKINS = {"player": PLAYER_SKIN, "ai": AI_SKIN, "player2": PLAYER2_SKIN}


def get_skin(name: str) -> Skin:
    """"player" = Grund-Aussehen, "player-rot" = derselbe Boxer in der Spielerfarbe Rot:
    Handschuhe (und bei Menschen die Hose) bekommen die Farbe (siehe shared/player_colors.py).
    "player-rot~krone+brille" trägt zusätzlich Krone und Sonnenbrille (Spind)."""
    from shared import player_colors
    name, _, outfit = name.partition("~")
    base, _, color = name.partition("-")
    skin = SKINS[base]
    if outfit:
        skin = replace(skin, outfit=tuple(outfit.split("+")))
    if not color:
        return skin
    main, dark = player_colors.rgb(color), player_colors.shade(color)
    if skin.robot:
        return replace(skin, name=name, gloves=main, gloves_shade=dark)
    return replace(skin, name=name, gloves=main, gloves_shade=dark, trunks=main, trunks_shade=dark)


# ---------------------------------------------------------------------------
# Welcher Frame gehört zu welchem Automaten-Zustand?
# ---------------------------------------------------------------------------
STATE_FRAMES = {
    FighterState.IDLE: ("idle_0", "idle_1"),
    FighterState.WALK_FORWARD: ("walk_0", "walk_1"),
    FighterState.WALK_BACK: ("walk_0", "walk_1"),
    FighterState.BLOCK: ("block",),
    FighterState.DUCK: ("duck",),
    FighterState.JAB_STARTUP: ("jab_startup",),
    FighterState.JAB_ACTIVE: ("jab_active",),
    FighterState.JAB_RECOVERY: ("jab_recovery",),
    FighterState.HOOK_STARTUP: ("hook_startup",),
    FighterState.HOOK_ACTIVE: ("hook_active",),
    FighterState.HOOK_RECOVERY: ("hook_recovery",),
    FighterState.UPPERCUT_STARTUP: ("uppercut_startup",),
    FighterState.UPPERCUT_ACTIVE: ("uppercut_active",),
    FighterState.UPPERCUT_RECOVERY: ("uppercut_recovery",),
    FighterState.HITSTUN: ("hit",),
    FighterState.KO: ("ko",),
}
ANIMATION_SPEED = {"idle": 24, "walk": 8}  # Ticks pro Bild bei mehrteiligen Animationen


def frame_name(state: FighterState, anim_tick: int) -> str:
    """Name des Frames für einen Zustand. anim_tick sorgt für Wippen/Laufen."""
    frames = STATE_FRAMES[state]
    if len(frames) == 1:
        return frames[0]
    speed = ANIMATION_SPEED[frames[0].split("_")[0]]
    return frames[(anim_tick // speed) % len(frames)]


# ---------------------------------------------------------------------------
# Zeichenfunktionen
# ---------------------------------------------------------------------------
def _p(x: float, y: float) -> tuple[int, int]:
    """Umrechnung: Koordinate relativ zum Ankerpunkt -> Pixel auf der Sprite-Fläche."""
    return int(ANCHOR_X + x), int(ANCHOR_Y + y)


def _layer() -> pygame.Surface:
    return pygame.Surface((SPRITE_WIDTH, SPRITE_HEIGHT), pygame.SRCALPHA)


def add_outline(surface: pygame.Surface, color=pal.BLACK) -> pygame.Surface:
    """Umrandet alle sichtbaren Pixel mit einer 1-Pixel-Linie (typischer Retro-Look)."""
    silhouette = pygame.mask.from_surface(surface).to_surface(
        setcolor=(*color, 255), unsetcolor=(0, 0, 0, 0))
    result = _layer()
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        result.blit(silhouette, (dx, dy))
    result.blit(surface, (0, 0))
    return result


def _draw_arm(shoulder, glove, skin: Skin, shaded: bool) -> pygame.Surface:
    layer = _layer()
    arm_color = skin.body_shade if shaded else skin.body
    glove_color = skin.gloves_shade if shaded else skin.gloves
    sx, sy = shoulder
    gx, gy = glove
    length = ((gx - sx) ** 2 + (gy - sy) ** 2) ** 0.5
    elbow = ((sx + gx) / 2, (sy + gy) / 2)
    if length < 18:  # angewinkelter Arm: Ellbogen hängt nach unten/hinten
        elbow = (elbow[0] - 3, elbow[1] + 5)
    pygame.draw.line(layer, arm_color, _p(sx, sy), _p(*elbow), 4)
    pygame.draw.line(layer, arm_color, _p(*elbow), _p(gx, gy), 4)
    pygame.draw.circle(layer, skin.gloves_shade, _p(gx, gy), 5)
    pygame.draw.circle(layer, glove_color, _p(gx, gy - 1), 4)
    if not shaded:
        layer.set_at(_p(gx + 1, gy - 3), pal.WHITE)  # Glanzpunkt
    return add_outline(layer)


def _draw_leg(hip, foot_x: float, crouch: int, skin: Skin, shaded: bool, layer) -> None:
    color = skin.body_shade if shaded else skin.body
    hx, hy = hip
    knee = ((hx + foot_x) / 2 + 2 + crouch / 3, (hy - 3) / 2)
    pygame.draw.line(layer, color, _p(hx, hy), _p(*knee), 4)
    pygame.draw.line(layer, color, _p(*knee), _p(foot_x, -3), 4)
    pygame.draw.rect(layer, skin.shoes, (*_p(foot_x - 2, -4), 7, 5))


def _draw_head(layer, head, skin: Skin) -> None:
    hx, hy = head
    if skin.robot:
        pygame.draw.rect(layer, skin.body, (*_p(hx - 6, hy - 6), 12, 13), border_radius=3)
        pygame.draw.rect(layer, skin.body_shade, (*_p(hx - 6, hy + 3), 12, 4))
        pygame.draw.rect(layer, pal.BLACK, (*_p(hx, hy - 2), 7, 4))
        pygame.draw.rect(layer, skin.eye, (*_p(hx + 1, hy - 1), 5, 2))   # Visier
        pygame.draw.line(layer, skin.body_shade, _p(hx - 2, hy - 7), _p(hx - 4, hy - 11))
        pygame.draw.rect(layer, pal.YELLOW, (*_p(hx - 5, hy - 12), 2, 2))  # Antenne
    else:
        pygame.draw.circle(layer, skin.body, _p(hx, hy), 6)
        pygame.draw.rect(layer, skin.hair, (*_p(hx - 6, hy - 7), 10, 4))
        pygame.draw.rect(layer, skin.hair, (*_p(hx - 6, hy - 4), 4, 6))
        layer.set_at(_p(hx + 3, hy - 1), skin.eye)
        layer.set_at(_p(hx + 3, hy - 2), skin.eye)
        layer.set_at(_p(hx - 1, hy), skin.body_shade)                     # Ohr
        pygame.draw.line(layer, skin.body_shade, _p(hx + 2, hy + 3), _p(hx + 4, hy + 3))


def _draw_hat(layer, head, skin: Skin) -> None:
    """Accessoires am Kopf (Boxer schaut nach rechts; oben am Kopf ist hy - 6)."""
    hx, hy = head
    top = hy - 6
    worn = set(skin.outfit)
    if "brille" in worn:                                   # Sonnenbrille
        pygame.draw.rect(layer, pal.BLACK, (*_p(hx, hy - 2), 7, 3))
        layer.set_at(_p(hx + 5, hy - 2), pal.SLATE)                       # Glanz
        pygame.draw.line(layer, pal.BLACK, _p(hx - 4, hy - 2), _p(hx, hy - 2))
    if "stirnband" in worn:                                # Stirnband mit flatternden Enden
        pygame.draw.rect(layer, pal.RED, (*_p(hx - 6, top + 3), 13, 2))
        pygame.draw.line(layer, pal.RED, _p(hx - 7, top + 4), _p(hx - 10, top + 7))
        pygame.draw.line(layer, pal.DARK_RED, _p(hx - 7, top + 5), _p(hx - 9, top + 8))
    if "cap" in worn:                                      # Kappe mit Schirm nach vorne
        pygame.draw.rect(layer, pal.BLUE, (*_p(hx - 6, top - 2), 12, 4), border_radius=2)
        pygame.draw.rect(layer, pal.DARK_BLUE, (*_p(hx + 3, top + 1), 6, 2))
        layer.set_at(_p(hx - 1, top - 2), pal.WHITE)
    if "zylinder" in worn:                                 # Zylinder mit rotem Band
        pygame.draw.rect(layer, pal.BLACK, (*_p(hx - 7, top), 15, 2))
        pygame.draw.rect(layer, pal.NIGHT, (*_p(hx - 4, top - 9), 9, 9))
        pygame.draw.rect(layer, pal.RED, (*_p(hx - 4, top - 3), 9, 2))
    if "krone" in worn:                                    # Krone des Turniersiegers
        pygame.draw.rect(layer, pal.YELLOW, (*_p(hx - 5, top - 2), 11, 3))
        for dx in (-5, 0, 5):
            pygame.draw.rect(layer, pal.YELLOW, (*_p(hx + dx - 1 + (dx < 0), top - 5), 2, 3))
        pygame.draw.rect(layer, pal.ORANGE, (*_p(hx - 5, top), 11, 1))
        layer.set_at(_p(hx, top - 1), pal.RED)                           # Edelstein
        layer.set_at(_p(hx - 3, top - 1), pal.BLUE)
        layer.set_at(_p(hx + 3, top - 1), pal.GREEN)


def _draw_belt(layer, hip, skin: Skin) -> None:
    """Meistergürtel über der Hose."""
    if "guertel" not in skin.outfit:
        return
    hx, hy = hip
    pygame.draw.rect(layer, pal.YELLOW, (*_p(hx - 8, hy - 6), 16, 3))
    pygame.draw.rect(layer, pal.ORANGE, (*_p(hx - 2, hy - 7), 6, 5))
    layer.set_at(_p(hx + 1, hy - 5), pal.RED)


def _draw_body(pose: Pose, skin: Skin, hip, torso_x: float, shoulder_y: float) -> pygame.Surface:
    """Beine, Hose, Oberkörper und Kopf auf einer gemeinsamen Ebene."""
    layer = _layer()
    hx, hy = hip
    _draw_leg((hx - 3, hy + 3), pose.stance[0], pose.crouch, skin, True, layer)
    _draw_leg((hx + 3, hy + 3), pose.stance[1], pose.crouch, skin, False, layer)
    torso = [_p(torso_x - 6, shoulder_y), _p(torso_x + 6, shoulder_y),
             _p(hx + 5, hy - 4), _p(hx - 5, hy - 4)]
    pygame.draw.polygon(layer, skin.body, torso)
    pygame.draw.line(layer, skin.body_shade, _p(torso_x - 6, shoulder_y + 1), _p(hx - 5, hy - 4), 2)
    if skin.robot:  # Brustplatte mit Statuslicht
        pygame.draw.rect(layer, skin.body_shade, (*_p(torso_x - 2, shoulder_y + 5), 6, 5))
        layer.set_at(_p(torso_x + 1, shoulder_y + 7), skin.eye)
    else:
        pygame.draw.line(layer, skin.body_shade, _p(torso_x, shoulder_y + 6), _p(torso_x + 4, shoulder_y + 6))
    pygame.draw.rect(layer, skin.trunks, (*_p(hx - 7, hy - 5), 14, 10))
    pygame.draw.rect(layer, skin.trunks_shade, (*_p(hx - 7, hy - 5), 3, 10))
    pygame.draw.line(layer, pal.WHITE, _p(hx - 7, hy - 5), _p(hx + 6, hy - 5))  # Hosenbund
    _draw_belt(layer, hip, skin)
    head = (torso_x + 1 + pose.head_x, shoulder_y - 7)
    _draw_head(layer, head, skin)
    _draw_hat(layer, head, skin)
    return add_outline(layer)


def draw_boxer(pose: Pose, skin: Skin) -> pygame.Surface:
    """Malt einen kompletten Boxer in einer Pose (schaut nach rechts)."""
    hip = (pose.lean // 2, -22 + pose.crouch)
    torso_x = hip[0] + pose.lean
    shoulder_y = hip[1] - 18
    front_shoulder = (torso_x + 3, shoulder_y + 3)
    back_shoulder = (torso_x - 3, shoulder_y + 2)
    front_glove = (front_shoulder[0] + pose.front[0], front_shoulder[1] + pose.front[1])
    back_glove = (back_shoulder[0] + pose.back[0], back_shoulder[1] + pose.back[1])

    sprite = _layer()
    back_arm = _draw_arm(back_shoulder, back_glove, skin, shaded=not pose.back_arm_front)
    if not pose.back_arm_front:
        sprite.blit(back_arm, (0, 0))
    sprite.blit(_draw_body(pose, skin, hip, torso_x, shoulder_y), (0, 0))
    if pose.back_arm_front:
        sprite.blit(back_arm, (0, 0))
    sprite.blit(_draw_arm(front_shoulder, front_glove, skin, shaded=False), (0, 0))
    return sprite


def draw_knocked_out(skin: Skin) -> pygame.Surface:
    """K.O.: die Treffer-Pose um 90 Grad gedreht, flach auf den Boden gelegt."""
    lying = pygame.transform.rotate(draw_boxer(POSES["hit"], skin), 90)
    bounds = pygame.mask.from_surface(lying).get_bounding_rects()[0]
    sprite = _layer()
    sprite.blit(lying, (ANCHOR_X - 6 - bounds.centerx, ANCHOR_Y + 1 - bounds.bottom))
    return sprite


def white_silhouette(surface: pygame.Surface) -> pygame.Surface:
    """Weiße Version eines Sprites für den Treffer-Blitz."""
    return pygame.mask.from_surface(surface).to_surface(
        setcolor=(*pal.WHITE, 255), unsetcolor=(0, 0, 0, 0))


class SpriteBank:
    """Liefert fertige Sprites und merkt sie sich (jedes Bild wird nur einmal gezeichnet)."""

    def __init__(self, asset_dir: Path | None = DEFAULT_ASSET_DIR):
        self.asset_dir = asset_dir
        self._cache: dict = {}

    def frame(self, skin_name: str, name: str, facing: int = 1, flash: bool = False) -> pygame.Surface:
        key = (skin_name, name, facing, flash)
        if key not in self._cache:
            if flash:
                image = white_silhouette(self.frame(skin_name, name, facing))
            elif facing < 0:
                image = pygame.transform.flip(self.frame(skin_name, name, 1), True, False)
            else:
                image = self._load_or_draw(skin_name, name)
            self._cache[key] = image
        return self._cache[key]

    def _load_or_draw(self, skin_name: str, name: str) -> pygame.Surface:
        if self.asset_dir is not None and "-" not in skin_name and "~" not in skin_name:
            png = Path(self.asset_dir) / skin_name / f"{name}.png"
            if png.exists():
                return pygame.image.load(str(png))
        skin = get_skin(skin_name)
        if name == "ko":
            return draw_knocked_out(skin)
        return draw_boxer(POSES[name], skin)

    def draw_fighter(self, surface: pygame.Surface, skin_name: str, state: FighterState,
                     x: float, floor_y: int, facing: int, anim_tick: int, flash: bool = False) -> None:
        """Zeichnet einen Kämpfer so, dass seine Füße bei (x, floor_y) stehen."""
        image = self.frame(skin_name, frame_name(state, anim_tick), facing, flash)
        anchor_x = ANCHOR_X if facing > 0 else SPRITE_WIDTH - 1 - ANCHOR_X
        surface.blit(image, (round(x) - anchor_x, floor_y - ANCHOR_Y))
