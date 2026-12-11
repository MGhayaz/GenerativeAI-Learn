import pytest

from core.errors import LLMError
from llms import chat


class FakeAPIError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"API error {status_code}")
        self.status_code = status_code


def test_non_retryable_status_raises_server_error() -> None:
    error = FakeAPIError(400)

    with pytest.raises(
        LLMError,
        match="Gemini server request failed",
    ) as exc_info:
        chat._retry_or_raise(error, attempt=0, max_retries=3)

    assert exc_info.value.__cause__ is error


def test_retry_exhaustion_raises_unavailable_error() -> None:
    error = FakeAPIError(503)

    with pytest.raises(
        LLMError,
        match="Gemini service is temporarily unavailable",
    ) as exc_info:
        chat._retry_or_raise(error, attempt=3, max_retries=3)

    assert exc_info.value.__cause__ is error


def test_retry_uses_existing_backoff_and_jitter(
    monkeypatch,
) -> None:
    delays: list[float] = []

    monkeypatch.setattr(
        chat.settings,
        "llm_retry_base_delay",
        2.0,
    )
    monkeypatch.setattr(
        chat.settings,
        "llm_retry_max_delay",
        10.0,
    )
    monkeypatch.setattr(
        chat.random,
        "uniform",
        lambda lower, upper: 0.25,
    )
    monkeypatch.setattr(
        chat.time,
        "sleep",
        delays.append,
    )

    chat._retry_or_raise(
        FakeAPIError(429),
        attempt=1,
        max_retries=3,
    )

    assert delays == [4.25]