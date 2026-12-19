
import time
from dataclasses import dataclass

from core.config import settings
from models.schemas import PendingAction, ToolCallRecord
from tools.executor import execute_pending_action
from tools.limiter import cap_text
from workflow.confirmation import is_confirmation, is_rejection
from workflow.tool_records import build_tool_call_record


@dataclass(frozen=True)
class PendingActionResolution:
    model_input: str
    tool_record: ToolCallRecord | None = None

def _describe_action(pending_action: PendingAction) -> tuple[str, str]:
    """(label, preview). File content kabhi model_input mein echo nahi hota."""
    command = pending_action.arguments.get("command")
    if command is not None:
        return "command", cap_text(str(command), settings.command_preview_chars).text
    subject = f"{pending_action.tool_name} {pending_action.arguments.get('path', '')}".strip()
    return "action", cap_text(subject, settings.command_preview_chars).text

def _execute_confirmed_action(
    pending_action: PendingAction,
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

    label, preview = _describe_action(pending_action)

    model_input = (
        f"The user confirmed. The {label} "
        f"`{preview}` was executed. "
        f"success={result.success}. "
        f"Output: {output_text}"
    )

    return PendingActionResolution(
        model_input=model_input,
        tool_record=tool_record,
    )
def resolve_pending_action(
    pending_action: PendingAction,
    user_text: str,
) -> PendingActionResolution:
    """Resolve the user's response to a pending action."""
    if is_confirmation(user_text):
        return _execute_confirmed_action(pending_action)

    if is_rejection(user_text):
        return PendingActionResolution(
            model_input=(
                "The user declined. The pending command was NOT executed. "
                "Acknowledge and do not retry it."
            )
        )

    return PendingActionResolution(model_input=user_text)
