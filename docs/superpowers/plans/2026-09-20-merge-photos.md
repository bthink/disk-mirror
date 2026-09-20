# Merge Photos (SD Card Dedup) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `merge_photos.py`, a standalone script that merges `.ARW` files from 4 SD-card folders into one output folder, deduplicated by exact EXIF `DateTimeOriginal` (not filename), renumbered sequentially in chronological order.

**Architecture:** Single-file script at project root (same pattern as existing `compare.py`), not integrated into the `disk-mirror` package. Pure functions (EXIF JSON parsing, dedup grouping) are unit tested with pytest since the project already has pytest infra and these are cheap/high-value to test. The exiftool subprocess call and file-copy I/O are thin glue, verified manually against real card folders per the spec (`docs/superpowers/specs/2026-09-20-merge-photos-design.md`).

**Tech Stack:** Python 3.11+ stdlib (`argparse`, `subprocess`, `json`, `shutil`, `csv`, `pathlib`, `dataclasses`), external `exiftool` binary (already installed via `brew install exiftool`).

## Global Constraints

- Only `.ARW` files are in scope (case-insensitive extension match).
- Exact `DateTimeOriginal` string match for dedup — no tolerance window.
- Dedup tie-break: largest file size wins; equal size → earliest input dir in CLI arg order wins.
- Files with no `DateTimeOriginal` are skipped (not copied), logged as warnings, script continues.
- Copy only — never move or delete source files.
- Fail immediately (before any copy) if: `exiftool` not found on PATH, or any input dir is missing/not a directory.
- Ask `[t/N]` confirmation (Polish prompt, same convention as `src/disk_mirror/cli.py:112-118`) before writing any files, and again if the output dir already contains files.
- Output filenames: `IMG_0001.ARW`, `IMG_0002.ARW`, ... zero-padded to 4 digits, chronological order.
- Write `merge_log.csv` into the output dir: columns `source_path,dest_name,timestamp,size`.
- No automated tests for the exiftool-subprocess/file-copy glue (per spec, one-off operational script) — pure logic (parsing, dedup) gets pytest tests using the project's existing `uv run pytest` setup.

---

### Task 1: `Candidate` dataclass + EXIF JSON parsing

**Files:**
- Create: `merge_photos.py`
- Test: `tests/test_merge_photos.py`

**Interfaces:**
- Produces: `Candidate` dataclass with fields `path: Path`, `size: int`, `timestamp: str | None`, `source_index: int`.
- Produces: `parse_exif_json(raw: list[dict], source_index: int) -> list[tuple[Path, str | None]]` — pure function, no I/O. Extracts `(Path(entry["SourceFile"]), entry.get("DateTimeOriginal"))` for each entry in the `exiftool -j` JSON array.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_merge_photos.py
from pathlib import Path

from merge_photos import parse_exif_json


def test_parse_exif_json_extracts_path_and_timestamp():
    raw = [
        {"SourceFile": "/cards/a/IMG_0001.ARW", "DateTimeOriginal": "2026:08:17 10:00:00"},
    ]
    result = parse_exif_json(raw, source_index=0)
    assert result == [(Path("/cards/a/IMG_0001.ARW"), "2026:08:17 10:00:00")]


def test_parse_exif_json_missing_timestamp_is_none():
    raw = [{"SourceFile": "/cards/a/IMG_0002.ARW"}]
    result = parse_exif_json(raw, source_index=0)
    assert result == [(Path("/cards/a/IMG_0002.ARW"), None)]


