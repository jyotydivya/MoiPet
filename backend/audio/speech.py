"""Speech queue: one utterance at a time, never overlapping. Engines are async (callback when finished)."""
from __future__ import annotations
import logging, threading
from collections import deque
from pathlib import Path
from typing import Callable, Protocol

log = logging.getLogger("moipet.speech")


class SpeechEngine(Protocol):
    name: str
    def speak(self, text: str, voice: dict, done: Callable[[], None]) -> None: ...
    def stop(self) -> None: ...


class PiperEngine:
    """Local neural TTS via piper-tts. Needs a voice .onnx (+ .onnx.json) chosen by the user; none is bundled or downloaded."""
    name = "piper"

    def __init__(self, voice_path: str, play_file: Callable[[Path, Callable[[], None]], None], tmp_dir: Path) -> None:
        if not voice_path or not Path(voice_path).is_file():
            raise FileNotFoundError("piper voice not found")
        try:
            from piper_tts import PiperVoice
        except ImportError:
            from piper import PiperVoice
        self.voice = PiperVoice.load(voice_path)
        self.play_file, self.tmp = play_file, Path(tmp_dir)
        self._n = 0

    def speak(self, text: str, voice: dict, done: Callable[[], None]) -> None:
        def work() -> None:
            import wave
            try:
                self._n += 1
                p = self.tmp / f"tts_{self._n % 4}.wav"
                with wave.open(str(p), "wb") as w:
                    self.voice.synthesize_wav(text, w)
                self.play_file(p, done)
            except Exception:
                log.exception("piper failed"); done()
        threading.Thread(target=work, name="piper-synth", daemon=True).start()

    def stop(self) -> None: pass


class SpeechQueue:
    def __init__(self, engine_getter: Callable[[], SpeechEngine | None], enabled_getter: Callable[[], bool],
                 on_state: Callable[[bool], None] | None = None, max_queue: int = 5) -> None:
        self.engine_getter, self.enabled, self.on_state = engine_getter, enabled_getter, on_state or (lambda s: None)
        self.q: deque[tuple[str, dict]] = deque(maxlen=max_queue)
        self.busy = False
        self._lock = threading.RLock()
        self._gen = 0

    def say(self, text: str, voice: dict | None = None) -> bool:
        if not self.enabled() or not text.strip():
            return False
        with self._lock:
            self.q.append((text.strip()[:400], voice or {}))
        self._next()
        return True

    def _next(self) -> None:
        with self._lock:
            if self.busy or not self.q:
                return
            eng = self.engine_getter()
            if eng is None:
                self.q.clear(); return
            text, voice = self.q.popleft()
            self.busy, gen = True, self._gen
        self.on_state(True)

        def done() -> None:
            with self._lock:
                if gen != self._gen:
                    return
                self.busy = False
            self.on_state(False) if not self.q else None
            self._next()
        try:
            eng.speak(text, voice, done)
        except Exception:
            log.exception("speak failed"); done()

    def stop(self) -> None:
        with self._lock:
            self._gen += 1
            self.q.clear(); self.busy = False
        eng = self.engine_getter()
        if eng: eng.stop()
        self.on_state(False)
