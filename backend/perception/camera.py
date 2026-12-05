"""Camera worker: capture + MediaPipe Face Landmarker in a dedicated thread. Frames live only in memory and are never stored or sent anywhere."""
from __future__ import annotations
import logging, threading, time
from pathlib import Path
from typing import Callable, Protocol
from .drowsiness import Calibrator, DetectorConfig, DrowsinessDetector, Reading, eye_aspect_ratio

log = logging.getLogger("moipet.camera")
RIGHT_EYE = [33, 160, 158, 133, 153, 144]
LEFT_EYE = [362, 385, 387, 263, 373, 380]


class FrameSource(Protocol):
    def open(self) -> bool: ...
    def read(self): ...
    def release(self) -> None: ...


class EyeEstimator(Protocol):
    def estimate(self, frame) -> tuple[float | None, float]: ...
    def close(self) -> None: ...


class CvFrameSource:
    def __init__(self, index: int = 0) -> None:
        self.index, self.cap = index, None

    def open(self) -> bool:
        import cv2
        self.cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
        if self.cap is not None and self.cap.isOpened():
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640); self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            return True
        self.release()
        return False

    def read(self):
        ok, frame = self.cap.read()
        return frame if ok else None

    def release(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None


class MediaPipeEyeEstimator:
    def __init__(self, model_path: str) -> None:
        from mediapipe.tasks.python import vision, BaseOptions
        if not model_path or not Path(model_path).is_file():
            raise FileNotFoundError("face_landmarker.task not found")
        opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=model_path), running_mode=vision.RunningMode.IMAGE,
                                            num_faces=1, output_face_blendshapes=False, min_face_detection_confidence=0.5)
        self.lm = vision.FaceLandmarker.create_from_options(opts)

    def estimate(self, frame) -> tuple[float | None, float]:
        import cv2, mediapipe as mp
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        res = self.lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        if not res.face_landmarks:
            return None, 0.0
        h, w = frame.shape[:2]
        lms = res.face_landmarks[0]
        def pts(ids): return [(lms[i].x * w, lms[i].y * h) for i in ids]
        ear = (eye_aspect_ratio(pts(RIGHT_EYE)) + eye_aspect_ratio(pts(LEFT_EYE))) / 2
        xs = [p.x for p in lms]
        face_w = max(xs) - min(xs)
        conf = max(0.0, min(1.0, face_w / 0.18))   # a tiny/far face -> less reliable eye geometry
        return ear, conf

    def close(self) -> None:
        try: self.lm.close()
        except Exception: pass


class CameraWorker:
    """States: stopped | starting | running | unavailable | error | calibrating."""

    def __init__(self, source_factory: Callable[[], FrameSource], estimator_factory: Callable[[], EyeEstimator],
                 detector: DrowsinessDetector, on_state: Callable[[str, str], None], on_reading: Callable[[Reading], None],
                 fps: float = 8.0, clock: Callable[[], float] = time.monotonic) -> None:
        self._sf, self._ef, self.detector = source_factory, estimator_factory, detector
        self.on_state, self.on_reading, self.fps, self.clock = on_state, on_reading, fps, clock
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._calib: Calibrator | None = None
        self._calib_cb: Callable[[float | None, str], None] | None = None
        self.state = "stopped"
        self.latencies: list[float] = []

    def _set(self, state: str, msg: str = "") -> None:
        self.state = state
        try: self.on_state(state, msg)
        except Exception: log.exception("state callback failed")

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._set("starting")
        self._thread = threading.Thread(target=self._run, name="camera-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout)
        self._thread = None
        if self.state != "stopped":
            self._set("stopped")

    def calibrate(self, cb: Callable[[float | None, str], None], seconds: float = 4.0) -> None:
        self._calib, self._calib_cb = Calibrator(seconds), cb

    @property
    def active(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _run(self) -> None:
        source = est = None
        try:
            try:
                est = self._ef()
            except Exception as e:
                log.warning("face model unavailable: %s", type(e).__name__)
                self._set("error", "Face landmark model is missing. Download it in Settings > Camera.")
                return
            try:
                source = self._sf()
                if not source.open():
                    self._set("unavailable", "Camera could not be opened (in use, missing or blocked by Windows privacy settings).")
                    return
            except Exception as e:
                log.warning("camera open failed: %s", type(e).__name__)
                self._set("unavailable", "Camera could not be opened.")
                return
            self._set("running")
            period, fails = 1.0 / self.fps, 0
            while not self._stop.is_set():
                t0 = self.clock()
                frame = source.read()
                if frame is None:
                    fails += 1
                    if fails > 30:
                        self._set("unavailable", "Camera stopped delivering frames.")
                        return
                    self._stop.wait(0.1); continue
                fails = 0
                try:
                    ear, conf = est.estimate(frame)
                except Exception:
                    log.exception("estimate failed"); ear, conf = None, 0.0
                del frame   # never retained
                t = self.clock()
                self.latencies = (self.latencies + [t - t0])[-120:]
                if self._calib:
                    try:
                        base = self._calib.feed(t, ear)
                    except ValueError as e:
                        cb, self._calib = self._calib_cb, None; cb and cb(None, str(e)); base = None
                    else:
                        if base is not None:
                            cb, self._calib = self._calib_cb, None; cb and cb(base, "ok")
                    continue
                try:
                    self.on_reading(self.detector.feed(t, ear, conf))
                except Exception:
                    log.exception("reading callback failed")
                self._stop.wait(max(0.0, period - (self.clock() - t0)))
        finally:
            if source is not None:
                try: source.release()
                except Exception: log.exception("release failed")
            if est is not None:
                est.close()
            if self.state in ("starting", "running", "calibrating"):
                self.state = "stopped"
                try: self.on_state("stopped", "")
                except Exception: pass
