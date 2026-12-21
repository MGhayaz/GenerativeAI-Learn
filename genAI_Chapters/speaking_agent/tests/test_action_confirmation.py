import pytest

from models.schemas import PendingAction, PendingIntent, ToolResult
from workflow import action_confirmation


@pytest.fixture(autouse=True)
def classifier_is_not_called_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exact yes/no/repeat must never reach the network classifier."""

    def unexpected(*args, **kwargs):
        pytest.fail("Classifier must not run for this reply")

    monkeypatch.setattr(action_confirmation, "classify_pending_reply", unexpected)


def install_classifier(monkeypatch, intent: str, remaining: str = ""):
    calls = []

    def classify(user_text, action_summary):
        calls.append((user_text, action_summary))
        return PendingIntent(intent=intent, remaining_query=remaining)

    monkeypatch.setattr(action_confirmation, "classify_pending_reply", classify)
    return calls


def forbid_execution(monkeypatch) -> None:
    def unexpected_execution(action: PendingAction) -> ToolResult:
        pytest.fail("Action must not execute")

    monkeypatch.setattr(action_confirmation, "execute_pending_action", unexpected_execution)


@pytest.fixture
def pending_action() -> PendingAction:
    return PendingAction(
        tool_name="delete_path",
        arguments={"path": "/Nvidia"},
    )


def test_confirmation_executes_action_and_records_success(
    monkeypatch: pytest.MonkeyPatch,
    pending_action: PendingAction,
) -> None:
    def fake_execute(action: PendingAction) -> ToolResult:
        assert action == pending_action
        return ToolResult(success=True, result="Deleted /Nvidia.")

    monkeypatch.setattr(action_confirmation, "execute_pending_action", fake_execute)

    resolution = action_confirmation.resolve_pending_action(pending_action, "yes")

    assert resolution.tool_record is not None
    assert resolution.tool_record.tool_name == "delete_path"
    assert resolution.tool_record.status == "success"
    assert resolution.tool_record.result == "Deleted /Nvidia."
    assert resolution.tool_record.error is None
    assert resolution.tool_record.output_chars == len("Deleted /Nvidia.")
    assert resolution.model_input == (
        "The user confirmed. The action `delete_path /Nvidia` was executed. "
        "success=True. Output: Deleted /Nvidia."
    )


def test_confirmation_records_execution_failure(
    monkeypatch: pytest.MonkeyPatch,
    pending_action: PendingAction,
) -> None:
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=False, error="Access denied"),
    )

    resolution = action_confirmation.resolve_pending_action(pending_action, "go ahead")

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

    monkeypatch.setattr(action_confirmation, "execute_pending_action", unexpected_execution)

    resolution = action_confirmation.resolve_pending_action(pending_action, "no")

    assert resolution.tool_record is None
    assert resolution.model_input == (
        "The user declined. The pending action was NOT executed. "
        "Acknowledge and do not retry it."
    )


def test_unrelated_input_is_preserved_without_execution(
    monkeypatch: pytest.MonkeyPatch,
    pending_action: PendingAction,
) -> None:
    def unexpected_execution(action: PendingAction) -> ToolResult:
        pytest.fail("Unrelated input must not execute pending action")

    monkeypatch.setattr(action_confirmation, "execute_pending_action", unexpected_execution)
    install_classifier(monkeypatch, "other")

    user_text = "What is the weather in Hyderabad?"
    resolution = action_confirmation.resolve_pending_action(pending_action, user_text)

    assert resolution.tool_record is None
    assert resolution.model_input == user_text
    assert resolution.outcome == "other"


def test_long_output_is_capped_for_model_input(
    monkeypatch: pytest.MonkeyPatch,
    pending_action: PendingAction,
) -> None:
    output = "A" * 100

    monkeypatch.setattr(action_confirmation.settings, "max_tool_output_chars", 20)
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=True, result=output),
    )

    resolution = action_confirmation.resolve_pending_action(pending_action, "yes")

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

    monkeypatch.setattr(action_confirmation.settings, "max_tool_output_chars", 2000)
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=True, result=output),
    )

    resolution = action_confirmation.resolve_pending_action(pending_action, "yes")

    assert resolution.tool_record is not None
    assert resolution.tool_record.result == output[:2000]
    assert len(resolution.tool_record.result) == 2000
    assert resolution.tool_record.output_chars == 2500
    assert resolution.tool_record.truncated is True


def test_long_path_is_previewed_in_model_input(monkeypatch) -> None:
    long_path = "/" + "a" * 5000
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=True, result="ok"),
    )
    resolution = action_confirmation.resolve_pending_action(
        PendingAction(tool_name="delete_path", arguments={"path": long_path}), "yes"
    )
    assert len(resolution.model_input) < 600
    assert resolution.tool_record.arguments["path"] == long_path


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


def test_fast_path_outcomes(monkeypatch, pending_action) -> None:
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=True, result="ok"),
    )
    assert action_confirmation.resolve_pending_action(pending_action, "yes").outcome == "confirmed"
    assert action_confirmation.resolve_pending_action(pending_action, "no").outcome == "rejected"
    assert action_confirmation.resolve_pending_action(pending_action, "can you repeat?").outcome == "repeat"


def test_classifier_receives_reply_and_short_action_summary(monkeypatch, pending_action) -> None:
    calls = install_classifier(monkeypatch, "unclear")
    action_confirmation.resolve_pending_action(pending_action, "haan par ruko")
    assert calls == [("haan par ruko", "delete_path /Nvidia")]


def test_classified_confirm_executes_the_action(monkeypatch, pending_action) -> None:
    install_classifier(monkeypatch, "confirm")
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=True, result="Deleted /Nvidia."),
    )
    resolution = action_confirmation.resolve_pending_action(pending_action, "haan kar do bhai")
    assert resolution.outcome == "confirmed"
    assert resolution.tool_record is not None and resolution.tool_record.status == "success"
    assert resolution.model_input == (
        "The user confirmed. The action `delete_path /Nvidia` was executed. "
        "success=True. Output: Deleted /Nvidia."
    )


def test_classified_confirm_passes_extra_request_to_the_model(monkeypatch, pending_action) -> None:
    install_classifier(monkeypatch, "confirm", "list the files")
    monkeypatch.setattr(
        action_confirmation,
        "execute_pending_action",
        lambda action: ToolResult(success=True, result="Deleted /Nvidia."),
    )
    resolution = action_confirmation.resolve_pending_action(pending_action, "yes and then list the files")
    assert resolution.model_input.endswith("\nThe user also said: list the files")
    assert resolution.tool_record is not None


def test_classified_reject_keeps_extra_request_and_does_not_execute(monkeypatch, pending_action) -> None:
    forbid_execution(monkeypatch)
    install_classifier(monkeypatch, "reject", "what is the weather")
    resolution = action_confirmation.resolve_pending_action(pending_action, "no, what is the weather")
    assert resolution.outcome == "rejected"
    assert resolution.tool_record is None
    assert resolution.model_input == (
        action_confirmation.DECLINED_INPUT + "\nThe user also said: what is the weather"
    )


@pytest.mark.parametrize(("intent", "outcome"), [("repeat", "repeat"), ("unclear", "reask")])
def test_repeat_and_unclear_only_reannounce(monkeypatch, pending_action, intent, outcome) -> None:
    forbid_execution(monkeypatch)
    install_classifier(monkeypatch, intent)
    resolution = action_confirmation.resolve_pending_action(pending_action, "hmm")
    assert resolution.outcome == outcome
    assert resolution.tool_record is None