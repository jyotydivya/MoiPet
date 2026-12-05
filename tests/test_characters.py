import json, shutil, zipfile
from pathlib import Path
import pytest
from backend.characters.manager import CharacterManager, PackError
from backend.characters.manifest import Manifest

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "character_packs"


def minimal(**over):
    m = {"id": "frieren-test", "name": "Test", "rendering": {"type": "image", "image": "a.png"}, "animations": {"idle": {"effect": "breathe"}},
         "personality": {"system_prompt": "You are a calm test character."}}
    m.update(over); return m


def make_pack(tmp_path, manifest=None, files=None):
    d = tmp_path / "pack"; d.mkdir()
    (d / "character.json").write_text(json.dumps(manifest or minimal()))
    for name, data in (files if files is not None else {"a.png": b"\x89PNG"}).items():
        (d / name).parent.mkdir(parents=True, exist_ok=True); (d / name).write_bytes(data)
    return d


@pytest.fixture
def mgr(tmp_path):
    return CharacterManager(PACKS, tmp_path / "user")


def test_builtin_packs_load_and_cover_all_render_types(mgr):
    ids = {c["id"]: c["rendering"] for c in mgr.list()}
    assert ids == {"default-dog": "sprite", "frieren": "sprite", "default-cat": "sprite", "default-cube3d": "model3d"} and not mgr.errors


def test_every_builtin_animation_asset_exists(mgr):
    for info in mgr.packs.values():
        for rel in info.manifest.referenced_files():
            assert (info.root / rel).is_file(), rel


def test_import_folder_pack_and_remove(mgr, tmp_path):
    d = make_pack(tmp_path)
    s = mgr.import_pack(d)
    assert s["id"] == "frieren-test" and "frieren-test" in mgr.packs
    mgr.remove("frieren-test"); assert "frieren-test" not in mgr.packs


def test_import_zip_with_top_level_folder(mgr, tmp_path):
    d = make_pack(tmp_path); z = tmp_path / "p.zip"
    with zipfile.ZipFile(z, "w") as f:
        for p in d.rglob("*"):
            if p.is_file(): f.write(p, "inner/" + p.relative_to(d).as_posix())
    assert mgr.import_pack(z)["id"] == "frieren-test"


def test_builtin_cannot_be_removed_or_replaced(mgr, tmp_path):
    with pytest.raises(PackError): mgr.remove("default-dog")
    d = make_pack(tmp_path, minimal(id="default-dog"))
    with pytest.raises(PackError): mgr.import_pack(d)


@pytest.mark.parametrize("mutate,msg", [
    (lambda m: m["animations"].pop("idle"), "idle"),
    (lambda m: m.update(id="Bad ID!"), "id"),
    (lambda m: m["animations"].update(idle={"effect": "exec"}), "effect"),
    (lambda m: m["rendering"].update(image="../../secret.png"), "unsafe"),
    (lambda m: m["rendering"].update(image="C:/x.png"), "unsafe"),
    (lambda m: m["rendering"].update(image="a.exe"), "not allowed"),
    (lambda m: m.update(sounds={"bark": "s.wav", "evil": "s.wav"}), "category"),
    (lambda m: m.update(behaviour_map={"X": {"animation": "nope"}}), "unknown animation"),
])
def test_invalid_manifests_rejected(mgr, tmp_path, mutate, msg):
    m = minimal(); mutate(m)
    d = make_pack(tmp_path, m, {"a.png": b"x", "s.wav": b"x"})
    with pytest.raises(PackError) as e: mgr.import_pack(d)
    assert msg in str(e.value).lower() or msg in str(e.value)


def test_scripts_and_html_in_pack_are_rejected(mgr, tmp_path):
    d = make_pack(tmp_path, files={"a.png": b"x", "evil.js": b"alert(1)"})
    with pytest.raises(PackError, match="not allowed"): mgr.import_pack(d)


def test_missing_referenced_asset_rejected(mgr, tmp_path):
    with pytest.raises(PackError, match="missing asset"): mgr.import_pack(make_pack(tmp_path, files={}))


def test_zip_slip_rejected(mgr, tmp_path):
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("character.json", json.dumps(minimal())); f.writestr("../outside.png", b"x")
    with pytest.raises(PackError, match="unsafe"): mgr.import_pack(z)
    assert not (tmp_path / "outside.png").exists()


def test_failed_import_leaves_library_untouched(mgr, tmp_path):
    before = set(mgr.packs)
    with pytest.raises(PackError): mgr.import_pack(make_pack(tmp_path, files={}))
    assert set(mgr.packs) == before and not list(mgr.user_dir.glob("*"))


@pytest.mark.parametrize("rel", ["../character_packs/default_cat/character.json", "character.json", "/etc/passwd", "a\\b.png", "C:/x.png", "..", ""])
def test_resolve_asset_blocks_traversal_and_manifest(mgr, rel):
    with pytest.raises(PackError): mgr.resolve_asset("default-dog", rel)


def test_resolve_asset_serves_valid_file(mgr):
    assert mgr.resolve_asset("default-dog", "sprites/idle.png").is_file()


def test_adapter_translates_same_event_per_character(mgr):
    dog, cat = mgr.adapt("default-dog", "USER_RETURNED"), mgr.adapt("default-cat", "USER_RETURNED")
    assert dog["movement"] == "approach" and dog["sound"] == "bark" and "Woof" in dog["say"]
    assert cat["movement"] == "stretch" and cat["sound"] == "meow" and "stretches" in cat["say"]
    assert mgr.adapt("default-cat", "DROWSY_CHECKIN")["movement"] == "nudge"


