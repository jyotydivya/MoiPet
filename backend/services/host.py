"""Interface the desktop (Qt) layer implements so the backend stays UI-framework agnostic and testable."""
from __future__ import annotations
from pathlib import Path
from typing import Any


class NullHost:
    """Headless/test host. Records calls."""
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple]] = []
        self.sounds: list[tuple[str, float]] = []
        self.picked: dict[str, str | None] = {}

    def _rec(self, name: str, *a: Any) -> None: self.calls.append((name, a))
    def play_sound(self, path: Path, volume: float) -> None: self.sounds.append((Path(path).stem, volume))
    def play_file(self, path: Path, done) -> None: self._rec("play_file", path); done()
    def speech_engine(self): return None
    def perform_movement(self, kind: str) -> None: self._rec("move", kind)
    def open_window(self, name: str) -> None: self._rec("open", name)
    def close_window(self, name: str) -> None: self._rec("close", name)
    def set_autostart(self, enabled: bool) -> None: self._rec("autostart", enabled)
    def apply_pet_window(self, size: int, on_top: bool) -> None: self._rec("pet_window", size, on_top)
    def show_cleaning_overlay(self, show: bool) -> None: self._rec("overlay", show)
    def walk_clean(self, start: bool) -> None: self._rec("walk_clean", start)
    def pick_file(self, kind: str) -> str | None: return self.picked.get(kind)
    def show_pet(self, visible: bool) -> None: self._rec("show_pet", visible)
    def quit(self) -> None: self._rec("quit")
    def pet_visible(self) -> bool: return True
