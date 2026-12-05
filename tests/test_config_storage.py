import json
import pytest
from backend.core.config import ConfigStore, Settings, migrate_legacy
from backend.core.events import EventBus, make_event
from backend.storage.db import Database


def test_defaults_are_privacy_safe():
    s = Settings()
    assert s.camera.enabled is False and s.camera.consent_given is False
    assert s.model.cloud_enabled is False and s.model.gguf_path == ""
    assert s.behaviour.idle_threshold_min == 10
    assert s.sound.speak_responses is False


def test_update_persists_and_reloads(tmp_path):
    c = ConfigStore(tmp_path / "s.json")
    c.update({"focus": {"focus_min": 50}, "pet": {"quiet_hours": {"enabled": True}}})
    c2 = ConfigStore(tmp_path / "s.json")
    assert c2.get().focus.focus_min == 50 and c2.get().pet.quiet_hours.enabled and c2.get().pet.quiet_hours.start == "22:00"


def test_invalid_patch_is_rejected_and_state_unchanged(tmp_path):
    c = ConfigStore(tmp_path / "s.json")
    with pytest.raises(Exception): c.update({"focus": {"focus_min": 0}})
    with pytest.raises(Exception): c.update({"pet": {"quiet_hours": {"start": "25:99"}}})
    assert c.get().focus.focus_min == 25


def test_corrupt_file_falls_back_to_defaults(tmp_path):
    p = tmp_path / "s.json"; p.write_text("{not json")
    assert ConfigStore(p).get() == Settings()
    assert (tmp_path / "s.corrupt.json").exists()


def test_unknown_keys_are_ignored(tmp_path):
    p = tmp_path / "s.json"; p.write_text(json.dumps({"focus": {"focus_min": 30, "evil": 1}, "zzz": 5}))
    assert ConfigStore(p).get().focus.focus_min == 30


def test_legacy_migration_never_copies_api_key():
    patch = migrate_legacy({"waterFrequency": 45, "petSize": 200, "apiKey": "sk-secret", "quietHours": {"enabled": True, "start": "21:00", "end": "07:00"}})
    assert "sk-secret" not in json.dumps(patch)
    s = Settings.model_validate({"behaviour": patch["behaviour"], "pet": patch["pet"]})
    assert s.behaviour.water_frequency_min == 45 and s.pet.pet_size == 200 and s.pet.quiet_hours.start == "21:00"


def test_event_schema_rejects_unknown_type():
    with pytest.raises(ValueError): make_event("DO_EVIL")
    assert make_event("PET_SAY", text="hi").payload["text"] == "hi"


def test_bus_isolates_broken_subscriber():
    bus, seen = EventBus(), []
    bus.subscribe(lambda e: 1 / 0); bus.subscribe(seen.append)
    bus.emit("PET_SAY", text="x")
    assert len(seen) == 1


def test_db_chat_history_persists_across_reopen(tmp_path):
    d = Database(tmp_path / "a.db"); d.add_message("user", "hi", "default-dog"); d.add_message("assistant", "woof", "default-dog"); d.close()
    d2 = Database(tmp_path / "a.db")
    assert [m["content"] for m in d2.recent_messages()] == ["hi", "woof"]


def test_db_memories_dedupe_and_delete(tmp_path):
    d = Database(tmp_path / "a.db"); d.add_memory("likes tea"); d.add_memory("likes tea")
    m = d.memories(); assert len(m) == 1
    d.delete_memory(m[0]["id"]); assert d.memories() == []


def test_db_focus_stats_and_kv(tmp_path):
    d = Database(tmp_path / "a.db")
    a = d.start_session("focus", 1500); d.end_session(a, True)
    b = d.start_session("focus", 1500); d.end_session(b, False)
    st = d.focus_stats(); assert st["completed_total"] == 1 and st["minutes_total"] == 25 and st["abandoned_total"] == 1
    d.kv_set("k", {"a": [1, 2]}); assert d.kv_get("k") == {"a": [1, 2]} and d.kv_get("none", 7) == 7
