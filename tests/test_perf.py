"""Micro-benchmarks with generous ceilings (regression guards, not claims about the target laptop). Real measurements: tools/measure_perf.py."""
import time
from backend.core.behavior import BehaviourEngine
from backend.core.events import EventBus
from backend.perception.drowsiness import DrowsinessDetector
from backend.storage.db import Database
from conftest import Clock


def test_detector_per_frame_cost_is_negligible():
    d = DrowsinessDetector(); t0 = time.perf_counter()
    for i in range(20000): d.feed(i * .1, .3 if i % 40 else .1)
    assert (time.perf_counter() - t0) / 20000 < 0.0002


def test_behaviour_engine_throughput():
    e = BehaviourEngine(EventBus(), Clock()); t0 = time.perf_counter()
    for i in range(5000): e.trigger("PETTED", force=True)
    assert time.perf_counter() - t0 < 1.0


def test_sqlite_write_latency(tmp_path):
    db = Database(tmp_path / "p.db"); t0 = time.perf_counter()
    for i in range(300): db.add_message("user", "x" * 100)
    assert (time.perf_counter() - t0) / 300 < 0.02
