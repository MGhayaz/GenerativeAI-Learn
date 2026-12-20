import os
from dataclasses import dataclass
from pathlib import Path

from models.schemas import PendingAction
from tools.paths import normalize_virtual_path

MAX_PROBE_ENTRIES = 500
_PREVIEW_CHARS = 60


@dataclass(frozen=True)
class ConfirmationMessage:
    display: str  # terminal + history + DB
    spoken: str   # TTS: chhota, bina symbols


@dataclass(frozen=True)
class TargetInfo:
    path: Path
    kind: str            # 'folder' | 'file' | 'missing'
    files: int = 0
    folders: int = 0
    size_bytes: int = 0
    capped: bool = False  # MAX_PROBE_ENTRIES tak hi gine


def probe_target(path: Path, limit: int = MAX_PROBE_ENTRIES) -> TargetInfo:
    """Sirf metadata dekhta hai: kuch padhta ya badalta nahi, symlinks follow nahi karta."""
    try:
        if not path.exists():
            return TargetInfo(path=path, kind="missing")
        if path.is_file():
            return TargetInfo(path=path, kind="file", size_bytes=path.stat().st_size)

        files = folders = size = 0
        stack = [path]
        while stack:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    if files + folders >= limit:
                        return TargetInfo(path, "folder", files, folders, size, capped=True)
                    if entry.is_symlink():
                        files += 1
                    elif entry.is_dir(follow_symlinks=False):
                        folders += 1
                        stack.append(Path(entry.path))
                    else:
                        files += 1
                        size += entry.stat(follow_symlinks=False).st_size
        return TargetInfo(path, "folder", files, folders, size)
    except OSError:
        return TargetInfo(path=path, kind="missing")


def _fmt_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _contents_text(info: TargetInfo) -> str:
    if info.kind != "folder":
        return ""
    if info.files == 0 and info.folders == 0:
        return "empty"
    plus = "+" if info.capped else ""
    parts = []
    if info.files:
        parts.append(_plural(info.files, "file") if not plus else f"{info.files}+ files")
    if info.folders:
        parts.append(_plural(info.folders, "folder") if not plus else f"{info.folders}+ folders")
    return ", ".join(parts) + (f", {_fmt_size(info.size_bytes)}" if info.size_bytes else "")

# ---------- typed filesystem tools ----------
def _preview(text: str) -> str:
    flat = text.replace("\r", " ").replace("\n", " ")
    return flat if len(flat) <= _PREVIEW_CHARS else flat[:_PREVIEW_CHARS] + "..."


def _typed_generic(tool_name: str) -> ConfirmationMessage:
    return ConfirmationMessage(
        display=(
            f"This action ({tool_name}) can change files in your playground.\n"
            "Say yes to proceed or no to cancel."
        ),
        spoken="I am about to change files in your playground. Say yes to proceed, or no to cancel.",
    )


def _target(arguments: dict, working_dir: Path) -> tuple[str, Path]:
    """Virtual path ('/a/b') -> (shown path, real path inside working_dir)."""
    shown = normalize_virtual_path(str(arguments.get("path", "")))
    return shown, working_dir / shown.lstrip("/")


def _delete_message(arguments: dict, working_dir: Path) -> ConfirmationMessage:
    shown, real = _target(arguments, working_dir)
    info = probe_target(real)

    if info.kind == "missing":
        return ConfirmationMessage(
            display=(
                f"Confirm: delete '{shown}' (in playground), but it was not found, "
                "nothing will change.\nSay yes to proceed or no to cancel."
            ),
            spoken=(
                f"I am about to delete {real.name}, but it was not found, so nothing "
                "will change. Say yes to proceed, or no to cancel."
            ),
        )

    impact = _contents_text(info)
    has_items = info.kind == "folder" and bool(info.files or info.folders)
    inside = " and everything inside it" if has_items else ""
    display = (
        f"Confirm: delete {info.kind} '{shown}' (in playground)"
        + (f" [{impact}]" if impact else "")
        + inside
        + ".\nThis cannot be undone.\nSay yes to proceed or no to cancel."
    )
    spoken = f"I am about to delete the {real.name} {info.kind}"
    if has_items:
        spoken += f", with {_plural(info.files + info.folders, 'item')} inside"
    spoken += ". This can't be undone. Say yes to proceed, or no to cancel."
    return ConfirmationMessage(display=display, spoken=spoken)


def _write_message(arguments: dict, working_dir: Path) -> ConfirmationMessage:
    shown, real = _target(arguments, working_dir)
    content = str(arguments.get("content", ""))
    info = probe_target(real)

    if info.kind == "file":
        display = (
            f"Confirm: overwrite file '{shown}' (in playground) "
            f"[{_fmt_size(info.size_bytes)} now, new content {len(content)} chars].\n"
            "This cannot be undone.\nSay yes to proceed or no to cancel."
        )
        spoken = (
            f"I am about to overwrite the {real.name} file. "
            "This can't be undone. Say yes to proceed, or no to cancel."
        )
    else:
        display = (
            f"Confirm: create file '{shown}' (in playground) [{len(content)} chars].\n"
            "Say yes to proceed or no to cancel."
        )
        spoken = f"I am about to create the {real.name} file. Say yes to proceed, or no to cancel."
    return ConfirmationMessage(display=display, spoken=spoken)


def _edit_message(arguments: dict, working_dir: Path) -> ConfirmationMessage:
    shown, real = _target(arguments, working_dir)
    old = _preview(str(arguments.get("old_text", "")))
    new = _preview(str(arguments.get("new_text", "")))
    missing = " [file not found]" if probe_target(real).kind == "missing" else ""
    return ConfirmationMessage(
        display=(
            f"Confirm: edit file '{shown}' (in playground){missing}: "
            f'replace "{old}" with "{new}".\n'
            "This cannot be undone.\nSay yes to proceed or no to cancel."
        ),
        spoken=(
            f"I am about to edit the {real.name} file. "
            "This can't be undone. Say yes to proceed, or no to cancel."
        ),
    )


_TYPED_BUILDERS = {
    "delete_path": _delete_message,
    "write_file": _write_message,
    "edit_file": _edit_message,
}


def build_confirmation_message(action: PendingAction, working_dir: Path) -> ConfirmationMessage:
    builder = _TYPED_BUILDERS.get(action.tool_name)
    if builder is None:
        return _typed_generic(action.tool_name)
    try:
        return builder(action.arguments, working_dir)
    except ValueError:  # PathError: invalid path, the tool will reject it anyway
        return _typed_generic(action.tool_name)