# Merge photos from 4 SD-card folders into one, dedupe by EXIF timestamp

## Problem

Sony camera dual-writes each shot to two SD cards. One card filled up mid-shoot,
so some shots exist on only one card. The camera's filename counter also wrapped
around, so `Finder`-level "file already exists" checks are wrong: same filename,
different photo content.

Need: merge `/Volumes/Untitled/DCIM/{100MSDCF,101MSDCF}` and
`/Volumes/Untitled 1/DCIM/{100MSDCF,101MSDCF}` into one output folder
(`/Volumes/Extreme SSD/zdjecia/zdjecia_merged_ostrawa`), deduplicated by
EXIF capture time (not filename), with output files renumbered sequentially
in chronological order. Parameters (input dirs, output dir, optional date
filter) come from a config file, not CLI args, since the same script gets
re-run for different shoots. Optionally restrict to photos shot on one
calendar day. Anything that doesn't make it into the output folder (no EXIF,
outside the date filter, deduped away, or a copy error) must be listed in a
readable log file for manual review.

## Non-goals

- Not a general-purpose tool. One-off script for this merge (and future similar
  merges), not integrated into the `disk-mirror` mirror pipeline.
- No JPG/RAW pairing — only `.ARW` files are in scope.
- No move/delete of source files — cards are untouched (copy only).
- No fuzzy timestamp matching — exact `DateTimeOriginal` match only (dual-write
  on the same camera produces identical EXIF timestamps).
- No date range filter — single optional day only (matches the concrete use
  case: a shoot spans one day).
- Not generalized to N input dirs — fixed at 4 (matches the concrete hardware:
  2 cards x 2 dirs each).

## Approach

Standalone script `merge_photos.py` in project root (same pattern as the
existing `compare.py`): plain script, config-file driven, no package
integration.

### Config file

`merge_config.toml` in cwd (gitignored, like `config.toml`), template
`merge_config.example.toml` (committed). TOML, parsed with `tomllib` (same
as `disk-mirror`).

```toml
in_dirs = [
  "/Volumes/Untitled/DCIM/100MSDCF",
  "/Volumes/Untitled/DCIM/101MSDCF",
  "/Volumes/Untitled 1/DCIM/100MSDCF",
  "/Volumes/Untitled 1/DCIM/101MSDCF",
]
out_dir = "/Volumes/Extreme SSD/zdjecia/zdjecia_merged_ostrawa"
date_filter = "2026-08-17"   # optional; ISO date; omit = no date filtering
```

`in_dirs` order = dedup tie-break priority (same semantics as the old CLI
positional order).

### CLI

```
python3 merge_photos.py [--config PATH]
```

`--config` defaults to `merge_config.toml` in cwd.

### Pipeline

1. **Load config** — parse TOML, validate `in_dirs` has exactly 4 entries,
   `out_dir` present. `date_filter`, if present, must parse as `YYYY-MM-DD`.
2. **Scan + read EXIF** — for each of the 4 input dirs (recursive), run
   `exiftool -j -r -DateTimeOriginal -ext ARW <dir>` once per dir (batch
   call, not per-file — ~12k files total, per-file subprocess spawn would be
   too slow). Parse JSON output into `(path, size, DateTimeOriginal | None)`.
3. **Classify**:
   - No `DateTimeOriginal` → skipped, logged in `problems_log.md`.
   - Has timestamp, `date_filter` set, date portion doesn't match → skipped,
     logged in `problems_log.md`.
   - Otherwise → candidate for merge.
4. **Dedupe** — group candidates by exact `DateTimeOriginal` string. Within a
   group, keep the largest file by size (protects against a truncated/corrupt
   write on one card). Tie-break (equal size): earliest input dir in
   `in_dirs` order. Losers logged in `problems_log.md`.
5. **Sort** — order kept candidates by `DateTimeOriginal` ascending.
6. **Preview + confirm** — print counts (scanned, no-EXIF skipped, date-filtered
   out, duplicates skipped, files to copy) and ask `[t/N]` before writing
   anything (matches the project's existing confirm-before-mutation
   convention).
7. **Copy + rename** — `shutil.copy2` each kept file into the output dir as
   `IMG_0001.ARW`, `IMG_0002.ARW`, ... in chronological order. Output dir is
   created if missing. Per-file copy errors logged in `problems_log.md`,
   script continues with remaining files.
8. **Audit logs** — write into the output dir:
   - `merge_log.csv`: `source_path,dest_name,timestamp,size` for copied files.
   - `problems_log.md`: everything that did NOT end up in the output dir,
     grouped by reason (see below).

### `problems_log.md` format

Markdown, one section per reason, each entry `source_path` (+ size/timestamp
where relevant). Sections, written only if non-empty:

- `## Brak EXIF DateTimeOriginal`
- `## Odrzucone przez filtr daty`
- `## Duplikaty pominięte` (with which file was kept instead)
- `## Błędy kopiowania` (with the exception message)

### Error handling

- `exiftool` not found on PATH → fail immediately with a clear message
  (already installed via `brew install exiftool` for this task, but the
  script should not assume it silently).
- Config file missing/invalid TOML/missing required keys → fail immediately
  with a clear message.
- Input dir missing/inaccessible → fail immediately (fail-closed, same
  philosophy as `disk-mirror`'s scanner — never act on a partial view of
  the source).
- Output dir: created if missing; if it already contains files, warn and
  ask for confirmation before writing into it (avoid silently mixing runs).
- Per-file copy error → log and continue with remaining files; report
  failures in the final summary; non-zero exit code if any occurred.

### Testing

Given this is a one-off operational script (not part of the `disk-mirror`
package's test suite), pure logic (config parsing, EXIF JSON parsing, dedup
grouping, date filtering, problems-log formatting) gets pytest unit tests
using the project's existing `uv run pytest` setup. The exiftool subprocess
call and file-copy I/O are thin glue, verified manually against real card
folders: dry-run-style review of the printed summary before confirming, then
spot checks of `merge_log.csv`, `problems_log.md`, and a handful of output
filenames against source EXIF timestamps.
