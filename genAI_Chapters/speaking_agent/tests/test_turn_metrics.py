
from google.genai import types

from models.schemas import (
    LLMCallRecord,
    UsageSnapshot,
    UsageTotals,
)
from workflow import chat_loop


def make_llm_call(
    prompt_tokens: int | None = 100,
    source: str = "api",
) -> LLMCallRecord:
    return LLMCallRecord(
        iteration=1,
        usage=UsageSnapshot(
            prompt_tokens=prompt_tokens,
            output_tokens=20,
            source=source,
        ),
        latency_ms=100,
    )


def test_metrics_without_llm_calls() -> None:
    result = chat_loop._calculate_turn_metrics(
        llm_calls=[],
        status="success",
        user_text="hello",
        turn_contents=[],
        predicted_prompt_tokens=100,
    )

    assert result.usage_totals is None
    assert result.footprint_tokens is None
    assert result.footprint_source is None
    assert result.actual_first_prompt_tokens is None
    assert result.prediction_error_pct is None


def test_failed_turn_skips_footprint(monkeypatch) -> None:
    calls = [make_llm_call()]

    result = chat_loop._calculate_turn_metrics(
        llm_calls=calls,
        status="failed",
        user_text="hello",
        turn_contents=[],
        predicted_prompt_tokens=110,
    )

    assert result.usage_totals is not None
    assert result.footprint_tokens is None
    assert result.footprint_source is None
    assert result.actual_first_prompt_tokens == 100
    assert result.prediction_error_pct == 10.0


def test_awaiting_confirmation_uses_last_two_contents(monkeypatch) -> None:
    calls = [make_llm_call()]
    contents = [
        types.Content(role="user", parts=[types.Part(text="first")]),
        types.Content(role="model", parts=[types.Part(text="second")]),
        types.Content(role="user", parts=[types.Part(text="third")]),
    ]

    captured = {}

    def fake_compute_footprint(**kwargs):
        captured.update(kwargs)
        return 150, "api"

    monkeypatch.setattr(
        chat_loop,
        "compute_footprint",
        fake_compute_footprint,
    )

    result = chat_loop._calculate_turn_metrics(
        llm_calls=calls,
        status="awaiting_confirmation",
        user_text="delete this folder",
        turn_contents=contents,
        predicted_prompt_tokens=110,
    )

    assert captured["tail_contents"] == contents[-2:]
    assert captured["user_text"] == "delete this folder"
    assert result.footprint_tokens == 150
    assert result.footprint_source == "api"


def test_metrics_calculate_prediction_error(monkeypatch) -> None:
    calls = [make_llm_call(prompt_tokens=125)]

    monkeypatch.setattr(
        chat_loop,
        "compute_footprint",
        lambda **kwargs: (80, "estimated"),
    )

    result = chat_loop._calculate_turn_metrics(
        llm_calls=calls,
        status="success",
        user_text="hello",
        turn_contents=[],
        predicted_prompt_tokens=100,
    )

    assert result.actual_first_prompt_tokens == 125
    assert result.prediction_error_pct == -20.0
    assert result.footprint_tokens == 80
    assert result.footprint_source == "estimated"
