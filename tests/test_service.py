import json
import pytest
from backend.services.app_service import CommandError
from desktop.web_channel import call_command
from conftest import Clock


def test_unknown_commands_and_bad_args_are_rejected(make_service):
    svc = make_service()
    for bad in ("os.system", "__class__", "get_state; drop", "", None, 5):
        with pytest.raises(CommandError): svc.dispatch(bad, [])
    with pytest.raises(CommandError): svc.dispatch("get_character", [1])
    with pytest.raises(CommandError): svc.dispatch("get_state", [1, 2, 3, 4, 5])
    with pytest.raises(CommandError): svc.dispatch("set_character", [{"id": 1}])


def test_frontend_cannot_supply_filesystem_paths(make_service):
    svc = make_service()
    # file selection only happens through native dialogs the user operates; the bridge has no path-taking commands
    names = set(svc.build_commands())
    assert not {"set_model_path", "read_file", "import_character_path", "exec", "open_path"} & names
    svc.host.picked["model"] = None
    assert svc.dispatch("browse_model", []) == {"ok": False, "error": "cancelled"}


def test_channel_json_layer(make_service):
    svc = make_service()
    r = json.loads(call_command(svc, None, "get_state", "[]")); assert r["ok"] and r["result"]["pet"]["character_id"] == "default-dog"
    assert not json.loads(call_command(svc, None, "nope", "[]"))["ok"]
    assert not json.loads(call_command(svc, None, "get_state", "{bad"))["ok"]
    assert not json.loads(call_command(svc, None, "win.drag_move", "[1,2]"))["ok"]       # window command without window handler
    assert not json.loads(call_command(svc, None, "chat_send", json.dumps(["x" * 300000])))["ok"]
    assert not json.loads(call_command(svc, None, "a" * 100, "[]"))["ok"]
    assert call_command(svc, lambda n, a: {"ok": True}, "win.drag_end", "[]")


def test_invalid_settings_rejected_without_change(make_service):
    svc = make_service()
    r = svc.dispatch("update_settings", [{"focus": {"focus_min": 9999}}]); assert not r["ok"] and "focus_min" in r["error"]
    assert svc.settings.focus.focus_min == 25
    with pytest.raises(CommandError): svc.dispatch("update_settings", ["x"])


def test_camera_is_never_started_by_default(make_service):
    svc = make_service(); svc.start()
    assert svc.camera.state == "stopped" and not svc.camera.active and svc.settings.camera.enabled is False


def test_camera_requires_explicit_consent(make_service):
    svc = make_service()
    r = svc.dispatch("camera_enable", [True, False]); assert not r["ok"] and not svc.settings.camera.enabled
    r = svc.dispatch("update_settings", [{"camera": {"enabled": True}}]); assert svc.settings.camera.enabled is False   # cannot bypass consent via settings
    assert not svc.camera.active


def test_camera_enable_disable_cycle_releases_device(make_service):
    from test_perception import FakeSource, FakeEstimator, wait
    src = FakeSource(); svc = make_service(camera_factories=(lambda: src, lambda: FakeEstimator()))
    assert svc.dispatch("camera_enable", [True, True])["ok"] and wait(lambda: svc.camera.state == "running")
    svc.dispatch("camera_enable", [False, True]); wait(lambda: not svc.camera.active)
    assert src.released == 1 and svc.camera.state == "stopped" and svc.settings.camera.enabled is False


def test_camera_failure_does_not_crash_app(make_service, events):
    from test_perception import FakeSource, FakeEstimator, wait
    svc = make_service(camera_factories=(lambda: FakeSource(opens=False), lambda: FakeEstimator())); svc.bus.subscribe(events.append)
    svc.dispatch("camera_enable", [True, True]); assert wait(lambda: svc.camera.state == "unavailable")
    svc.tick(); assert events.of("CAMERA_STATE")[-1].payload["state"] == "unavailable"


