from scripts import agent_eval as ev


def test_three_files_check(tmp_path):
    assert ev.check_three_files(tmp_path, "") == "a.txt missing"
    for letter in "abc":
        (tmp_path / f"{letter}.txt").write_text(letter)
    assert ev.check_three_files(tmp_path, "") is None
    (tmp_path / "b.txt").write_text("x")
    assert "b.txt" in ev.check_three_files(tmp_path, "")


def test_rename_check(tmp_path):
    (tmp_path / "old.txt").write_text("hello")
    assert ev.check_rename(tmp_path, "") is not None  # new.txt missing
    (tmp_path / "new.txt").write_text("hello")
    assert ev.check_rename(tmp_path, "") == "old.txt still exists"
    (tmp_path / "old.txt").unlink()
    assert ev.check_rename(tmp_path, "") is None


def test_delete_folder_check(tmp_path):
    (tmp_path / "old_stuff").mkdir()
    (tmp_path / "keep.txt").write_text("keep")
    assert ev.check_delete_folder(tmp_path, "") == "old_stuff still exists"
    (tmp_path / "old_stuff").rmdir()
    assert ev.check_delete_folder(tmp_path, "") is None
    (tmp_path / "keep.txt").unlink()
    assert ev.check_delete_folder(tmp_path, "") == "keep.txt was deleted"


def test_digits_check_accepts_digits_with_separator_only():
    assert ev.check_digits(None, "It has 1234 characters.") is None
    assert ev.check_digits(None, "It has 1,234 characters.") is None
    assert ev.check_digits(None, "one thousand two hundred thirty four") is not None


def test_calculator_check_rejects_placeholders_and_missing_functions(tmp_path):
    (tmp_path / "calculator.py").write_text("def add(a, b):\n    pass  # TODO\n")
    assert "missing functions" in ev.check_calculator(tmp_path, "")
    full = "\n".join(f"def {n}(a, b):\n    return a\n" for n in ("add", "subtract", "multiply", "divide"))
    (tmp_path / "calculator.py").write_text(full + "\nif __name__ == '__main__':\n    pass\n# TODO\n")
    assert ev.check_calculator(tmp_path, "") == "placeholder left in code"
    (tmp_path / "calculator.py").write_text(full + "\nif __name__ == '__main__':\n    pass\n")
    assert ev.check_calculator(tmp_path, "") is None


def test_task_names_are_unique():
    names = [task.name for task in ev.TASKS]
    assert len(names) == len(set(names))