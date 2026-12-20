from types import SimpleNamespace

import pytest

from llms import intent
from models.schemas import PendingIntent


def install_client(monkeypatch, outcomes):
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(text=outcome)

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr(intent, "get_client", lambda: client)
    return calls


@pytest.mark.parametrize(("raw", "expected_intent", "expected_remaining"), [
    ('{"intent": "confirm", "remaining_query": ""}', "confirm", ""),
    ('{"intent": "confirm", "remaining_query": "  list the files "}', "confirm", "list the files"),
    ('{"intent": "reject", "remaining_query": "what is the weather"}', "reject", "what is the weather"),
    ('{"intent": "repeat", "remaining_query": ""}', "repeat", ""),
    ('{"intent": "other", "remaining_query": ""}', "other", ""),
    ('{"intent": "unclear", "remaining_query": ""}', "unclear", ""),
])
def test_valid_replies_are_parsed(monkeypatch, raw, expected_intent, expected_remaining):
    install_client(monkeypatch, [raw])
    result = intent.classify_pending_reply("reply", "delete_path /x")
    assert (result.intent, result.remaining_query) == (expected_intent, expected_remaining)


@pytest.mark.parametrize("raw", [
    "not json",
    "",
    None,
    '{"intent": "approve", "remaining_query": ""}',
    '{"intent": "confirm"}',
    '{"remaining_query": ""}',
])
def test_invalid_replies_fail_safe_to_unclear(monkeypatch, raw):
    install_client(monkeypatch, [raw, raw])
    assert intent.classify_pending_reply("yes", "delete_path /x").intent == "unclear"


def test_overlong_remaining_query_fails_safe(monkeypatch):
    monkeypatch.setattr(intent.settings, "intent_max_remaining_chars", 20)
    raw = '{"intent": "confirm", "remaining_query": "' + "x" * 21 + '"}'
    install_client(monkeypatch, [raw, raw])
    assert intent.classify_pending_reply("yes", "delete_path /x").intent == "unclear"


def test_api_errors_return_unclear_and_never_raise(monkeypatch):
    calls = install_client(monkeypatch, [RuntimeError("429"), TimeoutError("slow")])
    result = intent.classify_pending_reply("yes", "delete_path /x")
    assert result == intent.UNCLEAR
    assert len(calls) == intent.settings.intent_max_attempts


def test_second_attempt_can_recover(monkeypatch):
    calls = install_client(
        monkeypatch,
        [RuntimeError("429"), '{"intent": "confirm", "remaining_query": ""}'],
    )
    assert intent.classify_pending_reply("yes", "delete_path /x").intent == "confirm"
    assert len(calls) == 2


def test_request_carries_action_reply_and_strict_config(monkeypatch):
    calls = install_client(monkeypatch, ['{"intent": "unclear", "remaining_query": ""}'])
    intent.classify_pending_reply("haan kar do", "delete_path /Nvidia")

    kwargs = calls[0]
    assert "delete_path /Nvidia" in kwargs["contents"]
    assert "haan kar do" in kwargs["contents"]
    config = kwargs["config"]
    assert config.temperature == 0
    assert config.response_schema is PendingIntent
    assert config.response_mime_type == "application/json"
    assert config.http_options.timeout == intent.settings.intent_timeout_ms


def test_timeout_is_not_retried(monkeypatch):
    import httpx

    calls = install_client(monkeypatch, [httpx.ReadTimeout("slow"), '{"intent": "confirm", "remaining_query": ""}'])
    assert intent.classify_pending_reply("yes", "delete_path /x") == intent.UNCLEAR
    assert len(calls) == 1