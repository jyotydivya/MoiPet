"""Filesystem locations. Frozen (PyInstaller) and dev layouts are both handled."""
from __future__ import annotations
import os, sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) if FROZEN else Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    override = os.environ.get("MOIPET_HOME")
    if override:
        p = Path(override)
    else:
        base = os.environ.get("APPDATA") or str(Path.home() / ".config")
        p = Path(base) / "MoiPet"
    p.mkdir(parents=True, exist_ok=True)
    return p


def frontend_dist() -> Path:
    return ROOT / "frontend" / "dist"


def builtin_packs_dir() -> Path:
    return ROOT / "character_packs"


def user_packs_dir() -> Path:
    p = data_dir() / "character_packs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def models_dir() -> Path:
    return ROOT / "models"


def sounds_dir() -> Path:
    p = data_dir() / "sounds"
    p.mkdir(parents=True, exist_ok=True)
    return p
