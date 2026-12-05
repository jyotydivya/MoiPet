import threading, time
import pytest
from backend.perception.activity import ActivityMonitor
from backend.perception.camera import CameraWorker
from backend.perception.drowsiness import Calibrator, DetectorConfig, DrowsinessDetector, eye_aspect_ratio

FPS = 10


def run(det, segments, t0=0.0):
    """segments: [(seconds, ear_or_None)] -> list of non-'none' levels and last reading."""
    t, levels, r = t0, [], None
    for dur, ear in segments:
        for _ in range(int(dur * FPS)):
            r = det.feed(t, ear); t += 1 / FPS
            if r.level != "none": levels.append(r.level)
    return levels, r


def test_ear_formula():
    open_eye = [(0, 0), (1, 1), (2, 1), (3, 0), (2, -1), (1, -1)]
    shut = [(0, 0), (1, .05), (2, .05), (3, 0), (2, -.05), (1, -.05)]
    assert eye_aspect_ratio(open_eye) == pytest.approx(2 / 3) and eye_aspect_ratio(shut) < 0.05


def test_normal_blinks_never_trigger():
    det = DrowsinessDetector()
    levels, r = run(det, [(2, .3), (.3, .1), (2, .3)] * 10)
    assert levels == [] and r.status == "ok"


def test_sustained_closure_gives_one_gentle_checkin():
    det = DrowsinessDetector()
    levels, _ = run(det, [(2, .3), (3, .08), (2, .3)])
    assert levels == ["checkin"]


def test_repeated_closures_escalate_to_repeated_once():
    det = DrowsinessDetector()
    seg = [(2, .3), (2, .08)] * 3 + [(2, .3)]
    levels, _ = run(det, seg)
    assert levels == ["checkin", "checkin", "repeated"]


def test_repeated_closures_outside_window_do_not_escalate():
    det = DrowsinessDetector(DetectorConfig(repeat_window_s=10))
    levels, _ = run(det, ([(2, .3), (2, .08)] + [(20, .3)]) * 3)
    assert "repeated" not in levels


def test_persistent_closure_fires_persistent_after_checkin():
    levels, _ = run(DrowsinessDetector(), [(1, .3), (8, .08)])
    assert levels == ["checkin", "persistent"]


def test_hysteresis_prevents_flicker_around_threshold():
    det = DrowsinessDetector(DetectorConfig(closed_threshold=.2, smooth_alpha=1.0))
    run(det, [(.5, .3), (.5, .15)])
    _, r = run(det, [(1, .21)], t0=1.0)                   # above threshold but under threshold*hysteresis -> still closed
    assert r.status == "closed"
    _, r = run(det, [(1, .26)], t0=2.0); assert r.status == "ok"


def test_missing_face_is_not_interpreted_as_sleep():
    det = DrowsinessDetector()
    levels, r = run(det, [(1, .08), (30, None)])
    assert levels == [] and r.status == "no_face" and r.closed_for == 0


def test_low_confidence_ignored():
    det = DrowsinessDetector(); t = 0
    for _ in range(100): r = det.feed(t, .05, confidence=.1); t += .1
    assert r.level == "none" and r.status == "low_confidence"


def test_calibration_changes_threshold_and_is_blink_robust():
    cal, base, t = Calibrator(4.0), None, 0.0
    while base is None:
        ear = .1 if int(t * 10) % 25 == 0 else .32           # occasional blink frames
        base = cal.feed(t, ear); t += .1
    assert base == pytest.approx(.32)
    cfg = DetectorConfig(open_baseline=base)
    assert cfg.threshold == pytest.approx(.224)
    det = DrowsinessDetector(cfg)
    levels, _ = run(det, [(1, .32), (2.5, .2)]); assert levels == ["checkin"]     # 0.2 is "open" for default, "closed" for this user


def test_calibration_fails_without_face():
    cal = Calibrator(1.0)
    with pytest.raises(ValueError):
        for i in range(30): cal.feed(i * .1, None)


# ---------------------------------------------------------------- camera worker (MOCKED camera: not real hardware validation)
class FakeSource:
    def __init__(self, opens=True, frames=None): self.opens, self.released, self.reads, self.frames = opens, 0, 0, frames
    def open(self): return self.opens
    def read(self):
        self.reads += 1
        return None if self.frames == 0 else object()
    def release(self): self.released += 1


class FakeEstimator:
    closed = False
    def __init__(self, ear=.3, boom=False): self.ear, self.boom = ear, boom
    def estimate(self, frame):
        if self.boom: raise RuntimeError("inference failed")
        return self.ear, 1.0
    def close(self): FakeEstimator.closed = True


def worker(src, est=None, estf=None, fps=200):
    states, readings = [], []
    det = DrowsinessDetector()
    w = CameraWorker(lambda: src, estf or (lambda: est or FakeEstimator()), det, lambda s, m: states.append((s, m)), readings.append, fps=fps)
    return w, states, readings


def wait(cond, t=3):
    end = time.time() + t
    while time.time() < end:
        if cond(): return True
        time.sleep(.01)
    return False


def test_camera_streams_readings_and_releases_on_stop():
    src = FakeSource(); w, states, readings = worker(src)
    w.start(); assert wait(lambda: len(readings) > 5)
    assert w.state == "running"; w.stop()
    assert src.released == 1 and FakeEstimator.closed and w.state == "stopped" and not w.active
    assert states[0][0] == "starting" and states[-1][0] == "stopped"


def test_camera_unavailable_does_not_crash_and_still_releases():
    src = FakeSource(opens=False); w, states, _ = worker(src)
    w.start(); assert wait(lambda: w.state == "unavailable")
    assert "could not be opened" in states[-1][1].lower(); w.stop(); assert not w.active


def test_missing_face_model_reports_error_state():
    def boom(): raise FileNotFoundError("model")
    w, states, _ = worker(FakeSource(), estf=boom)
    w.start(); assert wait(lambda: w.state == "error"); assert "model" in states[-1][1].lower()


def test_inference_exception_does_not_kill_worker():
    src = FakeSource(); w, _, readings = worker(src, FakeEstimator(boom=True))
    w.start(); assert wait(lambda: len(readings) > 3); assert w.active and readings[-1].ear is None
    w.stop(); assert src.released == 1


def test_frames_stop_arriving_marks_unavailable_and_releases():
    src = FakeSource(frames=0); w, _, _ = worker(src)
    w.start(); assert wait(lambda: w.state == "unavailable", 8); assert src.released == 1


def test_start_twice_does_not_spawn_second_thread():
    w, *_ = worker(FakeSource()); w.start(); t = w._thread; w.start(); assert w._thread is t; w.stop()


def test_worker_calibration_callback():
    got = []
    w, *_ = worker(FakeSource(), FakeEstimator(.31), fps=100)
    w.start(); assert wait(lambda: w.state == "running"); w.calibrate(lambda b, m: got.append((b, m)), seconds=.4)
    assert wait(lambda: got); w.stop(); assert got[0][0] == pytest.approx(.31)


def test_thread_count_returns_to_baseline_after_many_cycles():
    before = threading.active_count()
    for _ in range(5):
        w, *_ = worker(FakeSource()); w.start(); wait(lambda: w.state == "running"); w.stop()
    assert threading.active_count() <= before


# ---------------------------------------------------------------- activity
def test_activity_idle_then_returned_edges():
    idle = {"v": 0.0}; m = ActivityMonitor(lambda: idle["v"], 600)
    assert m.poll() is None
    idle["v"] = 601; assert m.poll() == "idle"; assert m.poll() is None       # fires once
    idle["v"] = 1; assert m.poll() == "returned"; assert m.poll() is None
