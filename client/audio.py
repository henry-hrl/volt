"""Chiptune-Sound: alle Klänge werden beim Start mit numpy berechnet (keine Audiodateien).

Wie alte Spielkonsolen benutzen wir nur einfache Wellenformen:
  * Rechteckwelle  – der typische "8-Bit"-Klang (Melodie, Piepser)
  * Dreieckwelle   – weicher, für Bass und Glocke
  * Rauschen       – für Schläge, Treffer und Publikum
Eine "Hüllkurve" (envelope) lässt den Ton schnell anschlagen und dann ausklingen.

Ohne Soundkarte (oder im Test) bleibt alles stumm, das Spiel läuft trotzdem.
"""

from __future__ import annotations

import numpy as np
import pygame

from shared import config

RATE = 22050  # Abtastrate (Samples pro Sekunde) – für 8-Bit-Klang mehr als genug

_instance: "Audio | None" = None


# ---------------------------------------------------------------------------
# Bausteine
# ---------------------------------------------------------------------------
def _time(seconds: float) -> np.ndarray:
    return np.arange(int(RATE * seconds)) / RATE


def square(freq, seconds: float, duty: float = 0.5) -> np.ndarray:
    """Rechteckwelle. freq darf eine Zahl oder ein Array (Tonhöhen-Verlauf) sein."""
    t = _time(seconds)
    freq = np.broadcast_to(np.asarray(freq, dtype=float), t.shape)
    phase = np.cumsum(freq) / RATE % 1.0
    return np.where(phase < duty, 1.0, -1.0)


def triangle(freq, seconds: float) -> np.ndarray:
    t = _time(seconds)
    freq = np.broadcast_to(np.asarray(freq, dtype=float), t.shape)
    phase = np.cumsum(freq) / RATE % 1.0
    return 4.0 * np.abs(phase - 0.5) - 1.0


