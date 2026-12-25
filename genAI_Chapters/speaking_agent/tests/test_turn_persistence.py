
from google.genai import types

from llms.context import ConversationState
from models.schemas import ContextInfo
from workflow import turn_persistence


def make_content() -> types.Content:
    return types.Content(
        role="user",
        parts=[types.Part(text="Hello")],
    )


def make_arguments(state=None, status="success"):
    return {
        "state": state or ConversationState(conversation_id="conv_test"),
        "conversation_id": "conv_test",
        "turn_index": 1,
        "user_message": "Hello",
        "tool_calls": [],
        "assistant_message": "Hi there",
        "status": status,
        "model": "test-model",
        "turn_contents": [make_content()],
        "llm_calls": [],
        "usage_totals": None,
        "footprint_tokens": 10,
        "footprint_source": "estimated",
        "failure_reason": None,
        "context": ContextInfo(),
    }


def test_commits_and_persists_successful_turn(monkeypatch):
    saved_records = []

    monkeypatch.setattr(
        turn_persistence,
        "save_turn",
        saved_records.append,
    )

    arguments = make_arguments()
    state = arguments["state"]

    turn_persistence.commit_and_persist_turn(**arguments)

    assert len(state.turns) == 1
    assert state.turns[0].turn_index == 1

    assert len(saved_records) == 1
    record = saved_records[0]

    assert record.conversation_id == "conv_test"
    assert record.user_message == "Hello"
    assert record.assistant_message == "Hi there"
    assert record.status == "success"
    assert record.model == "test-model"
    assert record.llm_contents == [
        arguments["turn_contents"][0].model_dump(
            mode="json",
            exclude_none=True,
        )
    ]


def test_failed_turn_is_persisted_but_not_committed(monkeypatch):
    saved_records = []

    monkeypatch.setattr(
        turn_persistence,
        "save_turn",
        saved_records.append,
    )

    arguments = make_arguments(status="failed")
    state = arguments["state"]

    turn_persistence.commit_and_persist_turn(**arguments)

    assert state.turns == []
    assert len(saved_records) == 1
    assert saved_records[0].status == "failed"


def test_commit_happens_before_database_save(monkeypatch):
    events = []

    class FakeState:
        def commit_turn(self, *args):
            events.append("commit")

    monkeypatch.setattr(
        turn_persistence,
        "save_turn",
        lambda record: events.append("save"),
    )

    arguments = make_arguments(state=FakeState())

    turn_persistence.commit_and_persist_turn(**arguments)

    assert events == ["commit", "save"]

def test_search_results_are_not_stored_but_stay_in_memory(monkeypatch):
    saved_records = []
    monkeypatch.setattr(turn_persistence, "save_turn", saved_records.append)
    search_response = types.Content(
        role="user",
        parts=[types.Part.from_function_response(
            name="web_search", response={"success": True, "result": "SNIPPET TEXT"}
        )],
    )
    arguments = make_arguments()
    arguments["turn_contents"] = [make_content(), search_response]

    turn_persistence.commit_and_persist_turn(**arguments)

    assert "SNIPPET TEXT" not in str(saved_records[0].llm_contents)
    assert "SNIPPET TEXT" in str(arguments["state"].turns[0].contents[1])