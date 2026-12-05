"""Window lifecycle: transparent pet window (click-through outside the pet), chat/settings windows, cleaning overlay."""
from __future__ import annotations
import logging, math, random
from pathlib import Path
from typing import Any, Callable
from PySide6.QtCore import QPoint, QRect, QTimer, Qt, QUrl, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QCursor, QGuiApplication, QRegion
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from backend.services.app_service import AppService, CLEAN_SECONDS
from .web_channel import Bridge, EventRelay

log = logging.getLogger("moipet.windows")


def pet_window_size(pet_size: int) -> tuple[int, int]:
    return max(pet_size, 240) + 40, pet_size + 170


def clamp_to_screens(x: int, y: int, w: int, h: int) -> tuple[int, int]:
    """Keep the window reachable on whichever monitor it is nearest to (handles unplugged monitors)."""
    screens = QGuiApplication.screens()
    best = None
    for s in screens:
        g = s.availableGeometry()
        if g.intersects(QRect(x, y, w, h)):
            best = g
            break
    if best is None:
        s = QGuiApplication.screenAt(QPoint(x, y)) or QGuiApplication.primaryScreen()
        best = s.availableGeometry()
    nx = min(max(x, best.left() - w // 2), best.right() - w // 2)
    ny = min(max(y, best.top()), best.bottom() - h + 40)
    return nx, ny


JS_MESSAGES: list[str] = []   # recent renderer errors/warnings (also useful for the smoke test)


class LoggingPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, nav_type, is_main_frame) -> bool:
        """The UI may never navigate away from our own scheme (no remote content, no file://)."""
        return url.scheme() == "moipet"

    def javaScriptConsoleMessage(self, level, message, line, source) -> None:
        if level != QWebEnginePage.JavaScriptConsoleMessageLevel.InfoMessageLevel:
            JS_MESSAGES.append(f"{level.name}: {message[:300]} ({source.split('/')[-1]}:{line})")
            del JS_MESSAGES[:-50]
            log.warning("js %s: %s", level.name, message[:200])


class WebWindow(QWebEngineView):
    """A QWebEngineView hosting one React view, with its own WebChannel bridge."""

    def __init__(self, profile: QWebEngineProfile, service: AppService, relay: EventRelay, view: str, query: str = "",
                 window_handler: Callable[[str, list], Any] | None = None, transparent: bool = False) -> None:
        super().__init__()
        self.view_name = view
        page = LoggingPage(profile, self)
        self.setPage(page)
        if transparent:
            page.setBackgroundColor(Qt.GlobalColor.transparent)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setStyleSheet("background: transparent")
        s = page.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        self.channel = QWebChannel(page)
        self.bridge = Bridge(service, relay, window_handler, self)
        self.channel.registerObject("bridge", self.bridge)
        page.setWebChannel(self.channel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.load(QUrl(f"moipet://app/index.html?view={view}{query}"))


class PetWindow(WebWindow):
    def __init__(self, wm: "WindowManager") -> None:
        self.wm = wm
        self._drag_origin: QPoint | None = None
        super().__init__(wm.profile, wm.service, wm.relay, "pet", window_handler=self.handle, transparent=True)
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint
        if wm.service.settings.pet.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.regions: list[list[int]] = []
        self.apply_size()

    def apply_size(self) -> None:
        w, h = pet_window_size(self.wm.service.settings.pet.pet_size)
        self.resize(w, h)

    def set_always_on_top(self, on: bool) -> None:
        was = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        if was:
            self.show()

    def handle(self, name: str, args: list) -> Any:
        if name == "win.set_regions":
            rects = args[0] if args else []
            region = QRegion()
            for r in rects[:20]:
                x, y, w, h = (int(v) for v in r[:4])
                region = region.united(QRegion(max(0, x), max(0, y), max(1, w), max(1, h)))
            self.regions = rects[:20]
            self.setMask(region if not region.isEmpty() else QRegion(self.rect()))
        elif name == "win.drag_begin":
            self.wm.cancel_motion()
            self._drag_origin = self.pos()
        elif name == "win.drag_move" and self._drag_origin is not None:
            dx, dy = float(args[0]), float(args[1])
            x, y = clamp_to_screens(int(self._drag_origin.x() + dx), int(self._drag_origin.y() + dy), self.width(), self.height())
            self.move(x, y)
        elif name == "win.drag_end":
            self._drag_origin = None
            self.wm.save_position()
        return {"ok": True}


class WindowManager:
    def __init__(self, service: AppService, relay: EventRelay, profile: QWebEngineProfile) -> None:
        self.service, self.relay, self.profile = service, relay, profile
        self.pet: PetWindow | None = None
        self.windows: dict[str, WebWindow] = {}
        self.overlay: WebWindow | None = None
        self._anim: QVariantAnimation | None = None
        self._clean_anim: QVariantAnimation | None = None
        self._saved_pos: QPoint | None = None
        self._wander = QTimer(); self._wander.timeout.connect(self._maybe_wander); self._wander.start(30_000)
        self._pause_timer = QTimer(); self._pause_timer.setSingleShot(True); self._pause_timer.timeout.connect(lambda: self.show_pet(True))

    # ---------------------------------------------------------------- pet window
    def show_pet(self, visible: bool = True) -> None:
        if visible:
            if self.pet is None:
                self.pet = PetWindow(self)
                self._place_initial()
            self.pet.show(); self.pet.raise_()
        elif self.pet:
            self.cancel_motion(); self.pet.hide()

    def pet_visible(self) -> bool:
        return bool(self.pet and self.pet.isVisible())

    def _place_initial(self) -> None:
        assert self.pet
        pos = self.service.settings.pet.position
        w, h = self.pet.width(), self.pet.height()
        if pos:
            x, y = clamp_to_screens(pos["x"], pos["y"], w, h)
        else:
            g = QGuiApplication.primaryScreen().availableGeometry()
            x, y = g.right() - w - 20, g.bottom() - h + 20
        self.pet.move(x, y)

    def save_position(self) -> None:
        if self.pet:
            try:
                self.service.config.update({"pet": {"position": {"x": self.pet.x(), "y": self.pet.y()}}})
            except Exception:
                log.exception("save position failed")

    def apply_pet_window(self, size: int, on_top: bool) -> None:
        if self.pet:
            self.pet.apply_size(); self.pet.set_always_on_top(on_top)

    # ---------------------------------------------------------------- movement
    def cancel_motion(self) -> None:
        for a in (self._anim,):
            if a:
                a.stop()
        self._anim = None

    def _emit_move(self, dx: float) -> None:
        if self.pet:
            ov = self.overlay.geometry().topLeft() if self.overlay else QPoint(0, 0)
            self.service.bus.emit("PET_MOVE", dx=dx, screen_x=self.pet.x(), screen_y=self.pet.y(), origin_x=ov.x(), origin_y=ov.y(), w=self.pet.width(), h=self.pet.height())

    def move_to(self, x: int, y: int, ms: int, then: Callable[[], None] | None = None) -> None:
        if not self.pet or not self.pet.isVisible():
            return
        self.cancel_motion()
        x, y = clamp_to_screens(x, y, self.pet.width(), self.pet.height())
        start = self.pet.pos()
        if abs(x - start.x()) + abs(y - start.y()) < 4:
            return
        anim = QVariantAnimation(self.pet)
        anim.setStartValue(start); anim.setEndValue(QPoint(x, y)); anim.setDuration(max(200, ms))
        anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        last = {"x": start.x()}

        def step(v: QPoint) -> None:
            if self.pet:
                self.pet.move(v)
                self._emit_move(v.x() - last["x"]); last["x"] = v.x()
        anim.valueChanged.connect(step)

        def done() -> None:
            self._anim = None
            self.save_position()
            if then: then()
        anim.finished.connect(done)
        self._anim = anim
        anim.start()

    def perform_movement(self, kind: str) -> None:
        if not self.pet or not self.pet.isVisible() or self._clean_anim:
            return
        cur = QCursor.pos()
        w, h = self.pet.width(), self.pet.height()
        if kind == "approach":       # walk to the user's pointer
            tx = cur.x() - w // 2 + (-w // 3 if cur.x() > self.pet.x() + w // 2 else w // 3)
            dist = abs(tx - self.pet.x())
            self.move_to(tx, cur.y() - h + 90, 500 + int(dist * 0.9))
        elif kind == "nudge":        # a short step towards the pointer and back
            home = self.pet.pos()
            step = 90 if cur.x() > home.x() + w // 2 else -90
            self.move_to(home.x() + step, home.y(), 300, lambda: self.move_to(home.x(), home.y(), 400))
        elif kind == "wander":
            self._maybe_wander(force=True)

    def _maybe_wander(self, force: bool = False) -> None:
        s = self.service
        if not self.pet or not self.pet.isVisible() or self._anim or self._clean_anim or not s.settings.pet.wander:
            return
        if not force and (s.behaviour.state.value != "idle" or s.sleep.state != "awake" or random.random() > 0.35):
            return
        g = (QGuiApplication.screenAt(self.pet.geometry().center()) or QGuiApplication.primaryScreen()).availableGeometry()
        tx = random.randint(g.left(), max(g.left() + 1, g.right() - self.pet.width()))
        self.move_to(tx, self.pet.y(), 1500 + abs(tx - self.pet.x()) * 4)

    # ---------------------------------------------------------------- cleaning
    def show_overlay(self, show: bool) -> None:
        if show:
            if self.overlay is None:
                self.overlay = WebWindow(self.profile, self.service, self.relay, "overlay", transparent=True)
                self.overlay.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint |
                                            Qt.WindowType.WindowTransparentForInput | Qt.WindowType.NoDropShadowWindowHint)
                self.overlay.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
                self.overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            scr = (QGuiApplication.screenAt(self.pet.geometry().center()) if self.pet else None) or QGuiApplication.primaryScreen()
            self.overlay.setGeometry(scr.geometry())
            self.overlay.show()
            if self.pet:
                self.pet.raise_()
        elif self.overlay:
            self.overlay.close(); self.overlay.deleteLater(); self.overlay = None

    def walk_clean(self, start: bool) -> None:
        if not start:
            if self._clean_anim:
                self._clean_anim.stop(); self._clean_anim = None
            if self._saved_pos and self.pet:
                self.move_to(self._saved_pos.x(), self._saved_pos.y(), 900)
            self._saved_pos = None
            return
        if not self.pet or not self.pet.isVisible():
            return
        self.cancel_motion()
        self._saved_pos = self.pet.pos()
        scr = (QGuiApplication.screenAt(self.pet.geometry().center()) or QGuiApplication.primaryScreen()).geometry()
        rows, w, h = 5, self.pet.width(), self.pet.height()
        anim = QVariantAnimation(self.pet)
        anim.setStartValue(0.0); anim.setEndValue(0.999); anim.setDuration((CLEAN_SECONDS - 2) * 1000)
        last = {"x": self.pet.x()}

        def step(p: float) -> None:
            if not self.pet:
                return
            q = p * rows; row = int(q); f = q - row
            fx = f if row % 2 == 0 else 1 - f
            x = scr.left() + int(fx * (scr.width() - w) ) ; y = scr.top() + int((row + 0.5) * scr.height() / rows - h * 0.7)
            self.pet.move(x, y); self._emit_move(x - last["x"]); last["x"] = x
        anim.valueChanged.connect(step)
        self._clean_anim = anim
        anim.start()

    # ---------------------------------------------------------------- normal windows
    TITLES = {"chat": "MoiPet - Chat", "settings": "MoiPet - Settings"}

    def open_window(self, name: str) -> None:
        if name == "pet":
            self.show_pet(True); return
        view, query, size = {"chat": ("chat", "", (380, 560)), "settings": ("settings", "", (860, 640)),
                             "focus": ("settings", "&tab=Focus", (860, 640)), "sleep": ("settings", "&tab=Sleep", (860, 640)),
                             "camera": ("settings", "&tab=Camera", (860, 640))}.get(name, (None, "", (0, 0)))
        if view is None:
            return
        key = name if view == "chat" else "settings"
        w = self.windows.get(key)
        if w is not None and w.isVisible() and view == "settings" and query:
            w.close(); w = None   # reopen on the requested tab
        if w is None or not w.isVisible():
            w = WebWindow(self.profile, self.service, self.relay, view, query)
            w.setWindowTitle(self.TITLES.get(view, "MoiPet"))
            w.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            w.destroyed.connect(lambda _=None, k=key: self.windows.pop(k, None))
            w.resize(*size)
            self.windows[key] = w
            self._position_near_pet(w)
        w.show(); w.raise_(); w.activateWindow()

    def close_window(self, name: str) -> None:
        w = self.windows.pop(name if name == "chat" else "settings", None)
        if w:
            w.close()

    def _position_near_pet(self, w: QWidget) -> None:   # noqa: F821
        scr = (QGuiApplication.screenAt(self.pet.geometry().center()) if self.pet else None) or QGuiApplication.primaryScreen()
        g = scr.availableGeometry()
        if self.pet and w.width() < 500:
            x = self.pet.x() - w.width() - 10
            if x < g.left():
                x = self.pet.x() + self.pet.width() + 10
            y = min(max(self.pet.y() + self.pet.height() - w.height(), g.top()), g.bottom() - w.height())
            w.move(x, y)
        else:
            w.move(g.center().x() - w.width() // 2, g.center().y() - w.height() // 2)

    def pause_pet(self, minutes: int = 60) -> None:
        self.show_pet(False); self._pause_timer.start(minutes * 60_000)

    def close_all(self) -> None:
        self._wander.stop(); self._pause_timer.stop(); self.cancel_motion()
        if self._clean_anim:
            self._clean_anim.stop()
        for w in list(self.windows.values()):
            w.close()
        if self.overlay:
            self.overlay.close()
        if self.pet:
            self.pet.close()
