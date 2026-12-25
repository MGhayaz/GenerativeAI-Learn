from core.config import settings
from prompts.system import SYSTEM_PROMPT
from tools.registry import TOOL_REGISTRY


def test_web_search_tool_follows_the_availability_switch():
    assert ("web_search" in TOOL_REGISTRY) == settings.web_search_available


def test_prompt_mentions_web_search_only_when_available():
    assert ("web_search(" in SYSTEM_PROMPT) == settings.web_search_available