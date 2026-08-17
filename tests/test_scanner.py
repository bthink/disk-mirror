from pathlib import Path
from disk_mirror.scanner import scan_tree, FileEntry

def _touch(p: Path, content: str = "x") -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)

def test_scan_returns_relpaths(tmp_path):
    _touch(tmp_path / "a.raw", "aa")
    _touch(tmp_path / "sub" / "b.raw", "bbb")
    index = scan_tree(tmp_path)
    assert set(index.keys()) == {"a.raw", "sub/b.raw"}
    assert index["a.raw"].size == 2
    assert index["sub/b.raw"].size == 3

def test_scan_skips_backup_info(tmp_path):
    _touch(tmp_path / "a.raw")
    _touch(tmp_path / "BACKUP_INFO.txt")
    index = scan_tree(tmp_path)
    assert set(index.keys()) == {"a.raw"}

def test_scan_empty_dir(tmp_path):
    assert scan_tree(tmp_path) == {}
