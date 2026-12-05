import pytest
from backend.core.behavior import BehaviourEngine, PetState, RULES
from backend.core.events import EventBus, Priority
from conftest import Clock


def engine(clock=None, quiet=(False, "22:00", "08:00")):
    bus, evs = EventBus(), []
    bus.subscribe(evs.append)
    e = BehaviourEngine(bus, clock or Clock(), lambda: quiet)
    return e, evs


def test_every_rule_reaches_its_state():
    for name, rule in RULES.items():
        e, _ = engine()
        assert e.trigger(name, force=True)
        assert e.state == rule.state


def test_event_payload_matches_schema():
    e, evs = engine()
    e.trigger("DROWSY_CHECKIN")
    p = [x for x in evs if x.type == "PET_STATE_CHANGED"][-1].payload
    assert p["state"] == "drowsy" and p["character_id"] == "default-dog" and p["priority"] == "high"


def test_timed_state_expires_back_to_idle():
    c = Clock(); e, _ = engine(c)
    e.trigger("PETTED"); assert e.state == PetState.HAPPY
    c.advance(10); e.expire()
    assert e.state == PetState.IDLE


def test_lower_priority_does_not_interrupt_higher():
    e, _ = engine()
    e.trigger("DROWSY_PERSISTENT")
    assert not e.trigger("BORED")
    assert e.state == PetState.ATTENTION


def test_higher_priority_interrupts():
    e, _ = engine()
    e.trigger("WATER_REMINDER")
    assert e.trigger("DROWSY_CHECKIN")
    assert e.state == PetState.DROWSY


def test_cooldown_prevents_repeated_notifications():
    c = Clock(); e, _ = engine(c)
    assert e.trigger("WATER_REMINDER")
    c.advance(20); e.expire()
    assert not e.trigger("WATER_REMINDER")       # cooldown 300 s
    c.advance(300)
    assert e.trigger("WATER_REMINDER")


def test_cooldown_scale_is_configurable():
    c = Clock(); e, _ = engine(c); e.set_cooldown_scale(0)
    assert e.trigger("WATER_REMINDER"); c.advance(11); e.expire()
    assert e.trigger("WATER_REMINDER")


def test_quiet_hours_suppress_low_priority_but_not_alerts():
    e, _ = engine(Clock(23, 0), quiet=(True, "22:00", "08:00"))
    assert not e.trigger("WATER_REMINDER")
    assert e.trigger("DROWSY_CHECKIN")           # safety-relevant alerts still pass


def test_quiet_hours_cross_midnight_and_off_during_day():
    assert engine(Clock(2, 0), quiet=(True, "22:00", "08:00"))[0].in_quiet_hours()
    assert not engine(Clock(12, 0), quiet=(True, "22:00", "08:00"))[0].in_quiet_hours()
    assert not engine(Clock(23, 0), quiet=(False, "22:00", "08:00"))[0].in_quiet_hours()


def test_sleep_suppresses_nonessential_and_resumes_after_interruption():
    c = Clock(); e, _ = engine(c)
    e.trigger("SLEEP_START", force=True)
    assert not e.trigger("WATER_REMINDER")
    assert not e.trigger("BORED")
    e.trigger("DROWSY_CHECKIN"); assert e.state == PetState.DROWSY
    c.advance(30); e.expire()
    assert e.state == PetState.SLEEPING          # resumed, not reset to idle


def test_focus_state_resumes_and_is_unobtrusive():
    c = Clock(); e, _ = engine(c)
    e.trigger("FOCUS_START", force=True)
    assert not e.trigger("CHECK_IN")
    e.trigger("DROWSY_CHECKIN"); c.advance(15); e.expire()
    assert e.state == PetState.FOCUS
    e.end("FOCUS_START"); assert e.state == PetState.IDLE


def test_wake_up_is_critical_and_overrides_sleep():
    e, _ = engine()
    e.trigger("SLEEP_START", force=True); e.end("SLEEP_START")
    assert e.trigger("WAKE_UP") and e.priority == Priority.CRITICAL


def test_unknown_event_raises():
    with pytest.raises(ValueError): engine()[0].trigger("NOPE")


def test_character_switch_republishes_state_with_new_character():
    e, evs = engine(); e.trigger("FOCUS_START", force=True); evs.clear()
    e.set_character("default-cat")
    p = evs[-1].payload
    assert p["character_id"] == "default-cat" and p["state"] == "focus"      # state preserved across the switch


def test_animation_resolver_and_say_are_emitted():
    e, evs = engine()
    e.animation_resolver = lambda cid, ev: {"animation": "celebrate", "sound": "happy", "say": "Yay"}
    e.trigger("FOCUS_COMPLETE")
    assert evs[-2].payload["animation"] == "celebrate" and evs[-1].type == "PET_SAY"


def test_talking_toggles_and_returns():
    e, _ = engine()
    e.set_talking(True); assert e.state == PetState.TALKING
    e.set_talking(False); assert e.state == PetState.IDLE
