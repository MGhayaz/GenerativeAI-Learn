import logging
import time

from pymongo.errors import PyMongoError

from core.config import settings
from database.mongodb_client import get_turns_collection
from models.schemas import TurnRecord

logger = logging.getLogger(__name__)

# DB down ho toh har turn pe poora timeout (5s+) bhugatne ki jagah thodi der skip karo.
_retry_after = 0.0


def save_turn(turn: TurnRecord) -> None:
    # DB failure must never kill the voice loop
    global _retry_after

    if time.monotonic() < _retry_after:
        logger.warning("MongoDB cooling down: turn %s not saved", turn.turn_index)
        return
    try:
        get_turns_collection().insert_one(turn.model_dump())
    except PyMongoError:
        _retry_after = time.monotonic() + settings.mongodb_cooldown_seconds
        logger.error("Failed to persist turn", exc_info=True)


def load_turns(conversation_id: str, limit: int | None = None) -> list[dict]:
    """Conversation ke last `limit` turns (saare statuses), turn_index ascending."""
    try:
        docs = list(
            get_turns_collection().find({"conversation_id": conversation_id})
            .sort("turn_index", -1)
            .limit(limit or settings.resume_turn_limit)
        )
    except PyMongoError:
        logger.error("Failed to load turns", exc_info=True)
        return []
    docs.reverse()
    return docs


def latest_conversation_id() -> str | None:
    try:
        doc = get_turns_collection().find_one(
            {}, sort=[("created_at", -1)], projection={"conversation_id": 1}
        )
    except PyMongoError:
        logger.error("Failed to find latest conversation", exc_info=True)
        return None
    return doc["conversation_id"] if doc else None