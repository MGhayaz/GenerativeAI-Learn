from types import SimpleNamespace

import httpx
import pytest

from core.errors import LLMError
from llms import chat, client
from speech import tts


class StatusError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"error {status_code}")
        self.status_code = status_code


def test_client_sets_timeout_and_disables_sdk_retry(monkeypatch):
    captured = {}
    monkeypatch.setattr(client, "_clients", {})
    monkeypatch.setattr(client.genai, "Client", lambda **kw: captured.update(kw))
    client.get_client()
    assert captured["http_options"].timeout == client.settings.gemini_timeout_ms
    assert captured["http_options"].retry_options.attempts == 1


def test_timeout_is_retried_only_once(monkeypatch):
    monkeypatch.setattr(chat.time, "sleep", lambda _: None)
    chat._retry_or_raise(httpx.ReadTimeout("slow"), attempt=0, max_retries=3)
    with pytest.raises(LLMError):
        chat._retry_or_raise(httpx.ReadTimeout("slow"), attempt=1, max_retries=3)


def test_rejected_key_moves_to_next_key(monkeypatch):
    monkeypatch.setattr(chat.settings, "gemini_keys", ["a", "b"])
    monkeypatch.setattr(chat.time, "sleep", lambda _: None)
    chat._retry_or_raise(StatusError(403), attempt=0, max_retries=3)


def test_tts_tries_next_key_on_429(monkeypatch):
    outcomes = [StatusError(429), SimpleNamespace(output_audio=SimpleNamespace(data="YWJj"))]

    def create(**kwargs):
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    fake = SimpleNamespace(interactions=SimpleNamespace(create=create))
    monkeypatch.setattr(tts.settings, "gemini_keys", ["a", "b"])
    monkeypatch.setattr(tts, "get_client", lambda: fake)
    assert tts.generate_tts("hi").audio_data == b"abc"