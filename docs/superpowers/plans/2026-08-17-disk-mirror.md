# disk-mirror Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** CLI tool that mirrors photo directories from master HDD to copy HDD, one-way, with confirmed deletions and live terminal progress.

**Architecture:** Small single-responsibility modules (config, scanner, differ, executor, reporter, backup_info) orchestrated by a `cli` module. Diff is computed live from filesystem scans (no persisted state). Copy via `shutil.copy2`; deletions on copy require interactive confirmation.

**Tech Stack:** Python 3.11+, `rich` (progress/UI), stdlib (`tomllib`, `pathlib`, `shutil`, `hashlib`, `argparse`), `pytest`, managed with `uv`.

## Global Constraints

- Python 3.11+ (uses stdlib `tomllib`).
- Only dependency beyond stdlib: `rich`. Dev: `pytest`.
- Direction is strictly master → copy. Never write to master.
- A DELETE on copy is only ever derived from a fully successful master scan. If master scan fails, skip the whole pair (no deletions).
- Comparison is path-based (size + mtime, tolerance 2s); `--verify` adds SHA256.
- All code, comments, identifiers in English.
- Package manager: `uv`.

---

### Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`
- Create: `src/disk_mirror/__init__.py`
- Create: `config.example.toml`
- Create: `tests/__init__.py`

**Interfaces:**
- Consumes: nothing.
- Produces: installable package `disk_mirror`, runnable `pytest`.

- [ ] **Step 1: Create `pyproject.toml`**

```toml
[project]
name = "disk-mirror"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["rich>=13"]

[project.optional-dependencies]
dev = ["pytest>=8"]

[project.scripts]
disk-mirror = "disk_mirror.cli:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/disk_mirror"]
```

- [ ] **Step 2: Create empty package + test init**

```python
# src/disk_mirror/__init__.py
"""disk-mirror: one-way master -> copy directory mirror."""
```

```python
# tests/__init__.py
```

- [ ] **Step 3: Create `config.example.toml`**

```toml
[[pair]]
name   = "Foto"
master = "/Volumes/bf_m1/Foto"
copy   = "/Volumes/bf_zdj1_c/Foto"
```

- [ ] **Step 4: Sync env and verify pytest runs**

Run: `uv sync --extra dev && uv run pytest -q`
Expected: pytest runs, "no tests ran" (exit 5) or 0 collected. No import errors.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml src/disk_mirror/__init__.py config.example.toml tests/__init__.py
git commit -m "chore: scaffold disk-mirror package"
```

---

### Task 2: Config loader

**Files:**
- Create: `src/disk_mirror/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `@dataclass(frozen=True) Pair: name: str; master: Path; copy: Path`
  - `load_config(path: Path) -> list[Pair]` — parses TOML `[[pair]]` array. Raises `ValueError` on missing keys or empty file.

- [ ] **Step 1: Write failing test**

```python
# tests/test_config.py
from pathlib import Path
import pytest
from disk_mirror.config import load_config, Pair

def test_load_config_parses_pairs(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        '[[pair]]\n'
        'name = "Foto"\n'
        'master = "/m/Foto"\n'
        'copy = "/c/Foto"\n'
    )
    pairs = load_config(cfg)
    assert pairs == [Pair(name="Foto", master=Path("/m/Foto"), copy=Path("/c/Foto"))]

def test_load_config_missing_key_raises(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('[[pair]]\nname = "X"\nmaster = "/m"\n')
    with pytest.raises(ValueError):
        load_config(cfg)

def test_load_config_empty_raises(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text("")
    with pytest.raises(ValueError):
        load_config(cfg)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_config.py -v`
Expected: FAIL with ImportError (no module `config`).

- [ ] **Step 3: Write implementation**

```python
# src/disk_mirror/config.py
from __future__ import annotations
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Pair:
    name: str
    master: Path
    copy: Path


def load_config(path: Path) -> list[Pair]:
    with path.open("rb") as f:
        data = tomllib.load(f)
    raw_pairs = data.get("pair", [])
    if not raw_pairs:
        raise ValueError(f"No [[pair]] entries in {path}")
    pairs: list[Pair] = []
    for i, p in enumerate(raw_pairs):
        try:
            pairs.append(Pair(name=p["name"], master=Path(p["master"]), copy=Path(p["copy"])))
        except KeyError as e:
            raise ValueError(f"pair[{i}] missing key {e}") from e
    return pairs
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_config.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add src/disk_mirror/config.py tests/test_config.py
git commit -m "feat: config loader for master/copy pairs"
```

