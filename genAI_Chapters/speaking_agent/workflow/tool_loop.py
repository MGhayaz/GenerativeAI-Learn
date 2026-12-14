
from dataclasses import dataclass
from typing import Any

from google.genai import types

from core.config import settings
from core.errors import LLMError
from llms import chat
from models.schemas import (
    LLMCallRecord,
    PendingAction,
    ToolCallRecord,
)
from workflow.tool_handler import handle_tool_calls

# Purpose : This function processes tool calls and follow-up LLM responses for one turn. It handles multiple iterations of tool calls, accumulates records, and manages pending actions or confirmation requirements. originally it was in chat_loop.py but moved to tool_loop.py for better organization and separation of concerns.

@dataclass
class ToolLoopResult:
    response: Any
    history: list[types.Content]
    records: list[ToolCallRecord]
    llm_calls: list[LLMCallRecord]
    pending_action: PendingAction | None = None
    requires_confirmation: bool = False


def run_tool_loop(
    response: Any,
    history: list[types.Content],
    context_contents: list[types.Content],
    tool_records: list[ToolCallRecord] | None = None,
    llm_calls: list[LLMCallRecord] | None = None,
) -> ToolLoopResult:
    """Process tool calls. Caller ki lists mein append hota hai, taaki exception pe data na khoye."""
    records = tool_records if tool_records is not None else []
    calls = llm_calls if llm_calls is not None else []
    tool_iterations = 0

    while response.function_calls:
        tool_iterations += 1

        if tool_iterations > settings.max_tool_iterations:
            raise LLMError("Tool iteration limit exceeded.")
        # OUR TOOL HANDLER RETURNS A TUPLE WHICH INCLUDES A LIST - HISTORY WITH TOOLS RESPONSES AND EXCEUTIONSUMMARY WHICH MAKED DECISION FOR SUSPECIOUS/DANGER CAUSING COMMANDS

        history, tool_summary = handle_tool_calls(
            response=response,
            history=history,
        )
        records.extend(tool_summary.records) # Agar LLM 2 baar tools call ke iterations kara toh second iteration ke time pehle iteration ke records accumulate kare

        if tool_summary.requires_confirmation:
            return ToolLoopResult(
                response=response,
                history=history,
                records=records,
                llm_calls=calls,
                pending_action=tool_summary.pending_action,
                requires_confirmation=True,
            )

        response, call = chat.generate_followup(
            history=context_contents + history,
            iteration=tool_iterations + 1,
        )
        calls.append(call)

    return ToolLoopResult(
        response=response,
        history=history,
        records=records,
        llm_calls=calls,
    )
