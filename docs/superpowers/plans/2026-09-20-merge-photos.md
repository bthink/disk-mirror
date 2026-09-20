# Merge Photos (SD Card Dedup, Config-Driven) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `merge_photos.py`, a standalone, config-driven script that merges `.ARW` files from 4 SD-card folders into one output folder, deduplicated by exact EXIF `DateTimeOriginal` (not filename), optionally restricted to a single calendar day, renumbered sequentially in chronological order, with everything excluded from the output written to a Markdown problems log.

**Architecture:** Single-file script at project root (same pattern as existing `compare.py`), not integrated into the `disk-mirror` package. Pure functions (config parsing, EXIF JSON parsing, date filtering, dedup grouping, problems-log formatting) are unit tested with pytest. The exiftool subprocess call and file-copy I/O are thin glue, verified manually against real card folders per the spec (`docs/superpowers/specs/2026-09-20-merge-photos-design.md`).

**Tech Stack:** Python 3.11+ stdlib (`argparse`, `subprocess`, `json`, `shutil`, `csv`, `tomllib`, `datetime`, `pathlib`, `dataclasses`), external `exiftool` binary (already installed via `brew install exiftool`).

## Global Constraints

- Only `.ARW` files are in scope (exiftool `-ext ARW` filter).
- Exact `DateTimeOriginal` string match for dedup — no tolerance window.
- Dedup tie-break: largest file size wins; equal size → earliest input dir in config `in_dirs` order wins.
- Files with no `DateTimeOriginal` are skipped (not copied), logged in `problems_log.md`, script continues.
- `date_filter` in config, if set, is a single ISO date (`YYYY-MM-DD`); only candidates whose `DateTimeOriginal` date portion matches are kept; the rest logged in `problems_log.md`. No `date_filter` = no date filtering.
- Copy only — never move or delete source files.
- Fail immediately (before any copy) if: `exiftool` not found on PATH, config file missing/invalid, or any `in_dirs` entry is missing/not a directory.
- Config file: TOML, default path `merge_config.toml` in cwd, overridable via `--config PATH`. Required keys: `in_dirs` (exactly 4 strings), `out_dir` (string). Optional key: `date_filter` (ISO date string).
- Ask `[t/N]` confirmation (Polish prompt, same convention as `src/disk_mirror/cli.py:112-118`) before writing any files, and again if the output dir already contains files.
- Output filenames: `IMG_0001.ARW`, `IMG_0002.ARW`, ... zero-padded to 4 digits, chronological order.
- Write `merge_log.csv` into the output dir: columns `source_path,dest_name,timestamp,size` — copied files only.
- Write `problems_log.md` into the output dir: Markdown sections (only if non-empty) for no-EXIF, date-filtered-out, duplicates-skipped, copy-failures.
- `merge_config.toml` is gitignored; `merge_config.example.toml` is committed as a template.
- No automated tests for the exiftool-subprocess/file-copy/CLI glue (per spec, one-off operational script) — pure logic gets pytest tests using the project's existing `uv run pytest` setup.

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
Parameters come from a TOML config file.

Usage:
  python3 merge_photos.py [--config PATH]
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

### Task 2: Config loading

**Files:**
- Modify: `merge_photos.py`
- Create: `merge_config.example.toml`
- Modify: `.gitignore` (add `merge_config.toml`)
- Test: `tests/test_merge_photos.py`

**Interfaces:**
- Produces: `MergeConfig` dataclass with fields `in_dirs: list[Path]`, `out_dir: Path`, `date_filter: str | None`.
- Produces: `class ConfigError(Exception)`.
- Produces: `load_config(path: Path) -> MergeConfig` — reads TOML, validates, raises `ConfigError` with a clear message on any problem (missing file, malformed TOML, missing keys, wrong `in_dirs` length, invalid `date_filter` format).

- [ ] **Step 1: Write the failing tests**

