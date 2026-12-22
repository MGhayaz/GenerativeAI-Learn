from core.config import settings
from pymongo import MongoClient

from urllib.parse import quote_plus

_CONNECTION_URI = (
    f"mongodb+srv://{quote_plus(settings.mongodb_connection_id)}:"
    f"{quote_plus(settings.mongodb_connection_password.get_secret_value())}"
    f"@{settings.mongodb_host}/"
)

mongo_client = MongoClient(
    _CONNECTION_URI,
    serverSelectionTimeoutMS=settings.mongodb_timeout_ms)

conversational_log_database = mongo_client[settings.mongodb_database_name]
regular_collection = conversational_log_database[settings.mongodb_regular_collection_name]
turns_collection = conversational_log_database[settings.mongodb_turns_collection_name]


# these indexes creation commands were only meant to run for one time while we have freshly created a collection, not meant to be run every time
# turns_collection.create_index([("conversation_id", 1), ("turn_index", 1)])
# turns_collection.create_index([("tool_calls.tool_name", 1), ("tool_calls.status", 1)])
#turns_collection.create_index([("created_at", -1)])






