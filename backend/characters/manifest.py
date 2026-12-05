"""Character pack manifest schema + validation. Packs are pure data: no scripts are ever loaded or executed."""
from __future__ import annotations
import re
from pathlib import PurePosixPath
from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,47}$")
ALLOWED_EXT = {".png", ".webp", ".gif", ".jpg", ".jpeg", ".glb", ".wav", ".ogg", ".mp3", ".json", ".txt", ".md"}
BINARY_ASSET_EXT = ALLOWED_EXT - {".json"}
IMAGE_EXT = {".png", ".webp", ".gif", ".jpg", ".jpeg"}
SOUND_EXT = {".wav", ".ogg", ".mp3"}
MAX_PACK_BYTES = 150 * 1024 * 1024
MAX_FILE_BYTES = 60 * 1024 * 1024
MAX_FILES = 400
EFFECTS = {"none", "breathe", "bob", "sway", "bounce", "shake", "float", "sleep", "droop", "spin", "pulse"}
SOUND_CATEGORIES = {"bark", "meow", "footsteps", "snore", "happy", "whine", "alert", "ui"}
STATES = {"idle", "walking", "playing", "happy", "sad", "sleeping", "focus", "bored", "attention", "drowsy", "cleaning", "celebrating", "talking"}
STANDARD_ANIMATIONS = ["idle", "walk", "sleep", "happy", "sad", "cleaning", "attention", "drowsy", "talk", "celebrate", "focus", "play", "bored"]


def safe_rel_path(p: str) -> str:
    if not p or "\\" in p or p.startswith("/") or re.match(r"^[A-Za-z]:", p) or "\x00" in p:
        raise ValueError(f"unsafe path: {p!r}")
    parts = PurePosixPath(p).parts
    if any(x in ("..", ".", "") for x in parts):
        raise ValueError(f"unsafe path: {p!r}")
    ext = PurePosixPath(p).suffix.lower()
    if ext not in BINARY_ASSET_EXT:
        raise ValueError(f"file type not allowed: {p!r}")
    return p


class Rendering(BaseModel):
    type: Literal["sprite", "image", "model3d"]
    default_size: int = Field(180, ge=60, le=600)
    animation_speed: float = Field(1.0, ge=0.25, le=3.0)
    facing: Literal["left", "right"] = "right"
    model: str | None = None      # model3d: .glb path
    image: str | None = None      # image: static artwork path
    camera_distance: float = Field(3.2, ge=0.5, le=20)
    model_scale: float = Field(1.0, ge=0.01, le=100)
    pixel_art: bool = False       # sprite: nearest-neighbour scaling when magnified

    @field_validator("model", "image")
    @classmethod
    def _p(cls, v):
        return safe_rel_path(v) if v else v


class Animation(BaseModel):
    # sprite
    file: str | None = None
    frames: int = Field(1, ge=1, le=240)
    columns: int | None = Field(None, ge=1, le=64)
    frame_width: int | None = Field(None, ge=1, le=4096)
    frame_height: int | None = Field(None, ge=1, le=4096)
    fps: float = Field(8, ge=0.5, le=60)
    # image (css-like effect from an allowlist) / model3d clip
    effect: str | None = None
    clip: str | None = None
    loop: bool = True

    @field_validator("file")
    @classmethod
    def _f(cls, v):
        return safe_rel_path(v) if v else v

    @field_validator("effect")
    @classmethod
    def _e(cls, v):
        if v is not None and v not in EFFECTS:
            raise ValueError(f"effect must be one of {sorted(EFFECTS)}")
        return v


class Expression(BaseModel):
    animation: str | None = None
    morph: dict[str, float] = Field(default_factory=dict)


class BehaviourEntry(BaseModel):
    animation: str | None = None
    sound: str | None = None
    movement: Literal["approach", "stretch", "nudge", "calm", "wander", "none"] | None = None
    say: list[str] = Field(default_factory=list)


class Personality(BaseModel):
    system_prompt: str = Field(..., min_length=10, max_length=2000)
    traits: list[str] = Field(default_factory=list, max_length=12)
    dialogue_style: str = Field("", max_length=300)
    voice: dict[str, float | str] = Field(default_factory=dict)  # e.g. {"rate":1.0,"pitch":1.0,"label":"..."}


class Manifest(BaseModel):
    id: str
    name: str = Field(..., min_length=1, max_length=40)
    description: str = Field("", max_length=400)
    character_type: str = Field("custom", max_length=30)
    version: str = "1.0.0"
    author: str = Field("", max_length=80)
    license: str = Field("", max_length=80)
    rendering: Rendering
    animations: dict[str, Animation]
    expressions: dict[str, Expression] = Field(default_factory=dict)
    sounds: dict[str, str] = Field(default_factory=dict)
    behaviour_map: dict[str, BehaviourEntry] = Field(default_factory=dict)
    state_map: dict[str, str] = Field(default_factory=dict)   # pet state -> animation name (overrides the generic defaults)
    personality: Personality

    @field_validator("id")
    @classmethod
    def _id(cls, v):
        if not ID_RE.match(v):
            raise ValueError("id must match [a-z0-9][a-z0-9_-]{1,47}")
        return v

    @field_validator("sounds")
    @classmethod
    def _s(cls, v):
        for cat, p in v.items():
            if cat not in SOUND_CATEGORIES:
                raise ValueError(f"unknown sound category {cat}")
            safe_rel_path(p)
            if PurePosixPath(p).suffix.lower() not in SOUND_EXT:
                raise ValueError(f"sound must be {sorted(SOUND_EXT)}")
        return v

    @model_validator(mode="after")
    def _consistency(self):
        if "idle" not in self.animations:
            raise ValueError("an 'idle' animation is required")
        t = self.rendering.type
        for name, a in self.animations.items():
            if t == "sprite":
                if not a.file: raise ValueError(f"animation {name}: sprite needs 'file'")
                if not (a.frame_width and a.frame_height): raise ValueError(f"animation {name}: frame_width/height required")
            elif t == "image" and not a.effect:
                raise ValueError(f"animation {name}: image packs need 'effect'")
            elif t == "model3d" and not a.clip:
                raise ValueError(f"animation {name}: model3d needs 'clip'")
        if t == "model3d" and not self.rendering.model: raise ValueError("model3d needs rendering.model")
        if t == "image" and not self.rendering.image: raise ValueError("image needs rendering.image")
        if t == "model3d" and not (self.rendering.model or "").lower().endswith(".glb"):
            raise ValueError("only .glb models are supported")
        for ev, entry in self.behaviour_map.items():
            if entry.animation and entry.animation not in self.animations:
                raise ValueError(f"behaviour_map[{ev}] references unknown animation {entry.animation}")
        for st, an in self.state_map.items():
            if st not in STATES or an not in self.animations:
                raise ValueError(f"state_map[{st}] -> {an}: unknown state or animation")
        for n, e in self.expressions.items():
            if e.animation and e.animation not in self.animations:
                raise ValueError(f"expression {n} references unknown animation")
        return self

    def referenced_files(self) -> list[str]:
        files = [a.file for a in self.animations.values() if a.file]
        files += [x for x in (self.rendering.model, self.rendering.image) if x]
        files += list(self.sounds.values())
        return sorted(set(files))
