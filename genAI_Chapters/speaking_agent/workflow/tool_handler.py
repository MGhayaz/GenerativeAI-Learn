import time
from google.genai import types

from core.config import settings
from llms import history as his
from llms import chat
from tools.executor import execute_tool_call
from models.schemas import ToolExecutionSummary, ToolCallRecord, ToolResult
from tools.limiter import cap_text


def _build_tool_call_record(
    tool_name: str,
    arguments: dict[str, object] | None,
    result: ToolResult,
    latency_ms: int,
) -> ToolCallRecord:
    """Build the persisted summary record for one tool execution."""
    raw_output = result.result or result.error or ""

    return ToolCallRecord(
        tool_name=tool_name,
        arguments=dict(arguments or {}),
        status=(
            "awaiting_confirmation" if result.requires_confirmation
            else "success" if result.success
            else "error"
        ),
        result=(result.result or "")[:2000] or None,
        error=(result.error or "")[:2000] or None,
        latency_ms=latency_ms,
        output_chars=len(raw_output),
        truncated=len(raw_output) > settings.max_tool_output_chars,
    )


# NOTE MOST_COMPLEX_THING IN PROJECT ,READ ALL TO UNDERSTAND
def handle_tool_calls(
    response,
    history,
) -> tuple[list, ToolExecutionSummary]:

    history = his.append_assistant(
        history=history,
        response=response,
    )

    tool_response_parts = []

    summary = ToolExecutionSummary()

    for tool_call in response.function_calls:
        started = time.perf_counter()
        result = execute_tool_call(tool_call)
        latency_ms = int((time.perf_counter() - started) * 1000)

        if result.requires_confirmation:
            summary.requires_confirmation = True
            summary.pending_action = result.pending_action # tool name to tool name and argument to argument pass

        summary.records.append(
            _build_tool_call_record(
                tool_name=tool_call.name,
                arguments=tool_call.args,
                result=result,
                latency_ms=latency_ms,
            )
        )

        tool_response_parts.append(
            build_tool_response_part(
                function_name=tool_call.name,
                result=result,
            )
        )

    history = his.append_tool(
        history=history,
        tool_response_parts=tool_response_parts,
    )
    # no gemini followup here - reducted this scripts responsibility
    return history, summary


def _cap_optional(text: str | None) -> str | None:
    if not text:
        return text
    return cap_text(text, settings.max_tool_output_chars).text


def build_tool_response_part(
    function_name: str,
    result: ToolResult,
) -> types.Part:

    response = {
        "success": result.success,
        "result": _cap_optional(result.result),
        "error": _cap_optional(result.error),
    }

    if result.requires_confirmation:
        response["requires_confirmation"] = True

    return types.Part.from_function_response(
        name=function_name,
        response=response,
    )
