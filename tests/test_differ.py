# tests/test_differ.py
from pathlib import Path
from disk_mirror.scanner import FileEntry
from disk_mirror.differ import diff, DiffResult

def test_new_file_is_copied():
    master = {"a.raw": FileEntry(10, 100.0)}
    copy = {}
    r = diff(master, copy, Path("/m"), Path("/c"))
    assert r == DiffResult(to_copy=["a.raw"], to_delete=[])

def test_identical_file_skipped():
    master = {"a.raw": FileEntry(10, 100.0)}
    copy = {"a.raw": FileEntry(10, 100.5)}  # within tolerance
    r = diff(master, copy, Path("/m"), Path("/c"))
    assert r == DiffResult(to_copy=[], to_delete=[])

def test_size_change_copies():
    master = {"a.raw": FileEntry(11, 100.0)}
    copy = {"a.raw": FileEntry(10, 100.0)}
    r = diff(master, copy, Path("/m"), Path("/c"))
    assert r.to_copy == ["a.raw"]

def test_mtime_change_beyond_tolerance_copies():
    master = {"a.raw": FileEntry(10, 200.0)}
    copy = {"a.raw": FileEntry(10, 100.0)}
    r = diff(master, copy, Path("/m"), Path("/c"))
    assert r.to_copy == ["a.raw"]

def test_orphan_on_copy_is_deleted():
    master = {}
    copy = {"old.raw": FileEntry(10, 100.0)}
    r = diff(master, copy, Path("/m"), Path("/c"))
    assert r.to_delete == ["old.raw"]

def test_verify_detects_content_diff_with_equal_meta(tmp_path):
    m = tmp_path / "m"; c = tmp_path / "c"
    (m).mkdir(); (c).mkdir()
    (m / "a.raw").write_text("AAAA")
    (c / "a.raw").write_text("BBBB")  # same size, set same mtime below
    import os
    os.utime(c / "a.raw", (100.0, 100.0)); os.utime(m / "a.raw", (100.0, 100.0))
    master = {"a.raw": FileEntry(4, 100.0)}
    copy = {"a.raw": FileEntry(4, 100.0)}
    r = diff(master, copy, m, c, verify=True)
    assert r.to_copy == ["a.raw"]
