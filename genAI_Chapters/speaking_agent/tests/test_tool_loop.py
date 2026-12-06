
from types import SimpleNamespace

import pytest

from core.errors import LLMError
from models.schemas import (
    LLMCallRecord,
    PendingAction,
    ToolExecutionSummary,
    UsageSnapshot,
)
from workflow import tool_loop


def make_response(has_tool_calls: bool = True) -> SimpleNamespace:
    return SimpleNamespace(
        function_calls=["fake_tool"] if has_tool_calls else [],
        text="Final response",
    )


def make_call(iteration: int) -> LLMCallRecord:
    return LLMCallRecord(
        iteration=iteration,
        usage=UsageSnapshot(source="estimated"),
        latency_ms=10,
    )


def test_no_tool_calls_returns_original_response() -> None:
    response = make_response(has_tool_calls=False)
    history = ["user"]
    context = ["context"]

    result = tool_loop.run_tool_loop(response, history, context)

    assert result.response is response
    assert result.history == history
    assert result.records == []
    assert result.llm_calls == []
    assert result.requires_confirmation is False


def test_tool_loop_processes_multiple_iterations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response1 = make_response()
    response2 = make_response()
    response3 = make_response(has_tool_calls=False)

    followup_calls = []

    def fake_handle_tool_calls(response, history):
        return (
            history + [f"tool_response_{len(followup_calls) + 1}"],
            ToolExecutionSummary(),
        )

    def fake_generate_followup(history, iteration):
        followup_calls.append((history, iteration))

        if iteration == 2:
            return response2, make_call(iteration)

        return response3, make_call(iteration)

    monkeypatch.setattr(
        tool_loop,
        "handle_tool_calls",
        fake_handle_tool_calls,
    )
    monkeypatch.setattr(
        tool_loop.chat,
        "generate_followup",
        fake_generate_followup,
    )

    result = tool_loop.run_tool_loop(
        response1,
        ["user"],
        ["context"],
    )

    assert result.response is response3
    assert result.history == [
        "user",
        "tool_response_1",
        "tool_response_2",
    ]
    assert [iteration for _, iteration in followup_calls] == [2, 3]
    assert len(result.llm_calls) == 2
    assert result.requires_confirmation is False


def test_confirmation_stops_tool_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response = make_response()
    pending = PendingAction(
        tool_name="execute_command",
        arguments={"command": "Get-ChildItem"},
    )

    monkeypatch.setattr(
        tool_loop,
        "handle_tool_calls",
        lambda response, history: (
            history,
            ToolExecutionSummary(
                requires_confirmation=True,
                pending_action=pending,
            ),
        ),
    )

    def unexpected_followup(*args, **kwargs):
        pytest.fail("Follow-up must not run when confirmation is required")

    monkeypatch.setattr(
        tool_loop.chat,
        "generate_followup",
        unexpected_followup,
    )

    result = tool_loop.run_tool_loop(
        response,
        ["user"],
        ["context"],
    )

    assert result.response is response
    assert result.pending_action == pending
    assert result.requires_confirmation is True
    assert result.llm_calls == []


def test_tool_iteration_limit_is_preserved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        tool_loop.settings,
        "max_tool_iterations",
        1,
    )

    monkeypatch.setattr(
        tool_loop,
        "handle_tool_calls",
        lambda response, history: (
            history,
            ToolExecutionSummary(),
        ),
    )

    monkeypatch.setattr(
        tool_loop.chat,
        "generate_followup",
        lambda history, iteration: (
            make_response(),
            make_call(iteration),
        ),
    )

    with pytest.raises(
        LLMError,
        match="Tool iteration limit exceeded",
    ):
        tool_loop.run_tool_loop(
            make_response(),
            ["user"],
            ["context"],
        )
