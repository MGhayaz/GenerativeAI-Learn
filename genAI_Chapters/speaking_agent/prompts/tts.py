"""TTS style instruction. Voice/persona text speech client se alag rakha hai."""

TTS_STYLE_INSTRUCTION = "Speak like a Russian woman speaking English: "


def build_tts_input(text: str) -> str:
    """Bolne wale text ke aage style instruction jodta hai."""
    return f"{TTS_STYLE_INSTRUCTION}{text}"