---

### Task 3: Scanner

**Files:**
- Create: `src/disk_mirror/scanner.py`
- Test: `tests/test_scanner.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `@dataclass(frozen=True) FileEntry: size: int; mtime: float`
  - `scan_tree(root: Path) -> dict[str, FileEntry]` — keys are POSIX relative paths from `root`, files only (no dirs). Skips symlinks. Skips the `BACKUP_INFO.txt` marker at root.

- [ ] **Step 1: Write failing test**

```python
# tests/test_scanner.py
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_scanner.py -v`
Expected: FAIL with ImportError.

- [ ] **Step 3: Write implementation**

```python
# src/disk_mirror/scanner.py
from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path

BACKUP_INFO_NAME = "BACKUP_INFO.txt"


@dataclass(frozen=True)
class FileEntry:
    size: int
    mtime: float


def scan_tree(root: Path) -> dict[str, FileEntry]:
    index: dict[str, FileEntry] = {}
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        for name in filenames:
            full = Path(dirpath) / name
            if full.is_symlink():
                continue
            rel = full.relative_to(root).as_posix()
            if rel == BACKUP_INFO_NAME:
                continue
            st = full.stat()
            index[rel] = FileEntry(size=st.st_size, mtime=st.st_mtime)
    return index
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_scanner.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add src/disk_mirror/scanner.py tests/test_scanner.py
git commit -m "feat: filesystem scanner producing relpath index"
```

---

### Task 4: Differ

**Files:**
- Create: `src/disk_mirror/differ.py`
- Test: `tests/test_differ.py`

**Interfaces:**
- Consumes: `FileEntry` from `disk_mirror.scanner`.
- Produces:
  - `@dataclass(frozen=True) DiffResult: to_copy: list[str]; to_delete: list[str]` (both sorted).
  - `MTIME_TOLERANCE: float = 2.0`
  - `sha256_file(path: Path) -> str`
  - `diff(master: dict[str, FileEntry], copy: dict[str, FileEntry], master_root: Path, copy_root: Path, verify: bool = False) -> DiffResult`

- [ ] **Step 1: Write failing test**

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_differ.py -v`
Expected: FAIL with ImportError.

- [ ] **Step 3: Write implementation**

```python
# src/disk_mirror/differ.py
from __future__ import annotations
import hashlib
from dataclasses import dataclass
from pathlib import Path

from disk_mirror.scanner import FileEntry

MTIME_TOLERANCE: float = 2.0


@dataclass(frozen=True)
class DiffResult:
    to_copy: list[str]
    to_delete: list[str]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _meta_equal(a: FileEntry, b: FileEntry) -> bool:
    return a.size == b.size and abs(a.mtime - b.mtime) <= MTIME_TOLERANCE


def diff(
    master: dict[str, FileEntry],
    copy: dict[str, FileEntry],
    master_root: Path,
    copy_root: Path,
    verify: bool = False,
) -> DiffResult:
    to_copy: list[str] = []
    for rel, m_entry in master.items():
        c_entry = copy.get(rel)
        if c_entry is None or not _meta_equal(m_entry, c_entry):
            to_copy.append(rel)
        elif verify and sha256_file(master_root / rel) != sha256_file(copy_root / rel):
            to_copy.append(rel)
    to_delete = [rel for rel in copy if rel not in master]
    return DiffResult(to_copy=sorted(to_copy), to_delete=sorted(to_delete))
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_differ.py -v`
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add src/disk_mirror/differ.py tests/test_differ.py
git commit -m "feat: differ with size/mtime and optional sha256 verify"
```

---

### Task 5: Executor

**Files:**
- Create: `src/disk_mirror/executor.py`
- Test: `tests/test_executor.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `copy_file(master_root: Path, copy_root: Path, relpath: str) -> None` — copies via `shutil.copy2` (preserves mtime), creating parent dirs on copy side.
  - `delete_file(copy_root: Path, relpath: str) -> None` — removes file; prunes now-empty parent dirs up to (not including) `copy_root`.

- [ ] **Step 1: Write failing test**

```python
# tests/test_executor.py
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_executor.py -v`
Expected: FAIL with ImportError.

- [ ] **Step 3: Write implementation**

