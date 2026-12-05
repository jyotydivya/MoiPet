"""Manual sleep mode + wake-up alarm with snooze and progressive intensity. Idle is never treated as sleep."""
from __future__ import annotations
import datetime as dt, time
from typing import Callable
from ..core.events import EventBus
from ..storage.db import Database

KEY = "sleep_state"
ESCALATE_EVERY_S = 30


def next_occurrence(hhmm: str, now_ts: float) -> float:
    h, m = map(int, hhmm.split(":"))
    now = dt.datetime.fromtimestamp(now_ts)
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if t <= now:
        t += dt.timedelta(days=1)
    return t.timestamp()


class SleepManager:
    def __init__(self, db: Database, bus: EventBus, settings_getter: Callable, clock: Callable[[], float] = time.time,
                 on_change: Callable[[str], None] | None = None) -> None:
        self.db, self.bus, self.settings_getter, self.clock = db, bus, settings_getter, clock
        self.on_change = on_change or (lambda s: None)
        self.state = "awake"      # awake | sleeping | ringing
        self.wake_ts = 0.0
        self.ring_start = 0.0
        self.level = 0

    def snapshot(self) -> dict:
        return {"state": self.state, "wake_ts": self.wake_ts, "level": self.level,
                "seconds_to_wake": max(0, round(self.wake_ts - self.clock())) if self.state == "sleeping" else 0}

    def _emit(self) -> None:
        self.db.kv_set(KEY, {"state": self.state, "wake_ts": self.wake_ts, "ring_start": self.ring_start})
        self.bus.emit("SLEEP_UPDATE", **self.snapshot())

    def start(self, wake_time: str | None = None, wake_ts: float | None = None) -> None:
        now = self.clock()
        self.wake_ts = wake_ts if wake_ts is not None else next_occurrence(wake_time or self.settings_getter().sleep.wake_time, now)
        self.state, self.level = "sleeping", 0
        self._emit(); self.on_change("sleeping")

    def cancel(self) -> None:
        self.state, self.level, self.wake_ts = "awake", 0, 0.0
        self._emit(); self.on_change("awake")

    dismiss = cancel

    def snooze(self) -> None:
        if self.state in ("ringing", "sleeping"):
            self.wake_ts = self.clock() + self.settings_getter().sleep.snooze_min * 60
            self.state, self.level = "sleeping", 0
            self._emit(); self.on_change("snoozed")

    def tick(self) -> None:
        now = self.clock()
        if self.state == "sleeping" and now >= self.wake_ts:
            self.state, self.ring_start, self.level = "ringing", now, 1
            self._emit(); self.on_change("ringing")
        elif self.state == "ringing":
            lvl = 1 + (int((now - self.ring_start) // ESCALATE_EVERY_S) if self.settings_getter().sleep.escalate else 0)
            lvl = min(lvl, 4)
            if lvl != self.level:
                self.level = lvl
                self._emit(); self.on_change("escalate")

    def restore(self) -> None:
        st = self.db.kv_get(KEY)
        if st and st.get("state") in ("sleeping", "ringing"):
            self.state, self.wake_ts, self.ring_start = st["state"], st["wake_ts"], st.get("ring_start", 0.0)
            self.level = 1 if self.state == "ringing" else 0
            self._emit(); self.on_change(self.state)
