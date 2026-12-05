"""Local-first LLM runtime: llama.cpp (GGUF) with streaming + cancellation, rule-based fallback, optional cloud (off by default)."""
from __future__ import annotations
import json, logging, os, random, threading, urllib.request, urllib.error
from pathlib import Path
from typing import Callable, Iterator, Protocol

log = logging.getLogger("moipet.llm")
Message = dict  # {"role": "system|user|assistant", "content": str}


class CancelToken:
    def __init__(self) -> None:
        self._e = threading.Event()
    def cancel(self) -> None: self._e.set()
    @property
    def cancelled(self) -> bool: return self._e.is_set()


class Backend(Protocol):
    name: str
    def stream(self, messages: list[Message], cancel: CancelToken) -> Iterator[str]: ...


class ModelLoadError(Exception):
    pass


class LlamaCppBackend:
    name = "llama.cpp"

    def __init__(self, path: str, n_ctx: int = 2048, n_threads: int = 4, n_gpu_layers: int = 0,
                 max_tokens: int = 160, temperature: float = 0.7, chat_format: str = "") -> None:
        p = Path(path)
        if not path or not p.is_file():
            raise ModelLoadError("Model file not found. Select a .gguf file in Settings > Model.")
        if p.suffix.lower() != ".gguf":
            raise ModelLoadError("Only .gguf models are supported.")
        try:
            from llama_cpp import Llama
        except Exception as e:  # ImportError or DLL problem
            raise ModelLoadError(f"llama-cpp-python is not usable: {type(e).__name__}") from None
        try:
            kw = dict(model_path=str(p), n_ctx=n_ctx, n_threads=n_threads, n_gpu_layers=n_gpu_layers, verbose=False)
            if chat_format:
                kw["chat_format"] = chat_format
            self.llm = Llama(**kw)
        except Exception as e:
            raise ModelLoadError(f"Could not load model: {e}") from None
        self.max_tokens, self.temperature = max_tokens, temperature
        self.model_name = p.name
        self._lock = threading.Lock()   # llama.cpp contexts are not re-entrant

    def stream(self, messages: list[Message], cancel: CancelToken) -> Iterator[str]:
        with self._lock:
            for chunk in self.llm.create_chat_completion(messages=messages, max_tokens=self.max_tokens,
                                                         temperature=self.temperature, stream=True,
                                                         stop=["<|im_end|>", "<|endoftext|>"]):
                if cancel.cancelled:
                    return
                delta = chunk["choices"][0].get("delta", {}).get("content")
                if delta:
                    yield delta

    def close(self) -> None:
        try:
            self.llm.close()
        except Exception:
            pass


class RuleBasedBackend:
    """Offline fallback with no model. Ports the legacy keyword responses; clearly labelled as non-LLM."""
    name = "rules"

    def stream(self, messages: list[Message], cancel: CancelToken) -> Iterator[str]:
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "").lower()
        words = set(last.replace("?", " ").replace("!", " ").replace(",", " ").split())
        if words & {"hi", "hello", "hey"}: r = "Hi there! How are you doing?"
        elif "nice to meet you" in last: r = "Nice to meet you too! I'll be hanging out right here."
        elif "how are you" in last: r = "I'm feeling great! Ready to help you stay focused."
        elif words & {"tired", "stressed", "sleepy", "exhausted"}: r = "Oh no. Maybe it's time for a quick break? Stretch your legs, or try sleep mode."
        elif words & {"water", "thirsty"}: r = "Yes! Staying hydrated is important. Go grab a glass."
        elif words & {"focus", "pomodoro", "work"}: r = "Open the Focus tab and I'll keep time while you work."
        else: r = random.choice(["I'm always here if you need a quick chat.", "Make sure to take breaks!", "You're doing great, keep it up!", "*happily wiggles*"])
        for w in r.split(" "):
            if cancel.cancelled: return
            yield w + " "


class CloudBackend:
    """Optional OpenAI-compatible chat. Disabled unless the user opts in. Only sends the chat messages - never camera/activity data."""
    name = "cloud"

    def __init__(self, api_key: str, model: str, max_tokens: int = 160, temperature: float = 0.7) -> None:
        self.key, self.model, self.max_tokens, self.temperature = api_key, model, max_tokens, temperature

    def stream(self, messages: list[Message], cancel: CancelToken) -> Iterator[str]:
        body = json.dumps({"model": self.model, "messages": messages, "max_tokens": self.max_tokens, "temperature": self.temperature, "stream": True}).encode()
        req = urllib.request.Request("https://api.openai.com/v1/chat/completions", data=body, headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                for raw in r:
                    if cancel.cancelled: return
                    line = raw.decode("utf-8", "ignore").strip()
                    if not line.startswith("data:") or line.endswith("[DONE]"): continue
                    delta = json.loads(line[5:])["choices"][0]["delta"].get("content")
                    if delta: yield delta
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Cloud request failed (HTTP {e.code})") from None
        except Exception as e:
            raise RuntimeError(f"Cloud request failed: {type(e).__name__}") from None


# --- API key storage (never written to settings.json) ---
KEY_SERVICE, KEY_NAME = "MoiPet", "openai_api_key"

def store_api_key(key: str) -> bool:
    try:
        import keyring
        if key: keyring.set_password(KEY_SERVICE, KEY_NAME, key)
        else: keyring.delete_password(KEY_SERVICE, KEY_NAME)
        return True
    except Exception:
        return False

def load_api_key() -> str:
    try:
        import keyring
        return keyring.get_password(KEY_SERVICE, KEY_NAME) or ""
    except Exception:
        return ""
