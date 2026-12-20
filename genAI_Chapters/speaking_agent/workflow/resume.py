from pydantic import ValidationError

from models.schemas import PendingAction
from tools.registry import TOOL_REGISTRY


def pending_from_docs(docs: list[dict]) -> PendingAction | None:
    """Sirf tab restore karo jab conversation ka last turn awaiting_confirmation ho
    aur tool abhi bhi registered ho (purane removed tools ke pending drop)."""
    if not docs:
        return None
    last = max(docs, key=lambda d: d.get("turn_index", 0))
    if last.get("status") != "awaiting_confirmation":
        return None
    for call in last.get("tool_calls") or []:
        if call.get("status") == "awaiting_confirmation":
            if call.get("tool_name") not in TOOL_REGISTRY:
                return None
            try:
                return PendingAction(
                    tool_name=call["tool_name"],
                    arguments=call["arguments"],
                )
            except (KeyError, ValidationError):
                return None
    return None