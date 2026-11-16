"""DEBUG-Ansicht (F1): Was denkt die KI gerade? – das Herzstück der Präsentation.

Die Größe ist einstellbar (Einstellungen -> DEBUG-GRÖSSE): Alle Panels werden zuerst auf
eine eigene 640x360-Ebene gezeichnet und dann einzeln verkleinert in ihre Bildschirmecke gesetzt.

Links:  der taktische Automat (Ebene 2) als Graph. 4 Zustände im Kreis, Pfeile für die
        Übergänge aus der Übergangstabelle. Der aktive Zustand leuchtet, die Zahl an jedem
        Pfeil sagt, wie oft der Übergang in diesem Kampf benutzt wurde. Ein gerade benutzter
        Pfeil blinkt gelb.
Rechts: was die KI "sieht", die Q-Werte der erlaubten Aktionen und die Vorhersage.
Unten:  der Kämpfer-Automat (Ebene 1) beider Boxer: Welche Phase ist gerade aktiv?

Die Ansicht zeichnet nur. Alle Daten kommen aus DecisionInfo (vom Server oder offline).
"""

from __future__ import annotations

import math

import pygame

from ai.brain import DecisionInfo
from ai.tactical_fsm import SIGNAL_TEXT, TRANSITIONS, Signal, Tactic
from client.render import palette as pal
from client.render.pixel_font import PixelFont
from shared import config
from shared.actions import ACTION_LABELS
from shared.engine import Engine
from shared.fighter import Phase

TACTIC_COLORS = {"AGGRESSIV": pal.RED, "DEFENSIV": pal.BLUE, "KONTER": pal.ORANGE,
                 "ERHOLEN": pal.GREEN}
LEFT_PANEL = pygame.Rect(4, 62, 222, 222)
RIGHT_PANEL = pygame.Rect(414, 62, 222, 222)
STRIP_TOP = 288
STRIP_RECTS = (pygame.Rect(4, STRIP_TOP, 314, 40), pygame.Rect(322, STRIP_TOP, 314, 40))
# Jedes Panel bleibt beim Verkleinern an "seiner" Ecke kleben
PANEL_ANCHORS = ((LEFT_PANEL, "topleft"), (RIGHT_PANEL, "topright"),
                 (STRIP_RECTS[0], "bottomleft"), (STRIP_RECTS[1], "bottomright"))

# Position der vier Zustände im Graph (Mittelpunkte auf der UI-Ebene)
_CX, _CY = LEFT_PANEL.centerx, LEFT_PANEL.top + 104
NODE_POSITIONS = {
    Tactic.AGGRESSIV: (_CX, _CY - 60),
    Tactic.KONTER: (_CX + 70, _CY),
    Tactic.ERHOLEN: (_CX, _CY + 60),
    Tactic.DEFENSIV: (_CX - 70, _CY),
}
NODE_SIZE = (62, 15)
FLASH_TICKS = 60

PHASE_BOXES = (  # Ebene 1: Phasen des Kämpfer-Automaten mit kurzen deutschen Namen
    (Phase.IDLE, "RUHE"), (Phase.WALK, "LAUF"), (Phase.STARTUP, "START"),
    (Phase.ACTIVE, "AKTIV"), (Phase.RECOVERY, "ERHOL"), (Phase.BLOCK, "BLOCK"),
    (Phase.DUCK, "DUCK"), (Phase.HITSTUN, "STUN"), (Phase.KO, "K.O."),
)
EDGES = sorted({(a, b) for (a, _signal), b in TRANSITIONS.items()}, key=lambda e: (e[0].value, e[1].value))


def _shade(surface: pygame.Surface, rect: pygame.Rect, alpha: int = 205) -> None:
    layer = pygame.Surface(rect.size, pygame.SRCALPHA)
    layer.fill((*pal.BLACK, alpha))
    surface.blit(layer, rect.topleft)
    pygame.draw.rect(surface, pal.SLATE, rect, 1)


