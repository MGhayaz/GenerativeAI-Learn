"""Workspace-confined file tools backed by deepagents' FilesystemBackend."""
from collections.abc import Callable
from functools import cache, wraps
from typing import Any

from deepagents.backends import FilesystemBackend

from core.config import settings
from models.schemas import ToolResult
from tools.paths import normalize_virtual_path


@cache
def _backend() -> FilesystemBackend:
    # virtual_mode=True: '/' is the workspace root, escapes are rejected.
    return FilesystemBackend(root_dir=settings.working_directory, virtual_mode=True)


def _guarded(function: Callable[..., ToolResult]) -> Callable[..., ToolResult]:
    """Turn path and OS errors into a failed ToolResult instead of an exception."""

    @wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> ToolResult:
        try:
            return function(*args, **kwargs)
        except (ValueError, OSError) as exc:
            return _failure(f"Filesystem error: {exc}")

    return wrapper


def _failure(error: str) -> ToolResult:
    return ToolResult(success=False, error=error)


def _success(text: str) -> ToolResult:
    return ToolResult(success=True, result=text)


def _format_entry(entry: dict) -> str:
    if entry["is_dir"]:
        return f"[dir]  {entry['path']}"
    return f"[file] {entry['path']} ({entry['size']} bytes)"


def file_exists(path: str) -> bool:
    """True if `path` is an existing file (not a folder). Raises ValueError on bad paths."""
    normalized = normalize_virtual_path(path)
    parent = normalized.rsplit("/", 1)[0] or "/"
    result = _backend().ls(parent)
    if result.error or not result.entries:
        return False
    wanted = normalized.lower()  # Windows paths are case-insensitive
    return any(
        entry["path"].lower() == wanted and not entry["is_dir"]
        for entry in result.entries
    )


@_guarded
def list_files(path: str = "/") -> ToolResult:
    result = _backend().ls(normalize_virtual_path(path))
    if result.error:
        return _failure(result.error)
    if not result.entries:
        return _success("(empty)")
    return _success("\n".join(_format_entry(entry) for entry in result.entries))


@_guarded
def read_file(path: str, offset: int = 0, limit: int = 200) -> ToolResult:
    result = _backend().read(normalize_virtual_path(path), offset, limit)
    if result.error:
        return _failure(result.error)

    data = result.file_data or {}
    if data.get("encoding") != "utf-8":
        return _failure("Only UTF-8 text files can be read.")

    text = f"[lines {result.start_line}-{result.end_line} of {result.total_lines}]\n{data['content']}"
    if result.next_offset is not None:
        text += f"\n[more lines remain: call read_file again with offset={result.next_offset}]"
    return _success(text)


@_guarded
def write_file(path: str, content: str) -> ToolResult:
    if len(content) > settings.max_write_chars:
        return _failure(f"Content is larger than {settings.max_write_chars} characters.")
    result = _backend().write(normalize_virtual_path(path), content)
    if result.error:
        return _failure(result.error)
    return _success(f"Wrote {result.path} ({len(content)} chars).")


@_guarded
def edit_file(path: str, old_text: str, new_text: str) -> ToolResult:
    if not old_text:
        return _failure("old_text must not be empty.")
    result = _backend().edit(normalize_virtual_path(path), old_text, new_text)
    if result.error:
        return _failure(result.error)
    return _success(f"Edited {result.path} ({result.occurrences} replacement).")


@_guarded
def delete_path(path: str) -> ToolResult:
    normalized = normalize_virtual_path(path)
    if normalized == "/":
        return _failure("Refusing to delete the workspace root.")
    result = _backend().delete(normalized)
    if result.error:
        return _failure(result.error)
    return _success(f"Deleted {result.path}.")