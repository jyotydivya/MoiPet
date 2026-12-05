import sys, time
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.app_service import AppService   # noqa: E402
from backend.services.host import NullHost   # noqa: E402


class Clock:
    """Controllable clock; starts at a fixed local noon so quiet-hour tests are deterministic."""
    def __init__(self, hh=12, mm=0):
        self.t = time.mktime((2026, 6, 15, hh, mm, 0, 0, 0, -1))
    def __call__(self): return self.t
    def advance(self, s): self.t += s


class FakeBackend:
    name = "fake"
    model_name = "fake.gguf"
    def __init__(self, tokens=("Woof", " woof", "!"), delay=0.0): self.tokens, self.delay, self.seen = tokens, delay, []
    def stream(self, messages, cancel):
        self.seen.append(messages)
        for t in self.tokens:
            if cancel.cancelled: return
            if self.delay: time.sleep(self.delay)
            yield t


@pytest.fixture
def clock(): return Clock()


@pytest.fixture
def make_service(tmp_path):
    made = []
    def make(**kw):
        kw.setdefault("clock", Clock())
        kw.setdefault("idle_provider", lambda: 0.0)
        kw.setdefault("host", NullHost())
        svc = AppService(tmp_path / f"data{len(made)}", chat_backend_factory=kw.pop("chat_backend_factory", lambda: FakeBackend()), **kw)
        made.append(svc)
        return svc
    yield make
    for s in made:
        try: s.shutdown()
        except Exception: pass


@pytest.fixture
def events():
    class Rec(list):
        def types(self): return [e.type for e in self]
        def of(self, t): return [e for e in self if e.type == t]
    return Rec()
