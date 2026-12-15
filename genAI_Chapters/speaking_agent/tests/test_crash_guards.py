from pathlib import Path
from types import SimpleNamespace

import pytest
from google.genai import types

from core.errors import AudioError, LLMError
from llms import chat
from models.schemas import TTSResult
from speech import audio
from workflow import chat_loop


@pytest.mark.parametrize("candidates", [
    [],
    [SimpleNamespace(content=None, finish_reason=None)],
    [SimpleNamespace(content=types.Content(role="model"), finish_reason=None)],
])
def test_empty_response_raises_llm_error(monkeypatch, candidates):
    response = SimpleNamespace(candidates=candidates, usage_metadata=None, function_calls=None)
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: response))
    monkeypatch.setattr(chat, "get_client_with_index", lambda: (client, 0))
    with pytest.raises(LLMError, match="Empty Gemini response"):
        chat.generate_content(history=[])


def test_playback_error_does_not_crash(monkeypatch, tmp_path):
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"x")

    def fail(_):
        raise AudioError("no device")

    monkeypatch.setattr(chat_loop.tts, "generate_tts",
                        lambda final_content: TTSResult(success=True, audio_data=b"x"))
    monkeypatch.setattr(chat_loop.audio, "create_temp_wav", lambda pcm: wav)
    monkeypatch.setattr(chat_loop.audio, "play_audio", fail)
    chat_loop._speak_response("hi", None)
    assert not wav.exists()


def test_special_characters_in_path_are_passed_as_data(monkeypatch, tmp_path):
    played = []
    monkeypatch.setattr(audio.winsound, "PlaySound", lambda path, flags: played.append(path))
    target = tmp_path / "it's a $test `file`.wav"
    audio.play_audio(target)
    assert played == [str(target.resolve())]


def test_winsound_failure_becomes_audio_error(monkeypatch):
    def fail(path, flags):
        raise RuntimeError("Failed to play sound")

    monkeypatch.setattr(audio.winsound, "PlaySound", fail)
    with pytest.raises(AudioError):
        audio.play_audio(Path("x.wav"))
def test_unqueued_note_counts_extra_gated_calls():
    from models.schemas import ToolCallRecord

    record = ToolCallRecord(tool_name="t", arguments={}, status="awaiting_confirmation", latency_ms=1)
    assert chat_loop._unqueued_note([record]) == ""
    assert "1 more" in chat_loop._unqueued_note([record, record])        