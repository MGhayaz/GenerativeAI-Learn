from models.schemas import PendingAction
from workflow.confirmation import is_repeat
from workflow.resume import pending_from_docs


def doc(turn_index, status, calls=()):
    return {"turn_index": turn_index, "status": status, "tool_calls": list(calls)}


GATED = {
    "tool_name": "execute_command",
    "arguments": {"command": "Remove-Item x"},
    "status": "awaiting_confirmation",
}


def test_restores_pending_from_last_awaiting_turn():
    docs = [doc(1, "success"), doc(2, "awaiting_confirmation", [GATED])]
    assert pending_from_docs(docs) == PendingAction(
        tool_name="execute_command", arguments={"command": "Remove-Item x"}
    )


def test_no_pending_when_last_turn_is_not_awaiting():
    assert pending_from_docs([doc(2, "awaiting_confirmation", [GATED]), doc(3, "success")]) is None


def test_no_pending_for_empty_or_malformed_docs():
    assert pending_from_docs([]) is None
    bad = {"tool_name": "execute_command", "status": "awaiting_confirmation"}
    assert pending_from_docs([doc(1, "awaiting_confirmation", [bad])]) is None


def test_repeat_phrases_are_detected():
    assert is_repeat("Can you repeat?")
    assert is_repeat("say again")


def test_other_text_is_not_repeat():
    assert not is_repeat("yes please")
    assert not is_repeat("what is the weather")
    