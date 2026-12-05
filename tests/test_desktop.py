"""Qt-layer tests. The GUI integration test drives the REAL app (Qt WebEngine + built React bundle) in a subprocess."""
import json, os, subprocess, sys, time
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "frontend" / "dist" / "index.html"
needs_dist = pytest.mark.skipif(not DIST.exists(), reason="run `npm run build` in frontend/ first")


@pytest.fixture(scope="module")
def qapp():
    from desktop.scheme import register_scheme
    register_scheme()
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@needs_dist
def test_scheme_handler_serves_app_and_validated_assets(qapp, tmp_path):
    from desktop.scheme import MoipetSchemeHandler
    from backend.characters.manager import CharacterManager
    cm = CharacterManager(ROOT / "character_packs", tmp_path)
    h = MoipetSchemeHandler(ROOT / "frontend" / "dist", cm)
    data, mime = h.resolve("/index.html"); assert mime == "text/html" and b"root" in data
    data, mime = h.resolve("/qwebchannel.js"); assert b"QWebChannel" in data
    data, mime = h.resolve("/pack/default-cube3d/cube_pup.glb"); assert data[:4] == b"glTF" and mime == "model/gltf-binary"
    for evil in ("/pack/default-dog/character.json", "/pack/default-dog/../default-cat/character.json", "/pack/default-dog/%2e%2e/x.png",
                 "/../../pyproject.toml", "/..%2f..%2fpyproject.toml", "/pack/nope/x.png", "/pack/default-dog", "/assets/../../backend/core/config.py"):
        assert h.resolve(evil) is None, evil


def test_window_size_and_screen_clamp(qapp):
    from desktop.window_manager import pet_window_size, clamp_to_screens
    w, h = pet_window_size(180); assert w >= 240 and h > 180
    x, y = clamp_to_screens(-99999, -99999, w, h)        # a window stranded off-screen (unplugged monitor) is pulled back
    from PySide6.QtGui import QGuiApplication
    assert any(s.availableGeometry().adjusted(-w, -h, w, h).contains(x, y) for s in QGuiApplication.screens())


@pytest.mark.gui
@pytest.mark.slow
@needs_dist
@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_real_app_boots_switches_characters_and_cleans_up(tmp_path):
    report = tmp_path / "report.json"
    env = dict(os.environ, MOIPET_HOME=str(tmp_path / "home"))
    p = subprocess.run([sys.executable, "-m", "desktop.app", "--data-dir", str(tmp_path / "data"), "--smoke-test", str(report)],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert report.exists(), p.stderr[-2000:]
    r = json.loads(report.read_text()); c = r["checks"]
    assert c["pet_window_visible"] and c["active_character_dom"] == "default-dog"          # React booted and got state over the bridge
    assert c["after_switch_to_cat"] == "default-cat|sprite"                                  # live switch, no restart
    assert c["after_switch_to_3d"].startswith("default-cube3d|model3d|canvas=1")
    assert c["character_persisted"] == "default-dog"
    assert set(r["windows"]) == {"chat", "settings"} and all(r["windows"].values())          # separate windows created
    assert c["windows_after_close"] == 0                                                     # ...and destroyed
    assert c["camera_state"] == "stopped"                                                     # camera never auto-started
    ct = c["click_through"]; assert ct["inside_hits_pet"] and not ct["transparent_corner_hits_pet"]
    errors = [m for m in r["js_messages"] if m.startswith("ErrorMessageLevel")]; assert errors == []
    assert p.returncode == 0
