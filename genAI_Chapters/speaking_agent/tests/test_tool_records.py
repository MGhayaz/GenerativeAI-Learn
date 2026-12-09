
from models.schemas import ToolResult
from workflow.tool_records import build_tool_call_record


def test_record_copies_arguments() -> None:
    arguments = {"command": "Get-ChildItem"}

    record = build_tool_call_record(
        tool_name="execute_command",
        arguments=arguments,
        result=ToolResult(success=True, result="Done"),
        latency_ms=10,
    )

    assert record.arguments == arguments
    assert record.arguments is not arguments


def test_confirmation_status_has_priority() -> None:
    record = build_tool_call_record(
        tool_name="execute_command",
        arguments={"command": "Remove-Item test.txt"},
        result=ToolResult(
            success=True,
            requires_confirmation=True,
        ),
        latency_ms=10,
    )

    assert record.status == "awaiting_confirmation"
