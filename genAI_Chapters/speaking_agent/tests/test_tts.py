import base64
from types import SimpleNamespace

from models.schemas import TTSResult
from speech import tts
from prompts.tts import build_tts_input


def make_interaction(data: str | None) -> SimpleNamespace:
    output_audio = (
        None
        if data is None
        else SimpleNamespace(data=data)
    )

    return SimpleNamespace(output_audio=output_audio)


def test_decode_valid_audio_payload() -> None:
    expected_audio = b"sample audio"
    encoded_audio = base64.b64encode(expected_audio).decode()

    result = tts._decode_tts_audio(
        make_interaction(encoded_audio)
    )

    assert result.success is True
    assert result.audio_data == expected_audio
    assert result.error is None


def test_decode_missing_audio_returns_failure() -> None:
    result = tts._decode_tts_audio(
        make_interaction(None)
    )

    assert result.success is False
    assert result.audio_data is None
    assert result.error == "TTS returned no audio data"


def test_decode_empty_audio_returns_failure() -> None:
    result = tts._decode_tts_audio(
        make_interaction("")
    )

    assert result.success is False
    assert result.audio_data is None
    assert result.error == "TTS returned no audio data"


def test_generate_tts_returns_decoded_audio(
    monkeypatch,
) -> None:
    expected_audio = b"sample audio"
    encoded_audio = base64.b64encode(expected_audio).decode()

    interaction = make_interaction(encoded_audio)

    fake_client = SimpleNamespace(
        interactions=SimpleNamespace(
            create=lambda **kwargs: interaction
        )
    )

    monkeypatch.setattr(
        tts,
        "get_client",
        lambda: fake_client,
    )

    result = tts.generate_tts("Hello")

    assert isinstance(result, TTSResult)
    assert result.success is True
    assert result.audio_data == expected_audio


def test_generate_tts_preserves_invalid_base64_error(
    monkeypatch,
) -> None:
    interaction = make_interaction("not-valid-base64!")

    fake_client = SimpleNamespace(
        interactions=SimpleNamespace(
            create=lambda **kwargs: interaction
        )
    )

    monkeypatch.setattr(
        tts,
        "get_client",
        lambda: fake_client,
    )

    result = tts.generate_tts("Hello")

    assert result.success is False
    assert result.audio_data is None
    assert result.error is not None
    assert result.error.startswith("TTS generation failed:")


def test_generate_tts_handles_provider_failure(
    monkeypatch,
) -> None:
    def raise_provider_error(**kwargs):
        raise RuntimeError("Provider unavailable")

    fake_client = SimpleNamespace(
        interactions=SimpleNamespace(
            create=raise_provider_error
        )
    )

    monkeypatch.setattr(
        tts,
        "get_client",
        lambda: fake_client,
    )

    result = tts.generate_tts("Hello")

    assert result.success is False
    assert result.audio_data is None
    assert result.error == (
        "TTS generation failed: Provider unavailable"
    )

def test_style_instruction_is_prefixed_to_spoken_text(monkeypatch) -> None:
    captured = {}

    def create(**kwargs):
        captured.update(kwargs)
        return make_interaction(base64.b64encode(b"x").decode())

    fake_client = SimpleNamespace(interactions=SimpleNamespace(create=create))
    monkeypatch.setattr(tts, "get_client", lambda: fake_client)

    tts.generate_tts("Hello there")

    assert captured["input"] == build_tts_input("Hello there")
    assert captured["input"].endswith("Hello there")    