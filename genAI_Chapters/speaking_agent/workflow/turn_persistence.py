
from typing import Literal

from google.genai import types

from core.config import settings

from database.repository import save_turn
from llms.context import ConversationState
from models.schemas import (
    ContextInfo,
    LLMCallRecord,
    ToolCallRecord,
    TurnRecord,
    TurnStatus,
    UsageTotals,
)
REDACTED_RESULT = "[results not stored]"


def _storable(content: types.Content) -> dict:
    """DB ke liye content dict. Kuch tools ke results (web search) store nahi hote."""
    dumped = content.model_dump(mode="json", exclude_none=True)
    for part in dumped.get("parts", []):
        function_response = part.get("function_response")
        if (
            function_response
            and function_response.get("name") in settings.unstored_result_tools
            and "result" in function_response.get("response", {})
        ):
            function_response["response"]["result"] = REDACTED_RESULT
    return dumped

def commit_and_persist_turn(
    *,
    state: ConversationState,
    conversation_id: str,
    turn_index: int,
    user_message: str,
    tool_calls: list[ToolCallRecord],
    assistant_message: str | None,
    status: TurnStatus,
    model: str,
    turn_contents: list[types.Content],
    llm_calls: list[LLMCallRecord],
    usage_totals: UsageTotals | None,
    footprint_tokens: int | None,
    footprint_source: Literal["api", "estimated"] | None,
    failure_reason: str | None,
    context: ContextInfo,
) -> None:
    """Commit the completed turn to conversation state and persist it."""
    state.commit_turn(
        turn_index,
        turn_contents,
        footprint_tokens,
        status,
    ) # failed turn state mein kabhi nahi jaata

    turn_record = TurnRecord(
        # database is storing following values, mongodb, collection name "turns"
        conversation_id=conversation_id,
        turn_index=turn_index,
        user_message=user_message,
        tool_calls=tool_calls,
        assistant_message=assistant_message,
        status=status,
        model=model,
        llm_contents=[
            _storable(content)
            for content in turn_contents
        ],
        llm_calls=llm_calls,
        usage_totals=usage_totals,
        footprint_tokens=footprint_tokens,
        footprint_source=footprint_source,
        failure_reason=failure_reason,
        context=context,
    )

    save_turn(turn_record)
