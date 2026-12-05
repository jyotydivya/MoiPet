"""MoiPet entry point:  python -m desktop.app   (add --smoke-test to start, verify, and exit)."""
from __future__ import annotations
import argparse, json, logging, os, sys, time
from pathlib import Path

if getattr(sys, "frozen", False):
    sys.path.insert(0, getattr(sys, "_MEIPASS", ""))
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desktop.scheme import MoipetSchemeHandler, register_scheme   # noqa: E402  (scheme registration must precede QApplication)

register_scheme()

from PySide6.QtCore import QLockFile, QTimer, Qt   # noqa: E402
from PySide6.QtGui import QIcon   # noqa: E402
from PySide6.QtWebEngineCore import QWebEngineProfile   # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox   # noqa: E402

from backend.core import paths   # noqa: E402
from backend.services.app_service import AppService   # noqa: E402
from desktop.host import QtHost   # noqa: E402
from desktop.system_tray import Tray   # noqa: E402
from desktop.web_channel import EventRelay   # noqa: E402
from desktop.window_manager import WindowManager   # noqa: E402

log = logging.getLogger("moipet.app")


class MoiPetApp:
    def __init__(self, qapp: QApplication, data_dir: Path | None = None) -> None:
        self.qapp = qapp
        self.host = QtHost()
        legacy = paths.ROOT / "legacy" / "settings.json"
        self.service = AppService(data_dir, host=self.host, legacy_settings=legacy)
        self.relay = EventRelay(); self.relay.attach(self.service)
        self.profile = QWebEngineProfile("moipet", qapp)   # named profile -> persistent storage under the Qt data dir
        self.profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
        self.handler = MoipetSchemeHandler(paths.frontend_dist(), self.service.characters, qapp)
        self.profile.installUrlSchemeHandler(b"moipet", self.handler)
        self.wm = WindowManager(self.service, self.relay, self.profile)
        self.host.wm = self.wm
        self.host.quit_cb = self.quit
        icon = paths.ROOT / "assets" / "moipet.png"
        self.tray = Tray(self.service, self.wm, icon if icon.exists() else None, self.quit)
        if icon.exists():
            qapp.setWindowIcon(QIcon(str(icon)))
        self.timer = QTimer(); self.timer.timeout.connect(self.service.tick); self.timer.start(1000)
        qapp.aboutToQuit.connect(self.cleanup)
        self._closed = False

    def start(self) -> None:
        self.service.start()
        if self.service.settings.pet.enabled:
            self.wm.show_pet(True)

    def quit(self) -> None:
        self.qapp.quit()

    def cleanup(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.timer.stop()
        self.wm.close_all()
        self.tray.hide()
        self.service.shutdown()    # stops camera, cancels generation, closes SQLite
        log.info("shutdown complete")


def click_through_probe(app: "MoiPetApp") -> dict:
    """Real Windows hit-testing: a point on the pet must resolve to our window, a point in its transparent area must not."""
    import ctypes
    from ctypes import wintypes
    pet = app.wm.pet
    u = ctypes.windll.user32
    u.WindowFromPoint.argtypes = [wintypes.POINT]; u.WindowFromPoint.restype = wintypes.HWND
    u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]; u.GetAncestor.restype = wintypes.HWND
    def root_at(x: int, y: int) -> int:
        h = u.WindowFromPoint(wintypes.POINT(x, y))
        return int(u.GetAncestor(h, 2) or 0) if h else 0
    mine = int(pet.winId())
    d = pet.devicePixelRatio()                           # Win32 hit-testing is in physical pixels
    g = pet.geometry(); mask = pet.mask().boundingRect()
    outside = (int((g.x() + 2) * d), int((g.y() + 2) * d))   # top-left corner: transparent
    inside = (int((g.x() + mask.center().x()) * d), int((g.y() + mask.center().y()) * d))
    return {"mask_rect": [mask.x(), mask.y(), mask.width(), mask.height()], "window_rect": [g.x(), g.y(), g.width(), g.height()],
            "dpr": d, "inside_hits_pet": root_at(*inside) == mine, "transparent_corner_hits_pet": root_at(*outside) == mine}


