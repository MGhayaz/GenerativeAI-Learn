import pytest
import speech_recognition as sr

from speech import microphone, stt


def install_recognizer(monkeypatch, outcome):
    def recognize_google(audio):
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(stt.recognizer, "recognize_google", recognize_google)


def test_successful_transcription_is_stripped(monkeypatch):
    install_recognizer(monkeypatch, "  hello there ")
    result = stt.speech_to_text(object())
    assert result.success is True and result.text == "hello there"


def test_unintelligible_speech_asks_to_repeat(monkeypatch):
    install_recognizer(monkeypatch, sr.UnknownValueError())
    result = stt.speech_to_text(object())
    assert result.success is False and "repeat" in result.error


@pytest.mark.parametrize("error", [sr.RequestError("connection failed"), TimeoutError("timed out")])
def test_network_failures_never_raise(monkeypatch, error):
    install_recognizer(monkeypatch, error)
    result = stt.speech_to_text(object())
    assert result.success is False
    assert result.error.startswith("Speech API error:")


def test_recognizer_has_an_operation_timeout():
    assert microphone.recognizer.operation_timeout == microphone.settings.stt_timeout_seconds
    assert microphone.recognizer.operation_timeout is not None