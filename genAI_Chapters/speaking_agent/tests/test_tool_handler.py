from types import SimpleNamespace

import pytest

from core.config import settings
from models.schemas import ToolResult
from workflow.tool_records import build_tool_call_record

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

    record = build_tool_call_record(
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

    record = build_tool_call_record(
        tool_name=tool_call.name,
        arguments=tool_call.args,
        result=ToolResult(success=True, result=output),
        latency_ms=50,
    )

    assert record.result == output[:2000]
    assert len(record.result) == 2000
    assert record.output_chars == 2500