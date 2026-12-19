from types import SimpleNamespace

import pytest
from deepagents.backends import FilesystemBackend

from models.schemas import PendingAction, ToolDefinition, ToolResult
from tools import filesystem, policy, registry
from tools.executor import execute_tool_call
from workflow.confirmation_message import build_confirmation_message


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "playground"
    root.mkdir()
    backend = FilesystemBackend(root_dir=root, virtual_mode=True)
    monkeypatch.setattr(filesystem, "_backend", lambda: backend)
    return root


def gate(name: str, arguments: dict) -> bool:
    return policy.requires_confirmation(registry.TOOL_REGISTRY[name], arguments)


def action(tool_name: str, **arguments) -> PendingAction:
    return PendingAction(tool_name=tool_name, arguments=arguments)


# ---------- gate rules ----------

def test_delete_and_edit_are_always_gated(workspace):
    assert gate("delete_path", {"path": "/anything"}) is True
    assert gate("edit_file", {"path": "/a.txt", "old_text": "x", "new_text": "y"}) is True


def test_write_is_gated_only_when_overwriting(workspace):
    assert gate("write_file", {"path": "/new.txt", "content": "x"}) is False
    (workspace / "old.txt").write_text("data")
    assert gate("write_file", {"path": "/old.txt", "content": "x"}) is True


def test_overwrite_check_ignores_letter_case(workspace):
    (workspace / "Notes.txt").write_text("data")
    assert gate("write_file", {"path": "/notes.TXT", "content": "x"}) is True


def test_invalid_write_path_is_not_gated_and_tool_rejects_it(workspace):
    assert gate("write_file", {"path": "/a/../b", "content": "x"}) is False
    result = filesystem.write_file("/a/../b", "x")
    assert result.success is False


def test_read_only_tools_are_not_gated(workspace):
    assert gate("list_files", {"path": "/"}) is False
    assert gate("read_file", {"path": "/a.txt"}) is False


def test_execute_command_still_gated_by_destructive_patterns():
    assert gate("execute_command", {"command": "Remove-Item x"}) is True
    assert gate("execute_command", {"command": "Get-ChildItem"}) is False


def test_executor_returns_pending_action_for_delete_without_deleting(workspace):
    (workspace / "keep.txt").write_text("x")
    result = execute_tool_call(SimpleNamespace(name="delete_path", args={"path": "/keep.txt"}))
    assert result.requires_confirmation is True
    assert result.pending_action == action("delete_path", path="/keep.txt")
    assert (workspace / "keep.txt").exists()


def test_executor_creates_new_file_but_gates_overwrite(workspace):
    created = execute_tool_call(SimpleNamespace(name="write_file", args={"path": "/a.txt", "content": "one"}))
    assert created.success is True and (workspace / "a.txt").read_text() == "one"

    gated = execute_tool_call(SimpleNamespace(name="write_file", args={"path": "/a.txt", "content": "two"}))
    assert gated.requires_confirmation is True
    assert (workspace / "a.txt").read_text() == "one"


# ---------- confirmation messages ----------

def make_playground(tmp_path):
    playground = tmp_path / "pg"
    (playground / "Nvidia" / "sub").mkdir(parents=True)
    (playground / "Nvidia" / "a.txt").write_text("hello")
    (playground / "Nvidia" / "b.txt").write_text("world")
    return playground


def test_delete_folder_message_has_impact(tmp_path):
    msg = build_confirmation_message(action("delete_path", path="/Nvidia"), make_playground(tmp_path))
    assert "delete folder '/Nvidia'" in msg.display
    assert "2 files" in msg.display and "1 folder" in msg.display
    assert "everything inside it" in msg.display
    assert "cannot be undone" in msg.display
    assert "3 items" in msg.spoken and "Nvidia folder" in msg.spoken


def test_delete_missing_path_says_nothing_will_change(tmp_path):
    msg = build_confirmation_message(action("delete_path", path="/ghost"), make_playground(tmp_path))
    assert "not found" in msg.display and "nothing will change" in msg.display


def test_delete_empty_folder_has_no_everything_inside(tmp_path):
    playground = make_playground(tmp_path)
    (playground / "empty").mkdir()
    msg = build_confirmation_message(action("delete_path", path="/empty"), playground)
    assert "[empty]" in msg.display and "everything inside" not in msg.display


def test_overwrite_message_shows_sizes(tmp_path):
    playground = make_playground(tmp_path)
    msg = build_confirmation_message(
        action("write_file", path="/Nvidia/a.txt", content="x" * 40), playground
    )
    assert "overwrite file '/Nvidia/a.txt'" in msg.display
    assert "5 B now" in msg.display and "40 chars" in msg.display
    assert "overwrite the a.txt file" in msg.spoken


def test_edit_message_previews_long_text(tmp_path):
    playground = make_playground(tmp_path)
    msg = build_confirmation_message(
        action("edit_file", path="/Nvidia/a.txt", old_text="hello", new_text="line\n" + "z" * 200),
        playground,
    )
    assert "edit file '/Nvidia/a.txt'" in msg.display
    assert 'replace "hello" with "line ' in msg.display
    assert "..." in msg.display and len(msg.display) < 300


def test_invalid_path_gets_generic_message(tmp_path):
    msg = build_confirmation_message(action("delete_path", path="/a/../b"), make_playground(tmp_path))
    assert "can change files" in msg.display and "Say yes" in msg.display


def test_spoken_text_has_no_code_symbols(tmp_path):
    playground = make_playground(tmp_path)
    for pending in (
        action("delete_path", path="/Nvidia"),
        action("write_file", path="/Nvidia/a.txt", content="x"),
        action("edit_file", path="/Nvidia/a.txt", old_text="{a}", new_text="`b`"),
    ):
        spoken = build_confirmation_message(pending, playground).spoken
        for symbol in ("\\", "`", "{", "}", ";", "/"):
            assert symbol not in spoken