def test_parse_exif_json_empty_list():
    assert parse_exif_json([], source_index=0) == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'merge_photos'` (or `ImportError`)

- [ ] **Step 3: Write minimal implementation**

```python
#!/usr/bin/env python3
"""Merge .ARW photos from 4 SD-card folders into one, deduped by EXIF
DateTimeOriginal (not filename), renamed sequentially by capture time.

Usage:
  python3 merge_photos.py <in_dir1> <in_dir2> <in_dir3> <in_dir4> <out_dir>
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class Candidate:
    path: Path
    size: int
    timestamp: str | None
    source_index: int


def parse_exif_json(raw: list[dict], source_index: int) -> list[tuple[Path, str | None]]:
    return [(Path(entry["SourceFile"]), entry.get("DateTimeOriginal")) for entry in raw]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Commit**

```bash
git add merge_photos.py tests/test_merge_photos.py
git commit -m "feat: add Candidate model and EXIF JSON parsing for merge-photos script"
```

---

### Task 2: Dedup grouping logic

**Files:**
- Modify: `merge_photos.py`
- Test: `tests/test_merge_photos.py`

**Interfaces:**
- Consumes: `Candidate` from Task 1 (`path`, `size`, `timestamp`, `source_index`).
- Produces: `DedupeResult` dataclass with fields `kept: list[Candidate]` (sorted by `timestamp` ascending), `duplicates_skipped: list[Candidate]`, `no_exif: list[Candidate]`.
- Produces: `dedupe_candidates(candidates: list[Candidate]) -> DedupeResult`.

- [ ] **Step 1: Write the failing tests**

```python
# append to tests/test_merge_photos.py
from merge_photos import Candidate, dedupe_candidates


def test_dedupe_keeps_largest_on_timestamp_collision():
    a = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    b = Candidate(Path("/b/1.ARW"), size=200, timestamp="2026:08:17 10:00:00", source_index=1)
    result = dedupe_candidates([a, b])
    assert result.kept == [b]
    assert result.duplicates_skipped == [a]


def test_dedupe_tie_break_prefers_earlier_source_index():
    a = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    b = Candidate(Path("/b/1.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=1)
    result = dedupe_candidates([a, b])
    assert result.kept == [a]
    assert result.duplicates_skipped == [b]


def test_dedupe_separates_no_exif_candidates():
    a = Candidate(Path("/a/1.ARW"), size=100, timestamp=None, source_index=0)
    result = dedupe_candidates([a])
    assert result.kept == []
    assert result.no_exif == [a]
    assert result.duplicates_skipped == []


def test_dedupe_sorts_kept_by_timestamp_ascending():
    early = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 09:00:00", source_index=0)
    late = Candidate(Path("/a/2.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    result = dedupe_candidates([late, early])
    assert result.kept == [early, late]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: FAIL with `ImportError: cannot import name 'dedupe_candidates'`

- [ ] **Step 3: Write minimal implementation**

```python
# add to merge_photos.py, below Candidate/parse_exif_json


@dataclass
class DedupeResult:
    kept: list[Candidate]
    duplicates_skipped: list[Candidate]
    no_exif: list[Candidate]


def dedupe_candidates(candidates: list[Candidate]) -> DedupeResult:
    no_exif = [c for c in candidates if c.timestamp is None]
    timed = [c for c in candidates if c.timestamp is not None]

    groups: dict[str, list[Candidate]] = {}
    for c in timed:
        groups.setdefault(c.timestamp, []).append(c)

    kept: list[Candidate] = []
    duplicates_skipped: list[Candidate] = []
    for group in groups.values():
        group.sort(key=lambda c: (-c.size, c.source_index))
        kept.append(group[0])
        duplicates_skipped.extend(group[1:])

    kept.sort(key=lambda c: c.timestamp)
    return DedupeResult(kept=kept, duplicates_skipped=duplicates_skipped, no_exif=no_exif)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: PASS (7 tests total)

- [ ] **Step 5: Commit**

```bash
git add merge_photos.py tests/test_merge_photos.py
git commit -m "feat: add dedup-by-timestamp grouping logic to merge-photos script"
```

---

### Task 3: Scan directories via exiftool (subprocess glue)

**Files:**
- Modify: `merge_photos.py`

**Interfaces:**
- Consumes: `Candidate` from Task 1, `parse_exif_json` from Task 1.
- Produces: `scan_dir(dir_path: Path, source_index: int) -> list[Candidate]`.
- Produces: `class ExiftoolNotFoundError(Exception)`.
- Produces: `check_exiftool_available() -> None` (raises `ExiftoolNotFoundError` if `exiftool` not on PATH).

No automated test for this task (subprocess + real filesystem I/O) — verified manually in Step 3 below against the actual SD card folders, per spec.

- [ ] **Step 1: Write the implementation**

```python
# add to merge_photos.py
import json
import shutil
import subprocess


class ExiftoolNotFoundError(Exception):
    pass


def check_exiftool_available() -> None:
    if shutil.which("exiftool") is None:
        raise ExiftoolNotFoundError(
            "exiftool nie znaleziony w PATH. Zainstaluj: brew install exiftool"
        )


def scan_dir(dir_path: Path, source_index: int) -> list[Candidate]:
    proc = subprocess.run(
        ["exiftool", "-j", "-r", "-DateTimeOriginal", "-ext", "ARW", str(dir_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    raw = json.loads(proc.stdout) if proc.stdout.strip() else []
    entries = parse_exif_json(raw, source_index)
    return [
        Candidate(path=path, size=path.stat().st_size, timestamp=ts, source_index=source_index)
        for path, ts in entries
    ]
```

- [ ] **Step 2: Manually verify against one real card folder**

Run:
```bash
uv run python3 -c "
from pathlib import Path
from merge_photos import scan_dir
c = scan_dir(Path('/Volumes/Untitled/DCIM/101MSDCF'), source_index=0)
print(len(c), c[0])
"
```
Expected: prints a count matching `ls /Volumes/Untitled/DCIM/101MSDCF | wc -l` (152, per the earlier scan) and a `Candidate(...)` with a real `.ARW` path, non-zero `size`, and a `DateTimeOriginal`-shaped `timestamp` string like `"2026:08:17 10:00:00"`.

- [ ] **Step 3: Commit**

```bash
git add merge_photos.py
git commit -m "feat: add exiftool-backed directory scan to merge-photos script"
```

---

### Task 4: CLI, confirmation, copy/rename, audit log

**Files:**
- Modify: `merge_photos.py`

**Interfaces:**
- Consumes: `scan_dir`, `check_exiftool_available`, `ExiftoolNotFoundError` from Task 3; `dedupe_candidates`, `DedupeResult` from Task 2; `Candidate` from Task 1.
- Produces: `confirm(prompt: str) -> bool`.
- Produces: `copy_and_rename(kept: list[Candidate], out_dir: Path) -> list[tuple[Candidate, Exception]]` (returns list of failures; empty list = all copied).
- Produces: `main(argv: list[str] | None = None) -> int`.

No automated test for this task (interactive confirm, real file copy, `sys.exit`) — verified manually end-to-end in Step 3.

- [ ] **Step 1: Write the implementation**

```python
# add to merge_photos.py
import argparse
import csv
import sys


def confirm(prompt: str) -> bool:
    return input(f"{prompt} [t/N] ").strip().lower() in ("t", "tak", "y", "yes")


def copy_and_rename(kept: list[Candidate], out_dir: Path) -> list[tuple[Candidate, Exception]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    failures: list[tuple[Candidate, Exception]] = []
    log_rows: list[tuple[str, str, str, int]] = []

    for i, c in enumerate(kept, start=1):
        dest_name = f"IMG_{i:04d}.ARW"
        dest_path = out_dir / dest_name
        try:
            shutil.copy2(c.path, dest_path)
        except OSError as exc:
            failures.append((c, exc))
            continue
        log_rows.append((str(c.path), dest_name, c.timestamp or "", c.size))

    with (out_dir / "merge_log.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["source_path", "dest_name", "timestamp", "size"])
        writer.writerows(log_rows)

    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="merge_photos",
        description="Merge .ARW photos from 4 SD-card folders, dedup by EXIF timestamp.",
    )
    parser.add_argument("in_dirs", type=Path, nargs=4, help="4 input directories, priority order for dedup tie-break")
    parser.add_argument("out_dir", type=Path)
    args = parser.parse_args(argv)

    try:
        check_exiftool_available()
    except ExiftoolNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    for d in args.in_dirs:
        if not d.is_dir():
            print(f"Brak folderu wejsciowego: {d}", file=sys.stderr)
            return 1

    all_candidates: list[Candidate] = []
    for i, d in enumerate(args.in_dirs):
        all_candidates.extend(scan_dir(d, source_index=i))

    result = dedupe_candidates(all_candidates)

    print(f"Znaleziono: {len(all_candidates)}")
    print(f"Bez EXIF (pominiete): {len(result.no_exif)}")
    for c in result.no_exif:
        print(f"  ! {c.path}")
    print(f"Duplikaty (pominiete): {len(result.duplicates_skipped)}")
    print(f"Do skopiowania: {len(result.kept)}")

    if not result.kept:
        print("Brak plikow do skopiowania.")
        return 0

    if not confirm(f"Skopiowac {len(result.kept)} plikow do {args.out_dir}?"):
        print("Przerwano.")
        return 0

    if args.out_dir.is_dir() and any(args.out_dir.iterdir()):
        if not confirm(f"Folder docelowy {args.out_dir} nie jest pusty. Kontynuowac?"):
            print("Przerwano.")
            return 0

    failures = copy_and_rename(result.kept, args.out_dir)
    print(f"Skopiowano: {len(result.kept) - len(failures)}")
    if failures:
        print(f"Bledy ({len(failures)}):", file=sys.stderr)
        for c, exc in failures:
            print(f"  ! {c.path}: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 2: Run the existing pure-logic tests to confirm no regression**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: PASS (7 tests, unchanged from Task 2)

- [ ] **Step 3: Manually verify end-to-end against the real cards**

Run:
```bash
uv run python3 merge_photos.py \
  "/Volumes/Untitled/DCIM/100MSDCF" "/Volumes/Untitled/DCIM/101MSDCF" \
  "/Volumes/Untitled 1/DCIM/100MSDCF" "/Volumes/Untitled 1/DCIM/101MSDCF" \
  "/Volumes/Extreme SSD/zdjecia/zdjecia_merged_ostrawa"
```
Expected: prints counts (scanned ~12139, no-EXIF, duplicates, to-copy), asks `[t/N]` confirmation. Answer `t`. After completion:
- `ls "/Volumes/Extreme SSD/zdjecia/zdjecia_merged_ostrawa" | wc -l` equals the "Skopiowano" count plus `merge_log.csv`.
- Filenames are `IMG_0001.ARW` .. `IMG_NNNN.ARW` with no gaps.
- `head -5 "/Volumes/Extreme SSD/zdjecia/zdjecia_merged_ostrawa/merge_log.csv"` shows sensible rows.
- Spot-check 2-3 output files: `exiftool -DateTimeOriginal <file>` timestamp is non-decreasing across increasing `IMG_NNNN` numbers.

- [ ] **Step 4: Commit**

```bash
git add merge_photos.py
git commit -m "feat: add CLI, confirmation, copy/rename, and audit log to merge-photos script"
```
