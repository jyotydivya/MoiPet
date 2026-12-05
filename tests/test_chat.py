import time
import pytest
from backend.intelligence.llm import CancelToken, LlamaCppBackend, ModelLoadError, RuleBasedBackend
from conftest import FakeBackend


def collect(svc, events):
    svc.bus.subscribe(events.append)


def test_streaming_tokens_then_done_and_persisted(make_service, events):
    svc = make_service(); collect(svc, events); svc.chat.load_model(blocking=True)
    svc.dispatch("chat_send", ["hello"]); svc.chat.wait()
    assert [e.payload["token"] for e in events.of("CHAT_TOKEN")] == ["Woof", " woof", "!"]
    assert events.of("CHAT_DONE")[-1].payload["text"] == "Woof woof!"
    assert [m["role"] for m in svc.chat.history()] == ["user", "assistant"]
    assert "generating" in [e.payload["state"] for e in events.of("CHAT_STATE")] and events.of("CHAT_STATE")[-1].payload["state"] == "idle"


def test_prompt_contains_active_character_personality_and_history(make_service):
    be = FakeBackend(); svc = make_service(chat_backend_factory=lambda: be); svc.chat.load_model(blocking=True)
    svc.dispatch("chat_send", ["first"]); svc.chat.wait()
    svc.dispatch("set_character", ["default-cat"])
    svc.dispatch("chat_send", ["second"]); svc.chat.wait()
    first, second = be.seen
    assert "Biscuit" in first[0]["content"] and "Mochi" in second[0]["content"]
    assert [m["content"] for m in second if m["role"] != "system"] == ["first", "Woof woof!", "second"]   # history kept across the switch


def test_cancel_stops_generation(make_service, events):
    be = FakeBackend(tokens=[f"t{i} " for i in range(100)], delay=0.02)
    svc = make_service(chat_backend_factory=lambda: be); collect(svc, events); svc.chat.load_model(blocking=True)
    svc.dispatch("chat_send", ["go"]); time.sleep(.15); svc.dispatch("chat_cancel"); svc.chat.wait(5)
    done = events.of("CHAT_DONE")[-1].payload
    assert done["cancelled"] and len(events.of("CHAT_TOKEN")) < 50


def test_second_send_while_generating_is_rejected(make_service, events):
    be = FakeBackend(tokens=["x "] * 20, delay=0.02)
    svc = make_service(chat_backend_factory=lambda: be); collect(svc, events); svc.chat.load_model(blocking=True)
    svc.dispatch("chat_send", ["a"]); svc.dispatch("chat_send", ["b"])
    assert events.of("CHAT_ERROR"); svc.chat.cancel(); svc.chat.wait()


def test_no_model_configured_uses_rule_fallback_and_reports_state(tmp_path):
    from backend.services.app_service import AppService
    svc = AppService(tmp_path / "d", idle_provider=lambda: 0)          # real factory path, no gguf configured
    try:
        svc.chat.load_model(blocking=True)
        assert svc.chat.state == "no_model" and isinstance(svc.chat.backend, RuleBasedBackend) and "No model" in svc.chat.error
        svc.dispatch("chat_send", ["hello there"]); svc.chat.wait()
        assert "Hi" in svc.chat.history()[-1]["content"]
    finally:
        svc.shutdown()


def test_missing_gguf_file_reports_error_and_keeps_working(tmp_path):
    from backend.services.app_service import AppService
    svc = AppService(tmp_path / "d", idle_provider=lambda: 0)
    try:
        svc.config.update({"model": {"gguf_path": str(tmp_path / "nope.gguf")}})
        svc.chat.load_model(blocking=True)
        assert svc.chat.state == "error" and "not found" in svc.chat.error.lower()
        svc.dispatch("chat_send", ["hi"]); svc.chat.wait(); assert svc.chat.history()[-1]["role"] == "assistant"
    finally:
        svc.shutdown()


def test_llamacpp_rejects_bad_files(tmp_path):
    with pytest.raises(ModelLoadError, match="not found"): LlamaCppBackend(str(tmp_path / "x.gguf"))
    p = tmp_path / "x.bin"; p.write_bytes(b"0"); 
    with pytest.raises(ModelLoadError, match="gguf"): LlamaCppBackend(str(p))
    g = tmp_path / "fake.gguf"; g.write_bytes(b"not a model")
    with pytest.raises(ModelLoadError, match="Could not load"): LlamaCppBackend(str(g))


def test_memory_requires_user_approval(make_service, events):
    svc = make_service(); collect(svc, events); svc.chat.load_model(blocking=True)
    svc.dispatch("chat_send", ["remember that I like green tea"]); svc.chat.wait()
    assert events.of("NOTIFICATION")[-1].payload["kind"] == "memory_request" and svc.db.memories() == []
    svc.dispatch("confirm_memory", [True]); assert svc.db.memories()[0]["text"] == "I like green tea"
    be = FakeBackend(); svc.chat.backend = be; svc.dispatch("chat_send", ["hi"]); svc.chat.wait()
    assert "green tea" in be.seen[0][0]["content"]


def test_memory_declined_is_not_stored(make_service):
    svc = make_service(); svc.chat.load_model(blocking=True)
    svc.dispatch("chat_send", ["remember my password is hunter2"]); svc.chat.wait(); svc.dispatch("confirm_memory", [False])
    assert svc.db.memories() == []


def test_cloud_is_off_by_default_and_never_selected(make_service):
    svc = make_service(); assert svc.settings.model.cloud_enabled is False
    from backend.intelligence.llm import CloudBackend
    assert not isinstance(svc.chat.backend, CloudBackend)


def test_empty_and_oversized_messages(make_service):
    svc = make_service(); svc.chat.load_model(blocking=True)
    svc.dispatch("chat_send", ["   "]); assert svc.db.recent_messages() == []
    from backend.services.app_service import CommandError
    with pytest.raises(CommandError): svc.dispatch("chat_send", ["x" * 5000])
    with pytest.raises(CommandError): svc.dispatch("chat_send", [123])


def test_rule_backend_respects_cancel():
    t = CancelToken(); t.cancel()
    assert list(RuleBasedBackend().stream([{"role": "user", "content": "hello"}], t)) == []