def test_animation_fallback_chain(mgr):
    assert mgr.resolve_animation("default-cat", "celebrate") == "celebrate"
    m = mgr.get("default-cat").manifest
    m.animations.pop("celebrate"); assert mgr.resolve_animation("default-cat", "celebrate") == "happy"
    m.animations.pop("happy"); assert mgr.resolve_animation("default-cat", "celebrate") == "idle"


def test_personality_prompt_differs(mgr):
    assert "Biscuit" in mgr.voice_prompt("default-dog") and "Mochi" in mgr.voice_prompt("default-cat")


def test_sprite_requires_frame_geometry():
    bad = minimal(rendering={"type": "sprite"}, animations={"idle": {"file": "a.png", "frames": 4}})
    with pytest.raises(Exception): Manifest.model_validate(bad)


# ---------------------------------------------------------------- pixel-art dog pack
DOG_ANIMS = {"idle", "walk", "run", "sit", "sleep", "jump", "play", "stretch"}


PIXEL_PACKS = ["default-dog", "frieren"]


@pytest.mark.parametrize("cid", PIXEL_PACKS)
def test_dog_pack_has_all_eight_animations_with_consistent_geometry(mgr, cid):
    m = mgr.get(cid).manifest
    assert DOG_ANIMS <= set(m.animations) and m.rendering.type == "sprite" and m.rendering.pixel_art
    geo = {(a.frame_width, a.frame_height) for a in m.animations.values()}
    assert len(geo) == 1, "all dog animations must share one frame size so the pet never changes size between animations"
    assert not m.animations["jump"].loop and not m.animations["stretch"].loop and m.animations["walk"].loop


@pytest.mark.parametrize("cid", PIXEL_PACKS)
def test_dog_sheets_have_real_transparency_and_match_manifest(mgr, cid):
    from PIL import Image
    import numpy as np
    info = mgr.get(cid); m = info.manifest
    for name in DOG_ANIMS:
        a = m.animations[name]; im = Image.open(info.root / a.file).convert("RGBA")
        assert im.size == (a.frame_width * a.frames, a.frame_height), name
        al = np.asarray(im)[..., 3]
        assert set(np.unique(al)) <= {0, 255}, "binary alpha expected"
        assert 0.35 < (al == 0).mean() < 0.9, f"{name}: no real transparent background"
        for f in range(a.frames):                                  # every frame contains a dog and no frame is clipped on the border
            fr = al[:, f * a.frame_width:(f + 1) * a.frame_width]
            assert (fr > 0).sum() > 1500, f"{name}[{f}] empty"
            assert not (fr[0].any() or fr[-1].any() or fr[:, 0].any() or fr[:, -1].any()), f"{name}[{f}] touches the border"
        rgb = np.asarray(im)[..., :3].astype(int); op = al > 0
        light_grey = (rgb.min(-1) > 200) & (rgb.max(-1) - rgb.min(-1) < 10) & op
        if cid == "default-dog":                                   # (Frieren's cloak and hair are legitimately near-white)
            assert light_grey.mean() < 0.004, f"{name}: leftover grey/white background pixels"


def test_old_dog_artwork_is_gone(mgr):
    assert not (mgr.get("default-dog").root / "dog.webp").exists() and mgr.get("default-dog").manifest.rendering.image is None


def test_frieren_pack_is_a_second_builtin_and_biscuit_is_untouched(mgr):
    f, d = mgr.get("frieren"), mgr.get("default-dog")
    assert f.builtin and f.manifest.name == "Frieren" and d.manifest.name.startswith("Biscuit")
    assert (f.root / "sprites" / "idle.png").is_file() and not (f.root / "character.json").parent == d.root
    assert mgr.resolve_asset("frieren", "sprites/run.png").is_file() and mgr.resolve_asset("default-dog", "sprites/run.png").is_file()
    assert "Frieren" in mgr.voice_prompt("frieren") and "Biscuit" in mgr.voice_prompt("default-dog")
    assert mgr.adapt("frieren", "USER_RETURNED")["movement"] == "calm" and mgr.adapt("default-dog", "USER_RETURNED")["movement"] == "approach"
    assert [mgr.state_animation("frieren", s) for s in ("walking", "attention", "sleeping", "focus", "bored", "playing", "happy")] == ["walk", "run", "sleep", "sit", "stretch", "play", "jump"]


def test_state_map_drives_default_animation_and_validates(mgr, tmp_path):
    assert [mgr.state_animation("default-dog", s) for s in ("walking", "attention", "sleeping", "drowsy", "bored", "playing", "happy", "focus")] ==         ["walk", "run", "sleep", "drowsy", "stretch", "play", "jump", "sit"]
    assert mgr.state_animation("default-cat", "walking") == "walk"        # packs without a state_map keep the generic mapping
    bad = minimal(state_map={"idle": "nope"})
    with pytest.raises(PackError): mgr.import_pack(make_pack(tmp_path, bad))


def test_dog_events_use_dog_animations(mgr):
    assert mgr.adapt("default-dog", "USER_RETURNED")["animation"] == "run" and mgr.adapt("default-dog", "PETTED")["animation"] == "jump"
    assert mgr.adapt("default-dog", "BORED")["animation"] == "stretch" and mgr.resolve_animation("default-dog", "run") == "run"
