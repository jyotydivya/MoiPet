"""AppService: wires every backend subsystem together and exposes a strictly allow-listed command API.

The Qt layer calls `dispatch(name, args)`; only names in `build_commands()` are callable, and each command validates its input.
"""
from __future__ import annotations
import json, logging, logging.handlers, random, threading, time, urllib.request
from pathlib import Path
from typing import Any, Callable
from pydantic import ValidationError

from ..audio.sounds import CATEGORIES, SoundLibrary, SoundPolicy
from ..audio.speech import PiperEngine, SpeechQueue
from ..characters.manager import CharacterManager, PackError, STATE_TO_ANIM
from ..core import paths
from ..core.behavior import BehaviourEngine
from ..core.config import ConfigStore, migrate_legacy
from ..core.events import Event, EventBus
from ..intelligence.chat import ChatService
from ..intelligence.llm import load_api_key, store_api_key
from ..perception.activity import ActivityMonitor, system_idle_seconds
from ..perception.camera import CameraWorker, CvFrameSource, MediaPipeEyeEstimator
from ..perception.drowsiness import DetectorConfig, DrowsinessDetector
from ..productivity.focus import FocusEngine
from ..productivity.sleep import SleepManager
from ..storage.db import Database
from .host import NullHost

log = logging.getLogger("moipet")
FACE_MODEL_URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
CLEAN_SECONDS = 14