```python
# src/disk_mirror/executor.py
from __future__ import annotations
import shutil
from pathlib import Path


def copy_file(master_root: Path, copy_root: Path, relpath: str) -> None:
    src = master_root / relpath
    dst = copy_root / relpath
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def delete_file(copy_root: Path, relpath: str) -> None:
    target = copy_root / relpath
    target.unlink(missing_ok=True)
    parent = target.parent
    while parent != copy_root and parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_executor.py -v`
Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add src/disk_mirror/executor.py tests/test_executor.py
git commit -m "feat: executor copy and delete with dir pruning"
```

---

### Task 6: Backup info writer + human size

**Files:**
- Create: `src/disk_mirror/backup_info.py`
- Test: `tests/test_backup_info.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `human_size(num_bytes: int) -> str` — e.g. `1536 -> "1.5 KB"`, binary units, up to TB.
  - `@dataclass BackupInfo: source: str; files_copied: int; files_deleted: int; total_files: int; total_bytes: int; last_verify: str; errors: int`
  - `write_backup_info(copy_root: Path, info: BackupInfo, when: datetime) -> None` — writes `BACKUP_INFO.txt` at `copy_root`.

- [ ] **Step 1: Write failing test**

```python
# tests/test_backup_info.py
from datetime import datetime
from pathlib import Path
from disk_mirror.backup_info import human_size, write_backup_info, BackupInfo

def test_human_size():
    assert human_size(0) == "0 B"
    assert human_size(1536) == "1.5 KB"
    assert human_size(1024 ** 4) == "1.0 TB"

def test_write_backup_info(tmp_path):
    info = BackupInfo(
        source="/Volumes/bf_m1/Foto", files_copied=128, files_deleted=0,
        total_files=45210, total_bytes=1024 ** 4 * 2, last_verify="never", errors=0,
    )
    write_backup_info(tmp_path, info, datetime(2026, 8, 17, 14, 32))
    text = (tmp_path / "BACKUP_INFO.txt").read_text()
    assert "Last backup:   2026-08-17 14:32" in text
    assert "/Volumes/bf_m1/Foto" in text
    assert "Files copied:  128" in text
    assert "2.0 TB" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_backup_info.py -v`
Expected: FAIL with ImportError.

- [ ] **Step 3: Write implementation**

```python
# src/disk_mirror/backup_info.py
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

BACKUP_INFO_NAME = "BACKUP_INFO.txt"


@dataclass
class BackupInfo:
    source: str
    files_copied: int
    files_deleted: int
    total_files: int
    total_bytes: int
    last_verify: str
    errors: int


def human_size(num_bytes: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    size = float(num_bytes)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


def write_backup_info(copy_root: Path, info: BackupInfo, when: datetime) -> None:
    lines = [
        f"Last backup:   {when:%Y-%m-%d %H:%M}",
        f"Source:        {info.source}",
        f"Files copied:  {info.files_copied}",
        f"Files deleted: {info.files_deleted}",
        f"Total files:   {info.total_files}",
        f"Total size:    {human_size(info.total_bytes)}",
        f"Last verify:   {info.last_verify}",
        f"Errors:        {info.errors}",
        "",
    ]
    (copy_root / BACKUP_INFO_NAME).write_text("\n".join(lines))
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_backup_info.py -v`
Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add src/disk_mirror/backup_info.py tests/test_backup_info.py
git commit -m "feat: BACKUP_INFO.txt writer and human size formatter"
```

---

### Task 7: Reporter (rich progress wrapper)

**Files:**
- Create: `src/disk_mirror/reporter.py`
- Test: `tests/test_reporter.py`

**Interfaces:**
- Consumes: `human_size` from `disk_mirror.backup_info`.
- Produces:
  - `class Reporter` with methods:
    - `pair_start(name: str, index: int, total: int) -> None`
    - `file_progress(current: int, total: int, remaining_bytes: int) -> None`
    - `info(msg: str) -> None`
    - `summary(copied: int, deleted: int, errors: int) -> None`
  - Uses `rich.console.Console`. Console is injectable via constructor `Reporter(console: Console | None = None)` for testing with `Console(file=StringIO)`.

Rich live rendering is not unit-tested for layout; only that methods run and emit text to the injected console.

- [ ] **Step 1: Write failing test**

```python
# tests/test_reporter.py
from io import StringIO
from rich.console import Console
from disk_mirror.reporter import Reporter

def _make():
    buf = StringIO()
    return Reporter(console=Console(file=buf, width=100)), buf

