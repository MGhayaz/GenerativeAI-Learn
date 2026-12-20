import logging

from google.genai import types

from core.config import settings
from llms.client import get_client
from llms.transport import is_timeout_error
from models.schemas import PendingIntent
from prompts.intent import INTENT_SYSTEM_PROMPT

logger = logging.getLogger(__name__)

UNCLEAR = PendingIntent(intent="unclear", remaining_query="")


def _parse_intent(raw_text: str | None) -> PendingIntent:
    intent = PendingIntent.model_validate_json(raw_text or "")
    remaining = intent.remaining_query.strip()
    if len(remaining) > settings.intent_max_remaining_chars:
        raise ValueError("remaining_query is too long")
    return PendingIntent(intent=intent.intent, remaining_query=remaining)


def classify_pending_reply(user_text: str, action_summary: str) -> PendingIntent:
    """Classify the user's reply to a pending confirmation.

    Never raises. Any failure (timeout, quota, bad JSON) returns 'unclear', so a
    classifier problem can never execute an action.
    """
    contents = f"Pending action: {action_summary}\nUser reply: {user_text}"

    for attempt in range(1, settings.intent_max_attempts + 1):
        try:
            response = get_client().models.generate_content(
                model=settings.intent_model_name or settings.model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=INTENT_SYSTEM_PROMPT,
                    temperature=0,
                    response_mime_type="application/json",
                    response_schema=PendingIntent,
                    http_options=types.HttpOptions(timeout=settings.intent_timeout_ms),
                ),
            )
            return _parse_intent(response.text)
        except Exception as exc:
            logger.warning(
                "Intent classification attempt %d/%d failed",
                attempt,
                settings.intent_max_attempts,
                exc_info=True,
            )
            if is_timeout_error(exc):
                break  # user ko dobara wait mat karao
    return UNCLEAR
