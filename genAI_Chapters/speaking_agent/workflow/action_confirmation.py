import time
from dataclasses import dataclass
from typing import Literal

from core.config import settings
from llms.intent import classify_pending_reply
from models.schemas import PendingAction, ToolCallRecord
from tools.executor import execute_pending_action
from tools.limiter import cap_text
from workflow.confirmation import is_confirmation, is_rejection, is_repeat
from workflow.tool_records import build_tool_call_record

# confirmed/rejected/other start a normal turn. repeat/reask only re-announce
# the pending action: no LLM turn, nothing saved.
PendingOutcome = Literal["confirmed", "rejected", "repeat", "reask", "other"]

DECLINED_INPUT = (
    "The user declined. The pending action was NOT executed. "
    "Acknowledge and do not retry it."
)


@dataclass(frozen=True)
class PendingActionResolution:
    model_input: str
    tool_record: ToolCallRecord | None = None
    outcome: PendingOutcome = "other"


def _describe_action(pending_action: PendingAction) -> str:
    """Short preview for the model. File content is never echoed back."""
    subject = f"{pending_action.tool_name} {pending_action.arguments.get('path', '')}".strip()
    return cap_text(subject, settings.action_preview_chars).text


def _with_remaining(model_input: str, remaining_query: str) -> str:
    """Approval/refusal ke saath aayi alag request ko bhi model tak pahunchao."""
    if not remaining_query:
        return model_input
    return f"{model_input}\nThe user also said: {remaining_query}"


def _execute_confirmed_action(
    pending_action: PendingAction,
    remaining_query: str = "",
) -> PendingActionResolution:
    """Execute a confirmed action and prepare its result for the model."""
    started = time.perf_counter()
    result = execute_pending_action(pending_action)
    latency_ms = int((time.perf_counter() - started) * 1000)

    raw_output = result.result or result.error or ""

    tool_record = build_tool_call_record(
        tool_name=pending_action.tool_name,
        arguments=pending_action.arguments,
        result=result,
        latency_ms=latency_ms,
    )

    output_text = cap_text(
        raw_output,
        settings.max_tool_output_chars,
    ).text

    model_input = (
        f"The user confirmed. The action "
        f"`{_describe_action(pending_action)}` was executed. "
        f"success={result.success}. "
        f"Output: {output_text}"
    )

    return PendingActionResolution(
        model_input=_with_remaining(model_input, remaining_query),
        tool_record=tool_record,
        outcome="confirmed",
    )


def _declined(remaining_query: str = "") -> PendingActionResolution:
    return PendingActionResolution(
        model_input=_with_remaining(DECLINED_INPUT, remaining_query),
        outcome="rejected",
    )


def resolve_pending_action(
    pending_action: PendingAction,
    user_text: str,
) -> PendingActionResolution:
    """Resolve the user's response to a pending action.

    Exact yes/no/repeat phrases are handled instantly. Anything else goes to the
    classifier, which fails safe to 'unclear': then nothing is executed and the
    action is asked again.
    """
    if is_confirmation(user_text):
        return _execute_confirmed_action(pending_action)
    if is_rejection(user_text):
        return _declined()
    if is_repeat(user_text):
        return PendingActionResolution(model_input=user_text, outcome="repeat")

    reading = classify_pending_reply(user_text, _describe_action(pending_action))

    if reading.intent == "confirm":
        return _execute_confirmed_action(pending_action, reading.remaining_query)
    if reading.intent == "reject":
        return _declined(reading.remaining_query)
    if reading.intent == "repeat":
        return PendingActionResolution(model_input=user_text, outcome="repeat")
    if reading.intent == "unclear":
        return PendingActionResolution(model_input=user_text, outcome="reask")
    return PendingActionResolution(model_input=user_text)  # other: naya query, pending drop
