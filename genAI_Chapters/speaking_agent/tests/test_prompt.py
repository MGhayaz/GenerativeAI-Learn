from prompts.system import SYSTEM_PROMPT
from tools.registry import TOOL_REGISTRY


def test_every_registered_tool_is_described_in_the_prompt():
    for name in TOOL_REGISTRY:
        assert f"{name}(" in SYSTEM_PROMPT, f"{name} missing from system prompt"


def test_prompt_does_not_mention_removed_shell_tool():
    lowered = SYSTEM_PROMPT.lower()
    assert "execute_command" not in lowered
    assert "powershell" not in lowered
