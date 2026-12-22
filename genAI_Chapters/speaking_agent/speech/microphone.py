import speech_recognition  as sr
from core.errors import SpeechError
from core.config import settings
import logging
logger = logging.getLogger(__name__)
recognizer = sr.Recognizer()
recognizer.operation_timeout = settings.stt_timeout_seconds  # warna wifi atakne pe app hang hota hai
recognizer.pause_threshold = settings.mic_pause_threshold
def record_audio()-> sr.AudioData: 
    try:
        with sr.Microphone() as mic : # mic file is open
            print("[🎙️]Speak")
            audio = recognizer.listen(
                mic,
                phrase_time_limit=settings.max_phrase_seconds) # actual record jahan mic open hai
            print("Processing...")
            return audio # this try has to be handled with exception 
        # because this type of error comes under Infrastructure Breakdown categorym here if we kept pydantic,
        # this will return validation error but that was not needed because when mic is not working, this system will anyway face under OS, 
        # pydantic is used when exceptions should not crash the system eg : [Expected Failures] category speech to text ,where user speech is collected again if our function fail to intrepret it
    except OSError as e :
        raise SpeechError(
            f"Microphone could not be accessed: {e}"
        ) from e    
def calibrate_microphone(duration: float |None = None,) -> None:
    try:
        with sr.Microphone() as microphone:
            #logger.info("[🎙️] Calibrating microphone...")
            recognizer.adjust_for_ambient_noise(
                microphone,
                duration=duration or settings.mic_calibration_seconds,
            )
            #logger.info("[🎙️] Microphone calibrated.")

    except OSError as e:
        raise SpeechError(
            f"Microphone calibration failed: {e}"
        ) from e