import pytest
from deepagents.backends import FilesystemBackend

from tools import filesystem
from tools.filesystem import delete_path, edit_file, list_files, read_file, write_file
from tools.paths import PathError, normalize_virtual_path


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "playground"
    root.mkdir()
    backend = FilesystemBackend(root_dir=root, virtual_mode=True)
    monkeypatch.setattr(filesystem, "_backend", lambda: backend)
    return root


def test_write_then_read_roundtrip(workspace):
    assert write_file("/notes/a.txt", "hello\nworld").success is True
    result = read_file("/notes/a.txt")
    assert result.success is True
    assert "hello" in result.result and "world" in result.result
    assert (workspace / "notes" / "a.txt").exists()


def test_list_files_shows_entries_and_empty(workspace):
    assert list_files("/").result == "(empty)"
    write_file("/a.txt", "x")
    listing = list_files("/").result
    assert "[file] /a.txt" in listing


def test_list_missing_directory_is_an_error(workspace):
    result = list_files("/ghost")
    assert result.success is False and result.error


def test_read_is_paginated(workspace):
    write_file("/long.txt", "\n".join(f"line {i}" for i in range(10)))
    result = read_file("/long.txt", offset=0, limit=3)
    assert "line 2" in result.result and "line 3" not in result.result
    assert "offset=3" in result.result


def test_read_missing_file_is_an_error(workspace):
    assert read_file("/ghost.txt").success is False


def test_edit_replaces_text(workspace):
    write_file("/a.txt", "hello world")
    assert edit_file("/a.txt", "world", "there").success is True
    assert "hello there" in read_file("/a.txt").result


def test_edit_missing_text_is_an_error(workspace):
    write_file("/a.txt", "hello")
    assert edit_file("/a.txt", "nope", "x").success is False
    assert edit_file("/a.txt", "", "x").success is False


def test_delete_file_and_folder(workspace):
    write_file("/dir/sub/f.txt", "x")
    assert delete_path("/dir").success is True
    assert not (workspace / "dir").exists()


def test_delete_workspace_root_is_refused(workspace):
    write_file("/keep.txt", "x")
    for root in ("/", "", "/.", "//"):
        assert delete_path(root).success is False
    assert (workspace / "keep.txt").exists()


def test_traversal_is_rejected_and_nothing_escapes(workspace):
    (workspace.parent / "secret.txt").write_text("SECRET")
    result = read_file("/../secret.txt")
    assert result.success is False and "SECRET" not in str(result)
    assert write_file("/../pwned.txt", "x").success is False
    assert not (workspace.parent / "pwned.txt").exists()


def test_symlink_escape_is_blocked(workspace):
    (workspace.parent / "secret.txt").write_text("SECRET")
    try:
        (workspace / "jump").symlink_to(workspace.parent, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks need extra privileges on this machine")
    result = read_file("/jump/secret.txt")
    assert "SECRET" not in str(result)
    delete_path("/jump/secret.txt")
    assert (workspace.parent / "secret.txt").exists()


def test_oversized_write_is_rejected(workspace, monkeypatch):
    monkeypatch.setattr(filesystem.settings, "max_write_chars", 10)
    assert write_file("/big.txt", "x" * 11).success is False
    assert not (workspace / "big.txt").exists()


@pytest.mark.parametrize("raw", [
    "", "   ", "C:/Windows/win.ini", "a\\b", "/a/../b", "/CON", "/nul.txt", "/com1",
    "/a./b", "/a /b", "/PROGRA~1/x", "/file.txt:stream", "/a*", "/a?b", "/x\x00y", "/" + "a" * 300,
])
def test_bad_paths_are_rejected(raw):
    with pytest.raises(PathError):
        normalize_virtual_path(raw)


@pytest.mark.parametrize(("raw", "expected"), [
    ("/", "/"),
    ("Nvidia/a.txt", "/Nvidia/a.txt"),
    ("/a//b/", "/a/b"),
    ("/./a", "/a"),
    ("  /a/b.txt ", "/a/b.txt"),
    ("//localhost/c$/x", "/localhost/c$/x"),
    ("/console.txt", "/console.txt"),
])
def test_paths_are_normalized(raw, expected):
    assert normalize_virtual_path(raw) == expected