"""ChatService: personality prompt, history, user-approved memory, streaming generation on a worker thread."""
from __future__ import annotations
import logging, re, threading
from typing import Callable
from ..core.events import EventBus
from ..storage.db import Database
from .llm import Backend, CancelToken, LlamaCppBackend, ModelLoadError, RuleBasedBackend, CloudBackend, load_api_key

log = logging.getLogger("moipet.chat")
HISTORY_TURNS = 10
REMEMBER_RE = re.compile(r"^\s*(?:please\s+)?remember(?:\s+that)?\s+(.{3,200})$", re.I)


class ChatService:
    def __init__(self, db: Database, bus: EventBus, settings_getter: Callable, persona_getter: Callable[[], tuple[str, str]],
                 backend_factory: Callable[[], Backend] | None = None) -> None:
        self.db, self.bus, self.settings_getter, self.persona_getter = db, bus, settings_getter, persona_getter
        self._factory = backend_factory
        self.backend: Backend = RuleBasedBackend()
        self.state = "no_model"      # no_model | loading | ready | error | cloud
        self.error = ""
        self._cancel: CancelToken | None = None
        self._gen_thread: threading.Thread | None = None
        self._load_thread: threading.Thread | None = None
        self._pending_memory: str | None = None

    # ---- model lifecycle
    def _emit_model(self) -> None:
        self.bus.emit("MODEL_STATE", state=self.state, backend=self.backend.name, error=self.error,
                      model=getattr(self.backend, "model_name", ""))

    def load_model(self, blocking: bool = False) -> None:
        if self.state == "loading":
            return
        s = self.settings_getter().model
        self.state, self.error = "loading", ""
        self._emit_model()

        def work() -> None:
            try:
                if self._factory:
                    b = self._factory()
                elif s.cloud_enabled and load_api_key():
                    b, self.state = CloudBackend(load_api_key(), s.cloud_model, s.max_tokens, s.temperature), "cloud"
                elif s.gguf_path:
                    b = LlamaCppBackend(s.gguf_path, s.n_ctx, s.n_threads, s.n_gpu_layers, s.max_tokens, s.temperature, s.chat_format)
                else:
                    raise ModelLoadError("No model configured - using simple built-in replies.")
                old, self.backend = self.backend, b
                if hasattr(old, "close"): old.close()
                if self.state != "cloud": self.state = "ready"
            except ModelLoadError as e:
                self.backend, self.error = RuleBasedBackend(), str(e)
                self.state = "no_model" if not s.gguf_path else "error"
            except Exception as e:
                log.exception("model load failed")
                self.backend, self.error, self.state = RuleBasedBackend(), f"Unexpected error: {type(e).__name__}", "error"
            self._emit_model()

        self._load_thread = threading.Thread(target=work, name="llm-load", daemon=True)
        self._load_thread.start()
        if blocking:
            self._load_thread.join()

    def unload(self) -> None:
        self.cancel()
        if hasattr(self.backend, "close"): self.backend.close()
        self.backend, self.state = RuleBasedBackend(), "no_model"
        self._emit_model()

    # ---- prompt building
    def build_messages(self, user_text: str) -> list[dict]:
        persona, char_name = self.persona_getter()
        mem = [m["text"] for m in self.db.memories()][-12:]
        sys = persona + " Keep replies under 60 words."
        if mem:
            sys += " Facts the user asked you to remember: " + "; ".join(mem) + "."
        msgs = [{"role": "system", "content": sys}]
        hist = self.db.recent_messages(HISTORY_TURNS * 2)
        msgs += [{"role": h["role"], "content": h["content"]} for h in hist if h["role"] in ("user", "assistant")]
        msgs.append({"role": "user", "content": user_text})
        return msgs

    # ---- chat
    def send(self, text: str, character_id: str) -> None:
        text = text.strip()[:2000]
        if not text:
            return
        if self._gen_thread and self._gen_thread.is_alive():
            self.bus.emit("CHAT_ERROR", message="Still answering the last message. Press stop first.")
            return
        msgs = self.build_messages(text)
        self.db.add_message("user", text, character_id)
        m = REMEMBER_RE.match(text)
        if m:   # memory is only stored after explicit user confirmation
            self._pending_memory = m.group(1).strip()
            self.bus.emit("NOTIFICATION", kind="memory_request", text=self._pending_memory)
        self._cancel = CancelToken()
        cancel = self._cancel
        self.bus.emit("CHAT_STATE", state="generating")

        def work() -> None:
            parts: list[str] = []
            try:
                for tok in self.backend.stream(msgs, cancel):
                    parts.append(tok)
                    self.bus.emit("CHAT_TOKEN", token=tok)
                reply = "".join(parts).strip()
                if reply:
                    self.db.add_message("assistant", reply, character_id)
                self.bus.emit("CHAT_DONE", text=reply, cancelled=cancel.cancelled, character_id=character_id)
            except Exception as e:
                log.exception("generation failed")
                self.bus.emit("CHAT_ERROR", message=str(e) if isinstance(e, RuntimeError) else f"Generation failed ({type(e).__name__}).")
            finally:
                self.bus.emit("CHAT_STATE", state="idle")

        self._gen_thread = threading.Thread(target=work, name="llm-generate", daemon=True)
        self._gen_thread.start()

    def cancel(self) -> None:
        if self._cancel: self._cancel.cancel()

    def wait(self, timeout: float = 30) -> None:
        if self._gen_thread: self._gen_thread.join(timeout)

    def confirm_memory(self, accept: bool) -> None:
        if accept and self._pending_memory:
            self.db.add_memory(self._pending_memory)
        self._pending_memory = None

    def history(self, limit: int = 50) -> list[dict]:
        return [{"role": h["role"], "content": h["content"], "ts": h["ts"], "character_id": h["character_id"]} for h in self.db.recent_messages(limit)]
