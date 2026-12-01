from agents.terminal.tools.artifact import read_artifact, search_artifact
from agents.terminal.tools.code_intelligence import code_intelligence
from agents.terminal.tools.discovery import list_directory, search_content, search_files
from agents.terminal.tools.reading import get_file_info, read_file
from agents.terminal.tools.shell import run_terminal

TOOLS = [
    search_files,
    code_intelligence,
    run_terminal,
    list_directory,
    search_content,
    read_file,
    get_file_info,
    search_artifact,
    read_artifact,
]
