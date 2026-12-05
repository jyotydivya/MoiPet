"""Structured, validated settings persisted as JSON. Unknown keys are dropped, bad values fall back to defaults."""
from __future__ import annotations
import json, logging, os, threading
from pathlib import Path
from typing import Any
from pydantic import BaseModel, Field, ValidationError, field_validator

log = logging.getLogger("moipet.config")


class QuietHours(BaseModel):
    enabled: bool = False
    start: str = "22:00"
    end: str = "08:00"

    @field_validator("start", "end")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        h, m = v.split(":")
        if not (0 <= int(h) < 24 and 0 <= int(m) < 60):
            raise ValueError("bad time")
        return f"{int(h):02d}:{int(m):02d}"


class PetSettings(BaseModel):
    enabled: bool = True
    pet_size: int = Field(220, ge=60, le=600)
    always_on_top: bool = True
    launch_on_start: bool = False
    animation_speed: float = Field(1.0, ge=0.25, le=3.0)
    active_character: str = "default-dog"
    position: dict[str, int] | None = None
    wander: bool = True
    quiet_hours: QuietHours = QuietHours()


class BehaviourSettings(BaseModel):
    visit_frequency_min: int = Field(0, ge=0, le=1440)   # legacy "check-in"; 0 disables
    water_frequency_min: int = Field(60, ge=0, le=1440)   # 0 disables
    check_ins: bool = False
    idle_alert_enabled: bool = True
    idle_threshold_min: float = Field(10, ge=0.1, le=240)
    idle_bark: bool = True
    notification_cooldown_min: float = Field(5, ge=0, le=240)
    cleaning_effects: bool = True


class SoundSettings(BaseModel):
    muted: bool = False
    master_volume: float = Field(0.7, ge=0, le=1)
    category_enabled: dict[str, bool] = Field(default_factory=lambda: {
        "bark": True, "meow": True, "footsteps": False, "snore": True, "happy": True, "whine": True, "alert": True, "ui": True})
    speak_responses: bool = False
    tts_engine: str = "auto"   # auto | piper | system
    piper_voice_path: str = ""
    focus_sounds: bool = False   # sounds stay silent during focus unless true


class FocusSettings(BaseModel):
    focus_min: int = Field(25, ge=1, le=240)
    break_min: int = Field(5, ge=1, le=60)
    long_break_min: int = Field(15, ge=1, le=120)
    sessions_before_long_break: int = Field(4, ge=2, le=12)
    auto_start_next: bool = False
    idle_nudge_in_focus: bool = True


class SleepSettings(BaseModel):
    wake_time: str = "07:00"
    alarm_sound: str = "alert"
    alarm_volume: float = Field(0.8, ge=0, le=1)
    bark_enabled: bool = True
    snooze_min: int = Field(5, ge=1, le=60)
    escalate: bool = True
    camera_during_sleep: bool = False


class CameraSettings(BaseModel):
    enabled: bool = False                    # OFF by default, requires explicit consent
    consent_given: bool = False
    device_index: int = Field(0, ge=0, le=9)
    fps: float = Field(8.0, ge=2, le=15)
    ear_closed_threshold: float = Field(0.19, ge=0.05, le=0.4)
    ear_open_baseline: float | None = None   # set by calibration
    closure_seconds: float = Field(1.5, ge=0.5, le=10)   # sustained closure -> gentle check-in
    repeat_window_s: float = Field(120, ge=30, le=900)
    repeat_count: int = Field(3, ge=2, le=10)
    persistent_seconds: float = Field(6, ge=2, le=60)    # -> bark / wake-up prompt
    bark_on_persistent: bool = True
    face_model_path: str = ""


class ModelSettings(BaseModel):
    gguf_path: str = ""
    n_ctx: int = Field(2048, ge=256, le=16384)
    n_threads: int = Field(4, ge=1, le=32)
    n_gpu_layers: int = Field(0, ge=0, le=200)
    max_tokens: int = Field(160, ge=16, le=1024)
    temperature: float = Field(0.7, ge=0, le=2)
    chat_format: str = ""     # empty -> read from GGUF metadata
    cloud_enabled: bool = False   # OFF by default
    cloud_model: str = "gpt-4o-mini"


class Settings(BaseModel):
    pet: PetSettings = PetSettings()
    behaviour: BehaviourSettings = BehaviourSettings()
    sound: SoundSettings = SoundSettings()
    focus: FocusSettings = FocusSettings()
    sleep: SleepSettings = SleepSettings()
    camera: CameraSettings = CameraSettings()
    model: ModelSettings = ModelSettings()


def _merge(base: dict, patch: dict) -> dict:
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class ConfigStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self.settings = self._load()

    def _load(self) -> Settings:
        if self.path.exists():
            try:
                return Settings.model_validate(json.loads(self.path.read_text("utf-8")))
            except (ValidationError, ValueError, OSError) as e:
                log.warning("settings unreadable (%s); backing up and using defaults", type(e).__name__)
                try:
                    self.path.replace(self.path.with_suffix(".corrupt.json"))
                except OSError:
                    pass
        return Settings()

    def get(self) -> Settings:
        with self._lock:
            return self.settings

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return self.settings.model_dump()

    def update(self, patch: dict[str, Any]) -> Settings:
        """Deep-merge a partial patch. Raises ValidationError (settings unchanged) when invalid."""
        with self._lock:
            merged = _merge(self.settings.model_dump(), patch)
            new = Settings.model_validate(merged)
            self.settings = new
            self._save()
            return new

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(self.settings.model_dump_json(indent=2), "utf-8")
        os.replace(tmp, self.path)


def migrate_legacy(legacy: dict[str, Any]) -> dict[str, Any]:
    """Map the old Electron settings.json onto the new schema (API keys are intentionally not migrated)."""
    patch: dict[str, Any] = {"pet": {}, "behaviour": {}}
    if "enabled" in legacy: patch["pet"]["enabled"] = bool(legacy["enabled"])
    if "petSize" in legacy: patch["pet"]["pet_size"] = int(legacy["petSize"])
    if "alwaysOnTop" in legacy: patch["pet"]["always_on_top"] = bool(legacy["alwaysOnTop"])
    if "launchOnStart" in legacy: patch["pet"]["launch_on_start"] = bool(legacy["launchOnStart"])
    if isinstance(legacy.get("quietHours"), dict):
        patch["pet"]["quiet_hours"] = legacy["quietHours"]
    if "waterFrequency" in legacy: patch["behaviour"]["water_frequency_min"] = int(legacy["waterFrequency"])
    if "visitFrequency" in legacy: patch["behaviour"]["visit_frequency_min"] = int(legacy["visitFrequency"])
    if "checkIns" in legacy: patch["behaviour"]["check_ins"] = bool(legacy["checkIns"])
    return patch
