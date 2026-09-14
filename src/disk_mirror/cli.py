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
from disk_mirror.scanner import scan_tree, ScanError

ConfirmFn = Callable[[list[str]], bool]


@dataclass
class PairResult:
    copied: int = 0
    deleted: int = 0
    errors: list[str] = field(default_factory=list)


def _folders_of(rels: list[str]) -> list[str]:
    folders = {str(Path(r).parent) for r in rels}
    folders.discard(".")
    return sorted(folders)


def sync_pair(
    pair: Pair,
    *,
    dry_run: bool,
    verify: bool,
    list_folders: bool = False,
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

    try:
        reporter.info(f"  skanuję master ({pair.master})...")
        master_index = scan_tree(pair.master)
        reporter.info(f"  skanuję copy ({pair.copy})...")
        copy_index = scan_tree(pair.copy)
    except ScanError as e:
        result.errors.append(f"{pair.name}: skan nieudany: {e}")
        return result

    if verify:
        reporter.info("  liczę SHA256 (--verify, może potrwać)...")
    plan = diff(master_index, copy_index, pair.master, pair.copy, verify=verify)

    total = len(plan.to_copy)
    remaining = sum(master_index[r].size if r in master_index else 0 for r in plan.to_copy)
    reporter.info(f"  do skopiowania: {total} plików, do usunięcia: {len(plan.to_delete)}")

    if dry_run:
        result.copied = total
        result.deleted = len(plan.to_delete)
        if list_folders:
            folders = sorted(set(_folders_of(plan.to_copy)) | set(_folders_of(plan.to_delete)))
            reporter.folder_diff(folders)
        return result

    for i, rel in enumerate(plan.to_copy, start=1):
        try:
            copy_file(pair.master, pair.copy, rel)
            result.copied += 1
        except OSError as e:
            result.errors.append(f"copy {rel}: {e}")
        remaining -= master_index[rel].size if rel in master_index else 0
        reporter.file_progress(i, total, max(remaining, 0))

    if plan.to_delete and confirm(plan.to_delete):
        for rel in plan.to_delete:
            try:
                delete_file(pair.copy, rel)
                result.deleted += 1
            except OSError as e:
                result.errors.append(f"delete {rel}: {e}")

    if not verify:
        last_verify = "never"
    elif not result.errors:
        last_verify = f"{now:%Y-%m-%d} (SHA256 verified)"
    else:
        last_verify = f"{now:%Y-%m-%d} (verify incomplete, {len(result.errors)} errors)"

    info = BackupInfo(
        source=str(pair.master),
        files_copied=result.copied,
        files_deleted=result.deleted,
        total_files=len(master_index),
        total_bytes=sum(e.size for e in master_index.values()),
        last_verify=last_verify,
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
    parser.add_argument("--list", action="store_true", dest="list_folders",
                         help="z --dry-run: wypisz unikalne różniące się foldery")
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
            pair, dry_run=args.dry_run, verify=args.verify, list_folders=args.list_folders,
            reporter=reporter, confirm=_interactive_confirm, now=now,
        )
        total_copied += res.copied
        total_deleted += res.deleted
        all_errors.extend(res.errors)

    reporter.summary(total_copied, total_deleted, len(all_errors), dry_run=args.dry_run)
    for e in all_errors:
        reporter.info(f"[red]ERROR[/] {e}")
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
