import os
import re
from dataclasses import dataclass
from pathlib import Path

from tools.paths import normalize_virtual_path

from models.schemas import PendingAction

MAX_PROBE_ENTRIES = 500
MAX_TARGETS = 3
MAX_COMMAND_PREVIEW = 300

# (regex, action, irreversible). Pehla match jeetta hai. Jo yahan nahi hai woh generic message pe jaata hai.
_ACTIONS: list[tuple[re.Pattern, str, bool]] = [
    (re.compile(r"\b(remove-item|rmdir|rm|rd|del|erase)\b", re.I), "delete", True),
    (re.compile(r"\b(move-item|mv)\b", re.I), "move", False),
    (re.compile(r"\b(rename-item|ren)\b", re.I), "rename", False),
    (re.compile(r"\b(set-content|out-file|clear-content)\b", re.I), "overwrite", True),
    (re.compile(r"\b(stop-process|taskkill|kill)\b", re.I), "stop", False),
]
_LEADING_CD = re.compile(
    r"^\s*(?:cd|set-location|sl)\s+(?:\"([^\"]+)\"|'([^']+)'|([^;\s]+))\s*;", re.I
)
_TOKEN = re.compile(r"\"([^\"]+)\"|'([^']+)'|([^\s,;|)}]+)")
_SEGMENT_END = re.compile(r"[;|}]")
_PATH_PARAMS = {"-path", "-literalpath"}


@dataclass(frozen=True)
class ConfirmationMessage:
    display: str  # terminal + history + DB: poori command ke saath
    spoken: str   # TTS: chhota, bina symbols


@dataclass(frozen=True)
class TargetInfo:
    path: Path
    kind: str            # 'folder' | 'file' | 'missing'
    files: int = 0
    folders: int = 0
    size_bytes: int = 0
    capped: bool = False  # MAX_PROBE_ENTRIES tak hi gine

@dataclass(frozen=True)
class TargetInspection:
    resolved_path: Path
    shown_path: str
    outside_workspace: bool
    info: TargetInfo | None

def _base_dir(command: str, working_dir: Path) -> tuple[Path, str]:
    """Command ke shuru mein `cd X;` ho toh relative paths us X se resolve honge."""
    match = _LEADING_CD.match(command)
    if not match:
        return working_dir, command
    raw = next(group for group in match.groups() if group)
    return Path(raw), command[match.end():]


def _parse(command: str) -> tuple[str, bool, set[str], list[str]] | None:
    """-> (action, irreversible, flags, targets). Samajh na aaye toh None."""
    for pattern, action, irreversible in _ACTIONS:
        match = pattern.search(command)
        if not match:
            continue
        tail = command[match.end():]
        segment = _SEGMENT_END.split(tail, maxsplit=1)[0]
        flags: set[str] = set()
        targets: list[str] = []
        for quoted_d, quoted_s, bare in _TOKEN.findall(segment):
            value = quoted_d or quoted_s or bare
            if not (quoted_d or quoted_s) and value.startswith("-"):
                flags.add(value.lower())
                continue
            if value.lower() in _PATH_PARAMS:
                continue
            targets.append(value)
        return action, irreversible, flags, targets[:MAX_TARGETS + 1]
    return None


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

def _inspect_target(
    command: str,
    target: str,
    working_dir: Path,
) -> TargetInspection | None:
    """Resolve a command target and inspect its filesystem metadata."""
    base, _ = _base_dir(command, working_dir)

    has_wildcard = any(ch in target for ch in "*?$")
    path = Path(target) if Path(target).is_absolute() else base / target

    workspace = working_dir.resolve()

    try:
        resolved = path.resolve()
        outside = not resolved.is_relative_to(workspace)
        shown = (
            resolved.relative_to(workspace).as_posix()
            if not outside
            else str(resolved)
        )
    except (OSError, ValueError):
        return None

    info = None if has_wildcard else probe_target(resolved)

    return TargetInspection(
        resolved_path=resolved,
        shown_path=shown,
        outside_workspace=outside,
        info=info,
    )

def _describe_target(
    inspection: TargetInspection,
    targets: list[str],
    verb: str,
) -> tuple[str, str, str]:
    """Build display, spoken, and impact descriptions for a target."""
    resolved = inspection.resolved_path
    shown = inspection.shown_path
    info = inspection.info

    extra = len(targets) - 1
    more = f" and {extra} more" if extra > 0 else ""

    if info is None:
        return (
            f"'{shown}'{more}",
            f"items matching {targets[0]}",
            "",
        )

    if info.kind == "missing":
        return (
            f"'{shown}'{more}",
            f"{resolved.name}",
            "not found, nothing will change",
        )

    noun = "folder" if info.kind == "folder" else "file"
    impact = _contents_text(info)

    return (
        f"{noun} '{shown}'{more}",
        f"the {resolved.name} {noun}",
        impact,
    )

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


def _generic(command: str) -> ConfirmationMessage:
    preview = command if len(command) <= MAX_COMMAND_PREVIEW else command[:MAX_COMMAND_PREVIEW] + "..."
    return ConfirmationMessage(
        display=(
            "This command can change files or settings on your machine.\n"
            f"Command: {preview}\n"
            "Say yes to proceed or no to cancel."
        ),
        spoken="I am about to run a command that can change your files. Say yes to proceed, or no to cancel.",
    )


def _build_command_message(action: PendingAction, working_dir: Path) -> ConfirmationMessage:
    command = str(action.arguments.get("command", "")).strip()
    parsed = _parse(command) if command else None
    if parsed is None or not parsed[3]:
        return _generic(command)

    verb, irreversible, flags, targets = parsed
    first = targets[0]
    inspection = _inspect_target(
        command=command,
        target=first,
        working_dir=working_dir,
    )

    if inspection is None:
        return _generic(command)

    outside = inspection.outside_workspace
    info = inspection.info

    what, what_spoken, impact = _describe_target(
        inspection=inspection,
        targets=targets,
        verb=verb,
    )

    recursive = bool(flags & {"-recurse", "-r", "-rf", "-fr"})
    inside = " and everything inside it" if (info and info.kind == "folder" and verb == "delete" and (recursive or info.files or info.folders)) else ""
    location = "outside your playground folder" if outside else "in playground"
    warning = "This cannot be undone." if irreversible else ""

    display_lines = [f"Confirm: {verb} {what} ({location})" + (f" [{impact}]" if impact else "") + inside + "."]
    if outside:
        display_lines.append("WARNING: this path is OUTSIDE the playground folder.")
    if warning:
        display_lines.append(warning)
    display_lines.append(f"Command: {command if len(command) <= MAX_COMMAND_PREVIEW else command[:MAX_COMMAND_PREVIEW] + '...'}")
    display_lines.append("Say yes to proceed or no to cancel.")

    spoken_bits = [f"I am about to {verb} {what_spoken}"]
    if info and info.kind == "folder" and (info.files or info.folders):
        spoken_bits[0] += f", with {_plural(info.files + info.folders, 'item')} inside"
    spoken_bits[0] += f", {location}."
    if outside:
        spoken_bits.append("Careful, this is not your playground.")
    if warning:
        spoken_bits.append("This can't be undone.")
    spoken_bits.append("Say yes to proceed, or no to cancel.")

    return ConfirmationMessage(display="\n".join(display_lines), spoken=" ".join(spoken_bits))

# ---------- typed filesystem tools ----------

_PREVIEW_CHARS = 60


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
        return _build_command_message(action, working_dir)
    try:
        return builder(action.arguments, working_dir)
    except ValueError:  # PathError: invalid path, the tool will reject it anyway
        return _typed_generic(action.tool_name)