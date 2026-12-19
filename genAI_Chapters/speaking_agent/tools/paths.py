"""Validation for model-supplied virtual paths ('/' is the workspace root).

The filesystem backend already confines paths to the workspace. This layer
rejects Windows-specific tricks (drive letters, alternate data streams,
reserved device names, 8.3 short names) before the backend ever sees them.
"""
import re

MAX_PATH_CHARS = 240
_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)
_FORBIDDEN_CHARS = re.compile(r'[<>:"|?*\\\x00-\x1f]')
_SHORT_NAME = re.compile(r"~\d")


class PathError(ValueError):
    """Raised when a model-supplied path is not acceptable."""


def normalize_virtual_path(raw: str) -> str:
    """Return a clean '/a/b' path, or raise PathError."""
    if not isinstance(raw, str) or not raw.strip():
        raise PathError("Path is empty.")
    if len(raw) > MAX_PATH_CHARS:
        raise PathError(f"Path is longer than {MAX_PATH_CHARS} characters.")
    if _FORBIDDEN_CHARS.search(raw):
        raise PathError(
            "Path contains forbidden characters. Use forward slashes only, "
            "with no drive letters, wildcards or stream names."
        )

    parts = [part for part in raw.strip().split("/") if part not in ("", ".")]
    for part in parts:
        if part == "..":
            raise PathError("Parent-directory segments ('..') are not allowed.")
        if part.endswith((".", " ")):
            raise PathError(f"Name '{part}' must not end with a dot or space.")
        if part.split(".")[0].lower() in _RESERVED_NAMES:
            raise PathError(f"Name '{part}' is a reserved Windows device name.")
        if _SHORT_NAME.search(part):
            raise PathError(f"Name '{part}' looks like a Windows short (8.3) name.")
    return "/" + "/".join(parts)