def test_sleep_mode_stops_camera_and_suppresses_reminders(make_service):
    from test_perception import FakeSource, FakeEstimator, wait
    c = Clock(); src = FakeSource(); svc = make_service(clock=c, camera_factories=(lambda: src, lambda: FakeEstimator()))
    svc.dispatch("camera_enable", [True, True]); wait(lambda: svc.camera.state == "running")
    svc.dispatch("sleep_start", ["13:00"]); wait(lambda: not svc.camera.active)
    assert svc.behaviour.state.value == "sleeping" and src.released == 1
    c.advance(1800)
    for _ in range(5): svc.tick()
    assert svc.behaviour.state.value == "sleeping"      # 60 min water reminder not due yet; and would be suppressed anyway
    svc.config.update({"behaviour": {"water_frequency_min": 1}}); c.advance(600)
    for _ in range(5): svc.tick()
    assert svc.behaviour.state.value == "sleeping"


def test_wake_alarm_rings_escalates_and_dismiss_stops(make_service):
    c = Clock(); svc = make_service(clock=c)
    svc.dispatch("sleep_start", ["12:30"]); c.advance(1801)
    svc.tick(); assert svc.sleep.state == "ringing" and svc.behaviour.state.value == "attention"
    alarm = [x for x in svc.host.sounds if x[0] != "snore"]
    assert alarm and alarm[0][0] == "alert" and not any(x[0] == "bark" for x in alarm)      # bark only joins as intensity rises
    c.advance(65); svc.tick(); assert svc.sleep.level >= 3
    assert any(s[0] == "bark" for s in svc.host.sounds)      # character sound joins in as intensity rises
    n = len(svc.host.sounds); svc.dispatch("sleep_cancel", []); c.advance(10); svc.tick()
    assert len(svc.host.sounds) == n and svc.behaviour.state.value != "attention"


def test_bark_can_be_disabled_for_alarm(make_service):
    c = Clock(); svc = make_service(clock=c); svc.config.update({"sleep": {"bark_enabled": False}})
    svc.dispatch("sleep_start", ["12:01"]); c.advance(61); svc.tick(); c.advance(100); svc.tick()
    assert not any(s[0] == "bark" for s in svc.host.sounds)


def test_idle_alert_after_threshold_and_return_greeting(make_service, events):
    idle = {"v": 0.0}; c = Clock(); svc = make_service(clock=c, idle_provider=lambda: idle["v"]); svc.bus.subscribe(events.append)
    idle["v"] = 601
    for _ in range(5): svc.tick()
    p = [e for e in events.of("PET_STATE_CHANGED") if e.payload.get("event") == "IDLE_ALERT"]
    assert p and p[0].payload["state"] == "attention" and events.of("ACTIVITY_IDLE")
    assert any(s[0] in ("bark", "alert") for s in svc.host.sounds)
    idle["v"] = 1; c.advance(1)
    for _ in range(5): svc.tick()
    assert [e for e in events.of("PET_STATE_CHANGED") if e.payload.get("event") == "USER_RETURNED"]


def test_idle_alert_can_be_disabled_and_idle_is_not_sleep(make_service):
    idle = {"v": 5000.0}; svc = make_service(idle_provider=lambda: idle["v"]); svc.config.update({"behaviour": {"idle_alert_enabled": False}})
    for _ in range(10): svc.tick()
    assert svc.behaviour.state.value != "attention" and svc.sleep.state == "awake" and svc.behaviour.state.value != "sleeping"


def test_idle_alert_ignores_sleeping_user(make_service):
    idle = {"v": 5000.0}; svc = make_service(idle_provider=lambda: idle["v"]); svc.dispatch("sleep_start", ["23:00"])
    for _ in range(10): svc.tick()
    assert svc.behaviour.state.value == "sleeping"


def test_idle_bark_off_means_silent(make_service):
    idle = {"v": 700.0}; svc = make_service(idle_provider=lambda: idle["v"]); svc.config.update({"behaviour": {"idle_bark": False}})
    for _ in range(5): svc.tick()
    assert svc.host.sounds == []


