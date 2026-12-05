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
    assert ids == {"default-dog": "image", "default-cat": "sprite", "default-cube3d": "model3d"} and not mgr.errors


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
    assert mgr.resolve_asset("default-dog", "dog.webp").is_file()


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