def noise(seconds: float, hold: int = 1, seed: int = 0) -> np.ndarray:
    """Rauschen. hold > 1 hält jeden Zufallswert länger -> dumpferes, "tieferes" Rauschen."""
    rng = np.random.default_rng(seed)
    count = int(RATE * seconds)
    values = rng.uniform(-1, 1, count // hold + 1)
    return np.repeat(values, hold)[:count]


def sweep(start: float, end: float, seconds: float) -> np.ndarray:
    """Tonhöhe, die sich von start nach end bewegt (exponentiell klingt natürlicher)."""
    return start * (end / start) ** np.linspace(0, 1, int(RATE * seconds))


def envelope(length: int, attack: float = 0.005, decay_power: float = 2.0) -> np.ndarray:
    """Hüllkurve: kurz einblenden, dann ausklingen."""
    env = np.linspace(1.0, 0.0, length) ** decay_power
    attack_samples = min(length, int(RATE * attack))
    if attack_samples:
        env[:attack_samples] *= np.linspace(0, 1, attack_samples)
    return env


def shaped(wave: np.ndarray, volume: float = 1.0, **kwargs) -> np.ndarray:
    return wave * envelope(len(wave), **kwargs) * volume


def mix(*waves: np.ndarray) -> np.ndarray:
    """Legt mehrere Wellen übereinander (verschieden lang erlaubt)."""
    out = np.zeros(max(len(w) for w in waves))
    for wave in waves:
        out[:len(wave)] += wave
    return out


def sequence(*parts: np.ndarray, gap: float = 0.0) -> np.ndarray:
    """Hängt Klänge hintereinander, optional mit Pause dazwischen."""
    silence = np.zeros(int(RATE * gap))
    pieces = []
    for part in parts:
        pieces += [part, silence]
    return np.concatenate(pieces)


# ---------------------------------------------------------------------------
# Die Soundeffekte
# ---------------------------------------------------------------------------
def make_effects() -> dict[str, np.ndarray]:
    bell_tone = mix(shaped(triangle(1046, 1.2), 0.6, decay_power=3),
                    shaped(triangle(1568, 0.8), 0.3, decay_power=4),
                    shaped(square(2093, 0.05, 0.25), 0.15))
    return {
        "swing": shaped(noise(0.09, hold=3, seed=1), 0.15, decay_power=1.5),
        "hit_light": mix(shaped(noise(0.07, hold=2, seed=2), 0.6),
                         shaped(square(sweep(260, 120, 0.07), 0.07), 0.3)),
        "hit_heavy": mix(shaped(noise(0.18, hold=5, seed=3), 0.8, decay_power=1.5),
                         shaped(square(sweep(180, 50, 0.18), 0.18), 0.45)),
        "counter": mix(shaped(noise(0.18, hold=5, seed=4), 0.8, decay_power=1.5),
                       shaped(square(sweep(180, 50, 0.18), 0.18), 0.4),
                       shaped(square(1318, 0.12, 0.25), 0.25)),
        "block": mix(shaped(square(880, 0.05, 0.25), 0.3), shaped(noise(0.04, seed=5), 0.25)),
        "dodge": shaped(square(sweep(400, 900, 0.09), 0.09, 0.25), 0.25, decay_power=1),
        "bell": bell_tone,
        "bell_end": sequence(bell_tone[: RATE // 4], bell_tone[: RATE // 4], bell_tone),
        "ko": mix(shaped(square(sweep(600, 70, 0.9), 0.9), 0.4, decay_power=1),
                  shaped(noise(0.3, hold=8, seed=6), 0.7)),
        "crowd": shaped(noise(1.6, hold=2, seed=7), 0.18, attack=0.4, decay_power=1),
        "menu_move": shaped(square(660, 0.04, 0.25), 0.3, decay_power=1),
        "menu_select": sequence(shaped(square(660, 0.05, 0.25), 0.3, decay_power=1),
                                shaped(square(990, 0.08, 0.25), 0.3, decay_power=1)),
    }


# Eigene kleine Melodie fürs Menü (a-Moll, 140 Schläge pro Minute). Notennamen -> Frequenz.
NOTE_NAMES = {"C": -9, "D": -7, "E": -5, "F": -4, "G": -2, "A": 0, "H": 2}


def note_freq(name: str) -> float:
    """z. B. "A4" = 440 Hz, "C5" = 523 Hz. "-" = Pause."""
    if name == "-":
        return 0.0
    semitones = NOTE_NAMES[name[0]] + (1 if "#" in name else 0) + 12 * (int(name[-1]) - 4)
    return 440.0 * 2 ** (semitones / 12)


MELODY = ("A4 C5 E5 C5 D5 - E5 G5 E5 D5 C5 - H4 C5 D5 - "
          "A4 C5 E5 A5 G5 - E5 D5 C5 D5 E5 - A4 - - -").split()
BASS = "A2 A2 E2 E2 F2 F2 G2 G2 A2 A2 E2 E2 F2 G2 A2 A2".split()


def make_menu_music(beats_per_minute: int = 140) -> np.ndarray:
    eighth = 60 / beats_per_minute / 2
    lead = np.concatenate([
        shaped(square(note_freq(n), eighth, 0.25), 0.22, decay_power=0.6) if n != "-"
        else np.zeros(int(RATE * eighth)) for n in MELODY])
    bass = np.concatenate([shaped(triangle(note_freq(n), eighth * 2), 0.35, decay_power=0.3)
                           for n in BASS])
    drums = np.concatenate([mix(shaped(noise(0.03, seed=i), 0.12), np.zeros(int(RATE * eighth)))
                            [: int(RATE * eighth)] for i in range(len(MELODY))])
    one_round = mix(lead, bass, drums)
    return np.tile(one_round, 2)


# ---------------------------------------------------------------------------
class Audio:
    """Spielt Effekte und Musik. Ist kein Ton möglich, passiert einfach nichts."""

    def __init__(self):
        self.enabled = False
        self.muted = False
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        self.music: pygame.mixer.Sound | None = None
        self.music_channel = None
        self.current_music: str | None = None
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=RATE, size=-16, channels=2, buffer=512)
            self.channels = pygame.mixer.get_init()[2]
            self.sounds = {name: self._to_sound(wave) for name, wave in make_effects().items()}
            self.music = self._to_sound(make_menu_music())
            pygame.mixer.set_reserved(1)
            self.music_channel = pygame.mixer.Channel(0)
            self.enabled = True
        except (pygame.error, ValueError) as error:
            print(f"Hinweis: kein Ton verfügbar ({error}). Das Spiel läuft ohne Sound.")

    def _to_sound(self, wave: np.ndarray) -> pygame.mixer.Sound:
        samples = (np.clip(wave, -1, 1) * 32767 * 0.8).astype(np.int16)
        if self.channels == 2:
            samples = np.column_stack([samples, samples])
        return pygame.sndarray.make_sound(np.ascontiguousarray(samples))

    def play(self, name: str) -> None:
        if self.enabled and not self.muted and name in self.sounds:
            sound = self.sounds[name]
            sound.set_volume(config.SOUND_VOLUME)
            sound.play()

    def set_music(self, name: str | None) -> None:
        """name = "menu" startet die Menü-Melodie (in Schleife), None stoppt sie."""
        if not self.enabled or name == self.current_music:
            return
        self.current_music = name
        if name is None:
            self.music_channel.fadeout(400)
        elif not self.muted:
            self.music_channel.set_volume(config.MUSIC_VOLUME)
            self.music_channel.play(self.music, loops=-1, fade_ms=300)

    def apply_volume(self) -> None:
        """Neue Musik-Lautstärke sofort übernehmen (Effekte lesen sie bei jedem Abspielen)."""
        if self.enabled and self.music_channel is not None:
            self.music_channel.set_volume(config.MUSIC_VOLUME)

    def toggle_mute(self) -> bool:
        self.muted = not self.muted
        if self.enabled:
            if self.muted:
                pygame.mixer.stop()
            elif self.current_music:
                music, self.current_music = self.current_music, None
                self.set_music(music)
        return self.muted


def init() -> Audio:
    """Erzeugt das Audio-Objekt einmal und merkt es sich (für play() von überall)."""
    global _instance
    _instance = Audio()
    return _instance


def play(name: str) -> None:
    """Spielt einen Effekt, falls Ton aktiv ist (darf überall aufgerufen werden)."""
    if _instance is not None:
        _instance.play(name)
