
from types import SimpleNamespace

import pytest

from core.errors import LLMError
from models.schemas import (
    LLMCallRecord,
    PendingAction,
    ToolCallRecord,
    UsageSnapshot,
)
from workflow import chat_loop


def make_call(iteration: int = 1) -> LLMCallRecord:
    return LLMCallRecord(
        iteration=iteration,
        usage=UsageSnapshot(source="estimated"),
        latency_ms=10,
    )


def make_response(
    text: str = "Assistant response",
) -> SimpleNamespace:
    return SimpleNamespace(
        function_calls=[],
        text=text,
    )


def make_tool_record(status: str = "success") -> ToolCallRecord:
    return ToolCallRecord(
        tool_name="test_tool",
        arguments={},
        status=status,
        latency_ms=10,
    )


def run_turn(monkeypatch, response=None, tool_result=None):
    response = response or make_response()

    monkeypatch.setattr(
        chat_loop.chat,
        "generate_content",
        lambda **kwargs: (response, make_call()),
    )

    if tool_result is None:
        tool_result = SimpleNamespace(
            response=response,
            history=["user"],
            records=[],
            llm_calls=[],
            pending_action=None,
            requires_confirmation=False,
        )

    def fake_loop(**kwargs):
        kwargs["tool_records"].extend(tool_result.records)
        kwargs["llm_calls"].extend(tool_result.llm_calls)
        return tool_result

    monkeypatch.setattr(chat_loop, "run_tool_loop", fake_loop)

    monkeypatch.setattr(
        chat_loop.history,
        "append_assistant",
        lambda history, response: history + ["assistant"],
    )

    return chat_loop._process_model_turn(
        current=["user"],
        context_contents=["context"],
        tool_records=[],
        llm_calls=[],
    )


def test_successful_model_turn(monkeypatch):
    result = run_turn(monkeypatch)

    assert result.status == "success"
    assert result.assistant_message == "Assistant response"
    assert result.history == ["user", "assistant"]
    assert len(result.llm_calls) == 1
    assert result.failure_reason is None


def test_accumulates_tool_records_and_llm_calls(monkeypatch):
    response = make_response()
    tool_record = make_tool_record()
    followup_call = make_call(iteration=2)

    tool_result = SimpleNamespace(
        response=response,
        history=["user", "tool_response"],
        records=[tool_record],
        llm_calls=[followup_call],
        pending_action=None,
        requires_confirmation=False,
    )

    result = run_turn(
        monkeypatch,
        response=response,
        tool_result=tool_result,
    )

    assert result.status == "success"
    assert result.tool_records == [tool_record]
    assert len(result.llm_calls) == 2
    assert result.history == ["user", "tool_response", "assistant"]


def test_confirmation_required_preserves_pending_action(monkeypatch):
    pending = PendingAction(
        tool_name="execute_command",
        arguments={"command": "Get-ChildItem"},
    )

    tool_result = SimpleNamespace(
        response=make_response(),
        history=["user", "tool_response"],
        records=[make_tool_record("awaiting_confirmation")],
        llm_calls=[],
        pending_action=pending,
        requires_confirmation=True,
    )

    result = run_turn(monkeypatch, tool_result=tool_result)

    assert result.status == "awaiting_confirmation"
    assert result.pending_action == pending
    assert result.assistant_message is None
    assert result.history == ["user", "tool_response"]


def test_llm_error_returns_failed_turn(monkeypatch):
    def raise_llm_error(**kwargs):
        raise LLMError("service unavailable")

    monkeypatch.setattr(
        chat_loop.chat,
        "generate_content",
        raise_llm_error,
    )

    result = chat_loop._process_model_turn(
        current=["user"],
        context_contents=["context"],
        tool_records=[],
        llm_calls=[],
    )

    assert result.status == "failed"
    assert result.failure_reason == "LLMError: service unavailable"
    assert result.assistant_message is None
    assert result.llm_calls == []


def test_unexpected_error_returns_failed_turn(
    monkeypatch,
    caplog,
):
    def raise_error(**kwargs):
        raise ValueError("unexpected problem")

    monkeypatch.setattr(
        chat_loop.chat,
        "generate_content",
        raise_error,
    )

    result = chat_loop._process_model_turn(
        current=["user"],
        context_contents=["context"],
        tool_records=[],
        llm_calls=[],
    )

    assert result.status == "failed"
    assert result.failure_reason == "ValueError: unexpected problem"
    assert "Unexpected failure in turn" in caplog.text


def test_tool_error_produces_partial_failure(monkeypatch):
    tool_result = SimpleNamespace(
        response=make_response(),
        history=["user", "tool_response"],
        records=[make_tool_record("error")],
        llm_calls=[],
        pending_action=None,
        requires_confirmation=False,
    )

    result = run_turn(monkeypatch, tool_result=tool_result)

    assert result.status == "partial_failure"
    assert result.assistant_message == "Assistant response"
    assert result.history == ["user", "tool_response", "assistant"]
