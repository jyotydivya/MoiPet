"""System tray icon + menu. Also shows the camera-active indicator in the tray tooltip/icon."""
from __future__ import annotations
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from backend.core.events import Event
from backend.services.app_service import AppService
from .window_manager import WindowManager


def make_icon(path: Path | None, camera_on: bool = False) -> QIcon:
    pm = QPixmap(str(path)) if path and path.exists() else QPixmap(64, 64)
    if pm.isNull() or not path or not path.exists():
        pm = QPixmap(64, 64); pm.fill(QColor("#ff8a65"))
    pm = pm.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    if camera_on:
        p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor("#ef5d6c")); p.setPen(QColor("white")); p.drawEllipse(40, 4, 20, 20); p.end()
    return QIcon(pm)


class Tray:
    def __init__(self, service: AppService, wm: WindowManager, icon_path: Path | None, quit_cb) -> None:
        self.service, self.wm, self.icon_path = service, wm, icon_path
        self.tray = QSystemTrayIcon(make_icon(icon_path))
        self.tray.setToolTip("MoiPet")
        m = QMenu()
        self.menu = m
        def add(label: str, fn) -> QAction:
            a = QAction(label, m); a.triggered.connect(lambda: fn()); m.addAction(a); return a
        add("Summon pet", lambda: (wm.show_pet(True), service.dispatch("summon", [])))
        add("Chat", lambda: wm.open_window("chat"))
        add("Focus", lambda: wm.open_window("focus"))
        add("Sleep mode", lambda: wm.open_window("sleep"))
        add("Clean the screen", lambda: service.dispatch("cleaning_start", ["both"]))
        add("Settings", lambda: wm.open_window("settings"))
        m.addSeparator()
        self.mute = QAction("Mute sounds", m); self.mute.setCheckable(True)
        self.mute.setChecked(service.settings.sound.muted)
        self.mute.triggered.connect(lambda c: service.dispatch("update_settings", [{"sound": {"muted": bool(c)}}]))
        m.addAction(self.mute)
        self.pause = add("Pause pet for 1 hour", lambda: wm.pause_pet(60))
        add("Hide pet", lambda: wm.show_pet(False))
        self.cam = QAction("Camera monitoring is ON – click to turn off", m)
        self.cam.triggered.connect(lambda: service.dispatch("camera_enable", [False, True]))
        self.cam.setVisible(False); m.addAction(self.cam)
        m.addSeparator()
        add("Quit MoiPet", quit_cb)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda r: wm.show_pet(True) if r == QSystemTrayIcon.ActivationReason.Trigger else None)
        service.bus.subscribe(self._on_event)
        self.tray.show()

    def _on_event(self, ev: Event) -> None:   # may be called from a worker thread -> bounce to the GUI thread
        if ev.type in ("CAMERA_STATE", "SETTINGS_CHANGED"):
            self._defer()

    def _defer(self) -> None:
        host = self.service.host
        host._gui(self.refresh)

    def refresh(self) -> None:
        on = self.service.camera.state in ("starting", "running")
        self.tray.setIcon(make_icon(self.icon_path, on))
        self.tray.setToolTip("MoiPet – camera monitoring ON" if on else "MoiPet")
        self.cam.setVisible(on)
        self.mute.setChecked(self.service.settings.sound.muted)

    def hide(self) -> None:
        self.tray.hide()
