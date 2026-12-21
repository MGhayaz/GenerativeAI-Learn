import speech_recognition as sr # intrepreter
from models.schemas import SpeechResult # pydantic
from speech.microphone import recognizer # speak se text banata
import logging
logger = logging.getLogger(__name__)

def speech_to_text(audio):
    try: # unknown input exception block
        #logger.info("making speech to text for LLM")
        text =  recognizer.recognize_google(audio) # this particular call make text from speech so that i can give it to llm
        return SpeechResult(
            success=True,
            text=text.strip(),
        )
    except sr.UnknownValueError:
        return SpeechResult(
            success=False,
            error="🗣️LLM: Please repeat the last sentence"
        )
    except (sr.RequestError, TimeoutError) as e: 
        return SpeechResult(
            success=False,
            error=f"Speech API error: {e}"
        )
        