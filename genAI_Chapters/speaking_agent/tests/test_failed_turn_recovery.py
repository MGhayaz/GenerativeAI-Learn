from types import SimpleNamespace

import pytest
from google.genai import types

from core.errors import LLMError
from models.schemas import ToolCallRecord, ToolExecutionSummary
from workflow import chat_loop, tool_loop

RECORD = ToolCallRecord(tool_name="t", arguments={}, status="success", latency_ms=1)
USER = types.Content(role="user", parts=[types.Part(text="hi")])
CALL = types.Content(
    role="model",
    parts=[types.Part(function_call=types.FunctionCall(name="t", args={}))],
)


def failed(records, contents):
    return chat_loop.TurnExecutionResult(
        history=list(contents), tool_records=records, llm_calls=[], status="failed",
        assistant_message=None, pending_action=None, failure_reason="LLMError: x",
    )


def test_records_survive_followup_failure(monkeypatch):
    def fail(**kwargs):
        raise LLMError("down")

    monkeypatch.setattr(
        tool_loop, "handle_tool_calls",
        lambda response, history: (history, ToolExecutionSummary(records=[RECORD])),
    )
    monkeypatch.setattr(tool_loop.chat, "generate_followup", fail)
    records = []
    with pytest.raises(LLMError):
        tool_loop.run_tool_loop(
            SimpleNamespace(function_calls=["t"]), [], [], tool_records=records
        )
    assert records == [RECORD]


def test_executed_turn_is_retained():
    result = chat_loop._recover_executed_turn(failed([RECORD], [USER]))
    assert result.status == "partial_failure"
    assert result.history[-1].role == "model"


@pytest.mark.parametrize(("records", "contents"), [([], [USER]), ([RECORD], [USER, CALL])])
def test_unsafe_or_empty_turn_stays_failed(records, contents):
    assert chat_loop._recover_executed_turn(failed(records, contents)).status == "failed"