def setup_logging(data_dir: Path) -> None:
    root = logging.getLogger("moipet")
    if root.handlers:
        return
    root.setLevel(logging.INFO)
    h = logging.handlers.RotatingFileHandler(data_dir / "moipet.log", maxBytes=512_000, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(h)


class CommandError(Exception):
    pass


def _str(v: Any, name: str, maxlen: int = 2000) -> str:
    if not isinstance(v, str) or len(v) > maxlen:
        raise CommandError(f"{name} must be a string")
    return v


class AppService:
    def __init__(self, data_dir: Path | None = None, host: Any = None, clock: Callable[[], float] = time.time,
                 builtin_packs: Path | None = None, idle_provider: Callable[[], float] = system_idle_seconds,
                 camera_factories: tuple | None = None, chat_backend_factory=None, legacy_settings: Path | None = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else paths.data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        setup_logging(self.data_dir)
        self.host = host or NullHost()
        self.clock = clock
        self.lock = threading.RLock()
        self.bus = EventBus()
        self.config = ConfigStore(self.data_dir / "settings.json")
        if legacy_settings and legacy_settings.exists() and not (self.data_dir / "settings.json").exists():
            try:
                self.config.update(migrate_legacy(json.loads(legacy_settings.read_text("utf-8"))))
                log.info("migrated legacy settings")
            except Exception:
                log.warning("legacy settings migration failed")
        self.db = Database(self.data_dir / "moipet.db")
        user_packs = self.data_dir / "character_packs"
        user_packs.mkdir(exist_ok=True)
        self.characters = CharacterManager(builtin_packs or paths.builtin_packs_dir(), user_packs)
        s = self.config.get
        self.behaviour = BehaviourEngine(self.bus, clock, lambda: (s().pet.quiet_hours.enabled, s().pet.quiet_hours.start, s().pet.quiet_hours.end))
        self.behaviour.animation_resolver = self._resolve_animation
        self.focus = FocusEngine(self.db, self.bus, s, clock, on_complete=self._focus_complete)
        self.sleep = SleepManager(self.db, self.bus, s, clock, on_change=self._sleep_changed)
        self.activity = ActivityMonitor(idle_provider, s().behaviour.idle_threshold_min * 60)
        self.sound_lib = SoundLibrary(self.data_dir / "sounds")
        self.policy = SoundPolicy(s, self.behaviour.in_quiet_hours, lambda: self.focus.phase == "focus" and self.focus.running,
                                  lambda: self.sleep.state == "sleeping")
        self.speech = SpeechQueue(self._speech_engine, lambda: s().sound.speak_responses and not s().sound.muted,
                                  lambda b: self.bus.emit("SPEECH_STATE", speaking=b))
        self._piper: PiperEngine | None = None
        self.chat = ChatService(self.db, self.bus, s, self._persona, chat_backend_factory)
        self.detector = DrowsinessDetector(self._detector_cfg())
        sf, ef = camera_factories or (lambda: CvFrameSource(s().camera.device_index), lambda: MediaPipeEyeEstimator(self._face_model_path()))
        self.camera = CameraWorker(sf, ef, self.detector, self._camera_state, self._camera_reading, fps=s().camera.fps)
        self._last_metrics = 0.0
        self.camera_msg = ""
        self._last_water = clock()
        self._last_visit = clock()
        self._last_alarm_sound = 0.0
        self._cleaning_until = 0.0
        self._cleaning_mode = ""
        self._tick_n = 0
        self._rng = random.Random()
        self._idle_since: float | None = None
        self._next_antic = 0.0
        self._cmds: dict[str, Callable[..., Any]] | None = None
        self.bus.subscribe(self._on_event)

    # ------------------------------------------------------------------ helpers
    @property
    def settings(self):
        return self.config.get()

    def _persona(self) -> tuple[str, str]:
        cid = self.settings.pet.active_character
        try:
            return self.characters.voice_prompt(cid), self.characters.get(cid).manifest.name
        except PackError:
            return "You are a friendly desktop pet. Reply briefly.", "Pet"

    def _resolve_animation(self, cid: str, event: str) -> dict:
        info = self.characters.adapt(cid, event)
        info["animation"] = (self.characters.resolve_animation(cid, info["animation"]) if info.get("animation")
                             else self.characters.state_animation(cid, self.behaviour.state.value))
        return info

    def _detector_cfg(self) -> DetectorConfig:
        c = self.settings.camera
        return DetectorConfig(closed_threshold=c.ear_closed_threshold, open_baseline=c.ear_open_baseline, closure_seconds=c.closure_seconds,
                              persistent_seconds=c.persistent_seconds, repeat_window_s=c.repeat_window_s, repeat_count=c.repeat_count)

    def _face_model_path(self) -> str:
        p = self.settings.camera.face_model_path
        for cand in (p, str(paths.models_dir() / "face_landmarker.task"), str(self.data_dir / "face_landmarker.task")):
            if cand and Path(cand).is_file():
                return cand
        return ""

    def character_voice_category(self) -> str:
        try:
            t = self.characters.get(self.settings.pet.active_character).manifest.character_type
        except PackError:
            t = ""
        return {"dog": "bark", "cat": "meow"}.get(t, "alert")

    def play(self, category: str, *, force: bool = False, alarm: bool = False, volume_scale: float = 1.0) -> bool:
        vol = self.policy.decide(category, force=force, alarm=alarm)
        if vol is None:
            return False
        path = None
        try:
            info = self.characters.get(self.settings.pet.active_character)
            rel = info.manifest.sounds.get(category)
            if rel:
                path = self.characters.resolve_asset(info.manifest.id, rel)
        except PackError:
            pass
        path = path or self.sound_lib.builtin(category)
        self.host.play_sound(path, max(0.0, min(1.0, vol * volume_scale)))
        return True

    # ------------------------------------------------------------------ behaviour glue
    def trigger(self, event: str, say: str | None = None, force: bool = False) -> bool:
        with self.lock:
            return self.behaviour.trigger(event, say=say, force=force)

    def _on_event(self, ev: Event) -> None:
        if ev.type == "PET_STATE_CHANGED" and ev.payload.get("reason") == "trigger":
            p = ev.payload
            snd, event = p.get("sound"), p.get("event")
            if event == "IDLE_ALERT" and not self.settings.behaviour.idle_bark:
                snd = None
            if event == "WAKE_UP":
                snd = None            # the alarm loop (tick) owns wake-up audio so volume/escalation/bark settings are honoured
            if event == "DROWSY_PERSISTENT" and not self.settings.camera.bark_on_persistent and snd:
                snd = "alert"
            if snd in CATEGORIES:
                self.play(snd, force=event == "WAKE_UP")
            if p.get("movement"):
                try:
                    self.host.perform_movement(p["movement"])
                except Exception:
                    log.exception("movement failed")
        elif ev.type == "PET_SAY":
            self.speech.say(ev.payload.get("text", ""), self._voice())
        elif ev.type == "CHAT_DONE" and ev.payload.get("text") and not ev.payload.get("cancelled"):
            self.speech.say(ev.payload["text"], self._voice())
        elif ev.type == "CHAT_STATE":
            with self.lock:
                self.behaviour.set_talking(ev.payload.get("state") == "generating")

    def _voice(self) -> dict:
        try:
            return dict(self.characters.get(self.settings.pet.active_character).manifest.personality.voice)
        except PackError:
            return {}

    def _speech_engine(self):
        s = self.settings.sound
        if s.tts_engine in ("auto", "piper") and s.piper_voice_path:
            if self._piper is None:
                try:
                    self._piper = PiperEngine(s.piper_voice_path, self.host.play_file, self.data_dir)
                except Exception as e:
                    log.warning("piper unavailable: %s", type(e).__name__)
                    self.bus.emit("NOTIFICATION", kind="tts", text="Piper voice could not be loaded; using the system voice.")
            if self._piper:
                return self._piper
        return self.host.speech_engine()

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if not self.db.kv_get("pixel_dog_resize"):      # one-time: the new pixel-art dog is wider; bump the old 180 px default
            self.db.kv_set("pixel_dog_resize", True)
            if self.settings.pet.pet_size == 180:
                self.config.update({"pet": {"pet_size": 220}})
        with self.lock:
            self.behaviour.set_character(self.settings.pet.active_character)
            self.focus.restore()
            self.sleep.restore()
            self.chat.load_model()
        self.trigger("STARTUP")
        if self.settings.camera.enabled and self.settings.camera.consent_given and self.sleep.state == "awake":
            self.camera.start()

    def shutdown(self) -> None:
        try:
            self.camera.stop()
            self.chat.cancel()
            self.chat.unload()
            self.speech.stop()
        finally:
            self.db.close()

    # ------------------------------------------------------------------ periodic tick (1 Hz, one Qt timer)
    def tick(self) -> None:
        with self.lock:
            self._tick_n += 1
            self.behaviour.expire()
            self.focus.tick()
            self.sleep.tick()
            if self.sleep.state == "ringing":
                self._alarm_sound()
            now = self.clock()
            if self._cleaning_until and now >= self._cleaning_until:
                self.stop_cleaning(done=True)
            if self._tick_n % 5 == 0:
                self._poll_activity()
                self._reminders(now)
                self._antics(now)

    def _alarm_sound(self) -> None:
        now, s = self.clock(), self.settings.sleep
        if now - self._last_alarm_sound < 4 or self.settings.sound.muted:
            return
        self._last_alarm_sound = now
        scale = min(1.0, 0.35 + 0.2 * self.sleep.level)
        self.host.play_sound(self.sound_lib.builtin(s.alarm_sound if s.alarm_sound in CATEGORIES else "alert"), min(1.0, s.alarm_volume * scale))
        if s.bark_enabled and self.sleep.level >= 2:
            self.play(self.character_voice_category(), alarm=True, volume_scale=scale)

    def _poll_activity(self) -> None:
        b = self.settings.behaviour
        self.activity.threshold_s = b.idle_threshold_min * 60
        evt = self.activity.poll()
        if evt == "idle" and b.idle_alert_enabled and self.sleep.state == "awake":
            mins = max(1, round(self.activity.idle_provider() / 60))
            in_focus = self.behaviour._base.value == "focus"
            if in_focus and not self.settings.focus.idle_nudge_in_focus:
                return
            msg = f"Still with me? No activity for {mins} min." if in_focus else f"You've been away for about {mins} min. Everything okay?"
            self.trigger("IDLE_ALERT", say=msg, force=in_focus)
            self.bus.emit("ACTIVITY_IDLE", minutes=mins)
        elif evt == "returned" and self.sleep.state == "awake":
            self.trigger("USER_RETURNED")

    def _reminders(self, now: float) -> None:
        b = self.settings.behaviour
        if not self.settings.pet.enabled or self.sleep.state != "awake":
            return
        if b.water_frequency_min > 0 and now - self._last_water >= b.water_frequency_min * 60:
            if self.trigger("WATER_REMINDER", say="Hi, want some water?"):
                self._last_water = now
        if b.check_ins and b.visit_frequency_min > 0 and now - self._last_visit >= b.visit_frequency_min * 60:
            if self.trigger("CHECK_IN", say="Hi, checking in. Need a stretch?"):
                self._last_visit = now

    def _antics(self, now: float) -> None:
        """After a few quiet minutes the pet stretches or plays on its own (needs 'wander' on; never while sleeping/focusing/in quiet hours)."""
        calm = (self.settings.pet.wander and self.sleep.state == "awake" and self.behaviour.state.value == "idle"
                and self.behaviour._base.value == "idle" and not self.behaviour.in_quiet_hours())
        if not calm:
            self._idle_since = None
            return
        if self._idle_since is None:
            self._idle_since, self._next_antic = now, now + self._rng.uniform(180, 360)
            return
        if now >= self._next_antic:
            self.trigger(self._rng.choice(["BORED", "PLAY"]))
            self._idle_since = None

    # ------------------------------------------------------------------ callbacks from subsystems
    def _focus_complete(self, phase: str, was_break: bool) -> None:
        if phase == "focus":
            self.behaviour.end("FOCUS_START")
            self.behaviour.trigger("FOCUS_COMPLETE", force=True, say=None)
            self.bus.emit("NOTIFICATION", kind="focus", text="Focus session complete!")
        else:
            self.behaviour.trigger("FOCUS_BREAK", say="Break's over. Ready for another round?", force=True)

    def _sleep_changed(self, what: str) -> None:
        if what == "sleeping":
            self.behaviour.trigger("SLEEP_START", say="Sleep mode on. Good night!", force=True)
            if not self.settings.sleep.camera_during_sleep:
                self.camera.stop()
        elif what in ("awake", "snoozed"):
            self.behaviour.end("WAKE_UP")
            self.behaviour.end("SLEEP_START")
            if what == "snoozed":
                self.behaviour.trigger("SLEEP_START", say="Snoozing...", force=True)
            else:
                c = self.settings.camera
                if c.enabled and c.consent_given:
                    self.camera.start()
        elif what == "ringing":
            self.behaviour.end("SLEEP_START")
            self.behaviour.trigger("WAKE_UP", force=True, say="Good morning! Time to wake up.")
            self._last_alarm_sound = 0.0
        elif what == "escalate":
            self.bus.emit("NOTIFICATION", kind="alarm", text="Wake up!")

    def _camera_state(self, state: str, msg: str) -> None:
        self.camera_msg = msg
        self.bus.emit("CAMERA_STATE", state=state, message=msg, active=state in ("starting", "running"))

    def _camera_reading(self, r) -> None:
        now = time.monotonic()
        if now - self._last_metrics >= 0.5:
            self._last_metrics = now
            self.bus.emit("CAMERA_METRICS", status=r.status, ear=None if r.ear is None else round(r.ear, 3), closed_for=round(r.closed_for, 1),
                          confidence=round(r.confidence, 2), closures=r.closures_in_window, threshold=round(self.detector.cfg.threshold, 3))
        if r.level != "none":
            event = {"checkin": "DROWSY_CHECKIN", "repeated": "DROWSY_REPEATED", "persistent": "DROWSY_PERSISTENT"}[r.level]
            self.bus.emit("DROWSINESS_LEVEL", level=r.level)
            msgs = {"checkin": "Your eyes were closed for a moment. Everything okay?", "repeated": "You seem drowsy. Maybe take a short break?",
                    "persistent": "Wake up! Your eyes have been closed for a while."}
            self.trigger(event, say=msgs[r.level])

    # ------------------------------------------------------------------ cleaning
    def start_cleaning(self, mode: str = "both") -> dict:
        if mode not in ("overlay", "character", "both"):
            raise CommandError("bad mode")
        if not self.settings.behaviour.cleaning_effects:
            return {"ok": False, "error": "Cleaning effects are disabled in settings."}
        self._cleaning_mode, self._cleaning_until = mode, self.clock() + CLEAN_SECONDS
        if mode in ("overlay", "both"):
            self.host.show_cleaning_overlay(True)
        if mode in ("character", "both"):
            self.host.walk_clean(True)
        self.bus.emit("CLEANING_START", mode=mode, seconds=CLEAN_SECONDS)
        with self.lock:
            self.behaviour.trigger("CLEANING_START", force=True)
        return {"ok": True}

    def stop_cleaning(self, done: bool = False) -> dict:
        if not self._cleaning_until:
            return {"ok": True}
        self._cleaning_until = 0.0
        self.host.show_cleaning_overlay(False)
        self.host.walk_clean(False)
        self.bus.emit("CLEANING_STOP", done=done)
        with self.lock:
            self.behaviour.end("CLEANING_START")
            if done:
                self.behaviour.trigger("PETTED", say="All clean!", force=True)
        return {"ok": True}

    # ------------------------------------------------------------------ commands (the ONLY surface exposed to the frontend)
    def state_snapshot(self) -> dict:
        b = self.behaviour
        return {"settings": self.config.as_dict(), "characters": self.characters.list(), "character_errors": self.characters.errors,
                "pet": {"state": b.state.value, "priority": b.priority.value, "character_id": b.character_id},
                "focus": self.focus.snapshot(), "sleep": self.sleep.snapshot(),
                "camera": {"state": self.camera.state, "message": self.camera_msg, "face_model": bool(self._face_model_path()),
                           "calibrated": self.settings.camera.ear_open_baseline is not None},
                "model": {"state": self.chat.state, "backend": self.chat.backend.name, "error": self.chat.error, "path": self.settings.model.gguf_path,
                          "cloud_key_set": bool(load_api_key())},
                "quiet_now": self.behaviour.in_quiet_hours(), "sounds": CATEGORIES}

    def _set_character(self, cid: str) -> dict:
        info = self.characters.get(_str(cid, "id", 64))
        self.config.update({"pet": {"active_character": cid}})
        with self.lock:
            self.behaviour.set_character(cid)
        self.bus.emit("CHARACTER_CHANGED", character_id=cid, character=info.full())
        return {"ok": True}

    def _update_settings(self, patch: dict) -> dict:
        if not isinstance(patch, dict):
            raise CommandError("patch must be an object")
        old = self.settings
        try:
            new = self.config.update(patch)
        except ValidationError as e:
            return {"ok": False, "error": "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:3])}
        if new.camera.enabled and not new.camera.consent_given:
            new = self.config.update({"camera": {"enabled": False}})
        self.detector.cfg = self._detector_cfg()
        self.camera.fps = new.camera.fps
        if new.pet.launch_on_start != old.pet.launch_on_start:
            self.host.set_autostart(new.pet.launch_on_start)
        if (new.pet.pet_size, new.pet.always_on_top) != (old.pet.pet_size, old.pet.always_on_top):
            self.host.apply_pet_window(new.pet.pet_size, new.pet.always_on_top)
        m0, m1 = old.model, new.model
        if (m1.gguf_path, m1.n_ctx, m1.n_threads, m1.n_gpu_layers, m1.cloud_enabled) != (m0.gguf_path, m0.n_ctx, m0.n_threads, m0.n_gpu_layers, m0.cloud_enabled):
            self.chat.load_model()
        if new.sound.piper_voice_path != old.sound.piper_voice_path:
            self._piper = None
        if new.camera.enabled != old.camera.enabled:
            if new.camera.enabled and self.sleep.state != "sleeping":
                self.camera.start()
            elif not new.camera.enabled:
                self.camera.stop()
        self.bus.emit("SETTINGS_CHANGED", settings=self.config.as_dict())
        return {"ok": True, "settings": self.config.as_dict()}

    def _camera_enable(self, enabled: bool, consent: bool = False) -> dict:
        if enabled and not consent and not self.settings.camera.consent_given:
            return {"ok": False, "error": "Camera monitoring needs your explicit permission."}
        return self._update_settings({"camera": {"enabled": bool(enabled), "consent_given": bool(consent) or self.settings.camera.consent_given}})

    def _camera_calibrate(self) -> dict:
        if not self.camera.active:
            return {"ok": False, "error": "Start camera monitoring first."}

        def done(base, msg):
            if base is None:
                self.bus.emit("NOTIFICATION", kind="calibration", text=msg)
                return
            self._update_settings({"camera": {"ear_open_baseline": round(base, 4)}})
            self.bus.emit("NOTIFICATION", kind="calibration", text=f"Calibrated. Open-eye baseline {base:.3f}.")
        self.camera.calibrate(done)
        self.bus.emit("NOTIFICATION", kind="calibration", text="Calibrating: look at the screen normally for 4 seconds.")
        return {"ok": True}

    def download_face_model(self) -> dict:
        """Explicit, user-initiated download of the 3.7 MB MediaPipe face model (no user data is sent). Runs off the GUI thread."""
        dest = self.data_dir / "face_landmarker.task"

        def work() -> None:
            try:
                with urllib.request.urlopen(FACE_MODEL_URL, timeout=30) as r:
                    data = r.read()
                dest.write_bytes(data)
                self.bus.emit("NOTIFICATION", kind="download", text="Face model downloaded. You can now start camera monitoring.")
            except Exception as e:
                self.bus.emit("NOTIFICATION", kind="download", text=f"Download failed ({type(e).__name__}). Place face_landmarker.task in {self.data_dir}.")
        threading.Thread(target=work, name="face-model-download", daemon=True).start()
        return {"ok": True, "pending": True}

    def _select_model(self, path: str) -> dict:
        p = Path(_str(path, "path", 1000))
        if p.suffix.lower() != ".gguf" or not p.is_file():
            return {"ok": False, "error": "Choose an existing .gguf file."}
        return self._update_settings({"model": {"gguf_path": str(p)}})

    def _import_character(self, path: str | None = None) -> dict:
        path = path or self.host.pick_file("character")
        if not path:
            return {"ok": False, "error": "cancelled"}
        try:
            s = self.characters.import_pack(path)
        except PackError as e:
            return {"ok": False, "error": str(e)}
        self.bus.emit("LIBRARY_CHANGED", characters=self.characters.list())
        return {"ok": True, "character": s}

    def _remove_character(self, cid: str) -> dict:
        try:
            self.characters.remove(_str(cid, "id", 64))
        except PackError as e:
            return {"ok": False, "error": str(e)}
        if self.settings.pet.active_character == cid:
            self._set_character("default-dog" if "default-dog" in self.characters.packs else next(iter(self.characters.packs)))
        self.bus.emit("LIBRARY_CHANGED", characters=self.characters.list())
        return {"ok": True}

    def _focus_cmd(self, fn: str) -> dict:
        with self.lock:
            getattr(self.focus, fn)()
            if fn in ("start", "resume"):
                self.behaviour.trigger("FOCUS_START", force=True)
            elif fn in ("stop", "pause") or (fn == "skip" and self.focus.phase == "idle"):
                self.behaviour.end("FOCUS_START")
        return {"ok": True, "focus": self.focus.snapshot()}

    def _sleep_start(self, wake_time: str | None = None) -> dict:
        if wake_time is not None:
            try:
                self.config.update({"sleep": {"wake_time": wake_time}})
            except ValidationError:
                return {"ok": False, "error": "Wake time must be HH:MM."}
        with self.lock:
            self.sleep.start(wake_time=self.settings.sleep.wake_time)
        return {"ok": True, "sleep": self.sleep.snapshot()}

    def _model_browse(self) -> dict:
        p = self.host.pick_file("model")
        return self._select_model(p) if p else {"ok": False, "error": "cancelled"}

    def _voice_browse(self) -> dict:
        p = self.host.pick_file("voice")
        return self._update_settings({"sound": {"piper_voice_path": p}}) if p else {"ok": False, "error": "cancelled"}

    def build_commands(self) -> dict[str, Callable[..., Any]]:
        s = self

        def ok(fn, *a):
            fn(*a)
            return {"ok": True}
        return {
            "get_state": s.state_snapshot,
            "update_settings": s._update_settings,
            "set_character": s._set_character,
            "get_character": lambda cid: s.characters.get(_str(cid, "id", 64)).full(),
            "list_characters": s.characters.list,
            "import_character": s._import_character,
            "remove_character": s._remove_character,
            "chat_history": lambda limit=50: s.chat.history(max(1, min(int(limit), 200))),
            "chat_send": lambda text: ok(s.chat.send, _str(text, "text"), s.settings.pet.active_character),
            "chat_cancel": lambda: ok(s.chat.cancel),
            "chat_clear": lambda: ok(s.db.clear_messages),
            "confirm_memory": lambda accept: ok(s.chat.confirm_memory, bool(accept)),
            "list_memories": s.db.memories,
            "delete_memory": lambda mid: ok(s.db.delete_memory, int(mid)),
            "browse_model": s._model_browse,
            "reload_model": lambda: ok(s.chat.load_model),
            "unload_model": lambda: ok(s.chat.unload),
            "set_cloud_key": lambda key: {"ok": store_api_key(_str(key, "key", 300))},
            "browse_voice": s._voice_browse,
            "focus_start": lambda: s._focus_cmd("start"), "focus_pause": lambda: s._focus_cmd("pause"),
            "focus_resume": lambda: s._focus_cmd("resume"), "focus_stop": lambda: s._focus_cmd("stop"), "focus_skip": lambda: s._focus_cmd("skip"),
            "focus_state": lambda: {**s.focus.snapshot(), "history": s.db.focus_history(30)},
            "sleep_start": s._sleep_start,
            "sleep_cancel": lambda: ok(s.sleep.cancel),
            "sleep_snooze": lambda: ok(s.sleep.snooze),
            "camera_enable": s._camera_enable,
            "camera_calibrate": s._camera_calibrate,
            "camera_reset_calibration": lambda: s._update_settings({"camera": {"ear_open_baseline": None}}),
            "download_face_model": s.download_face_model,
            "cleaning_start": s.start_cleaning,
            "cleaning_stop": lambda: s.stop_cleaning(),
            "summon": lambda: (s.host.show_pet(True), {"ok": s.trigger("SUMMONED", force=True)})[1],
            "pet_petted": lambda: {"ok": s.trigger("PETTED")},
            "play_test_sound": lambda category: {"ok": category in CATEGORIES and s.play(category, force=True)},
            "speak_test": lambda: {"ok": s.speech.say("Hello! This is how I sound.", s._voice())},
            "stop_speech": lambda: ok(s.speech.stop),
            "open_window": lambda name: ok(s.host.open_window, _str(name, "name", 20)),
            "close_window": lambda name: ok(s.host.close_window, _str(name, "name", 20)),
            "hide_pet": lambda: ok(s.host.show_pet, False),
            "quit_app": lambda: ok(s.host.quit),
        }

    def dispatch(self, name: str, args: list | None = None) -> Any:
        if self._cmds is None:
            self._cmds = self.build_commands()
        fn = self._cmds.get(name) if isinstance(name, str) else None
        if fn is None:
            raise CommandError(f"unknown command {name!r}")
        if not isinstance(args, (list, tuple, type(None))) or (args and len(args) > 4):
            raise CommandError("bad arguments")
        try:
            return fn(*(args or []))
        except (CommandError, PackError):
            raise
        except TypeError as e:
            raise CommandError(f"bad arguments for {name}") from e
        except (ValueError, KeyError) as e:
            raise CommandError(str(e)) from e