```python
# append to tests/test_merge_photos.py
import tomllib

import pytest

from merge_photos import ConfigError, load_config


def _write_config(tmp_path, body: str) -> Path:
    config_path = tmp_path / "merge_config.toml"
    config_path.write_text(body)
    return config_path


def test_load_config_parses_valid_file(tmp_path):
    config_path = _write_config(
        tmp_path,
        """
        in_dirs = ["/a", "/b", "/c", "/d"]
        out_dir = "/out"
        date_filter = "2026-08-17"
        """,
    )
    config = load_config(config_path)
    assert config.in_dirs == [Path("/a"), Path("/b"), Path("/c"), Path("/d")]
    assert config.out_dir == Path("/out")
    assert config.date_filter == "2026-08-17"


def test_load_config_date_filter_optional(tmp_path):
    config_path = _write_config(
        tmp_path,
        """
        in_dirs = ["/a", "/b", "/c", "/d"]
        out_dir = "/out"
        """,
    )
    config = load_config(config_path)
    assert config.date_filter is None


def test_load_config_missing_file_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "does_not_exist.toml")


def test_load_config_wrong_number_of_in_dirs_raises(tmp_path):
    config_path = _write_config(
        tmp_path,
        """
        in_dirs = ["/a", "/b", "/c"]
        out_dir = "/out"
        """,
    )
    with pytest.raises(ConfigError):
        load_config(config_path)


def test_load_config_invalid_date_filter_raises(tmp_path):
    config_path = _write_config(
        tmp_path,
        """
        in_dirs = ["/a", "/b", "/c", "/d"]
        out_dir = "/out"
        date_filter = "17-08-2026"
        """,
    )
    with pytest.raises(ConfigError):
        load_config(config_path)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: FAIL with `ImportError: cannot import name 'ConfigError'`

- [ ] **Step 3: Write minimal implementation**

```python
# add to merge_photos.py
import tomllib
from datetime import date


class ConfigError(Exception):
    pass


@dataclass
class MergeConfig:
    in_dirs: list[Path]
    out_dir: Path
    date_filter: str | None


