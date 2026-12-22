from models.schemas import ToolResult

END_SESSION_TOOL = "end_session"


def end_session(reason: str = "") -> ToolResult:
    """Sirf signal: chat_loop is turn ke reply ke baad band ho jaata hai."""
    return ToolResult(success=True, result="Session will end after your goodbye.")