
import time
from dataclasses import dataclass

from core.config import settings
from models.schemas import PendingAction, ToolCallRecord
from tools.executor import execute_pending_action
from tools.limiter import cap_text
from workflow.confirmation import is_confirmation, is_rejection


@dataclass(frozen=True)
class PendingActionResolution:
    model_input: str
    tool_record: ToolCallRecord | None = None


def resolve_pending_action(
    pending_action: PendingAction,
    user_text: str,
) -> PendingActionResolution:
    """Resolve the user's response to a pending action."""
    if is_confirmation(user_text):
        started = time.perf_counter()
        result = execute_pending_action(pending_action)
        latency_ms = int((time.perf_counter() - started) * 1000)

        raw_output = result.result or result.error or ""

        tool_record = ToolCallRecord(
            tool_name=pending_action.tool_name,
            arguments=pending_action.arguments,
            status="success" if result.success else "error",
            result=(result.result or "")[:2000] or None,
            error=(result.error or "")[:2000] or None,
            latency_ms=latency_ms,
            output_chars=len(raw_output),
            truncated=len(raw_output) > settings.max_tool_output_chars,
        )

        output_text = cap_text(
            raw_output,
            settings.max_tool_output_chars,
        ).text

        model_input = (
            f"The user confirmed. The command "
            f"`{pending_action.arguments.get('command')}` was executed. "
            f"success={result.success}. "
            f"Output: {output_text}"
        )

        return PendingActionResolution(
            model_input=model_input,
            tool_record=tool_record,
        )

    if is_rejection(user_text):
        return PendingActionResolution(
            model_input=(
                "The user declined. The pending command was NOT executed. "
                "Acknowledge and do not retry it."
            )
        )

    return PendingActionResolution(model_input=user_text)