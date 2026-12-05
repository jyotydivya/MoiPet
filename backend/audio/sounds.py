"""Sound effect library + playback policy.

Built-in effects are *synthesised* (numpy) so the app ships with no third-party audio. They are simple
stylised cues (bark-like, meow-like ...), not recordings. Character packs can override any category
with their own .wav/.ogg/.mp3 via the manifest `sounds` map.
"""
from __future__ import annotations
import math, wave
from pathlib import Path
from typing import Callable
import numpy as np

SR = 22050
CATEGORIES = ["bark", "meow", "footsteps", "snore", "happy", "whine", "alert", "ui"]


def _env(n, a=0.01, r=0.1):
    e = np.ones(n); na, nr = max(1, min(n // 2, int(a * SR))), max(1, min(n // 2, int(r * SR)))
    e[:na] = np.linspace(0, 1, na); e[-nr:] *= np.linspace(1, 0, nr)
    return e


def _tone(f0, f1, dur, wave_="saw", harm=1):
    n = int(dur * SR); f = np.linspace(f0, f1, n); ph = np.cumsum(2 * math.pi * f / SR)
    s = np.sin(ph) if wave_ == "sine" else (2 * ((ph / (2 * math.pi)) % 1) - 1) * 0.6 + np.sin(ph) * 0.4
    return s * _env(n)


def synth(category: str) -> np.ndarray:
    rng = np.random.default_rng(7)
    if category == "bark":
        def one(d=0.16): n = int(d * SR); return (_tone(520, 240, d) * 0.8 + rng.normal(0, .25, n) * np.linspace(1, 0, n)) * _env(n, .004, .08)
        gap = np.zeros(int(.09 * SR)); out = np.concatenate([one(), gap, one(.2)])
    elif category == "meow":
        n = int(.7 * SR); f = 500 + 350 * np.sin(np.linspace(0, math.pi, n)) ** 1.2
        ph = np.cumsum(2 * math.pi * f / SR); out = (np.sin(ph) + .4 * np.sin(2 * ph) + .2 * np.sin(3 * ph)) * _env(n, .06, .25) * .6
    elif category == "footsteps":
        step = lambda: (rng.normal(0, 1, int(.05 * SR)) * np.linspace(1, 0, int(.05 * SR)) ** 3) * .5
        out = np.concatenate([step(), np.zeros(int(.18 * SR)), step(), np.zeros(int(.18 * SR)), step()])
    elif category == "snore":
        n = int(1.2 * SR); t = np.linspace(0, 1.2, n); out = rng.normal(0, 1, n) * (np.sin(math.pi * t / 1.2) ** 2) * .25
        out = out * (1 + .5 * np.sin(2 * math.pi * 28 * t)) * .6
    elif category == "happy":
        out = np.concatenate([_tone(660, 880, .09, "sine"), _tone(880, 1320, .12, "sine"), _tone(1100, 1500, .14, "sine")]) * .5
    elif category == "whine":
        n = int(.8 * SR); f = 700 + 220 * np.sin(np.linspace(0, 2 * math.pi, n)) - np.linspace(0, 250, n)
        ph = np.cumsum(2 * math.pi * f / SR); out = np.sin(ph) * _env(n, .08, .3) * .45
    elif category == "alert":
        out = np.concatenate([_tone(880, 880, .15, "sine"), np.zeros(int(.07 * SR)), _tone(880, 880, .15, "sine"), np.zeros(int(.07 * SR)), _tone(1180, 1180, .25, "sine")]) * .6
    else:  # ui
        out = _tone(600, 1100, .09, "sine") * .35
    return np.clip(out, -1, 1)


def write_wav(path: Path, data: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((data * 32767).astype("<i2").tobytes())


class SoundLibrary:
    def __init__(self, cache_dir: Path) -> None:
        self.cache = Path(cache_dir); self.cache.mkdir(parents=True, exist_ok=True)

    def builtin(self, category: str) -> Path:
        if category not in CATEGORIES:
            raise ValueError(category)
        p = self.cache / f"{category}.wav"
        if not p.exists():
            write_wav(p, synth(category))
        return p


class SoundPolicy:
    """Decides whether a sound should play, and at what volume."""
    def __init__(self, settings_getter: Callable, quiet_getter: Callable[[], bool], focus_getter: Callable[[], bool], sleeping_getter: Callable[[], bool]):
        self.s, self.quiet, self.focus, self.sleeping = settings_getter, quiet_getter, focus_getter, sleeping_getter

    def decide(self, category: str, *, force: bool = False, alarm: bool = False) -> float | None:
        snd = self.s().sound
        if snd.muted:
            return None
        if not snd.category_enabled.get(category, True) and not alarm:
            return None
        if not force and not alarm:
            if self.quiet() or (self.focus() and not snd.focus_sounds) or self.sleeping() and category != "snore":
                return None
        return snd.master_volume
