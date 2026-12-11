
from pathlib import Path

import pytest

from models.schemas import TTSResult
from workflow import chat_loop


def test_speak_response_generates_and_plays_audio(
    monkeypatch,
    tmp_path: Path,
) -> None:
    audio_file = tmp_path / "response.wav"
    played_files: list[Path] = []

    monkeypatch.setattr(
        chat_loop.tts,
        "generate_tts",
        lambda final_content: TTSResult(
            success=True,
            audio_data=b"sample audio",
        ),
    )

    def create_temp_wav(pcm: bytes) -> Path:
        assert pcm == b"sample audio"
        audio_file.write_bytes(pcm)
        return audio_file

    monkeypatch.setattr(
        chat_loop.audio,
        "create_temp_wav",
        create_temp_wav,
    )
    monkeypatch.setattr(
        chat_loop.audio,
        "play_audio",
        lambda filename: played_files.append(filename),
    )

    chat_loop._speak_response(
        final_content="Display text",
        spoken_message="Spoken text",
    )

    assert played_files == [audio_file]
    assert not audio_file.exists()


def test_speak_response_skips_playback_on_tts_failure(
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.setattr(
        chat_loop.tts,
        "generate_tts",
        lambda final_content: TTSResult(
            success=False,
            error="Provider unavailable",
        ),
    )

    def unexpected_playback(filename):
        pytest.fail("Playback should not run after TTS failure")

    monkeypatch.setattr(
        chat_loop.audio,
        "play_audio",
        unexpected_playback,
    )

    chat_loop._speak_response(
        final_content="Display text",
        spoken_message=None,
    )

    assert "TTS error: Provider unavailable" in capsys.readouterr().out


def test_speak_response_deletes_temp_file_when_playback_fails(
    monkeypatch,
    tmp_path: Path,
) -> None:
    audio_file = tmp_path / "response.wav"

    monkeypatch.setattr(
        chat_loop.tts,
        "generate_tts",
        lambda final_content: TTSResult(
            success=True,
            audio_data=b"sample audio",
        ),
    )

    def create_temp_wav(pcm: bytes) -> Path:
        audio_file.write_bytes(pcm)
        return audio_file

    monkeypatch.setattr(
        chat_loop.audio,
        "create_temp_wav",
        create_temp_wav,
    )

    def fail_playback(filename: Path) -> None:
        raise RuntimeError("Playback failed")

    monkeypatch.setattr(
        chat_loop.audio,
        "play_audio",
        fail_playback,
    )

    with pytest.raises(RuntimeError, match="Playback failed"):
        chat_loop._speak_response(
            final_content="Display text",
            spoken_message=None,
        )

    assert not audio_file.exists()

