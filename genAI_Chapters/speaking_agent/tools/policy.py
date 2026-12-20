from models.schemas import ToolDefinition
from tools.filesystem import file_exists


def writes_over_existing_file(arguments: dict) -> bool:
    """write_file sirf tab confirm maangta hai jab existing file overwrite ho."""
    try:
        return file_exists(arguments.get("path", ""))
    except (ValueError, OSError):
        return False  # invalid path: tool khud reject karega, kuch touch nahi hota


def requires_confirmation(
    tool_definition: ToolDefinition,
    arguments: dict,
) -> bool:
    if not tool_definition.requires_confirmation:
        return False
    if tool_definition.confirm_when is None:
        return True
    return tool_definition.confirm_when(arguments)