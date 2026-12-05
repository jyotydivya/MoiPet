"""Typed, validated event/command schema shared by backend and frontend."""
from __future__ import annotations
import time
from enum import Enum
from typing import Any, Callable
from pydantic import BaseModel, Field, ValidationError


class Priority(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


PRIORITY_RANK = {Priority.LOW: 0, Priority.NORMAL: 1, Priority.HIGH: 2, Priority.CRITICAL: 3}

# Every event type the backend may emit to the frontend.
EVENT_TYPES = {
    "PET_STATE_CHANGED", "PET_SAY", "PET_MOVE", "PLAY_SOUND", "CHARACTER_CHANGED",
    "SETTINGS_CHANGED", "CHAT_TOKEN", "CHAT_DONE", "CHAT_ERROR", "CHAT_STATE",
    "FOCUS_UPDATE", "SLEEP_UPDATE", "CAMERA_STATE", "CAMERA_METRICS", "DROWSINESS_LEVEL",
    "ACTIVITY_IDLE", "CLEANING_START", "CLEANING_STOP", "MODEL_STATE", "SPEECH_STATE",
    "NOTIFICATION", "LIBRARY_CHANGED",
}


class Event(BaseModel):
    type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    ts: float = Field(default_factory=time.time)

    def validated(self) -> "Event":
        if self.type not in EVENT_TYPES:
            raise ValueError(f"unknown event type {self.type}")
        return self

    def to_json(self) -> str:
        return self.model_dump_json()


def make_event(type_: str, **payload: Any) -> Event:
    return Event(type=type_, payload=payload).validated()


class EventBus:
    """Tiny synchronous pub/sub. Subscribers must be cheap; thread hops happen in the Qt layer."""

    def __init__(self) -> None:
        self._subs: list[Callable[[Event], None]] = []

    def subscribe(self, fn: Callable[[Event], None]) -> Callable[[], None]:
        self._subs.append(fn)
        return lambda: self._subs.remove(fn) if fn in self._subs else None

    def emit(self, type_: str, **payload: Any) -> Event:
        ev = make_event(type_, **payload)
        for fn in list(self._subs):
            try:
                fn(ev)
            except Exception:  # a broken subscriber must never break the backend
                import logging
                logging.getLogger("moipet.events").exception("subscriber failed for %s", type_)
        return ev


__all__ = ["Event", "EventBus", "Priority", "PRIORITY_RANK", "make_event", "ValidationError", "EVENT_TYPES"]
