import base64
from typing import Any

from prompts.tts import build_tts_input
from llms.client import get_client
from core.config import settings
from models.schemas import TTSResult 

def _decode_tts_audio(interaction: Any) -> TTSResult:
    """Validate the provider response and decode its audio payload."""
    output_audio = interaction.output_audio

    if output_audio is None or not output_audio.data:
        return TTSResult(
            success=False,
            error="TTS returned no audio data",
        )

    return TTSResult(
        success=True,
        audio_data=base64.b64decode(
            output_audio.data,
            validate=True,
        ),
    )


def generate_tts(final_content: str) -> TTSResult:
    error: Exception | None = None

    for _ in range(len(settings.gemini_keys)):
        try:
            interaction = get_client().interactions.create(
                model=settings.tts_model,
                input=build_tts_input(final_content),
                response_format={"type": "audio"},
                generation_config={"speech_config": [{"voice": settings.voice_name}]},
            )
            return _decode_tts_audio(interaction)
        except Exception as exc:
            error = exc
            status = getattr(exc, "status_code", None)
            if status not in settings.retryable_status_codes | {401, 403}:
                break  # timeout ya bad request: user ko wait mat karao

    return TTSResult(success=False, error=f"TTS generation failed: {error}")