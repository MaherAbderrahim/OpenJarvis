"""Recovery from a dead CUDA runner in the Ollama engine.

When llama.cpp's CUDA runner dies while loading the model, Ollama answers
500 with "llama-server process ... exit status 0xc0000409 ... CUDA error".
The driver context is briefly poisoned, so unloading the broken runner and
loading it again succeeds. The engine must do that instead of failing the
user's request.
"""

from __future__ import annotations

import httpx
import pytest

from openjarvis.core.types import Message, Role
from openjarvis.engine.ollama import OllamaEngine, _is_cuda_runner_failure

_CUDA_BODY = (
    '{"error":"llama-server process no longer running: exit status 0xc0000409: '
    "The system detected an overrun of a stack-based buffer in this "
    'application. CUDA error: shared object initialization failed"}'
)


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = payload.get("error", "")

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "boom",
                request=httpx.Request("POST", "http://ollama/api/chat"),
                response=httpx.Response(
                    self.status_code,
                    text=self.text,
                    request=httpx.Request("POST", "http://ollama/api/chat"),
                ),
            )


def _messages() -> list[Message]:
    return [Message(role=Role.USER, content="bonjour")]


def test_cuda_failure_is_recognised():
    assert _is_cuda_runner_failure(_CUDA_BODY)
    assert not _is_cuda_runner_failure("model not found")
    assert not _is_cuda_runner_failure("")


def test_generate_retries_after_a_cuda_runner_crash(monkeypatch):
    engine = OllamaEngine()
    calls = {"chat": 0, "unload": 0}
    sleeps: list[float] = []

    def fake_post(path, json=None, timeout=None, **kwargs):
        if path == "/api/generate":
            calls["unload"] += 1
            return _FakeResponse(200, {})
        calls["chat"] += 1
        if calls["chat"] == 1:
            return _FakeResponse(500, {"error": _CUDA_BODY})
        return _FakeResponse(
            200,
            {
                "message": {"content": "Bonjour !"},
                "prompt_eval_count": 3,
                "eval_count": 5,
            },
        )

    monkeypatch.setattr(engine._client, "post", fake_post)
    monkeypatch.setattr("openjarvis.engine.ollama.time.sleep", sleeps.append)

    result = engine.generate(_messages(), model="qwen3.5:9b-q8_0")

    assert result["content"] == "Bonjour !"
    assert calls["chat"] == 2
    assert calls["unload"] == 1
    assert sleeps  # the driver was given time to release the context


def test_generate_gives_up_after_the_retry_budget(monkeypatch):
    engine = OllamaEngine()
    calls = {"chat": 0}

    def fake_post(path, json=None, timeout=None, **kwargs):
        if path == "/api/generate":
            return _FakeResponse(200, {})
        calls["chat"] += 1
        return _FakeResponse(500, {"error": _CUDA_BODY})

    monkeypatch.setattr(engine._client, "post", fake_post)
    monkeypatch.setattr("openjarvis.engine.ollama.time.sleep", lambda _s: None)

    with pytest.raises(RuntimeError, match="CUDA error"):
        engine.generate(_messages(), model="qwen3.5:9b-q8_0")

    # First attempt plus the retry budget.
    assert calls["chat"] == 3


def test_other_errors_are_not_retried(monkeypatch):
    engine = OllamaEngine()
    calls = {"chat": 0}

    def fake_post(path, json=None, timeout=None, **kwargs):
        calls["chat"] += 1
        return _FakeResponse(404, {"error": "model 'x' not found"})

    monkeypatch.setattr(engine._client, "post", fake_post)

    with pytest.raises(RuntimeError, match="404"):
        engine.generate(_messages(), model="x")

    assert calls["chat"] == 1