def test_character_switch_preserves_focus_chat_settings_and_state(make_service):
    c = Clock(); svc = make_service(clock=c); svc.chat.load_model(blocking=True)
    svc.dispatch("update_settings", [{"focus": {"focus_min": 40}, "sound": {"master_volume": .3}}])
    svc.dispatch("focus_start", []); c.advance(120)
    svc.dispatch("chat_send", ["hi"]); svc.chat.wait()
    svc.dispatch("set_character", ["default-cat"]); svc.dispatch("set_character", ["default-cube3d"])
    assert svc.focus.phase == "focus" and svc.focus.running and round(svc.focus.remaining()) == 2280
    assert len(svc.chat.history()) == 2 and svc.settings.focus.focus_min == 40 and svc.settings.sound.master_volume == .3
    assert svc.behaviour.character_id == "default-cube3d" and svc.behaviour.state.value == "focus"
    assert svc.settings.pet.active_character == "default-cube3d"


def test_switch_dog_frieren_dog_without_restart_keeps_state(make_service):
    c = Clock(); svc = make_service(clock=c)
    svc.dispatch("focus_start", [])
    for cid in ("frieren", "default-dog", "frieren"):
        svc.dispatch("set_character", [cid])
        assert svc.settings.pet.active_character == cid and svc.behaviour.character_id == cid
        assert svc.focus.running and svc.behaviour.state.value == "focus"
        assert svc.characters.state_animation(cid, "focus") == "sit"
    svc.behaviour.end("FOCUS_START"); svc.behaviour.trigger("PETTED", force=True)
    assert svc.characters.get("frieren").manifest.animations["jump"].frames == 8
    svc.dispatch("set_character", ["default-dog"]); assert svc.settings.pet.active_character == "default-dog"


def test_remove_active_custom_character_falls_back(make_service, tmp_path):
    from test_characters import make_pack
    svc = make_service(); svc.host.picked["x"] = None
    r = svc._import_character(str(make_pack(tmp_path))); assert r["ok"]
    svc.dispatch("set_character", ["frieren-test"]); svc.dispatch("remove_character", ["frieren-test"])
    assert svc.settings.pet.active_character == "default-dog"


def test_import_rejects_malicious_pack_via_command(make_service, tmp_path):
    from test_characters import make_pack
    svc = make_service(); r = svc._import_character(str(make_pack(tmp_path, files={"a.png": b"x", "run.bat": b"del *"})))
    assert not r["ok"] and "not allowed" in r["error"]


def test_focus_complete_celebrates_and_character_reacts(make_service, events):
    c = Clock(); svc = make_service(clock=c); svc.bus.subscribe(events.append)
    svc.dispatch("focus_start", []); c.advance(1501); svc.tick()
    ev = [e for e in events.of("PET_STATE_CHANGED") if e.payload.get("event") == "FOCUS_COMPLETE"]
    assert ev and ev[0].payload["state"] == "celebrating" and svc.focus.phase == "break"


def test_sounds_respect_mute_quiet_focus_and_categories(make_service):
    c = Clock(); svc = make_service(clock=c)
    assert svc.play("bark") and svc.host.sounds[-1][0] == "bark"
    svc.config.update({"sound": {"muted": True}}); n = len(svc.host.sounds); assert not svc.play("bark") and len(svc.host.sounds) == n
    svc.config.update({"sound": {"muted": False, "category_enabled": {"bark": False}}}); assert not svc.play("bark")
    svc.config.update({"sound": {"category_enabled": {"bark": True}}}); svc.dispatch("focus_start", []); assert not svc.play("bark")    # silent in focus
    svc.config.update({"sound": {"focus_sounds": True}}); assert svc.play("bark")


def test_character_specific_sound_override(make_service, tmp_path):
    import json, wave
    from test_characters import minimal, make_pack
    m = minimal(sounds={"bark": "snd.wav"})
    d = make_pack(tmp_path, m, {"a.png": b"x", "snd.wav": b"RIFF"})
    svc = make_service(); svc._import_character(str(d)); svc.dispatch("set_character", ["frieren-test"])
    svc.play("bark", force=True); assert svc.host.sounds[-1][0] == "snd"


def test_cleaning_overlay_and_character_modes(make_service, events):
    c = Clock(); svc = make_service(clock=c); svc.bus.subscribe(events.append)
    assert svc.dispatch("cleaning_start", ["both"])["ok"]
    assert ("overlay", (True,)) in svc.host.calls and ("walk_clean", (True,)) in svc.host.calls and svc.behaviour.state.value == "cleaning"
    c.advance(20); svc.tick()
    assert ("overlay", (False,)) in svc.host.calls and events.of("CLEANING_STOP")[-1].payload["done"] and svc.behaviour.state.value == "happy"
    with pytest.raises(CommandError): svc.dispatch("cleaning_start", ["rm -rf"])


