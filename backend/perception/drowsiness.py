"""Drowsiness *estimation* from eye openness. Not medically validated sleep detection.

Pure logic (no camera/Qt) so it is fully unit-testable with synthetic EAR streams.
"""
from __future__ import annotations
import statistics
from dataclasses import dataclass, field


def eye_aspect_ratio(pts: list[tuple[float, float]]) -> float:
    """pts = [p1..p6] in the classic Soukupova & Cech ordering (corner, upper x2, corner, lower x2)."""
    def d(a, b): return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
    horiz = d(pts[0], pts[3])
    return 0.0 if horiz == 0 else (d(pts[1], pts[5]) + d(pts[2], pts[4])) / (2 * horiz)


@dataclass
class DetectorConfig:
    closed_threshold: float = 0.19
    open_baseline: float | None = None      # when calibrated, threshold = baseline * closed_ratio
    closed_ratio: float = 0.70
    hysteresis: float = 1.12                 # must exceed threshold*hysteresis to count as open again
    smooth_alpha: float = 0.5
    closure_seconds: float = 1.5
    persistent_seconds: float = 6.0
    repeat_window_s: float = 120.0
    repeat_count: int = 3
    no_face_after_s: float = 2.0
    min_confidence: float = 0.4

    @property
    def threshold(self) -> float:
        return self.open_baseline * self.closed_ratio if self.open_baseline else self.closed_threshold


@dataclass
class Reading:
    status: str                   # ok | closed | no_face | low_confidence
    ear: float | None
    smoothed: float | None
    closed_for: float
    confidence: float
    level: str                    # none | checkin | repeated | persistent  (edge-triggered: only on the frame it fires)
    closures_in_window: int


class DrowsinessDetector:
    def __init__(self, cfg: DetectorConfig | None = None) -> None:
        self.cfg = cfg or DetectorConfig()
        self.reset()

    def reset(self) -> None:
        self._s: float | None = None
        self._closed_since: float | None = None
        self._is_closed = False
        self._fired_checkin = self._fired_persistent = False
        self._episodes: list[float] = []
        self._last_face_t: float | None = None
        self._no_face_since: float | None = None

    def feed(self, t: float, ear: float | None, confidence: float = 1.0) -> Reading:
        c = self.cfg
        if ear is None or confidence < c.min_confidence:
            # Do NOT interpret a missing face as sleep: just reset the closure episode.
            if self._no_face_since is None:
                self._no_face_since = t
            self._closed_since, self._is_closed, self._fired_checkin, self._fired_persistent = None, False, False, False
            self._s = None
            status = "no_face" if ear is None and t - self._no_face_since >= c.no_face_after_s else ("low_confidence" if ear is not None else "ok")
            if ear is None and status == "ok":
                status = "no_face" if t - self._no_face_since >= c.no_face_after_s else "ok"
            return Reading(status, ear, None, 0.0, confidence, "none", len(self._episodes))
        self._no_face_since = None
        self._s = ear if self._s is None else c.smooth_alpha * ear + (1 - c.smooth_alpha) * self._s
        thr = c.threshold
        # hysteresis
        if self._is_closed:
            if self._s > thr * c.hysteresis:
                self._is_closed, self._closed_since = False, None
                self._fired_checkin = self._fired_persistent = False
        elif self._s < thr:
            self._is_closed, self._closed_since = True, t
        closed_for = (t - self._closed_since) if self._is_closed and self._closed_since is not None else 0.0
        level = "none"
        if self._is_closed:
            if closed_for >= c.persistent_seconds and not self._fired_persistent:
                self._fired_persistent, self._fired_checkin, level = True, True, "persistent"
            elif closed_for >= c.closure_seconds and not self._fired_checkin:
                self._fired_checkin, level = True, "checkin"
                self._episodes = [e for e in self._episodes if t - e <= c.repeat_window_s] + [t]
                if len(self._episodes) >= c.repeat_count:
                    level, self._episodes = "repeated", []
        n = len([e for e in self._episodes if t - e <= c.repeat_window_s])
        return Reading("closed" if self._is_closed else "ok", ear, self._s, closed_for, confidence, level, n)


class Calibrator:
    """Collects open-eye EAR samples while the user looks at the screen normally; baseline = median (robust to blinks)."""
    def __init__(self, seconds: float = 4.0) -> None:
        self.seconds, self.samples, self.t0 = seconds, [], None

    def feed(self, t: float, ear: float | None) -> float | None:
        if self.t0 is None: self.t0 = t
        if ear is not None: self.samples.append(ear)
        if t - self.t0 >= self.seconds:
            if len(self.samples) < 10:
                raise ValueError("Face not visible long enough to calibrate")
            return statistics.median(self.samples)
        return None

    @property
    def progress(self) -> float: return 0.0
