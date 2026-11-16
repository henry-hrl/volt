"""Übersetzt Tastendrücke in eine Action pro Tick.

Diese Datei kennt pygame bewusst NICHT (sie bekommt nur Aktionen), damit man sie
ohne Fenster testen kann – und damit auch der Mehrspieler-Server sie benutzen kann.
Die Zuordnung Taste -> Aktion steht in config.CONTROLS.

Zwei Arten von Eingaben:
  * Halten  (Blocken, Ducken, Laufen): gilt, solange die Taste gedrückt ist.
  * Drücken (Schläge): löst einmal aus. Drückt man etwas zu früh (der Kämpfer ist
    noch im letzten Schlag), merkt sich das Spiel den Schlag ein paar Ticks lang
    ("Eingabe-Puffer"). Das fühlt sich viel flüssiger an.
"""

from __future__ import annotations

from shared import config
from shared.actions import Action


class PlayerInput:
    """Merkt sich gehaltene Tasten und gepufferte Schläge des Spielers."""

    def __init__(self):
        self.held: set[Action] = set()
        self.buffered_attack: Action | None = None
        self.buffer_ticks_left = 0

    def press(self, action: Action) -> None:
        """Eine Taste wurde gerade gedrückt."""
        if action.is_attack:
            self.buffered_attack = action
            self.buffer_ticks_left = config.INPUT_BUFFER_TICKS
        else:
            self.held.add(action)

    def release(self, action: Action) -> None:
        """Eine Taste wurde losgelassen."""
        self.held.discard(action)

    def clear(self) -> None:
        """Alles vergessen (z. B. nach der Pause)."""
        self.held.clear()
        self.buffered_attack = None

    def next_action(self, can_act: bool) -> Action:
        """Liefert die Aktion für den nächsten Engine-Tick.

        Priorität: gepufferter Schlag > Block > Ducken > Laufen > nichts.
        """
        if self.buffered_attack is not None:
            if can_act:
                attack, self.buffered_attack = self.buffered_attack, None
                return attack
            self.buffer_ticks_left -= 1
            if self.buffer_ticks_left <= 0:
                self.buffered_attack = None  # Zu lange gewartet -> verfällt
        if Action.BLOCK in self.held:
            return Action.BLOCK
        if Action.DUCK in self.held:
            return Action.DUCK
        forward = Action.STEP_FORWARD in self.held
        back = Action.STEP_BACK in self.held
        if forward and not back:
            return Action.STEP_FORWARD
        if back and not forward:
            return Action.STEP_BACK
        return Action.NONE
