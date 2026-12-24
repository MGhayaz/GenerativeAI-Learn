from functools import cache
from urllib.parse import quote_plus

from pymongo import MongoClient
from pymongo.collection import Collection

from core.config import settings


def _connection_uri() -> str:
    return (
        f"mongodb+srv://{quote_plus(settings.mongodb_connection_id)}:"
        f"{quote_plus(settings.mongodb_connection_password.get_secret_value())}"
        f"@{settings.mongodb_host}/"
    )


@cache
def _client() -> MongoClient:
    # Lazy: pehle import time pe bana tha, toh offline startup pe SRV DNS lookup app ko maar deta tha.
    return MongoClient(
        _connection_uri(),
        connectTimeoutMS=settings.mongodb_timeout_ms,  # SRV DNS lookup ka lifetime bhi yahi hai (default 20s)
    )


def get_turns_collection() -> Collection:
    return _client()[settings.mongodb_database_name][settings.mongodb_turns_collection_name]


# these indexes creation commands were only meant to run for one time while we have freshly created a collection, not meant to be run every time
# get_turns_collection().create_index([("conversation_id", 1), ("turn_index", 1)])
# get_turns_collection().create_index([("tool_calls.tool_name", 1), ("tool_calls.status", 1)])
# get_turns_collection().create_index([("created_at", -1)])