def smoke_test(app: MoiPetApp, out: str | None) -> None:
    """Starts the real UI, waits for React to boot via the bridge, verifies key behaviours, writes a JSON report and quits."""
    report: dict = {"windows": {}, "checks": {}}

    def step1() -> None:
        pet = app.wm.pet
        report["checks"]["pet_window_visible"] = bool(pet and pet.isVisible())
        report["checks"]["backend_events"] = len(app.service.behaviour.history)
        pet.page().runJavaScript("document.querySelectorAll('[data-testid=character]').length", lambda v: report["checks"].__setitem__("character_elements", v))
        pet.page().runJavaScript("document.querySelector('[data-testid=character]')?.dataset.character", lambda v: report["checks"].__setitem__("active_character_dom", v))
        pet.page().runJavaScript("document.body.innerText.slice(0,120)", lambda v: report["checks"].__setitem__("pet_text", v))
        app.wm.pet.raise_()
        QTimer.singleShot(1200, probe)
        app.service.dispatch("set_character", ["default-cat"])

    def probe() -> None:
        report["checks"]["click_through"] = click_through_probe(app)
        if out:
            try:
                from PIL import ImageGrab
                g = app.wm.pet.geometry()
                d = app.wm.pet.devicePixelRatio()
                ImageGrab.grab(bbox=(int(g.x() * d), int(g.y() * d), int((g.x() + g.width()) * d), int((g.y() + g.height()) * d)), all_screens=True).save(out + ".desktop.png")
            except Exception as e:
                report["checks"]["desktop_grab"] = repr(e)
        if out:
            app.wm.pet.grab().save(out + ".pet.png")
            for k, w in app.wm.windows.items():
                w.grab().save(f"{out}.{k}.png")

    def step2() -> None:
        app.wm.pet.page().runJavaScript("document.querySelector('[data-testid=character]')?.dataset.character + '|' + document.querySelector('[data-testid=character]')?.dataset.rendering",
                                        lambda v: report["checks"].__setitem__("after_switch_to_cat", v))
        app.service.dispatch("set_character", ["default-cube3d"])
        app.wm.open_window("chat"); app.wm.open_window("settings")

    def step3() -> None:
        app.wm.pet.page().runJavaScript("document.querySelector('[data-testid=character]')?.dataset.character + '|' + document.querySelector('[data-testid=character]')?.dataset.rendering + '|canvas=' + document.querySelectorAll('canvas').length",
                                        lambda v: report["checks"].__setitem__("after_switch_to_3d", v))
        report["windows"] = {k: w.isVisible() for k, w in app.wm.windows.items()}
        app.service.dispatch("set_character", ["default-dog"])

    def finish() -> None:
        report["checks"]["character_persisted"] = app.service.settings.pet.active_character
        report["checks"]["camera_state"] = app.service.camera.state
        for k in list(app.wm.windows):
            app.wm.close_window(k)
        report["checks"]["windows_after_close"] = len(app.wm.windows)
        from desktop.window_manager import JS_MESSAGES
        report["js_messages"] = list(JS_MESSAGES)
        if out:
            Path(out).write_text(json.dumps(report, indent=2), "utf-8")
        print(json.dumps(report, indent=2))
        app.quit()

    for ms, fn in ((4000, step1), (7000, step2), (10500, step3), (13000, finish)):
        QTimer.singleShot(ms, fn)


