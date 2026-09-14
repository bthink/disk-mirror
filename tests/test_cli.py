# tests/test_cli.py
import os
from datetime import datetime
from io import StringIO
from pathlib import Path
from rich.console import Console
from disk_mirror.config import Pair
from disk_mirror.reporter import Reporter
from disk_mirror.cli import sync_pair

def _reporter():
    return Reporter(console=Console(file=StringIO(), width=100))

def _pair(tmp_path):
    m = tmp_path / "m"; c = tmp_path / "c"
    m.mkdir(); c.mkdir()
    return Pair(name="T", master=m, copy=c), m, c

def test_sync_copies_new_files(tmp_path):
    pair, m, c = _pair(tmp_path)
    (m / "a.raw").write_text("data")
    res = sync_pair(pair, dry_run=False, verify=False, reporter=_reporter(),
                    confirm=lambda paths: True, now=datetime(2026, 8, 17, 14, 32))
    assert (c / "a.raw").read_text() == "data"
    assert res.copied == 1 and res.deleted == 0 and res.errors == []
    assert (c / "BACKUP_INFO.txt").exists()

def test_sync_dry_run_touches_nothing(tmp_path):
    pair, m, c = _pair(tmp_path)
    (m / "a.raw").write_text("data")
    res = sync_pair(pair, dry_run=True, verify=False, reporter=_reporter(),
                    confirm=lambda paths: True, now=datetime(2026, 8, 17, 14, 32))
    assert not (c / "a.raw").exists()
    assert not (c / "BACKUP_INFO.txt").exists()
    assert res.copied == 1  # planned count

def test_sync_dry_run_list_folders(tmp_path):
    pair, m, c = _pair(tmp_path)
    (m / "sub_a").mkdir()
    (m / "sub_a" / "a.raw").write_text("data")
    (m / "sub_b").mkdir()
    (m / "sub_b" / "b.raw").write_text("data")
    console = Console(file=StringIO(), width=200)
    sync_pair(pair, dry_run=True, verify=False, list_folders=True, reporter=Reporter(console=console),
               confirm=lambda paths: True, now=datetime(2026, 8, 17, 14, 32))
    out = console.file.getvalue()
    assert "sub_a" in out and "sub_b" in out
    assert "różne foldery (2)" in out

def test_sync_delete_requires_confirm_yes(tmp_path):
    pair, m, c = _pair(tmp_path)
    (c / "old.raw").write_text("x")
    res = sync_pair(pair, dry_run=False, verify=False, reporter=_reporter(),
                    confirm=lambda paths: False, now=datetime(2026, 8, 17, 14, 32))
    assert (c / "old.raw").exists()  # declined
    assert res.deleted == 0

def test_sync_delete_confirmed(tmp_path):
    pair, m, c = _pair(tmp_path)
    (c / "old.raw").write_text("x")
    res = sync_pair(pair, dry_run=False, verify=False, reporter=_reporter(),
                    confirm=lambda paths: True, now=datetime(2026, 8, 17, 14, 32))
    assert not (c / "old.raw").exists()
    assert res.deleted == 1

def test_sync_skips_when_master_missing(tmp_path):
    m = tmp_path / "nope"; c = tmp_path / "c"; c.mkdir()
    pair = Pair(name="T", master=m, copy=c)
    res = sync_pair(pair, dry_run=False, verify=False, reporter=_reporter(),
                    confirm=lambda paths: True, now=datetime(2026, 8, 17, 14, 32))
    assert res.errors and res.copied == 0 and res.deleted == 0

def test_sync_skips_pair_and_no_delete_when_master_scan_fails(tmp_path):
    pair, m, c = _pair(tmp_path)
    locked = m / "locked"
    locked.mkdir()
    (locked / "b.raw").write_text("x")
    (c / "orphan.raw").write_text("should not be deleted")
    os.chmod(locked, 0o000)
    try:
        res = sync_pair(pair, dry_run=False, verify=False, reporter=_reporter(),
                        confirm=lambda paths: True, now=datetime(2026, 8, 17, 14, 32))
    finally:
        os.chmod(locked, 0o755)
    assert res.errors
    assert res.deleted == 0
    assert (c / "orphan.raw").exists()
