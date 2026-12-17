from types import SimpleNamespace

import pytest
from google.genai import types

from core.errors import LLMError
from models.schemas import LLMCallRecord, SpeechResult, UsageSnapshot
from workflow import chat_loop, turn_persistence


def speech(text: str) -> SpeechResult:
    return SpeechResult(success=True, text=text)


def make_response(text: str = "Hi") -> SimpleNamespace:
    content = types.Content(role="model", parts=[types.Part(text=text)])
    return SimpleNamespace(
        function_calls=[], text=text, candidates=[SimpleNamespace(content=content)]
    )


def make_call() -> LLMCallRecord:
    return LLMCallRecord(
        iteration=1, usage=UsageSnapshot(source="estimated"), latency_ms=1
    )


@pytest.fixture
def harness(monkeypatch):
    h = SimpleNamespace(utterances=[], saved=[], spoken=[])
    monkeypatch.setattr(chat_loop.microphone, "calibrate_microphone", lambda: None)
    monkeypatch.setattr(chat_loop.microphone, "record_audio", lambda: object())
    monkeypatch.setattr(
        chat_loop.stt, "speech_to_text", lambda audio: h.utterances.pop(0)
    )
    monkeypatch.setattr(turn_persistence, "save_turn", h.saved.append)
    monkeypatch.setattr(
        chat_loop,
        "_speak_response",
        lambda final_content, spoken_message: h.spoken.append(final_content),
    )
    monkeypatch.setattr(
        chat_loop.chat,
        "generate_content",
        lambda **kwargs: (make_response(), make_call()),
    )
    return h


def test_normal_turn_is_spoken_and_saved(harness):
    harness.utterances[:] = [speech("hello"), speech("exit")]

    chat_loop.run_conversation()

    assert [r.user_message for r in harness.saved] == ["hello"]
    assert harness.saved[0].status == "success"
    assert harness.saved[0].assistant_message == "Hi"
    assert harness.spoken == ["Hi"]


def test_unrecognised_speech_does_not_start_a_turn(harness):
    harness.utterances[:] = [
        SpeechResult(success=False, error="repeat please"),
        speech("hello"),
        speech("exit"),
    ]

    chat_loop.run_conversation()

    assert len(harness.saved) == 1


def test_llm_failure_is_saved_and_apologised(harness, monkeypatch):
    def fail(**kwargs):
        raise LLMError("down")

    monkeypatch.setattr(chat_loop.chat, "generate_content", fail)
    harness.utterances[:] = [speech("hello"), speech("exit")]

    chat_loop.run_conversation()

    assert harness.saved[0].status == "failed"
    assert harness.spoken == [chat_loop.FAILED_REPLY]