import os
import pytest
from pathlib import Path
from disk_mirror.scanner import scan_tree, FileEntry, ScanError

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

def test_scan_raises_on_unreadable_subdir(tmp_path):
    _touch(tmp_path / "a.raw")
    subdir = tmp_path / "locked"
    subdir.mkdir()
    _touch(subdir / "b.raw")
    os.chmod(subdir, 0o000)
    try:
        with pytest.raises(ScanError):
            scan_tree(tmp_path)
    finally:
        os.chmod(subdir, 0o755)
