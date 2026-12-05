"""Pomodoro engine driven by wall-clock deadlines and persisted to SQLite, so it survives restarts."""
from __future__ import annotations
import time
from typing import Callable
from ..core.events import EventBus
from ..storage.db import Database

KEY = "focus_state"


class FocusEngine:
    def __init__(self, db: Database, bus: EventBus, settings_getter: Callable, clock: Callable[[], float] = time.time,
                 on_complete: Callable[[str, bool], None] | None = None) -> None:
        self.db, self.bus, self.settings_getter, self.clock = db, bus, settings_getter, clock
        self.on_complete = on_complete or (lambda phase, last: None)
        self.phase = "idle"          # idle | focus | break | long_break
        self.running = False
        self.end_ts = 0.0
        self.remaining_s = 0.0       # valid when paused
        self.planned_s = 0
        self.completed_focus = 0     # consecutive focus sessions (for long breaks)
        self.session_id: int | None = None
        self.restored_note = ""

    # -- helpers
    def _dur(self, phase: str) -> int:
        f = self.settings_getter().focus
        return {"focus": f.focus_min, "break": f.break_min, "long_break": f.long_break_min}[phase] * 60

    def remaining(self) -> float:
        if self.phase == "idle": return 0.0
        return max(0.0, self.end_ts - self.clock()) if self.running else self.remaining_s

    def snapshot(self) -> dict:
        return {"phase": self.phase, "running": self.running, "remaining_s": round(self.remaining(), 1), "planned_s": self.planned_s,
                "completed_in_cycle": self.completed_focus, "stats": self.db.focus_stats(), "note": self.restored_note}

    def _persist(self) -> None:
        self.db.kv_set(KEY, {"phase": self.phase, "running": self.running, "end_ts": self.end_ts, "remaining_s": self.remaining_s,
                             "planned_s": self.planned_s, "completed_focus": self.completed_focus, "session_id": self.session_id})

    def _emit(self) -> None:
        self.bus.emit("FOCUS_UPDATE", **self.snapshot())

    # -- control
    def start(self, phase: str = "focus") -> None:
        if self.phase != "idle":
            self._close_session(False)
        self.phase, self.running = phase, True
        self.planned_s = self._dur(phase)
        self.end_ts = self.clock() + self.planned_s
        self.session_id = self.db.start_session("focus" if phase == "focus" else "break", self.planned_s)
        self.restored_note = ""
        self._persist(); self._emit()

    def pause(self) -> None:
        if self.phase != "idle" and self.running:
            self.remaining_s, self.running = self.remaining(), False
            self._persist(); self._emit()

    def resume(self) -> None:
        if self.phase != "idle" and not self.running:
            self.end_ts, self.running = self.clock() + self.remaining_s, True
            self._persist(); self._emit()

    def stop(self) -> None:
        if self.phase != "idle":
            self._close_session(False)
        self.phase, self.running, self.remaining_s, self.planned_s, self.completed_focus = "idle", False, 0.0, 0, 0
        self._persist(); self._emit()

    def skip(self) -> None:
        if self.phase != "idle":
            self._close_session(False)
            self._next_phase()

    def _close_session(self, completed: bool) -> None:
        if self.session_id is not None:
            self.db.end_session(self.session_id, completed)
            self.session_id = None

    def _next_phase(self) -> None:
        f = self.settings_getter().focus
        if self.phase == "focus":
            self.completed_focus += 1
            nxt = "long_break" if self.completed_focus % f.sessions_before_long_break == 0 else "break"
            self.start(nxt)
        else:
            if f.auto_start_next: self.start("focus")
            else:
                self.phase, self.running = "idle", False
                self._persist(); self._emit()

    def tick(self) -> None:
        if self.phase == "idle" or not self.running:
            return
        if self.clock() >= self.end_ts:
            finished = self.phase
            self._close_session(True)
            self.on_complete(finished, finished != "focus")
            self._next_phase()
        else:
            self._emit()

    # -- restart recovery
    def restore(self) -> None:
        st = self.db.kv_get(KEY)
        if not st or st.get("phase", "idle") == "idle":
            return
        self.phase, self.running, self.end_ts = st["phase"], st["running"], st["end_ts"]
        self.remaining_s, self.planned_s = st["remaining_s"], st["planned_s"]
        self.completed_focus, self.session_id = st["completed_focus"], st["session_id"]
        if self.running and self.clock() >= self.end_ts:
            # the segment ended while MoiPet was closed: record it honestly instead of silently dropping it
            self.restored_note = f"Your {self.phase.replace('_', ' ')} finished while MoiPet was closed."
            self._close_session(True)
            self.phase, self.running = "idle", False
            self._persist()
        elif self.running:
            self.restored_note = "Resumed your session after restart."
        else:
            self.restored_note = "Paused session restored."
        self._emit()
