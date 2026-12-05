"""Qt WebChannel bridge. The ONLY object exposed to JavaScript. Calls are allow-listed by name and validated in Python."""
from __future__ import annotations
import json, logging
from typing import Any, Callable
from PySide6.QtCore import QObject, Signal, Slot

from backend.core.events import Event
from backend.services.app_service import AppService, CommandError

log = logging.getLogger("moipet.bridge")
WINDOW_COMMANDS = {"win.set_regions", "win.drag_begin", "win.drag_move", "win.drag_end"}


class EventRelay(QObject):
    """Thread-safe fan-out: backend threads emit here; Qt queues delivery to the GUI thread."""
    event = Signal(str)

    def attach(self, service: AppService) -> None:
        service.bus.subscribe(lambda ev: self.event.emit(ev.to_json()))


class Bridge(QObject):
    eventEmitted = Signal(str)

    def __init__(self, service: AppService, relay: EventRelay, window_handler: Callable[[str, list], Any] | None = None, parent=None) -> None:
        super().__init__(parent)
        self.service, self.window_handler = service, window_handler
        relay.event.connect(self.eventEmitted)

    @Slot(str, str, result=str)
    def invoke(self, name: str, args_json: str) -> str:
        return call_command(self.service, self.window_handler, name, args_json)


def call_command(service: AppService, window_handler, name: str, args_json: str) -> str:
    """Pure function (no Qt) so the allow-list/validation path can be tested directly."""
    try:
        if not isinstance(name, str) or len(name) > 40:
            raise CommandError("bad command name")
        args = json.loads(args_json) if args_json else []
        if len(args_json or "") > 200_000:
            raise CommandError("payload too large")
        if name in WINDOW_COMMANDS:
            if window_handler is None:
                raise CommandError("not available in this window")
            result = window_handler(name, args)
        else:
            result = service.dispatch(name, args)
        return json.dumps({"ok": True, "result": result}, default=str)
    except CommandError as e:
        return json.dumps({"ok": False, "error": str(e)})
    except Exception as e:
        log.exception("command %s failed", name if isinstance(name, str) else "?")
        return json.dumps({"ok": False, "error": f"{type(e).__name__}"})