def tour_run(app: "MoiPetApp", out: str) -> None:
    """Drives every dog animation through real behaviour events in the live window, then checks drag / click / locomotion / always-on-top."""
    from PySide6.QtCore import QPoint
    svc, wm = app.service, app.wm
    rep: dict = {"animations": {}, "switches": [], "interactions": {}}
    chars = ["default-dog", "frieren"]
    wm.pet.page()   # ensure created
    JS = "(()=>{const e=document.querySelector('[data-testid=sprite]');return e?e.dataset.anim+'|'+e.dataset.frame:''})()"
    seq = [("idle", None, "idle"), ("walk", "WALK", "walk"), ("run", "SUMMONED", "run"), ("sit", "FOCUS_START", "sit"), ("drowsy", "DROWSY_REPEATED", "drowsy"),
           ("sleep", "SLEEP_START", "sleep"), ("jump", "PETTED", "jump"), ("play", "PLAY", "play"), ("stretch", "BORED", "stretch")]
    state = {"i": 0, "c": -1}

    def grab(name: str) -> None:
        try:
            from PIL import ImageGrab
            g = wm.pet.geometry(); d = wm.pet.devicePixelRatio()
            ImageGrab.grab(bbox=(int(g.x() * d), int(g.y() * d), int((g.x() + g.width()) * d), int((g.y() + g.height()) * d)), all_screens=True).save(f"{out}.{name}.png")
        except Exception as e:
            rep["grab_error"] = repr(e)

    def next_anim() -> None:
        i = state["i"]
        if state["c"] < 0 or i >= len(seq):
            state["c"] += 1; state["i"] = i = 0
            if state["c"] >= len(chars):
                return interactions()
            svc.dispatch("set_character", [chars[state["c"]]])
            return QTimer.singleShot(1200, lambda: switched(next_anim))
        name, ev, want = seq[i]
        for e in ("FOCUS_START", "SLEEP_START", "CLEANING_START"):
            svc.behaviour.end(e)
        if ev:
            svc.behaviour._last_fired.clear(); svc.behaviour.trigger(ev, force=True)
        elif svc.behaviour._current:
            svc.behaviour.end(svc.behaviour._current.event)     # the previous character's timed reaction would otherwise still be playing
        def read1() -> None:
            wm.pet.page().runJavaScript(JS, lambda v: after1(name, want, v))
        QTimer.singleShot(900, read1)

    def switched(then) -> None:
        cid = chars[state["c"]]
        wm.pet.page().runJavaScript("(()=>{const e=document.querySelector('[data-testid=character]');return e?e.dataset.character+'|'+e.dataset.rendering:''})()",
                                    lambda v: (rep["switches"].append({"to": cid, "dom": v, "ok": v == f"{cid}|sprite"}), then()))

    def after1(name, want, v1) -> None:
        def read2() -> None:
            wm.pet.page().runJavaScript(JS, lambda v2: done(name, want, v1, v2))
        QTimer.singleShot(500, read2)

    def done(name, want, v1, v2) -> None:
        f1, f2 = (v1.split("|") + ["", ""])[:2], (v2.split("|") + ["", ""])[:2]
        rep["animations"].setdefault(chars[state["c"]], {})[name] = {"sheet": f1[0], "ok_sheet": f1[0].endswith(f"/{want}.png") or f1[0].endswith(f"{want}.png"),
                                   "frame_t1": f1[1], "frame_t2": f2[1], "advanced": f1[1] != f2[1], "state": svc.behaviour.state.value}
        grab(chars[state["c"]] + "." + name)
        state["i"] += 1
        QTimer.singleShot(100, next_anim)

    def interactions() -> None:
        for e in ("FOCUS_START", "SLEEP_START"):
            svc.behaviour.end(e)
        svc.behaviour.trigger("PETTED", force=True); svc.behaviour.expire()
        pet = wm.pet
        # always on top + translucent + frameless
        from PySide6.QtCore import Qt
        rep["interactions"]["always_on_top"] = bool(pet.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        rep["interactions"]["frameless"] = bool(pet.windowFlags() & Qt.WindowType.FramelessWindowHint)
        # drag
        p0 = pet.pos(); pet.handle("win.drag_begin", []); pet.handle("win.drag_move", [-120, -40]); pet.handle("win.drag_end", [])
        p1 = pet.pos(); rep["interactions"]["drag_moved"] = [p1.x() - p0.x(), p1.y() - p0.y()]
        rep["interactions"]["drag_persisted"] = svc.settings.pet.position == {"x": p1.x(), "y": p1.y()}
        # click -> chat opens (synthetic pointer events through the real DOM handlers)
        pet.page().runJavaScript("(()=>{const b=document.querySelector('.pet-body');const o={bubbles:true,button:0,pointerId:1,screenX:10,screenY:10};b.dispatchEvent(new PointerEvent('pointerdown',o));b.dispatchEvent(new PointerEvent('pointerup',o))})()")
        QTimer.singleShot(1200, lambda: loco(p1))

    def loco(p1) -> None:
        rep["interactions"]["click_opens_chat"] = "chat" in wm.windows and wm.windows["chat"].isVisible()
        wm.close_window("chat")
        pet = wm.pet
        wm.move_to(p1.x() - 300, p1.y(), 1400)          # walking left, slow
        seen: list[str] = []
        def sample() -> None:
            pet.page().runJavaScript("(()=>{const e=document.querySelector('[data-testid=character]');const s=document.querySelector('[data-testid=sprite]');return (s?s.dataset.anim:'')+'|'+(e?e.style.transform:'')})()", lambda v: seen.append(v))
        for k in range(1, 6):
            QTimer.singleShot(k * 250, sample)
        QTimer.singleShot(2200, lambda: fin(seen, p1))

    def fin(seen, p1) -> None:
        rep["interactions"]["moving_samples"] = seen
        rep["interactions"]["walk_or_run_while_moving"] = any(("walk" in x or "run" in x) for x in seen)
        rep["interactions"]["faces_left_when_moving_left"] = any("scaleX(-1)" in x for x in seen)
        rep["interactions"]["window_moved_left"] = wm.pet.x() < p1.x()
        rep["interactions"]["still_transparent_click_through"] = click_through_probe(app)
        rep["interactions"]["character_during_interactions"] = svc.settings.pet.active_character
        svc.dispatch("set_character", ["default-dog"])
        QTimer.singleShot(1200, lambda: switched_back())

    def switched_back() -> None:
        state["c"] = 0
        def chk(v) -> None:
            rep["switches"].append({"to": "default-dog (final)", "dom": v, "ok": v == "default-dog|sprite"})
            wm.pet.page().runJavaScript(JS, lambda a: (rep.__setitem__("final_dog_sprite", a), end()))
        wm.pet.page().runJavaScript("(()=>{const e=document.querySelector('[data-testid=character]');return e?e.dataset.character+'|'+e.dataset.rendering:''})()", chk)

    def end() -> None:
        Path(out).write_text(json.dumps(rep, indent=2), "utf-8"); print(json.dumps(rep, indent=2)); app.quit()

    QTimer.singleShot(3500, next_anim)


def perf_run(app: "MoiPetApp", out: str) -> None:
    """Measures startup, RAM (whole process tree incl. WebEngine renderers), CPU and animation FPS per scenario. Real numbers on THIS machine."""
    import psutil
    proc = psutil.Process()
    result: dict = {"cores": psutil.cpu_count(logical=True), "scenarios": {}}
    result["startup_to_backend_ready_s"] = round(time.time() - proc.create_time(), 2)

    def poll_ready() -> None:
        if "startup_to_react_ready_s" in result:
            return
        app.wm.pet.page().runJavaScript("!!document.querySelector('[data-testid=character]')", on_ready)
        QTimer.singleShot(50, poll_ready)

    def on_ready(ok) -> None:
        if ok and "startup_to_react_ready_s" not in result:
            result["startup_to_react_ready_s"] = round(time.time() - proc.create_time(), 2)
    QTimer.singleShot(0, poll_ready)

    def tree():
        return [proc, *proc.children(recursive=True)]
    for p_ in tree():
        p_.cpu_percent(None)
    samples: list[tuple[float, float]] = []

    def sample() -> None:
        ps = tree()
        rss = sum(p_.memory_info().rss for p_ in ps if p_.is_running()) / 1e6
        cpu = sum(p_.cpu_percent(None) for p_ in ps if p_.is_running())
        samples.append((rss, cpu))

    fps_js = "window.__fps=0;(()=>{let n=0,t0=performance.now();function f(t){n++;if(t-t0>=3000){window.__fps=n*1000/(t-t0);return}requestAnimationFrame(f)}requestAnimationFrame(f)})()"
    scenarios = [("idle_dog_image", "default-dog"), ("sprite_cat", "default-cat"), ("model3d_cube", "default-cube3d")]
    state = {"i": -1}

    def begin() -> None:
        state["i"] += 1
        if state["i"] >= len(scenarios):
            result["process_count"] = len(tree()); result["process_names"] = sorted(p_.name() for p_ in tree())
            Path(out).write_text(json.dumps(result, indent=2), "utf-8"); print(json.dumps(result, indent=2)); app.quit(); return
        name, cid = scenarios[state["i"]]
        app.service.dispatch("set_character", [cid]); samples.clear()
        QTimer.singleShot(2500, lambda: (app.wm.pet.page().runJavaScript(fps_js), [proc.cpu_percent(None)] + [p_.cpu_percent(None) for p_ in proc.children(recursive=True)]))
        for k in range(3, 10):
            QTimer.singleShot(k * 1000, sample)
        QTimer.singleShot(10_000, lambda: app.wm.pet.page().runJavaScript("window.__fps", lambda v: finish(name, v)))

    def finish(name: str, fps) -> None:
        rss = [a for a, _ in samples]; cpu = [b for _, b in samples]
        result["scenarios"][name] = {"rss_mb_mean": round(sum(rss) / len(rss), 1), "rss_mb_max": round(max(rss), 1),
                                     "cpu_percent_of_one_core_mean": round(sum(cpu) / len(cpu), 1), "animation_fps": round(float(fps or 0), 1)}
        begin()
    QTimer.singleShot(3000, begin)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke-test", metavar="REPORT", nargs="?", const="", help="start, verify the UI boots, write a report and exit")
    ap.add_argument("--tour", metavar="REPORT", help="drive every animation + interactions in the live window and write a report")
    ap.add_argument("--perf", metavar="REPORT", help="measure startup/RAM/CPU/FPS and write a JSON report")
    ap.add_argument("--data-dir", help="override the data directory (for tests)")
    args, qt_args = ap.parse_known_args(argv)
    if os.environ.get("MOIPET_SOFTWARE") == "1":
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")
    qapp = QApplication([sys.argv[0], *qt_args])
    qapp.setApplicationName("MoiPet"); qapp.setOrganizationName("MoiPet")
    qapp.setQuitOnLastWindowClosed(False)
    data_dir = Path(args.data_dir) if args.data_dir else paths.data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(data_dir / "moipet.lock"))
    if not lock.tryLock(100):
        QMessageBox.information(None, "MoiPet", "MoiPet is already running (check the system tray).")
        return 1
    app = MoiPetApp(qapp, data_dir if args.data_dir else None)
    app.start()
    if args.smoke_test is not None:
        smoke_test(app, args.smoke_test or None)
    if args.tour:
        tour_run(app, args.tour)
    if args.perf:
        perf_run(app, args.perf)
    code = qapp.exec()
    lock.unlock()
    return code


if __name__ == "__main__":
    sys.exit(main())
