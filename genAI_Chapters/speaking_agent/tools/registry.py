from tools.command import execute_command
from tools.weather import weather
from models.schemas import WeatherArgs, CommandArgs, ToolDefinition, ListFilesArgs, ReadFileArgs, WriteFileArgs, EditFileArgs, DeletePathArgs,ListFilesArgs, ReadFileArgs

from tools.filesystem import delete_path, edit_file, list_files, read_file, write_file
from tools.policy import command_is_destructive, writes_over_existing_file

TOOL_REGISTRY : dict[str,ToolDefinition] = {
    "weather" : ToolDefinition(
        function = weather,
        schemas = WeatherArgs,
        description= "Get current weather of a city.",
        requires_confirmation= False,
    ),
    "execute_command" : ToolDefinition(
        function = execute_command,
        schemas = CommandArgs,
        description= "Execute a shell command on the local Windows machine and return the output.",
        requires_confirmation= True, # this tool does require confimration from user to make wild changes eg : file deletion etc
        confirm_when=command_is_destructive,
    ),
    "list_files": ToolDefinition(
        function=list_files,
        schemas=ListFilesArgs,
        description="List files and folders in a workspace directory. Paths start with '/', the workspace root.",
        requires_confirmation=False,
    ),
    "read_file": ToolDefinition(
        function=read_file,
        schemas=ReadFileArgs,
        description="Read a UTF-8 text file from the workspace, in pages of lines.",
        requires_confirmation=False,
    ),
    "write_file": ToolDefinition(
        function=write_file,
        schemas=WriteFileArgs,
        description="Create a text file in the workspace, or overwrite an existing one (overwriting needs user confirmation).",
        requires_confirmation=True,
        confirm_when=writes_over_existing_file,
    ),
    "edit_file": ToolDefinition(
        function=edit_file,
        schemas=EditFileArgs,
        description="Replace one exact piece of text in a workspace file. Always needs user confirmation.",
        requires_confirmation=True,
    ),
    "delete_path": ToolDefinition(
        function=delete_path,
        schemas=DeletePathArgs,
        description="Delete a file, or a folder with everything inside it. Always needs user confirmation.",
        requires_confirmation=True,
    ),
}   