def load_config(path: Path) -> MergeConfig:
    try:
        raw = tomllib.loads(path.read_text())
    except FileNotFoundError as exc:
        raise ConfigError(f"Plik konfiguracyjny nie znaleziony: {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Blad parsowania TOML w {path}: {exc}") from exc

    in_dirs = raw.get("in_dirs")
    out_dir = raw.get("out_dir")
    date_filter = raw.get("date_filter")

    if not isinstance(in_dirs, list) or len(in_dirs) != 4:
        raise ConfigError("Config musi zawierac dokladnie 4 foldery w 'in_dirs'")
    if not isinstance(out_dir, str) or not out_dir:
        raise ConfigError("Config musi zawierac 'out_dir'")
    if date_filter is not None:
        try:
            date.fromisoformat(date_filter)
        except ValueError as exc:
            raise ConfigError(
                f"'date_filter' musi byc data w formacie YYYY-MM-DD, dostal: {date_filter!r}"
            ) from exc

    return MergeConfig(
        in_dirs=[Path(d) for d in in_dirs],
        out_dir=Path(out_dir),
        date_filter=date_filter,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: PASS (8 tests total)

- [ ] **Step 5: Add config template and gitignore entry**

```bash
cat > merge_config.example.toml <<'EOF'
# Copy to merge_config.toml and fill in real paths (merge_config.toml is gitignored).
in_dirs = [
  "/Volumes/Untitled/DCIM/100MSDCF",
  "/Volumes/Untitled/DCIM/101MSDCF",
  "/Volumes/Untitled 1/DCIM/100MSDCF",
  "/Volumes/Untitled 1/DCIM/101MSDCF",
]
out_dir = "/Volumes/Extreme SSD/zdjecia/zdjecia_merged_ostrawa"
# Optional: restrict to photos shot on one calendar day (YYYY-MM-DD). Omit for no filtering.
# date_filter = "2026-08-17"
EOF
echo "merge_config.toml" >> .gitignore
```

- [ ] **Step 6: Commit**

```bash
git add merge_photos.py tests/test_merge_photos.py merge_config.example.toml .gitignore
git commit -m "feat: add TOML config loading to merge-photos script"
```

---

### Task 3: Date filtering

**Files:**
- Modify: `merge_photos.py`
- Test: `tests/test_merge_photos.py`

**Interfaces:**
- Consumes: `Candidate` from Task 1.
- Produces: `filter_by_date(candidates: list[Candidate], date_filter: str | None) -> tuple[list[Candidate], list[Candidate]]` — returns `(kept, filtered_out)`. `date_filter` is `None` or `YYYY-MM-DD`. Compares against the date portion of `Candidate.timestamp` (EXIF format `YYYY:MM:DD HH:MM:SS`, first 10 chars with `:` replaced by `-`). Candidates passed in are assumed to have non-`None` timestamps (no-EXIF filtering happens separately, before this call).

- [ ] **Step 1: Write the failing tests**

```python
# append to tests/test_merge_photos.py
from merge_photos import filter_by_date


def test_filter_by_date_none_keeps_all():
    a = Candidate(Path("/a/1.ARW"), size=1, timestamp="2026:08:17 10:00:00", source_index=0)
    b = Candidate(Path("/a/2.ARW"), size=1, timestamp="2026:08:18 10:00:00", source_index=0)
    kept, filtered_out = filter_by_date([a, b], None)
    assert kept == [a, b]
    assert filtered_out == []


def test_filter_by_date_keeps_matching_day_only():
    a = Candidate(Path("/a/1.ARW"), size=1, timestamp="2026:08:17 10:00:00", source_index=0)
    b = Candidate(Path("/a/2.ARW"), size=1, timestamp="2026:08:18 10:00:00", source_index=0)
    kept, filtered_out = filter_by_date([a, b], "2026-08-17")
    assert kept == [a]
    assert filtered_out == [b]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: FAIL with `ImportError: cannot import name 'filter_by_date'`

- [ ] **Step 3: Write minimal implementation**

```python
# add to merge_photos.py


def filter_by_date(
    candidates: list[Candidate], date_filter: str | None
) -> tuple[list[Candidate], list[Candidate]]:
    if date_filter is None:
        return list(candidates), []

    kept: list[Candidate] = []
    filtered_out: list[Candidate] = []
    for c in candidates:
        exif_date = c.timestamp[:10].replace(":", "-")
        if exif_date == date_filter:
            kept.append(c)
        else:
            filtered_out.append(c)
    return kept, filtered_out
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: PASS (10 tests total)

- [ ] **Step 5: Commit**

```bash
git add merge_photos.py tests/test_merge_photos.py
git commit -m "feat: add single-day date filtering to merge-photos script"
```

---

### Task 4: Dedup grouping logic

**Files:**
- Modify: `merge_photos.py`
- Test: `tests/test_merge_photos.py`

**Interfaces:**
- Consumes: `Candidate` from Task 1. Input list is assumed to already have non-`None` timestamps (no-EXIF and date-filtered candidates are excluded before this call).
- Produces: `DedupeResult` dataclass with fields `kept: list[Candidate]` (sorted by `timestamp` ascending), `duplicates_skipped: list[tuple[Candidate, Candidate]]` — each tuple is `(dropped, kept_instead)`.
- Produces: `dedupe_candidates(candidates: list[Candidate]) -> DedupeResult`.

- [ ] **Step 1: Write the failing tests**

```python
# append to tests/test_merge_photos.py
from merge_photos import DedupeResult, dedupe_candidates


def test_dedupe_keeps_largest_on_timestamp_collision():
    a = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    b = Candidate(Path("/b/1.ARW"), size=200, timestamp="2026:08:17 10:00:00", source_index=1)
    result = dedupe_candidates([a, b])
    assert result.kept == [b]
    assert result.duplicates_skipped == [(a, b)]


def test_dedupe_tie_break_prefers_earlier_source_index():
    a = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    b = Candidate(Path("/b/1.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=1)
    result = dedupe_candidates([a, b])
    assert result.kept == [a]
    assert result.duplicates_skipped == [(b, a)]


def test_dedupe_no_collision_keeps_both():
    a = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 09:00:00", source_index=0)
    b = Candidate(Path("/a/2.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    result = dedupe_candidates([a, b])
    assert result.duplicates_skipped == []
    assert result.kept == [a, b]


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
# add to merge_photos.py, below Candidate/parse_exif_json/filter_by_date


@dataclass
class DedupeResult:
    kept: list[Candidate]
    duplicates_skipped: list[tuple[Candidate, Candidate]]


def dedupe_candidates(candidates: list[Candidate]) -> DedupeResult:
    groups: dict[str, list[Candidate]] = {}
    for c in candidates:
        groups.setdefault(c.timestamp, []).append(c)

    kept: list[Candidate] = []
    duplicates_skipped: list[tuple[Candidate, Candidate]] = []
    for group in groups.values():
        group.sort(key=lambda c: (-c.size, c.source_index))
        winner = group[0]
        kept.append(winner)
        duplicates_skipped.extend((loser, winner) for loser in group[1:])

    kept.sort(key=lambda c: c.timestamp)
    return DedupeResult(kept=kept, duplicates_skipped=duplicates_skipped)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: PASS (14 tests total)

- [ ] **Step 5: Commit**

```bash
git add merge_photos.py tests/test_merge_photos.py
git commit -m "feat: add dedup-by-timestamp grouping logic to merge-photos script"
```

---

### Task 5: Problems log (Markdown) formatting

**Files:**
- Modify: `merge_photos.py`
- Test: `tests/test_merge_photos.py`

**Interfaces:**
- Consumes: `Candidate` from Task 1.
- Produces: `format_problems_md(no_exif: list[Candidate], date_filtered_out: list[Candidate], duplicates_skipped: list[tuple[Candidate, Candidate]], copy_failures: list[tuple[Candidate, Exception]]) -> str` — pure function, no I/O. Returns Markdown text with one `##` section per non-empty category, in that order. Returns `"# Problems log\n\nBrak problemow.\n"` if all four inputs are empty.

- [ ] **Step 1: Write the failing tests**

```python
# append to tests/test_merge_photos.py
from merge_photos import format_problems_md


def test_format_problems_md_all_empty():
    result = format_problems_md([], [], [], [])
    assert result == "# Problems log\n\nBrak problemow.\n"


def test_format_problems_md_includes_only_nonempty_sections():
    no_exif = [Candidate(Path("/a/1.ARW"), size=1, timestamp=None, source_index=0)]
    result = format_problems_md(no_exif, [], [], [])
    assert "## Brak EXIF DateTimeOriginal" in result
    assert "/a/1.ARW" in result
    assert "## Odrzucone przez filtr daty" not in result
    assert "## Duplikaty pominiete" not in result
    assert "## Bledy kopiowania" not in result


def test_format_problems_md_duplicates_show_kept_instead():
    dropped = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    kept = Candidate(Path("/b/1.ARW"), size=200, timestamp="2026:08:17 10:00:00", source_index=1)
    result = format_problems_md([], [], [(dropped, kept)], [])
    assert "## Duplikaty pominiete" in result
    assert "/a/1.ARW" in result
    assert "/b/1.ARW" in result


def test_format_problems_md_copy_failures_include_error_message():
    c = Candidate(Path("/a/1.ARW"), size=1, timestamp="2026:08:17 10:00:00", source_index=0)
    result = format_problems_md([], [], [], [(c, OSError("disk full"))])
    assert "## Bledy kopiowania" in result
    assert "/a/1.ARW" in result
    assert "disk full" in result
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: FAIL with `ImportError: cannot import name 'format_problems_md'`

- [ ] **Step 3: Write minimal implementation**

```python
# add to merge_photos.py


def format_problems_md(
    no_exif: list[Candidate],
    date_filtered_out: list[Candidate],
    duplicates_skipped: list[tuple[Candidate, Candidate]],
    copy_failures: list[tuple[Candidate, Exception]],
) -> str:
    sections: list[str] = []

    if no_exif:
        lines = [f"- `{c.path}`" for c in no_exif]
        sections.append("## Brak EXIF DateTimeOriginal\n\n" + "\n".join(lines))

    if date_filtered_out:
        lines = [f"- `{c.path}` (timestamp: {c.timestamp})" for c in date_filtered_out]
        sections.append("## Odrzucone przez filtr daty\n\n" + "\n".join(lines))

    if duplicates_skipped:
        lines = [f"- `{dropped.path}` (zachowano zamiast: `{kept.path}`)" for dropped, kept in duplicates_skipped]
        sections.append("## Duplikaty pominiete\n\n" + "\n".join(lines))

    if copy_failures:
        lines = [f"- `{c.path}`: {exc}" for c, exc in copy_failures]
        sections.append("## Bledy kopiowania\n\n" + "\n".join(lines))

    if not sections:
        return "# Problems log\n\nBrak problemow.\n"

    return "# Problems log\n\n" + "\n\n".join(sections) + "\n"
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: PASS (18 tests total)

- [ ] **Step 5: Commit**

```bash
git add merge_photos.py tests/test_merge_photos.py
git commit -m "feat: add problems_log.md formatting to merge-photos script"
```

---

### Task 6: Scan directories via exiftool (subprocess glue)

**Files:**
- Modify: `merge_photos.py`

**Interfaces:**
- Consumes: `Candidate`, `parse_exif_json` from Task 1.
- Produces: `scan_dir(dir_path: Path, source_index: int) -> list[Candidate]`.
- Produces: `class ExiftoolNotFoundError(Exception)`.
- Produces: `check_exiftool_available() -> None` (raises `ExiftoolNotFoundError` if `exiftool` not on PATH).

No automated test for this task (subprocess + real filesystem I/O) — verified manually in Step 2 below against a real card folder.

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
Expected: prints a count matching `ls /Volumes/Untitled/DCIM/101MSDCF | wc -l` and a `Candidate(...)` with a real `.ARW` path, non-zero `size`, and a `DateTimeOriginal`-shaped `timestamp` string like `"2026:08:17 10:00:00"`.

- [ ] **Step 3: Commit**

```bash
git add merge_photos.py
git commit -m "feat: add exiftool-backed directory scan to merge-photos script"
```

---

### Task 7: CLI, confirmation, copy/rename, audit logs

**Files:**
- Modify: `merge_photos.py`

**Interfaces:**
- Consumes: `MergeConfig`, `ConfigError`, `load_config` from Task 2; `filter_by_date` from Task 3; `dedupe_candidates`, `DedupeResult` from Task 4; `format_problems_md` from Task 5; `scan_dir`, `check_exiftool_available`, `ExiftoolNotFoundError` from Task 6; `Candidate` from Task 1.
- Produces: `confirm(prompt: str) -> bool`.
- Produces: `copy_and_rename(kept: list[Candidate], out_dir: Path) -> list[tuple[Candidate, Exception]]` (returns list of failures; empty list = all copied; also writes `merge_log.csv`).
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
    parser.add_argument("--config", type=Path, default=Path("merge_config.toml"))
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    try:
        check_exiftool_available()
    except ExiftoolNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    for d in config.in_dirs:
        if not d.is_dir():
            print(f"Brak folderu wejsciowego: {d}", file=sys.stderr)
            return 1

    all_candidates: list[Candidate] = []
    for i, d in enumerate(config.in_dirs):
        all_candidates.extend(scan_dir(d, source_index=i))

    no_exif = [c for c in all_candidates if c.timestamp is None]
    timed = [c for c in all_candidates if c.timestamp is not None]

    date_kept, date_filtered_out = filter_by_date(timed, config.date_filter)
    dedupe_result = dedupe_candidates(date_kept)

    print(f"Znaleziono: {len(all_candidates)}")
    print(f"Bez EXIF (pominiete): {len(no_exif)}")
    print(f"Odrzucone przez filtr daty: {len(date_filtered_out)}")
    print(f"Duplikaty (pominiete): {len(dedupe_result.duplicates_skipped)}")
    print(f"Do skopiowania: {len(dedupe_result.kept)}")

    if not dedupe_result.kept:
        print("Brak plikow do skopiowania.")
        return 0

    if not confirm(f"Skopiowac {len(dedupe_result.kept)} plikow do {config.out_dir}?"):
        print("Przerwano.")
        return 0

    if config.out_dir.is_dir() and any(config.out_dir.iterdir()):
        if not confirm(f"Folder docelowy {config.out_dir} nie jest pusty. Kontynuowac?"):
            print("Przerwano.")
            return 0

    failures = copy_and_rename(dedupe_result.kept, config.out_dir)

    problems_md = format_problems_md(no_exif, date_filtered_out, dedupe_result.duplicates_skipped, failures)
    (config.out_dir / "problems_log.md").write_text(problems_md)

    print(f"Skopiowano: {len(dedupe_result.kept) - len(failures)}")
    if failures:
        print(f"Bledy ({len(failures)}), szczegoly w problems_log.md:", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 2: Run the existing pure-logic tests to confirm no regression**

Run: `uv run pytest tests/test_merge_photos.py -v`
Expected: PASS (18 tests, unchanged from Task 5)

- [ ] **Step 3: Manually verify end-to-end against the real cards**

```bash
cp merge_config.example.toml merge_config.toml
# edit merge_config.toml with real paths and desired date_filter
uv run python3 merge_photos.py
```
Expected: prints counts (scanned ~12139, no-EXIF, date-filtered, duplicates, to-copy), asks `[t/N]` confirmation. Answer `t`. After completion:
- `ls "<out_dir>" | wc -l` equals the "Skopiowano" count plus `merge_log.csv` plus `problems_log.md`.
- Filenames are `IMG_0001.ARW` .. `IMG_NNNN.ARW` with no gaps.
- `head -5 "<out_dir>/merge_log.csv"` shows sensible rows.
- `cat "<out_dir>/problems_log.md"` shows sensible sections matching the printed counts.
- Spot-check 2-3 output files: `exiftool -DateTimeOriginal <file>` timestamp is non-decreasing across increasing `IMG_NNNN` numbers, and (if `date_filter` set) matches that day.

- [ ] **Step 4: Commit**

```bash
git add merge_photos.py
git commit -m "feat: add CLI, confirmation, copy/rename, and audit logs to merge-photos script"
```
