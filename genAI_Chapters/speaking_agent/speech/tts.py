import base64
from typing import Any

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


def generate_tts(final_content : str)-> TTSResult:
    try:
        
        print("creating audio through ai response")
        interaction = get_client().interactions.create(
            model=settings.tts_model,
            input=f"Speak like a Russian woman speaking English: {final_content}", # defining style and input in input feild as google specifies
            response_format={"type": "audio"}, # response type declare
            generation_config={
            "speech_config": [{"voice": settings.voice_name}]
            } # speaker type 
        )
        print("ai audio created")
        return _decode_tts_audio(interaction)

    except Exception as exc:
        return TTSResult(
            success=False,
            error=f"TTS generation failed: {exc}",
        )   