"""Centralised pet behaviour engine (explicit state machine).

All pet-state decisions go through `BehaviourEngine.trigger()`. Nothing in the frontend decides
what the pet does - it only renders the state/animation this engine publishes.
Time is injected (`clock`) so transitions, cooldowns and quiet hours are unit-testable.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable
from .events import EventBus, Priority, PRIORITY_RANK


class PetState(str, Enum):
    IDLE = "idle"; WALKING = "walking"; PLAYING = "playing"; HAPPY = "happy"; SAD = "sad"
    SLEEPING = "sleeping"; FOCUS = "focus"; BORED = "bored"; ATTENTION = "attention"
    DROWSY = "drowsy"; CLEANING = "cleaning"; CELEBRATING = "celebrating"; TALKING = "talking"


# Behavioural events (what happened) -> (target state, priority, how long to hold, base state afterwards)
@dataclass(frozen=True)
class Rule:
    state: PetState
    priority: Priority
    hold_s: float | None          # None = stays until explicitly cleared
    cooldown_s: float = 0.0       # per-event repeat suppression
    respects_quiet: bool = True   # suppressed during quiet hours / sleep / focus (unless priority>=HIGH)
    event_name: str | None = None


RULES: dict[str, Rule] = {
    "STARTUP":         Rule(PetState.HAPPY, Priority.NORMAL, 4, 0, False),
    "SUMMONED":        Rule(PetState.HAPPY, Priority.NORMAL, 4, 0, False),
    "USER_RETURNED":   Rule(PetState.HAPPY, Priority.NORMAL, 5, 30, False),
    "CHECK_IN":        Rule(PetState.ATTENTION, Priority.LOW, 8, 60),
    "WATER_REMINDER":  Rule(PetState.ATTENTION, Priority.NORMAL, 10, 300),
    "IDLE_ALERT":      Rule(PetState.ATTENTION, Priority.NORMAL, 12, 120),
    "BORED":           Rule(PetState.BORED, Priority.LOW, 8, 600),
    "PLAY":            Rule(PetState.PLAYING, Priority.LOW, 6, 0, False),
    "PETTED":          Rule(PetState.HAPPY, Priority.NORMAL, 3, 0, False),
    "SAD":             Rule(PetState.SAD, Priority.LOW, 6, 60),
    "WALK":            Rule(PetState.WALKING, Priority.LOW, 5, 0, False),
    "SLEEP_START":     Rule(PetState.SLEEPING, Priority.HIGH, None, 0, False),
    "WAKE_UP":         Rule(PetState.ATTENTION, Priority.CRITICAL, None, 0, False),
    "FOCUS_START":     Rule(PetState.FOCUS, Priority.NORMAL, None, 0, False),
    "FOCUS_BREAK":     Rule(PetState.HAPPY, Priority.NORMAL, 6, 0, False),
    "FOCUS_COMPLETE":  Rule(PetState.CELEBRATING, Priority.NORMAL, 8, 0, False),
    "DROWSY_CHECKIN":  Rule(PetState.DROWSY, Priority.HIGH, 10, 60, False),
    "DROWSY_REPEATED": Rule(PetState.DROWSY, Priority.HIGH, 12, 120, False),
    "DROWSY_PERSISTENT": Rule(PetState.ATTENTION, Priority.CRITICAL, 15, 60, False),
    "CLEANING_START":  Rule(PetState.CLEANING, Priority.NORMAL, None, 0, False),
    "TALK_START":      Rule(PetState.TALKING, Priority.LOW, None, 0, False),
}

# State that the pet falls back to when a timed state expires.
def _is_quiet_time(now_struct: time.struct_time, start: str, end: str) -> bool:
    cur = now_struct.tm_hour * 60 + now_struct.tm_min
    sh, sm = map(int, start.split(":")); eh, em = map(int, end.split(":"))
    s, e = sh * 60 + sm, eh * 60 + em
    if s == e:
        return False
    return s <= cur < e if s < e else (cur >= s or cur < e)


@dataclass
class _Held:
    event: str
    rule: Rule
    until: float | None


class BehaviourEngine:
    def __init__(self, bus: EventBus, clock: Callable[[], float] = time.time,
                 quiet_provider: Callable[[], tuple[bool, str, str]] | None = None) -> None:
        self.bus = bus
        self.clock = clock
        self.quiet_provider = quiet_provider or (lambda: (False, "22:00", "08:00"))
        self.character_id = "default-dog"
        self.animation_resolver: Callable[[str, str], dict] | None = None  # (character_id, event)->{animation,sound,say}
        self.state = PetState.IDLE
        self.priority = Priority.LOW
        self._current: _Held | None = None
        self._base: PetState = PetState.IDLE        # "resumed" state: focus / sleeping persist under interruptions
        self._base_event: str | None = None
        self._last_fired: dict[str, float] = {}
        self._cooldown_scale = 1.0
        self.talking = False
        self.history: list[tuple[float, str, str]] = []

    # -- configuration
    def set_character(self, character_id: str) -> None:
        self.character_id = character_id
        self._publish(self._current.event if self._current else (self._base_event or "IDLE"), reason="character_switch")

    def set_cooldown_scale(self, scale: float) -> None:
        self._cooldown_scale = max(0.0, scale)

    # -- queries
    def in_quiet_hours(self) -> bool:
        enabled, s, e = self.quiet_provider()
        return enabled and _is_quiet_time(time.localtime(self.clock()), s, e)

    def _suppressed(self, rule: Rule) -> bool:
        if not rule.respects_quiet or PRIORITY_RANK[rule.priority] >= PRIORITY_RANK[Priority.HIGH]:
            return False
        if self.in_quiet_hours():
            return True
        return self._base in (PetState.SLEEPING, PetState.FOCUS) and rule.priority != Priority.CRITICAL

    # -- main entry
    def trigger(self, event: str, *, say: str | None = None, force: bool = False) -> bool:
        """Request a behaviour. Returns True if it was accepted and published."""
        rule = RULES.get(event)
        if rule is None:
            raise ValueError(f"unknown behaviour event {event}")
        now = self.clock()
        self.expire()
        if not force:
            if self._suppressed(rule):
                return False
            last = self._last_fired.get(event)
            if last is not None and now - last < rule.cooldown_s * self._cooldown_scale:
                return False
            # do not let a lower-priority event interrupt a more important running one
            if self._current and PRIORITY_RANK[rule.priority] < PRIORITY_RANK[self._current.rule.priority]:
                return False
            if (self._current and event == self._current.event):
                return False
        self._last_fired[event] = now
        if rule.hold_s is None:
            self._base, self._base_event = rule.state, event  # persistent states become the resume target
            self._current = _Held(event, rule, None)
        else:
            self._current = _Held(event, rule, now + rule.hold_s)
        self._set_state(rule.state, rule.priority)
        self._publish(event, say=say)
        return True

    def end(self, event: str) -> None:
        """Explicitly end a persistent state (e.g. sleep cancelled, focus stopped)."""
        if self._base_event == event:
            self._base, self._base_event = PetState.IDLE, None
        if self._current and self._current.event == event:
            self._current = None
        self._resume()

    def expire(self) -> None:
        """Called periodically (and before each trigger) to resume the base state when a timed state elapses."""
        if self._current and self._current.until is not None and self.clock() >= self._current.until:
            self._current = None
            self._resume()

    def _resume(self) -> None:
        if self._current:
            return
        self._set_state(self._base, Priority.LOW)
        self._publish(self._base_event or "IDLE", reason="resume")

    def set_talking(self, talking: bool) -> None:
        if talking == self.talking:
            return
        self.talking = talking
        if talking:
            if self.state in (PetState.IDLE, PetState.HAPPY, PetState.WALKING):
                self.trigger("TALK_START", force=True)
        else:
            self.end("TALK_START")

    def _set_state(self, state: PetState, prio: Priority) -> None:
        self.history.append((self.clock(), self.state.value, state.value))
        del self.history[:-200]
        self.state, self.priority = state, prio

    def _publish(self, event: str, say: str | None = None, reason: str = "trigger") -> None:
        info = self.animation_resolver(self.character_id, event) if self.animation_resolver else {}
        payload = {"state": self.state.value, "character_id": self.character_id, "priority": self.priority.value,
                   "event": event, "reason": reason, "animation": info.get("animation") or self.state.value,
                   "sound": info.get("sound"), "movement": info.get("movement")}
        text = say or info.get("say")
        self.bus.emit("PET_STATE_CHANGED", **payload)
        if text and reason == "trigger":
            self.bus.emit("PET_SAY", text=text, character_id=self.character_id, priority=self.priority.value)
