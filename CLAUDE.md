# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

- Install deps: `uv sync` (dev extras: `uv sync --extra dev`)
- Run tool: `uv run disk-mirror [--dry-run] [--list] [--verify] [--pair NAME] [--config PATH]`
  - `--list` (with `--dry-run`): print unique parent folders of planned copies/deletes instead of just counts.
- Run tests: `uv run pytest`
- Single test file: `uv run pytest tests/test_differ.py`
- Single test: `uv run pytest tests/test_differ.py::test_name`

Python >=3.11 (uses `tomllib`). Config lives in `config.toml` (gitignored); template is `config.example.toml`.

## What it does

One-way mirror `master -> copy` for photo directories on external HDDs. Master is source of truth; copy is a blind mirror. Multiple `[[pair]]` entries per config, each with `name`, `master`, `copy` paths. No two-way sync, no move detection (path-based compare: moved file = delete old + copy new), no persisted state (diff scans live each run).

## Architecture

Pipeline in `sync_pair` (`cli.py`), one pass per pair:

1. `config.load_config` -> list of `Pair(name, master, copy)`. Fails if no `[[pair]]`.
2. `scanner.scan_tree` -> `dict[relpath, FileEntry(size, mtime)]` for master and copy. Skips symlinks and `BACKUP_INFO.txt`.
3. `differ.diff` -> `DiffResult(to_copy, to_delete)`. Copy when missing or metadata differs (`size` + `mtime` within `MTIME_TOLERANCE=2.0s`); with `--verify`, also SHA256-compares metadata-equal files. Delete = present in copy, absent in master.
4. `executor.copy_file` (`shutil.copy2`, makes parent dirs) / `delete_file` (unlink + prune now-empty dirs up to copy root).
5. `backup_info.write_backup_info` -> writes `BACKUP_INFO.txt` at copy root with last-run summary.

`reporter.Reporter` = all Rich console output (pair start, per-file progress, folder-diff list, summary). `cli.main` loops pairs, aggregates counts/errors, returns exit 1 on any error.

## Critical invariants (safety)

- **Fail-closed scan**: `scan_tree` uses `os.walk(onerror=_onerror)` and raises `ScanError` on any stat/walk failure. A partial scan must never happen — a half-read master would wrongly mark real files for deletion on copy.
- **Deletions always require interactive confirmation** (`_interactive_confirm`, Polish prompt `[t/N]`). Never bypass this. `--dry-run` mutates nothing.
- Pair aborts (recorded as error, no mutation) if master or copy dir is not accessible.

## Conventions

- User-facing CLI strings and prompts are in **Polish**; code, identifiers, comments stay English.
- Pure functions per module, dataclasses for data, typed error handling. Keep modules small and single-purpose.
- Every code change: run `uv run pytest` before claiming done. Each module has a matching `tests/test_*.py`.

## Design docs

`docs/superpowers/specs/2026-08-17-disk-mirror-design.md` (design + YAGNI non-goals), `docs/superpowers/plans/2026-08-17-disk-mirror.md` (plan).
