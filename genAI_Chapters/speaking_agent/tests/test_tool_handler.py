from types import SimpleNamespace
from google.genai import types
import pytest

from core.config import settings
from models.schemas import PendingAction,ToolCallRecord,ToolResult
from workflow import tool_handler

@pytest.mark.parametrize(
    ("result", "expected_status"),
    [
        (ToolResult(success=True, result="Folder contents"), "success"),
        (ToolResult(success=False, error="Command failed"), "error"),
        (
            ToolResult(
                success=False,
                requires_confirmation=True,
                error="Confirmation required",
            ),
            "awaiting_confirmation",
        ),
    ],
)
def test_build_tool_call_record_preserves_result_metadata(
    result: ToolResult,
    expected_status: str,
) -> None:
    tool_call = SimpleNamespace(
        name="execute_command",
        args={"command": "Get-ChildItem"},
    )

    record = tool_handler.build_tool_call_record(
        tool_name=tool_call.name,
        arguments=tool_call.args,
        result=result,
        latency_ms=125,
    )

    raw_output = result.result or result.error or ""

    assert record.tool_name == "execute_command"
    assert record.arguments == {"command": "Get-ChildItem"}
    assert record.status == expected_status
    assert record.result == ((result.result or "")[:2000] or None)
    assert record.error == ((result.error or "")[:2000] or None)
    assert record.latency_ms == 125
    assert record.output_chars == len(raw_output)
    assert record.truncated == (
        len(raw_output) > settings.max_tool_output_chars
    )


def test_build_tool_call_record_limits_stored_result_to_2000_chars() -> None:
    output = "A" * 2500

    tool_call = SimpleNamespace(
        name="execute_command",
        args={"command": "Get-ChildItem"},
    )

    record = tool_handler.build_tool_call_record(
        tool_name=tool_call.name,
        arguments=tool_call.args,
        result=ToolResult(success=True, result=output),
        latency_ms=50,
    )

    assert record.result == output[:2000]
    assert len(record.result) == 2000
    assert record.output_chars == 2500


def test_process_single_tool_call_builds_record_and_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tool_call = SimpleNamespace(
        name="weather",
        args={"city": "Hyderabad"},
    )
    result = ToolResult(
        success=True,
        result="Sunny",
    )
    timestamps = iter([10.0, 10.125])

    monkeypatch.setattr(
        tool_handler.time,
        "perf_counter",
        lambda: next(timestamps),
    )
    monkeypatch.setattr(
        tool_handler,
        "execute_tool_call",
        lambda call: result,
    )

    processed_result, record, response_part = (
        tool_handler._process_single_tool_call(tool_call)
    )

    assert processed_result is result
    assert record.tool_name == "weather"
    assert record.arguments == {"city": "Hyderabad"}
    assert record.status == "success"
    assert record.latency_ms == 125
    assert isinstance(response_part, types.Part)


def test_handle_tool_calls_preserves_sequential_order_and_first_pending_action(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_pending = PendingAction(
        tool_name="execute_command",
        arguments={"command": "first"},
    )
    second_pending = PendingAction(
        tool_name="execute_command",
        arguments={"command": "second"},
    )

    tool_calls = [
        SimpleNamespace(name="first", args={}),
        SimpleNamespace(name="second", args={}),
    ]
    response = SimpleNamespace(function_calls=tool_calls)
    history = ["initial"]
    execution_order: list[str] = []
    appended_parts: list[list] = []

    def fake_append_assistant(history, response):
        assert history == ["initial"]
        history.append("assistant")
        return history

    def fake_process(tool_call):
        execution_order.append(tool_call.name)

        pending_action = (
            first_pending if tool_call.name == "first"
            else second_pending
        )

        result = ToolResult(
            success=False,
            requires_confirmation=True,
            pending_action=pending_action,
        )
        record = ToolCallRecord(
            tool_name=tool_call.name,
            arguments={},
            status="awaiting_confirmation",
            latency_ms=10,
        )
        response_part = types.Part.from_text(text=tool_call.name)

        return result, record, response_part

    def fake_append_tool(history, tool_response_parts):
        appended_parts.append(tool_response_parts)
        history.append("tool_responses")
        return history

    monkeypatch.setattr(
        tool_handler.his,
        "append_assistant",
        fake_append_assistant,
    )
    monkeypatch.setattr(
        tool_handler,
        "_process_single_tool_call",
        fake_process,
    )
    monkeypatch.setattr(
        tool_handler.his,
        "append_tool",
        fake_append_tool,
    )

    updated_history, summary = tool_handler.handle_tool_calls(
        response,
        history,
    )

    assert execution_order == ["first", "second"]
    assert updated_history == [
        "initial",
        "assistant",
        "tool_responses",
    ]
    assert len(appended_parts[0]) == 2
    assert summary.requires_confirmation is True
    assert summary.pending_action == first_pending
    assert "Not queued" in appended_parts[0][1].function_response.response["error"]
    assert [record.tool_name for record in summary.records] == [
        "first",
        "second",
    ]