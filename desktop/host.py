"""Qt implementation of the backend Host interface. Every call is marshalled to the GUI thread (backend workers call in from anywhere)."""
from __future__ import annotations
import logging, sys
from pathlib import Path
from typing import Callable
from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtMultimedia import QSoundEffect
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from backend.services.host import NullHost

log = logging.getLogger("moipet.host")


class QtSpeechEngine:
    """System voice (Windows SAPI/WinRT) through Qt TextToSpeech. Used when no Piper voice is configured."""
    name = "system"

    def __init__(self) -> None:
        from PySide6.QtTextToSpeech import QTextToSpeech
        self.tts = QTextToSpeech()
        self._done: Callable[[], None] | None = None
        self.tts.stateChanged.connect(self._on_state)
        self._was_speaking = False

    def _on_state(self, state) -> None:
        from PySide6.QtTextToSpeech import QTextToSpeech
        if state == QTextToSpeech.State.Speaking:
            self._was_speaking = True
        elif state in (QTextToSpeech.State.Ready, QTextToSpeech.State.Error) and self._was_speaking:
            self._was_speaking = False
            d, self._done = self._done, None
            if d: d()

    def speak(self, text: str, voice: dict, done: Callable[[], None]) -> None:
        self._done = done
        self.tts.setRate(max(-1.0, min(1.0, (float(voice.get("rate", 1.0)) - 1.0))))
        self.tts.setPitch(max(-1.0, min(1.0, (float(voice.get("pitch", 1.0)) - 1.0))))
        self.tts.say(text)

    def stop(self) -> None:
        self._done = None
        self.tts.stop()


class QtHost(QObject, NullHost):
    _invoke = Signal(object)

    def __init__(self, app_name: str = "MoiPet") -> None:
        QObject.__init__(self)
        NullHost.__init__(self)
        self.wm = None            # WindowManager, set by app.py
        self.tray = None
        self._effects: dict[str, QSoundEffect] = {}
        self._tts: QtSpeechEngine | None = None
        self._invoke.connect(self._exec)
        self.quit_cb: Callable[[], None] = lambda: QApplication.quit()

    @Slot(object)
    def _exec(self, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception:
            log.exception("host call failed")

    def _gui(self, fn: Callable[[], None]) -> None:
        self._invoke.emit(fn)

    # --- audio
    def play_sound(self, path: Path, volume: float) -> None:
        def go() -> None:
            key = str(path)
            eff = self._effects.get(key)
            if eff is None:
                eff = QSoundEffect(self); eff.setSource(QUrl.fromLocalFile(key)); self._effects[key] = eff
            eff.setVolume(max(0.0, min(1.0, volume)))
            eff.play()
        self._gui(go)

    def play_file(self, path: Path, done: Callable[[], None]) -> None:
        def go() -> None:
            eff = QSoundEffect(self)
            eff.setSource(QUrl.fromLocalFile(str(path)))
            eff.setVolume(0.9)
            def changed() -> None:
                if not eff.isPlaying():
                    eff.deleteLater(); done()
            eff.playingChanged.connect(changed)
            eff.play()
        self._gui(go)

    def speech_engine(self):
        try:
            if self._tts is None:
                self._tts = QtSpeechEngine()
            return _MainThreadEngine(self, self._tts)
        except Exception:
            log.warning("system TTS unavailable")
            return None

    # --- windows
    def perform_movement(self, kind: str) -> None:
        if self.wm: self._gui(lambda: self.wm.perform_movement(kind))

    def open_window(self, name: str) -> None:
        if self.wm: self._gui(lambda: self.wm.open_window(name))

    def close_window(self, name: str) -> None:
        if self.wm: self._gui(lambda: self.wm.close_window(name))

    def apply_pet_window(self, size: int, on_top: bool) -> None:
        if self.wm: self._gui(lambda: self.wm.apply_pet_window(size, on_top))

    def show_cleaning_overlay(self, show: bool) -> None:
        if self.wm: self._gui(lambda: self.wm.show_overlay(show))

    def walk_clean(self, start: bool) -> None:
        if self.wm: self._gui(lambda: self.wm.walk_clean(start))

    def show_pet(self, visible: bool) -> None:
        if self.wm: self._gui(lambda: self.wm.show_pet(visible))

    def pet_visible(self) -> bool:
        return bool(self.wm and self.wm.pet_visible())

    def quit(self) -> None:
        self._gui(self.quit_cb)

    # --- OS integration
    def set_autostart(self, enabled: bool) -> None:
        if sys.platform != "win32":
            return
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
        try:
            if enabled:
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}"'
                else:
                    exe = Path(sys.executable).with_name("pythonw.exe")
                    cmd = f'"{exe if exe.exists() else sys.executable}" -m desktop.app'
                winreg.SetValueEx(key, "MoiPet", 0, winreg.REG_SZ, cmd)
            else:
                try: winreg.DeleteValue(key, "MoiPet")
                except FileNotFoundError: pass
        finally:
            winreg.CloseKey(key)

    def pick_file(self, kind: str) -> str | None:
        parent = None
        if kind == "model":
            p, _ = QFileDialog.getOpenFileName(parent, "Choose a GGUF model", "", "GGUF models (*.gguf)")
        elif kind == "voice":
            p, _ = QFileDialog.getOpenFileName(parent, "Choose a Piper voice", "", "Piper voice (*.onnx)")
        elif kind == "character":
            box = QMessageBox(QMessageBox.Icon.Question, "Import character pack", "Import from a .zip file or an unpacked folder?")
            z, f = box.addButton("Zip file…", QMessageBox.ButtonRole.AcceptRole), box.addButton("Folder…", QMessageBox.ButtonRole.AcceptRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton() is z:
                p, _ = QFileDialog.getOpenFileName(parent, "Character pack", "", "Character pack (*.zip)")
            elif box.clickedButton() is f:
                p = QFileDialog.getExistingDirectory(parent, "Character pack folder")
            else:
                p = ""
        else:
            p = ""
        return p or None


class _MainThreadEngine:
    """Adapter: SpeechQueue may call from worker threads; Qt TTS must be touched only on the GUI thread."""
    name = "system"

    def __init__(self, host: QtHost, eng: QtSpeechEngine) -> None:
        self.host, self.eng = host, eng

    def speak(self, text: str, voice: dict, done: Callable[[], None]) -> None:
        self.host._gui(lambda: self.eng.speak(text, voice, done))

    def stop(self) -> None:
        self.host._gui(self.eng.stop)
