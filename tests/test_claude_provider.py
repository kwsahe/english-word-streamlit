"""ClaudeProvider: 요청 형태·응답 처리·오류 매핑 (실제 API 호출 없음)."""
import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from services.ai import AIError, ClaudeProvider, ExampleResult, OCRResult, _map_claude_error


def _provider(resp=None, exc=None):
    p = ClaudeProvider("test-key")
    calls = []

    def create(**kw):
        calls.append(kw)
        if exc:
            raise exc
        return resp

    p._client = SimpleNamespace(messages=SimpleNamespace(create=create))
    return p, calls


def _resp(text, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, usage=SimpleNamespace(input_tokens=10, output_tokens=5),
                           content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)])


def test_text_request_uses_schema_and_low_effort():
    body = json.dumps({"sentence": "a", "translation": "b"})
    p, calls = _provider(_resp(body))
    text, meta = p.generate(model="claude-haiku-5-5", prompt="hi", schema=ExampleResult)
    assert text == body and meta == {"tokens_in": 10, "tokens_out": 5}
    kw = calls[0]
    assert kw["model"] == "claude-haiku-5-5" and "temperature" not in kw
    assert kw["output_config"]["effort"] == "low"
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["messages"][0]["content"] == [{"type": "text", "text": "hi"}]


def test_ocr_sends_image_first_with_default_effort():
    p, calls = _provider(_resp("{}"))
    p.generate(model="m", prompt="read", schema=OCRResult, image_png=b"\x89PNG")
    content = calls[0]["messages"][0]["content"]
    assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/png"
    assert content[1]["type"] == "text" and "effort" not in calls[0]["output_config"]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_refusal_or_truncation_is_invalid(stop):
    p, _ = _provider(_resp("{", stop=stop))
    with pytest.raises(AIError) as e:
        p.generate(model="m", prompt="x", schema=ExampleResult)
    assert e.value.kind == "invalid" and not e.value.retryable


def _status_error(cls, code, headers=None, message="err"):
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls(message, response=httpx2.Response(code, headers=headers or {}, request=req), body=None)


def test_error_mapping():
    e = _map_claude_error(_status_error(anthropic.RateLimitError, 429, {"retry-after": "7"}))
    assert (e.kind, e.retry_after, e.retryable) == ("rate_limited", 7.0, True)
    assert _map_claude_error(_status_error(anthropic.NotFoundError, 404)).kind == "model"
    assert _map_claude_error(_status_error(anthropic.BadRequestError, 400, message="model: bad id")).kind == "model"
    e = _map_claude_error(_status_error(anthropic.InternalServerError, 529))
    assert e.kind == "error" and e.retryable
    e = _map_claude_error(_status_error(anthropic.AuthenticationError, 401))
    assert e.kind == "error" and not e.retryable
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    assert _map_claude_error(anthropic.APITimeoutError(request=req)).kind == "timeout"


def test_provider_errors_are_mapped():
    p, _ = _provider(exc=_status_error(anthropic.RateLimitError, 429))
    with pytest.raises(AIError) as e:
        p.generate(model="m", prompt="x", schema=ExampleResult)
    assert e.value.kind == "rate_limited"


def test_ai_ui_selects_claude(monkeypatch):
    from views import ai_ui
    monkeypatch.setenv("AI_PROVIDER", "claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    made = []
    monkeypatch.setattr(ai_ui, "_provider", lambda kind, key: made.append(kind) or object())
    ai = ai_ui.get_ai(store=None)
    assert made == ["claude"] and ai.enabled
    assert ai.model_main == ai.model_lite == "claude-haiku-5-5" and ai.fallback_model is None
