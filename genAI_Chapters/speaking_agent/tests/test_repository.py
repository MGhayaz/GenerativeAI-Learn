from types import SimpleNamespace

import pytest
from pymongo.errors import ConfigurationError, PyMongoError

from database import repository
from models.schemas import TurnRecord


def make_turn(turn_index: int = 1) -> TurnRecord:
    return TurnRecord(
        conversation_id="conv_test",
        turn_index=turn_index,
        user_message="hi",
        status="success",
        model="test-model",
    )


@pytest.fixture(autouse=True)
def reset_cooldown(monkeypatch):
    monkeypatch.setattr(repository, "_retry_after", 0.0)


def install_collection(monkeypatch, insert_one):
    collection = SimpleNamespace(insert_one=insert_one)
    monkeypatch.setattr(repository, "get_turns_collection", lambda: collection)


def test_successful_save_inserts_the_turn(monkeypatch):
    saved = []
    install_collection(monkeypatch, saved.append)
    repository.save_turn(make_turn())
    assert saved[0]["conversation_id"] == "conv_test"


def test_failure_never_raises_and_starts_cooldown(monkeypatch):
    calls = []

    def fail(doc):
        calls.append(doc)
        raise PyMongoError("down")

    install_collection(monkeypatch, fail)
    repository.save_turn(make_turn(1))
    repository.save_turn(make_turn(2))  # cooldown: DB ko dobara touch nahi karna
    assert len(calls) == 1


def test_save_is_retried_after_the_cooldown(monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(repository.time, "monotonic", lambda: clock["now"])
    calls = []

    def fail(doc):
        calls.append(doc)
        raise PyMongoError("down")

    install_collection(monkeypatch, fail)
    repository.save_turn(make_turn(1))
    clock["now"] += repository.settings.mongodb_cooldown_seconds + 1
    repository.save_turn(make_turn(2))
    assert len(calls) == 2


def test_collection_construction_failure_is_contained(monkeypatch):
    def broken():
        raise ConfigurationError("The DNS operation timed out")

    monkeypatch.setattr(repository, "get_turns_collection", broken)
    repository.save_turn(make_turn())  # raise nahi karna chahiye
    assert repository.load_turns("conv_test") == []
    assert repository.latest_conversation_id() is None