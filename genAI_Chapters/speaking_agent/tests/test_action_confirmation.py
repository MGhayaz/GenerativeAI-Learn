
import pytest

from core.config import settings
from models.schemas import PendingAction, ToolResult
from workflow import action_confirmation


@pytest.fixture
def pending_action() -> PendingAction:
    return PendingAction(
        tool_name="execute_command",
        arguments={"command": "Get-ChildItem"},
    )


def test_confirmation_executes_action_and_records_success(
    monkeypatch: pytest.MonkeyPatch,
    pending_action: PendingAction,
) -> None:
    def fake_execute(action: PendingAction) -> ToolResult:
        assert action == pending_action
        return ToolResult(success=True, result="File1.txt")

    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        fake_execute,
    )

    resolution = action_confirmation.resolve_pending_action(
        pending_action,
        "yes",
    )

    assert resolution.tool_record is not None
    assert resolution.tool_record.tool_name == "execute_command"
    assert resolution.tool_record.status == "success"
    assert resolution.tool_record.result == "File1.txt"
    assert resolution.tool_record.error is None
    assert resolution.tool_record.output_chars == len("File1.txt")
    assert resolution.model_input == (
        "The user confirmed. The command "
        "`Get-ChildItem` was executed. success=True. Output: File1.txt"
    )


def test_confirmation_records_execution_failure(
    monkeypatch: pytest.MonkeyPatch,
    pending_action: PendingAction,
) -> None:
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(
            success=False,
            error="Access denied",
        ),
    )

    resolution = action_confirmation.resolve_pending_action(
        pending_action,
        "go ahead",
    )

    assert resolution.tool_record is not None
    assert resolution.tool_record.status == "error"
    assert resolution.tool_record.error == "Access denied"
    assert resolution.tool_record.result is None
    assert "success=False" in resolution.model_input
    assert "Output: Access denied" in resolution.model_input


def test_rejection_does_not_execute_action(
    monkeypatch: pytest.MonkeyPatch,
    pending_action: PendingAction,
) -> None:
    def unexpected_execution(action: PendingAction) -> ToolResult:
        pytest.fail("Rejected action must not execute")

    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        unexpected_execution,
    )

    resolution = action_confirmation.resolve_pending_action(
        pending_action,
        "no",
    )

    assert resolution.tool_record is None
    assert resolution.model_input == (
        "The user declined. The pending command was NOT executed. "
        "Acknowledge and do not retry it."
    )


def test_unrelated_input_is_preserved_without_execution(
    monkeypatch: pytest.MonkeyPatch,
    pending_action: PendingAction,
) -> None:
    def unexpected_execution(action: PendingAction) -> ToolResult:
        pytest.fail("Unrelated input must not execute pending action")

    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        unexpected_execution,
    )

    user_text = "What is the weather in Hyderabad?"

    resolution = action_confirmation.resolve_pending_action(
        pending_action,
        user_text,
    )

    assert resolution.tool_record is None
    assert resolution.model_input == user_text


def test_long_output_is_capped_for_model_input(
    monkeypatch: pytest.MonkeyPatch,
    pending_action: PendingAction,
) -> None:
    output = "A" * 100

    monkeypatch.setattr(
        action_confirmation.settings,
        "max_tool_output_chars",
        20,
    )
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=True, result=output),
    )

    resolution = action_confirmation.resolve_pending_action(
        pending_action,
        "yes",
    )

    assert resolution.tool_record is not None
    assert resolution.tool_record.output_chars == 100
    assert resolution.tool_record.truncated is True
    assert "chars omitted" in resolution.model_input
    assert "A" * 14 in resolution.model_input
    assert "A" * 6 in resolution.model_input


def test_tool_record_preserves_existing_metadata_limits(
    monkeypatch: pytest.MonkeyPatch,
    pending_action: PendingAction,
) -> None:
    output = "B" * 2500

    monkeypatch.setattr(
        action_confirmation.settings,
        "max_tool_output_chars",
        2000,
    )
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=True, result=output),
    )

    resolution = action_confirmation.resolve_pending_action(
        pending_action,
        "yes",
    )

    assert resolution.tool_record is not None
    assert resolution.tool_record.result == output[:2000]
    assert len(resolution.tool_record.result) == 2000
    assert resolution.tool_record.output_chars == 2500
    assert resolution.tool_record.truncated is True

def test_long_command_is_previewed_in_model_input(monkeypatch) -> None:
    command = "python -c " + "x" * 5000
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=True, result="ok"),
    )
    resolution = action_confirmation.resolve_pending_action(
        PendingAction(tool_name="execute_command", arguments={"command": command}), "yes"
    )
    assert len(resolution.model_input) < 600
    assert resolution.tool_record.arguments["command"] == command

def test_typed_action_is_described_by_tool_and_path(monkeypatch) -> None:
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=True, result="Deleted /Nvidia."),
    )
    resolution = action_confirmation.resolve_pending_action(
        PendingAction(tool_name="delete_path", arguments={"path": "/Nvidia"}), "yes"
    )
    assert resolution.model_input == (
        "The user confirmed. The action `delete_path /Nvidia` was executed. "
        "success=True. Output: Deleted /Nvidia."
    )


def test_write_content_is_never_echoed_to_the_model(monkeypatch) -> None:
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=True, result="Wrote /a.txt (6000 chars)."),
    )
    resolution = action_confirmation.resolve_pending_action(
        PendingAction(tool_name="write_file", arguments={"path": "/a.txt", "content": "SECRET" * 1000}),
        "yes",
    )
    assert "SECRET" not in resolution.model_input    