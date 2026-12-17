from pydantic import ValidationError

from models.schemas import PendingAction


def pending_from_docs(docs: list[dict]) -> PendingAction | None:
    """Sirf tab restore karo jab conversation ka last turn awaiting_confirmation ho."""
    if not docs:
        return None
    last = max(docs, key=lambda d: d.get("turn_index", 0))
    if last.get("status") != "awaiting_confirmation":
        return None
    for call in last.get("tool_calls") or []:
        if call.get("status") == "awaiting_confirmation":
            try:
                return PendingAction(
                    tool_name=call["tool_name"],
                    arguments=call["arguments"],
                )
            except (KeyError, ValidationError):
                return None
    return None