"""Character Manager: discovery, validation, import/remove, safe asset resolution, animation adapter."""
from __future__ import annotations
import json, logging, random, shutil, tempfile, zipfile
from pathlib import Path, PurePosixPath
from pydantic import ValidationError
from .manifest import (ALLOWED_EXT, MAX_FILE_BYTES, MAX_FILES, MAX_PACK_BYTES, Manifest, STANDARD_ANIMATIONS)

log = logging.getLogger("moipet.characters")
MANIFEST = "character.json"

# Fallback animation chain when a pack lacks a requested animation.
FALLBACKS = {"run": ["walk", "idle"], "celebrate": ["happy", "idle"], "happy": ["idle"], "sad": ["idle"], "drowsy": ["sleep", "idle"],
             "attention": ["happy", "idle"], "talk": ["idle"], "focus": ["idle"], "play": ["happy", "walk", "idle"],
             "bored": ["sad", "idle"], "cleaning": ["walk", "idle"], "walk": ["idle"], "sleep": ["idle"]}

STATE_TO_ANIM = {"idle": "idle", "walking": "walk", "playing": "play", "happy": "happy", "sad": "sad", "sleeping": "sleep",
                 "focus": "focus", "bored": "bored", "attention": "attention", "drowsy": "drowsy", "cleaning": "cleaning",
                 "celebrating": "celebrate", "talking": "talk"}

# Generic behaviour defaults (used when a pack does not override an event).
DEFAULT_BEHAVIOUR = {
    "USER_RETURNED": {"movement": "approach", "sound": "happy"},
    "DROWSY_CHECKIN": {"movement": "nudge", "sound": "whine"},
    "DROWSY_REPEATED": {"movement": "approach", "sound": "whine"},
    "DROWSY_PERSISTENT": {"movement": "approach", "sound": "alert"},
    "IDLE_ALERT": {"movement": "approach", "sound": "alert"},
    "WAKE_UP": {"movement": "approach", "sound": "alert"},
    "FOCUS_COMPLETE": {"sound": "happy"},
    "SUMMONED": {"movement": "approach", "sound": "happy"},
    "SLEEP_START": {"sound": "snore"},
}


class PackError(Exception):
    pass


class CharacterInfo:
    def __init__(self, manifest: Manifest, root: Path, builtin: bool) -> None:
        self.manifest, self.root, self.builtin = manifest, root, builtin

    def summary(self) -> dict:
        m = self.manifest
        return {"id": m.id, "name": m.name, "description": m.description, "character_type": m.character_type, "author": m.author,
                "license": m.license, "version": m.version, "builtin": self.builtin, "rendering": m.rendering.type,
                "animations": sorted(m.animations), "expressions": sorted(m.expressions), "sounds": sorted(m.sounds)}

    def full(self) -> dict:
        d = json.loads(self.manifest.model_dump_json())
        d["builtin"] = self.builtin
        return d


def validate_pack_dir(root: Path) -> Manifest:
    mp = root / MANIFEST
    if not mp.is_file():
        raise PackError(f"{MANIFEST} not found")
    if mp.stat().st_size > 512 * 1024:
        raise PackError("manifest too large")
    try:
        manifest = Manifest.model_validate(json.loads(mp.read_text("utf-8")))
    except (ValidationError, ValueError) as e:
        raise PackError(f"invalid manifest: {e}") from None
    files = [p for p in root.rglob("*") if p.is_file()]
    if len(files) > MAX_FILES:
        raise PackError("too many files")
    total = 0
    for p in files:
        if p.is_symlink():
            raise PackError(f"symlink not allowed: {p.name}")
        rel = p.relative_to(root).as_posix()
        if p.suffix.lower() not in ALLOWED_EXT:
            raise PackError(f"file type not allowed: {rel}")
        s = p.stat().st_size
        if s > MAX_FILE_BYTES:
            raise PackError(f"file too large: {rel}")
        total += s
    if total > MAX_PACK_BYTES:
        raise PackError("pack too large")
    for rel in manifest.referenced_files():
        if not (root / rel).is_file():
            raise PackError(f"missing asset: {rel}")
    return manifest


