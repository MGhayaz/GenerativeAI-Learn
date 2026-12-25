from models.schemas import ToolResult
from workflow.tool_records import build_tool_call_record


def test_record_stores_log_text_instead_of_the_result():
    record = build_tool_call_record(
        tool_name="web_search",
        arguments={"query": "q"},
        result=ToolResult(success=True, result="SECRET SNIPPET " * 20, log_text="query: q | sources: a.com"),
        latency_ms=5,
    )
    assert record.result == "query: q | sources: a.com"
    assert record.output_chars == len("SECRET SNIPPET " * 20)


def test_record_without_log_text_keeps_the_result():
    record = build_tool_call_record(
        tool_name="list_files", arguments={}, result=ToolResult(success=True, result="ok"), latency_ms=1
    )
    assert record.result == "ok"