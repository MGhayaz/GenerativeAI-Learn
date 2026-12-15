import time
from google.genai import types

from workflow.tool_records import build_tool_call_record
from core.config import settings
from llms import history as his
from tools.executor import execute_tool_call
from models.schemas import ToolExecutionSummary,ToolResult,ToolCallRecord
from tools.limiter import cap_text

NOT_QUEUED = "Not queued: another action is already awaiting confirmation. Request it again later."

# NOTE MOST_COMPLEX_THING IN PROJECT ,READ ALL TO UNDERSTAND

def _process_single_tool_call(
    tool_call: types.FunctionCall,
) -> tuple[ToolResult, ToolCallRecord, types.Part]:
    """Execute one tool call and build its record and response part."""
    started = time.perf_counter()
    result = execute_tool_call(tool_call)
    latency_ms = int((time.perf_counter() - started) * 1000)

    record = build_tool_call_record(
        tool_name=tool_call.name,
        arguments=tool_call.args or {},
        result=result,
        latency_ms=latency_ms,
    )

    response_part = build_tool_response_part(
        function_name=tool_call.name,
        result=result,
    )

    return result, record, response_part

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
        result, record, response_part = _process_single_tool_call(
            tool_call
        )
        # if result.requires_confirmation:
        #     summary.requires_confirmation = True
        #     summary.pending_action = result.pending_action # tool name to tool name and argument to argument pass

        if result.requires_confirmation:
            if not summary.requires_confirmation:
                summary.requires_confirmation = True
                summary.pending_action = result.pending_action
            else:
                response_part = build_tool_response_part(
                    tool_call.name, ToolResult(success=False, error=NOT_QUEUED)
                )
        summary.records.append(record)    
        tool_response_parts.append(response_part)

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
    result : ToolResult,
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

# the above function is now made to be more generic and not depend on the tool_call object directly, instead it takes the tool name and arguments as parameters. This allows for more flexibility in how tool calls are handled and recorded. The function now builds a consistent record for an executed or pending tool call, capturing the necessary details such as tool name, arguments, status, result, error, latency, output characters, and whether the output was truncated.
# def build_tool_call_record(
#     tool_call: types.FunctionCall,
#     result: ToolResult,
#     latency_ms: int,
# ) -> ToolCallRecord:
#     raw_output = result.result or result.error or ""

#     return ToolCallRecord(
#         tool_name=tool_call.name,
#         arguments=dict(tool_call.args or {}),
#         status=(
#             "awaiting_confirmation" if result.requires_confirmation
#             else "success" if result.success
#             else "error"
#         ),
#         result=(result.result or "")[:2000] or None,
#         error=(result.error or "")[:2000] or None,
#         latency_ms=latency_ms,
#         output_chars=len(raw_output),
#         truncated=len(raw_output) > settings.max_tool_output_chars,
#     )