class CharacterManager:
    def __init__(self, builtin_dir: Path, user_dir: Path) -> None:
        self.builtin_dir, self.user_dir = Path(builtin_dir), Path(user_dir)
        self.packs: dict[str, CharacterInfo] = {}
        self.errors: dict[str, str] = {}
        self.refresh()

    # --- discovery
    def refresh(self) -> None:
        self.packs, self.errors = {}, {}
        for base, builtin in ((self.builtin_dir, True), (self.user_dir, False)):
            for d in sorted(base.iterdir()) if base.exists() else []:
                if not d.is_dir() or not (d / MANIFEST).exists():
                    continue
                try:
                    m = validate_pack_dir(d)
                    if m.id in self.packs:
                        raise PackError(f"duplicate id {m.id}")
                    self.packs[m.id] = CharacterInfo(m, d, builtin)
                except PackError as e:
                    self.errors[d.name] = str(e)
                    log.warning("pack %s rejected: %s", d.name, e)

    def list(self) -> list[dict]:
        return [p.summary() for p in self.packs.values()]

    def get(self, cid: str) -> CharacterInfo:
        if cid not in self.packs:
            raise PackError(f"unknown character {cid}")
        return self.packs[cid]

    # --- import / remove
    def import_pack(self, src: str | Path) -> dict:
        src = Path(src)
        with tempfile.TemporaryDirectory(prefix="moipet_pack_") as tmp:
            staging = Path(tmp) / "pack"
            if src.is_file() and src.suffix.lower() == ".zip":
                self._safe_extract(src, staging)
                # allow a single top-level folder inside the zip
                if not (staging / MANIFEST).exists():
                    kids = [k for k in staging.iterdir() if k.is_dir()]
                    if len(kids) == 1 and (kids[0] / MANIFEST).exists():
                        staging = kids[0]
            elif src.is_dir():
                shutil.copytree(src, staging, symlinks=False)
            else:
                raise PackError("choose a .zip file or a folder")
            manifest = validate_pack_dir(staging)
            if manifest.id in self.packs and self.packs[manifest.id].builtin:
                raise PackError("cannot replace a built-in character")
            dest = self.user_dir / manifest.id
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(staging, dest)
        self.refresh()
        return self.get(manifest.id).summary()

    @staticmethod
    def _safe_extract(zpath: Path, dest: Path) -> None:
        dest.mkdir(parents=True)
        with zipfile.ZipFile(zpath) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > MAX_FILES:
                raise PackError("too many files")
            if sum(i.file_size for i in infos) > MAX_PACK_BYTES:
                raise PackError("pack too large when extracted")
            for i in infos:
                name = i.filename
                parts = PurePosixPath(name).parts
                if name.startswith(("/", "\\")) or ".." in parts or ":" in name or "\\" in name:
                    raise PackError(f"unsafe path in zip: {name}")
                if PurePosixPath(name).suffix.lower() not in ALLOWED_EXT:
                    raise PackError(f"file type not allowed: {name}")
                if i.file_size > MAX_FILE_BYTES:
                    raise PackError(f"file too large: {name}")
                target = dest.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as r, open(target, "wb") as w:
                    shutil.copyfileobj(r, w)

    def remove(self, cid: str) -> None:
        info = self.get(cid)
        if info.builtin:
            raise PackError("built-in characters cannot be removed")
        shutil.rmtree(info.root)
        self.refresh()

    # --- safe asset access (used by the URL scheme handler)
    def resolve_asset(self, cid: str, rel: str) -> Path:
        info = self.get(cid)
        if not rel or ".." in rel.split("/") or "\\" in rel or rel.startswith("/") or ":" in rel:
            raise PackError("bad asset path")
        p = (info.root / rel).resolve()
        if info.root.resolve() not in p.parents or not p.is_file() or p.suffix.lower() not in ALLOWED_EXT - {".json"}:
            raise PackError("asset not available")
        return p

    # --- animation adapter: behavioural event -> character-specific animation / sound / movement / dialogue
    def adapt(self, cid: str, event: str) -> dict:
        info = self.packs.get(cid)
        if not info:
            return {}
        m = info.manifest
        entry = m.behaviour_map.get(event)
        default = DEFAULT_BEHAVIOUR.get(event, {})
        anim = entry.animation if entry and entry.animation else None
        say = random.choice(entry.say) if entry and entry.say else None
        return {"animation": anim, "sound": (entry.sound if entry and entry.sound else default.get("sound")),
                "movement": (entry.movement if entry and entry.movement else default.get("movement")), "say": say}

    def resolve_animation(self, cid: str, wanted: str) -> str:
        info = self.packs.get(cid)
        if not info:
            return "idle"
        anims = info.manifest.animations
        for cand in [wanted, *FALLBACKS.get(wanted, []), "idle"]:
            if cand in anims:
                return cand
        return next(iter(anims))

    def state_animation(self, cid: str, state: str) -> str:
        """Default animation for a pet state: the pack's `state_map` first, then the generic mapping, with fallbacks."""
        info = self.packs.get(cid)
        wanted = (info.manifest.state_map.get(state) if info else None) or STATE_TO_ANIM.get(state, "idle")
        return self.resolve_animation(cid, wanted)

    def voice_prompt(self, cid: str) -> str:
        m = self.get(cid).manifest
        extra = f" Traits: {', '.join(m.personality.traits)}." if m.personality.traits else ""
        style = f" Style: {m.personality.dialogue_style}" if m.personality.dialogue_style else ""
        return m.personality.system_prompt + extra + style
