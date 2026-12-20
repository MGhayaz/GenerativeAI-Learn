from workflow.confirmation_message import probe_target


def make_playground(tmp_path):
    playground = tmp_path / "playground"
    instagram = playground / "Instagram"

    (instagram / "sub").mkdir(parents=True, exist_ok=True)

    (instagram / "a.txt").write_text("hello", encoding="utf-8")
    (instagram / "b.txt").write_text("world", encoding="utf-8")

    return playground


def test_probe_counts_files_and_folders(tmp_path):
    info = probe_target(make_playground(tmp_path) / "Instagram")
    assert (info.kind, info.files, info.folders) == ("folder", 2, 1)
    assert info.size_bytes == 10


def test_probe_missing_and_file(tmp_path):
    playground = make_playground(tmp_path)
    assert probe_target(playground / "nope").kind == "missing"
    assert probe_target(playground / "Instagram" / "a.txt").kind == "file"


def test_probe_caps_large_folders(tmp_path):
    big = tmp_path / "big"
    big.mkdir()
    for i in range(30):
        (big / f"f{i}.txt").write_text("x")
    info = probe_target(big, limit=10)
    assert info.capped is True and info.files == 10