def test_pair_start_emits_name():
    r, buf = _make()
    r.pair_start("Foto", 1, 3)
    assert "Foto" in buf.getvalue()
    assert "1/3" in buf.getvalue()

def test_summary_emits_counts():
    r, buf = _make()
    r.summary(copied=5, deleted=2, errors=0)
    out = buf.getvalue()
    assert "5" in out and "2" in out
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_reporter.py -v`
Expected: FAIL with ImportError.

- [ ] **Step 3: Write implementation**

```python
# src/disk_mirror/reporter.py
from __future__ import annotations

from rich.console import Console

from disk_mirror.backup_info import human_size


class Reporter:
    def __init__(self, console: Console | None = None) -> None:
        self.console = console or Console()

    def pair_start(self, name: str, index: int, total: int) -> None:
        self.console.print(f"[bold cyan]== {name} ==[/] (katalog {index}/{total})")

    def file_progress(self, current: int, total: int, remaining_bytes: int) -> None:
        self.console.print(
            f"  pliki {current}/{total}  |  zostało {human_size(remaining_bytes)}",
            end="\r",
        )

    def info(self, msg: str) -> None:
        self.console.print(msg)

    def summary(self, copied: int, deleted: int, errors: int) -> None:
        self.console.print(
            f"[bold]Podsumowanie:[/] skopiowano {copied}, skasowano {deleted}, błędy {errors}"
        )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_reporter.py -v`
Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add src/disk_mirror/reporter.py tests/test_reporter.py
git commit -m "feat: rich-based terminal reporter"
```

---

### Task 8: CLI orchestration

**Files:**
- Create: `src/disk_mirror/cli.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `load_config`/`Pair`, `scan_tree`, `diff`, `copy_file`/`delete_file`, `Reporter`, `write_backup_info`/`BackupInfo`, `human_size`.
- Produces:
  - `@dataclass PairResult: copied: int; deleted: int; errors: list[str]`
  - `sync_pair(pair: Pair, *, dry_run: bool, verify: bool, reporter: Reporter, confirm: Callable[[list[str]], bool], now: datetime) -> PairResult` — scans, diffs, copies, confirms+deletes, writes BACKUP_INFO (unless dry_run). Skips pair (returns error) if master or copy path missing.
  - `main(argv: list[str] | None = None) -> int` — argparse (`--dry-run`, `--verify`, `--pair`, `--config`), default confirm = interactive `input()` prompt. Returns exit code (0 ok, 1 if any errors).

- [ ] **Step 1: Write failing test**

```python
# tests/test_cli.py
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_cli.py -v`
Expected: FAIL with ImportError.

- [ ] **Step 3: Write implementation**

```python
# src/disk_mirror/cli.py
from __future__ import annotations
import argparse
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from disk_mirror.backup_info import BackupInfo, write_backup_info
from disk_mirror.config import Pair, load_config
from disk_mirror.differ import diff
from disk_mirror.executor import copy_file, delete_file
from disk_mirror.reporter import Reporter
from disk_mirror.scanner import scan_tree

ConfirmFn = Callable[[list[str]], bool]


@dataclass
class PairResult:
    copied: int = 0
    deleted: int = 0
    errors: list[str] = field(default_factory=list)


def sync_pair(
    pair: Pair,
    *,
    dry_run: bool,
    verify: bool,
    reporter: Reporter,
    confirm: ConfirmFn,
    now: datetime,
) -> PairResult:
    result = PairResult()
    if not pair.master.is_dir():
        result.errors.append(f"{pair.name}: master niedostępny: {pair.master}")
        return result
    if not pair.copy.is_dir():
        result.errors.append(f"{pair.name}: copy niedostępny: {pair.copy}")
        return result

    master_index = scan_tree(pair.master)
    copy_index = scan_tree(pair.copy)
    plan = diff(master_index, copy_index, pair.master, pair.copy, verify=verify)

    total = len(plan.to_copy)
    remaining = sum(master_index[r].size for r in plan.to_copy)
    reporter.info(f"  do skopiowania: {total} plików, do usunięcia: {len(plan.to_delete)}")

    if dry_run:
        result.copied = total
        result.deleted = len(plan.to_delete)
        return result

    for i, rel in enumerate(plan.to_copy, start=1):
        try:
            copy_file(pair.master, pair.copy, rel)
            result.copied += 1
        except OSError as e:
            result.errors.append(f"copy {rel}: {e}")
        remaining -= master_index[rel].size
        reporter.file_progress(i, total, max(remaining, 0))

    if plan.to_delete and confirm(plan.to_delete):
        for rel in plan.to_delete:
            try:
                delete_file(pair.copy, rel)
                result.deleted += 1
            except OSError as e:
                result.errors.append(f"delete {rel}: {e}")

    info = BackupInfo(
        source=str(pair.master),
        files_copied=result.copied,
        files_deleted=result.deleted,
        total_files=len(master_index),
        total_bytes=sum(e.size for e in master_index.values()),
        last_verify=f"{now:%Y-%m-%d} (SHA256 OK)" if verify else "never",
        errors=len(result.errors),
    )
    write_backup_info(pair.copy, info, now)
    return result


