"""Windows idle detection via GetLastInputInfo (tick of the last input only - never key contents, never hooks)."""
from __future__ import annotations
import ctypes, sys, time


def system_idle_seconds() -> float:
    if sys.platform != "win32":
        return 0.0
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    info = LASTINPUTINFO(); info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    tick = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    return ((tick - info.dwTime) & 0xFFFFFFFF) / 1000.0


class ActivityMonitor:
    """Edge-detector: reports IDLE once when the threshold is crossed and RETURNED when input resumes."""

    def __init__(self, idle_provider=system_idle_seconds, threshold_s: float = 600.0) -> None:
        self.idle_provider, self.threshold_s = idle_provider, threshold_s
        self.idle_fired = False

    def poll(self) -> str | None:
        idle = self.idle_provider()
        if not self.idle_fired and idle >= self.threshold_s:
            self.idle_fired = True
            return "idle"
        if self.idle_fired and idle < min(self.threshold_s, 5.0):
            self.idle_fired = False
            return "returned"
        return None
