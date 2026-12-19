from tools.command import execute_command
from tools.weather import weather
from models.schemas import WeatherArgs,CommandArgs,ToolDefinition,ListFilesArgs, ReadFileArgs

from tools.filesystem import list_files, read_file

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
}   