def _interactive_confirm(paths: list[str]) -> bool:
    print(f"\nDo usunięcia z copy ({len(paths)}):")
    for p in paths[:50]:
        print(f"  - {p}")
    if len(paths) > 50:
        print(f"  ... i {len(paths) - 50} więcej")
    return input("Usunąć te pliki? [t/N] ").strip().lower() in ("t", "tak", "y", "yes")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="disk-mirror", description="Mirror master -> copy.")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--pair", type=str, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)

    reporter = Reporter()
    pairs = load_config(args.config)
    if args.pair:
        pairs = [p for p in pairs if p.name == args.pair]
        if not pairs:
            reporter.info(f"Brak pary o nazwie {args.pair}")
            return 1

    now = datetime.now()
    total_copied = total_deleted = 0
    all_errors: list[str] = []
    for i, pair in enumerate(pairs, start=1):
        reporter.pair_start(pair.name, i, len(pairs))
        res = sync_pair(
            pair, dry_run=args.dry_run, verify=args.verify,
            reporter=reporter, confirm=_interactive_confirm, now=now,
        )
        total_copied += res.copied
        total_deleted += res.deleted
        all_errors.extend(res.errors)

    reporter.summary(total_copied, total_deleted, len(all_errors))
    for e in all_errors:
        reporter.info(f"[red]ERROR[/] {e}")
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_cli.py -v`
Expected: 5 passed.

- [ ] **Step 5: Full suite + commit**

Run: `uv run pytest -q`
Expected: all pass.

```bash
git add src/disk_mirror/cli.py tests/test_cli.py
git commit -m "feat: CLI orchestration for disk-mirror"
```

---

### Task 9: README quickstart

**Files:**
- Create: `README.md`

**Interfaces:** none.

- [ ] **Step 1: Write README**

```markdown
# disk-mirror

One-way mirror of photo directories from master HDD to copy HDD.

## Setup

    uv sync
    cp config.example.toml config.toml   # edit paths

## Usage

    uv run disk-mirror --dry-run     # preview
    uv run disk-mirror               # copy + confirm deletions
    uv run disk-mirror --verify      # add SHA256 integrity check
    uv run disk-mirror --pair Foto   # only one configured pair

Deletions on copy always require interactive confirmation.
Each copy directory gets a `BACKUP_INFO.txt` with the last backup summary.
```

- [ ] **Step 2: Commit**

```bash
git add README.md
git commit -m "docs: add disk-mirror README"
```

---

## Self-Review

**Spec coverage:**
- Direction master→copy, no writes to master → Tasks 5/8. ✓
- Multiple pairs via TOML → Tasks 2/8. ✓
- Mirror with confirmed deletion → Task 8 (`confirm`). ✓
- Size+mtime default, `--verify` SHA256 → Task 4. ✓
- Live terminal progress (dir index, current dir, files remaining, bytes remaining) → Tasks 7/8. ✓
- BACKUP_INFO.txt on copy root → Tasks 6/8. ✓
- Flags `--dry-run/--verify/--pair/--config` → Task 8. ✓
- Error handling per-file, skip pair on missing master, exit≠0 on errors → Task 8. ✓
- No JSON state, no move detection → honored (nothing persisted, path-based diff). ✓
- Tests for all cases from spec → Tasks 2-8. ✓

**Placeholder scan:** none.

**Type consistency:** `FileEntry`, `DiffResult`, `Pair`, `BackupInfo`, `PairResult`, `Reporter` methods, `sync_pair` signature consistent across tasks. `BACKUP_INFO_NAME` defined in both `scanner` and `backup_info` (independent constants, intentional; scanner skips the marker, writer creates it).
