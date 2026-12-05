from backend.core.config import ConfigStore
from backend.core.events import EventBus
from backend.productivity.focus import FocusEngine
from backend.productivity.sleep import SleepManager, next_occurrence
from backend.storage.db import Database
from conftest import Clock


def setup(tmp_path, clock=None):
    clock = clock or Clock(); cfg = ConfigStore(tmp_path / "c.json"); db = Database(tmp_path / "d.db"); bus = EventBus()
    done = []
    f = FocusEngine(db, bus, cfg.get, clock, on_complete=lambda p, b: done.append(p))
    return clock, cfg, db, bus, f, done


def test_focus_runs_to_completion_then_short_break(tmp_path):
    c, cfg, db, bus, f, done = setup(tmp_path)
    f.start(); assert f.phase == "focus" and f.remaining() == 1500
    c.advance(1499); f.tick(); assert f.phase == "focus"
    c.advance(2); f.tick()
    assert done == ["focus"] and f.phase == "break" and f.remaining() == 300
    assert db.focus_stats()["completed_total"] == 1


def test_long_break_after_configured_sessions(tmp_path):
    c, cfg, db, bus, f, done = setup(tmp_path)
    cfg.update({"focus": {"sessions_before_long_break": 2}})
    f.start(); c.advance(1501); f.tick(); assert f.phase == "break"
    c.advance(301); f.tick(); assert f.phase == "idle"      # no auto start
    f.start(); c.advance(1501); f.tick(); assert f.phase == "long_break"


def test_pause_resume_preserves_remaining(tmp_path):
    c, *_, f, done = setup(tmp_path)
    f.start(); c.advance(600); f.pause()
    c.advance(5000); f.tick(); assert f.phase == "focus" and f.remaining() == 900     # paused: clock ignored
    f.resume(); c.advance(100); assert f.remaining() == 800


def test_stop_records_abandoned_session(tmp_path):
    c, cfg, db, bus, f, done = setup(tmp_path)
    f.start(); f.stop(); assert f.phase == "idle"
    s = db.focus_stats(); assert s["completed_total"] == 0 and s["abandoned_total"] == 1


def test_auto_start_next(tmp_path):
    c, cfg, db, bus, f, done = setup(tmp_path); cfg.update({"focus": {"auto_start_next": True}})
    f.start(); c.advance(1501); f.tick(); c.advance(301); f.tick(); assert f.phase == "focus"


def test_session_survives_restart(tmp_path):
    c, cfg, db, bus, f, _ = setup(tmp_path)
    f.start(); c.advance(300)
    f2 = FocusEngine(db, bus, cfg.get, c); f2.restore()          # "restart"
    assert f2.phase == "focus" and f2.running and abs(f2.remaining() - 1200) < 1 and "Resumed" in f2.restored_note


def test_paused_session_survives_restart(tmp_path):
    c, cfg, db, bus, f, _ = setup(tmp_path)
    f.start(); c.advance(300); f.pause(); c.advance(9999)
    f2 = FocusEngine(db, bus, cfg.get, c); f2.restore()
    assert f2.phase == "focus" and not f2.running and f2.remaining() == 1200


def test_session_that_ended_while_closed_is_recorded_not_lost(tmp_path):
    c, cfg, db, bus, f, _ = setup(tmp_path)
    f.start(); c.advance(4000)
    f2 = FocusEngine(db, bus, cfg.get, c); f2.restore()
    assert f2.phase == "idle" and "finished while MoiPet was closed" in f2.restored_note and db.focus_stats()["completed_total"] == 1


def test_sleep_wakes_at_time_then_escalates_and_dismisses(tmp_path):
    c, cfg, db, bus, f, _ = setup(tmp_path)
    changes = []; s = SleepManager(db, bus, cfg.get, c, on_change=changes.append)
    s.start(wake_time="13:00")            # clock is 12:00
    c.advance(3500); s.tick(); assert s.state == "sleeping"
    c.advance(200); s.tick(); assert s.state == "ringing" and s.level == 1
    c.advance(31); s.tick(); assert s.level == 2
    c.advance(200); s.tick(); assert s.level == 4              # capped
    s.dismiss(); assert s.state == "awake" and changes[-1] == "awake"


def test_sleep_snooze_and_cancel(tmp_path):
    c, cfg, db, bus, f, _ = setup(tmp_path)
    s = SleepManager(db, bus, cfg.get, c); s.start(wake_ts=c() + 10); c.advance(11); s.tick()
    s.snooze(); assert s.state == "sleeping" and abs(s.wake_ts - (c() + 300)) < 1
    s.cancel(); assert s.state == "awake"


def test_no_escalation_when_disabled(tmp_path):
    c, cfg, db, bus, f, _ = setup(tmp_path); cfg.update({"sleep": {"escalate": False}})
    s = SleepManager(db, bus, cfg.get, c); s.start(wake_ts=c() + 1); c.advance(2); s.tick(); c.advance(500); s.tick(); assert s.level == 1


def test_sleep_state_restored_after_restart(tmp_path):
    c, cfg, db, bus, f, _ = setup(tmp_path)
    s = SleepManager(db, bus, cfg.get, c); s.start(wake_time="07:00")
    s2 = SleepManager(db, bus, cfg.get, c); s2.restore(); assert s2.state == "sleeping" and s2.wake_ts == s.wake_ts


def test_next_occurrence_rolls_to_tomorrow():
    c = Clock(12, 0); assert next_occurrence("13:00", c()) - c() == 3600
    assert next_occurrence("11:00", c()) - c() == 23 * 3600