class FsmView:
    """Merkt sich, welche Übergänge gerade neu benutzt wurden (zum Aufblinken)."""

    def __init__(self, font: PixelFont):
        self.font = font
        self.known_counts: dict[str, int] = {}
        self.flash: dict[str, int] = {}
        self.tick = 0

    def update(self, info: DecisionInfo) -> None:
        self.tick += 1
        for key, count in info.transitions.items():
            if count > self.known_counts.get(key, 0):
                self.flash[key] = FLASH_TICKS
        self.known_counts = dict(info.transitions)
        self.flash = {k: t - 1 for k, t in self.flash.items() if t > 1}

    # ---------------------------------------------------------------- Zeichnen
    def draw_scaled(self, screen: pygame.Surface, info: DecisionInfo, engine: Engine,
                    names: tuple[str, str], size: str) -> None:
        """Zeichnet die Ansicht direkt ins Fenster, in der eingestellten Größe."""
        if not hasattr(self, "_layer"):
            self._layer = pygame.Surface((640, 360), pygame.SRCALPHA)
        layer = self._layer
        layer.fill((0, 0, 0, 0))
        self.draw(layer, info, engine, names)
        factor = config.DEBUG_SIZES.get(size, 1.5)       # Bildschirmpixel pro Ebenen-Pixel
        ui_scale = screen.get_width() / layer.get_width()  # 2 bei 1280x720
        for rect, anchor in PANEL_ANCHORS:
            image = pygame.transform.scale(layer.subsurface(rect),
                                           (round(rect.width * factor), round(rect.height * factor)))
            target = image.get_rect()
            corner_x = rect.left if "left" in anchor else rect.right
            corner_y = rect.top if "top" in anchor else rect.bottom
            setattr(target, anchor, (round(corner_x * ui_scale), round(corner_y * ui_scale)))
            screen.blit(image, target)

    def draw(self, ui: pygame.Surface, info: DecisionInfo, engine: Engine,
             names: tuple[str, str]) -> None:
        self._draw_graph(ui, info)
        self._draw_thoughts(ui, info)
        for fighter, name in zip(engine.fighters, names):
            self._draw_phase_strip(ui, fighter, name)

    # ------------------------------------------------- Ebene 2: Graph
    def _draw_graph(self, ui: pygame.Surface, info: DecisionInfo) -> None:
        font = self.font
        _shade(ui, LEFT_PANEL)
        font.draw(ui, "TAKTISCHER AUTOMAT (EBENE 2)", (LEFT_PANEL.left + 6, LEFT_PANEL.top + 5), pal.YELLOW)
        biggest = max(info.transitions.values(), default=0)
        for a, b in EDGES:
            self._draw_edge(ui, a, b, info.transitions.get(f"{a.value}>{b.value}", 0), biggest)
        for tactic, center in NODE_POSITIONS.items():
            self._draw_node(ui, tactic, center, active=tactic.value == info.tactic)
        self._draw_last_transition(ui, info)

    def _draw_edge(self, ui, a: Tactic, b: Tactic, count: int, biggest: int) -> None:
        (x1, y1), (x2, y2) = NODE_POSITIONS[a], NODE_POSITIONS[b]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        ux, uy = dx / length, dy / length
        if (b, a) in EDGES:  # Hin- und Rückweg: zwei parallele Pfeile nebeneinander
            x1, y1, x2, y2 = x1 - uy * 4, y1 + ux * 4, x2 - uy * 4, y2 + ux * 4
        half_w, half_h = NODE_SIZE[0] / 2 + 2, NODE_SIZE[1] / 2 + 2
        cut = min(half_w / abs(ux) if ux else 1e9, half_h / abs(uy) if uy else 1e9)
        start = (x1 + ux * cut, y1 + uy * cut)
        end = (x2 - ux * cut, y2 - uy * cut)
        key = f"{a.value}>{b.value}"
        if key in self.flash and (self.flash[key] // 6) % 2 == 0:
            color = pal.YELLOW
        else:
            color = pal.GREY if count else pal.SLATE
        width = 1 + (round(2 * count / biggest) if biggest else 0)
        pygame.draw.line(ui, color, start, end, width)
        tip = 6  # Pfeilspitze
        left = (end[0] - ux * tip - uy * 3, end[1] - uy * tip + ux * 3)
        right = (end[0] - ux * tip + uy * 3, end[1] - uy * tip - ux * 3)
        pygame.draw.polygon(ui, color, [end, left, right])
        if count:
            mid = ((start[0] + end[0]) / 2 - uy * 7, (start[1] + end[1]) / 2 + ux * 7 - 3)
            self.font.draw(ui, str(count), (int(mid[0]), int(mid[1])), color, align="center", shadow=None)

    def _draw_node(self, ui, tactic: Tactic, center, active: bool) -> None:
        color = TACTIC_COLORS[tactic.value]
        rect = pygame.Rect(0, 0, *NODE_SIZE)
        rect.center = center
        if active:
            glow = rect.inflate(6, 6)
            pygame.draw.rect(ui, pal.WHITE if (self.tick // 10) % 2 else color, glow, 2)
            pygame.draw.rect(ui, color, rect)
            self.font.draw(ui, tactic.value, (rect.centerx, rect.top + 4), pal.BLACK, align="center",
                           shadow=None)
        else:
            pygame.draw.rect(ui, pal.BLACK, rect)
            pygame.draw.rect(ui, color, rect, 1)
            self.font.draw(ui, tactic.value, (rect.centerx, rect.top + 4), color, align="center",
                           shadow=None)

    def _draw_last_transition(self, ui, info: DecisionInfo) -> None:
        x, y = LEFT_PANEL.left + 6, LEFT_PANEL.bottom - 34
        if not info.last_transition:
            self.font.draw(ui, "NOCH KEIN WECHSEL", (x, y), pal.GREY)
            return
        source, target = info.last_transition.split(">")
        self.font.draw(ui, "LETZTER WECHSEL:", (x, y), pal.GREY)
        self.font.draw(ui, f"{source} > {target}", (x, y + 10), TACTIC_COLORS.get(target, pal.WHITE))
        if info.signal:
            reason = SIGNAL_TEXT.get(Signal(info.signal), info.signal)
            self.font.draw(ui, f"WEIL: {reason}", (x, y + 20), pal.WHITE)

    # ------------------------------------------- rechts: was die KI denkt
    def _draw_thoughts(self, ui: pygame.Surface, info: DecisionInfo) -> None:
        font = self.font
        _shade(ui, RIGHT_PANEL)
        x, y = RIGHT_PANEL.left + 6, RIGHT_PANEL.top + 5
        font.draw(ui, "WAS VOLT SIEHT:", (x, y), pal.YELLOW)
        y += 11
        for line in _describe_state(info.state_key):
            font.draw(ui, line, (x, y), pal.WHITE)
            y += 9
        y += 4
        font.draw(ui, "Q-WERTE DER ERLAUBTEN AKTIONEN:", (x, y), pal.YELLOW)
        y = _draw_bars(ui, font, {ACTION_LABELS[a]: v for a, v in info.q_values.items()},
                       ACTION_LABELS[info.chosen] if info.q_values else None, x, y + 11, signed=True)
        if info.explored:
            font.draw(ui, "ZUFÄLLIG AUSPROBIERT (ERKUNDEN)", (x, y), pal.ORANGE)
            y += 9
        font.draw(ui, f"LETZTE BELOHNUNG: {info.last_reward:+.1f}", (x, y + 2), pal.GREY)
        y += 16
        font.draw(ui, "SPIELER MACHT VERMUTLICH:", (x, y), pal.YELLOW)
        y += 11
        if info.predicted is None:
            font.draw(ui, "NOCH KEINE DATEN", (x, y), pal.GREY)
            return
        top = sorted(info.prediction_probs.items(), key=lambda item: -item[1])[:3]
        _draw_bars(ui, font, {ACTION_LABELS[a]: p for a, p in top}, ACTION_LABELS[info.predicted],
                   x, y, percent=True)
        source = {"ordnung 2": "AUS DEN LETZTEN 2 AKTIONEN", "ordnung 1": "AUS DER LETZTEN AKTION",
                  "gesamt": "AUS DER GESAMTHÄUFIGKEIT"}.get(info.prediction_source, "")
        font.draw(ui, f"(MARKOV: {source})", (x, RIGHT_PANEL.bottom - 12), pal.GREY)

    # ---------------------------------------------------- Ebene 1 unten
    def _draw_phase_strip(self, ui: pygame.Surface, fighter, name: str) -> None:
        font = self.font
        rect = STRIP_RECTS[fighter.index]
        left = rect.left
        _shade(ui, rect)
        color = pal.PLAYER_COLOR if fighter.index == 0 else pal.AI_COLOR
        timer = f" ({fighter.state_timer})" if fighter.state_timer else ""
        font.draw(ui, f"EBENE 1 - {name}: {fighter.state.value}{timer}", (left + 5, STRIP_TOP + 4), color)
        box_w = 34
        for i, (phase, label) in enumerate(PHASE_BOXES):
            box = pygame.Rect(left + 5 + i * box_w, STRIP_TOP + 16, box_w - 3, 18)
            if phase is fighter.phase:
                pygame.draw.rect(ui, color, box)
                font.draw(ui, label, (box.centerx, box.top + 6), pal.BLACK, align="center", shadow=None)
            else:
                pygame.draw.rect(ui, pal.SLATE, box, 1)
                font.draw(ui, label, (box.centerx, box.top + 6), pal.SLATE, align="center", shadow=None)


def _describe_state(state_key: str) -> list[str]:
    """Macht aus dem Zustandsschlüssel der Q-Tabelle drei lesbare Zeilen."""
    parts = state_key.split("|")
    values = dict(p.split(":", 1) for p in parts[1:-1] if ":" in p)
    if len(parts) < 5 or not {"ausdauer", "gegner", "vorhersage"} <= set(values):
        return ["(NOCH KEINE ENTSCHEIDUNG)"]
    return [f"ABSTAND: {parts[0]}   AUSDAUER: {values['ausdauer']}",
            f"GEGNER: {values['gegner']}",
            f"VORHERSAGE-GRUPPE: {values['vorhersage']}"]


def _draw_bars(ui, font: PixelFont, values: dict[str, float], chosen: str | None, x: int, y: int,
               signed: bool = False, percent: bool = False) -> int:
    """Kleine Balken mit Beschriftung. Gibt die y-Position unter dem letzten Balken zurück."""
    bar_max = 80
    biggest = max((abs(v) for v in values.values()), default=1.0) or 1.0
    zero = x + 62 + (bar_max // 2 if signed else 0)
    for label, value in values.items():
        is_chosen = label == chosen
        color = pal.YELLOW if is_chosen else pal.WHITE
        font.draw(ui, (">" if is_chosen else " ") + label, (x, y), color, shadow=None)
        span = bar_max // 2 if signed else bar_max
        length = max(1, int(abs(value) / (1.0 if percent else biggest) * span))
        bar_color = (pal.GREEN if value >= 0 else pal.RED) if signed else color
        left = zero if value >= 0 else zero - length
        pygame.draw.rect(ui, bar_color, (left, y + 1, length, 5))
        if signed:
            pygame.draw.line(ui, pal.SLATE, (zero, y - 1), (zero, y + 7))
        text = f"{value:.0%}" if percent else f"{value:+.1f}"
        font.draw(ui, text, (x + 62 + bar_max + 6, y), color, shadow=None)
        y += 9
    return y
