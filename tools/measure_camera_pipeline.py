"""Measures the MediaPipe face-landmarker + EAR pipeline per frame on SYNTHETIC frames (no webcam is opened, nothing recorded).

Because the frames contain no face the detector exits early, so this is a LOWER BOUND on real per-frame latency.
Use `--real` (needs your explicit consent; opens the webcam for ~10 s, keeps nothing) to measure with a live face.
"""
import argparse, statistics, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from backend.perception.camera import CvFrameSource, MediaPipeEyeEstimator
from backend.core import paths

ap = argparse.ArgumentParser(); ap.add_argument("--real", action="store_true"); args = ap.parse_args()
model = next((str(p) for p in (paths.models_dir() / "face_landmarker.task", paths.data_dir() / "face_landmarker.task") if p.exists()), "")
est = MediaPipeEyeEstimator(model)
lat = []
if args.real:
    src = CvFrameSource(0); assert src.open(), "camera not available"
    t_end = time.time() + 10
    while time.time() < t_end:
        f = src.read()
        if f is None: continue
        t = time.perf_counter(); est.estimate(f); lat.append((time.perf_counter() - t) * 1000); del f
    src.release()
else:
    rng = np.random.default_rng(0)
    frame = rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)
    for _ in range(5): est.estimate(frame)
    for _ in range(100):
        t = time.perf_counter(); est.estimate(frame); lat.append((time.perf_counter() - t) * 1000)
est.close()
lat.sort()
print(f"frames={len(lat)} mean={statistics.mean(lat):.1f} ms median={statistics.median(lat):.1f} ms p95={lat[int(len(lat)*.95)-1]:.1f} ms mode={'real webcam' if args.real else 'synthetic no-face frames'}")