def test_cleaning_can_be_disabled(make_service):
    svc = make_service(); svc.config.update({"behaviour": {"cleaning_effects": False}})
    assert not svc.dispatch("cleaning_start", ["overlay"])["ok"] and not svc.host.calls


def test_water_reminder_and_quiet_hours(make_service):
    c = Clock(); svc = make_service(clock=c); svc.config.update({"behaviour": {"water_frequency_min": 30}})
    c.advance(1801)
    for _ in range(5): svc.tick()
    assert svc.behaviour.state.value == "attention"
    c2 = Clock(23, 0); s2 = make_service(clock=c2); s2.config.update({"behaviour": {"water_frequency_min": 1}, "pet": {"quiet_hours": {"enabled": True}}})
    c2.advance(120)
    for _ in range(5): s2.tick()
    assert s2.behaviour.state.value == "happy" or s2.behaviour.state.value == "idle"    # startup/none, never 'attention'
    assert s2.behaviour.state.value != "attention"


def test_state_snapshot_is_json_serialisable(make_service):
    json.dumps(make_service().state_snapshot())


def test_drowsiness_levels_trigger_pet_and_persistent_bark(make_service, events):
    from backend.perception.drowsiness import Reading
    svc = make_service(); svc.bus.subscribe(events.append)
    svc._camera_reading(Reading("closed", .1, .1, 1.6, 1.0, "checkin", 1))
    svc._camera_reading(Reading("closed", .1, .1, 6.1, 1.0, "persistent", 1))
    states = [e.payload["event"] for e in events.of("PET_STATE_CHANGED")]
    assert "DROWSY_CHECKIN" in states and "DROWSY_PERSISTENT" in states and any(s[0] == "bark" for s in svc.host.sounds)
    svc.host.sounds.clear(); svc.config.update({"camera": {"bark_on_persistent": False}}); svc.behaviour._last_fired.clear()
    svc._camera_reading(Reading("closed", .1, .1, 6.1, 1.0, "persistent", 1))
    assert not any(s[0] == "bark" for s in svc.host.sounds)


def test_shutdown_is_clean(make_service):
    svc = make_service(); svc.start(); svc.shutdown()
    with pytest.raises(Exception): svc.db.recent_messages()      # sqlite closed


def test_idle_antics_stretch_or_play_then_respect_calm_rules(make_service, events):
    c = Clock(); svc = make_service(clock=c); svc.bus.subscribe(events.append); svc.behaviour.end("STARTUP"); c.advance(10); svc.behaviour.expire()
    for _ in range(5): svc.tick()
    assert svc._idle_since is not None
    c.advance(400)
    for _ in range(5): svc.tick()
    ev = [e.payload["event"] for e in events.of("PET_STATE_CHANGED") if e.payload.get("reason") == "trigger"]
    assert "BORED" in ev[-1:] or "PLAY" in ev[-1:]
    anim = [e.payload["animation"] for e in events.of("PET_STATE_CHANGED")][-1]; assert anim in ("stretch", "play")


def test_no_antics_when_wander_off_or_sleeping(make_service):
    c = Clock(); svc = make_service(clock=c); svc.config.update({"pet": {"wander": False}}); c.advance(10); svc.behaviour.expire()
    for _ in range(5): svc.tick()
    assert svc._idle_since is None
    svc.config.update({"pet": {"wander": True}}); svc.dispatch("sleep_start", ["23:00"])
    for _ in range(5): svc.tick()
    assert svc._idle_since is None


def test_old_default_pet_size_is_migrated_once(make_service):
    svc = make_service(); svc.config.update({"pet": {"pet_size": 180}}); svc.start()
    assert svc.settings.pet.pet_size == 220
    svc.config.update({"pet": {"pet_size": 180}}); svc.start(); assert svc.settings.pet.pet_size == 180     # user's later choice respected
