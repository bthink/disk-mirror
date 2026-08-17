import os
from pathlib import Path
from disk_mirror.executor import copy_file, delete_file

def test_copy_creates_file_and_preserves_mtime(tmp_path):
    m = tmp_path / "m"; c = tmp_path / "c"
    src = m / "sub" / "a.raw"
    src.parent.mkdir(parents=True); src.write_text("data")
    os.utime(src, (123.0, 123.0))
    copy_file(m, c, "sub/a.raw")
    dst = c / "sub" / "a.raw"
    assert dst.read_text() == "data"
    assert abs(dst.stat().st_mtime - 123.0) < 1

def test_delete_removes_file_and_prunes_empty_dirs(tmp_path):
    c = tmp_path / "c"
    target = c / "sub" / "old.raw"
    target.parent.mkdir(parents=True); target.write_text("x")
    delete_file(c, "sub/old.raw")
    assert not target.exists()
    assert not (c / "sub").exists()
    assert c.exists()
