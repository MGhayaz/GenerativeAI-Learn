
from models.schemas import ToolCallRecord, ToolResult
from core.config import settings


def build_tool_call_record(
    *,
    tool_name: str,
    arguments: dict,
    result: ToolResult,
    latency_ms: int,
) -> ToolCallRecord:
    """Build a consistent record for an executed or pending tool call."""
    raw_output = result.result or result.error or ""

    if result.requires_confirmation:
        status = "awaiting_confirmation"
    elif result.success:
        status = "success"
    else:
        status = "error"

    return ToolCallRecord(
        tool_name=tool_name,
        arguments=dict(arguments),
        status=status,
        result=(result.result or "")[:2000] or None,
        error=(result.error or "")[:2000] or None,
        latency_ms=latency_ms,
        output_chars=len(raw_output),
        truncated=len(raw_output) > settings.max_tool_output_chars,
    )
