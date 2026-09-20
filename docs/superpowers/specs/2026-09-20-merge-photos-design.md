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
in chronological order.

## Non-goals

- Not a general-purpose tool. One-off script for this merge (and future similar
  merges), not integrated into the `disk-mirror` mirror pipeline.
- No JPG/RAW pairing — only `.ARW` files are in scope.
- No move/delete of source files — cards are untouched (copy only).
- No fuzzy timestamp matching — exact `DateTimeOriginal` match only (dual-write
  on the same camera produces identical EXIF timestamps).

## Approach

Standalone script `merge_photos.py` in project root (same pattern as the
existing `compare.py`): plain script, CLI args, no package integration.

### Pipeline

1. **Scan + read EXIF** — for each of the 4 input dirs (recursive), run
   `exiftool -j -r -DateTimeOriginal <dir>` once per dir (batch call, not
   per-file — ~12k files total, per-file subprocess spawn would be too slow).
   Parse JSON output into `(path, size, DateTimeOriginal | None)`.
2. **Classify**:
   - No `DateTimeOriginal` → skipped, logged as warning, script continues.
   - Has timestamp → candidate for merge.
3. **Dedupe** — group candidates by exact `DateTimeOriginal` string. Within a
   group, keep the largest file by size (protects against a truncated/corrupt
   write on one card). Tie-break (equal size): earliest input dir in the order
   given on the CLI.
4. **Sort** — order kept candidates by `DateTimeOriginal` ascending.
5. **Preview + confirm** — print counts (scanned, no-EXIF skipped, duplicates
   skipped, files to copy) and ask `[t/N]` before writing anything (matches
   the project's existing confirm-before-mutation convention).
6. **Copy + rename** — `shutil.copy2` each kept file into the output dir as
   `IMG_0001.ARW`, `IMG_0002.ARW`, ... in chronological order. Output dir is
   created if missing.
7. **Audit log** — write `merge_log.csv` into the output dir:
   `source_path,dest_name,timestamp,size`.

### CLI

```
python3 merge_photos.py <in_dir1> <in_dir2> <in_dir3> <in_dir4> <out_dir>
```

Input dir order = dedup tie-break priority. Fixed at 4 dirs (matches the
concrete use case — not generalized to N dirs, YAGNI).

### Error handling

- `exiftool` not found on PATH → fail immediately with a clear message
  (already installed via `brew install exiftool` for this task, but the
  script should not assume it silently).
- Input dir missing/inaccessible → fail immediately (fail-closed, same
  philosophy as `disk-mirror`'s scanner — never act on a partial view of
  the source).
- Output dir: created if missing; if it already contains files, warn and
  ask for confirmation before writing into it (avoid silently mixing runs).
- Per-file copy error → log and continue with remaining files; report
  failures in the final summary; non-zero exit code if any occurred.

### Testing

Given this is a one-off operational script (not part of the `disk-mirror`
package's test suite), no automated tests are planned. Manual verification:
dry-run-style review of the printed summary before confirming, then spot
checks of `merge_log.csv` and a handful of output filenames against source
EXIF timestamps.
