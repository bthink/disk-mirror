#!/usr/bin/env python3
"""Compare a same-named folder on two disks by relative path + size.

Usage: python3 compare.py <folder-name>
Example: python3 compare.py sesja1
  -> compares /Volumes/ExtremeSSD/sesja1 vs /Volumes/DiscHDD/sesja1
"""

from __future__ import annotations

import sys
from pathlib import Path

# Adjust to real volume names.
DISK_A = Path("/Volumes/Extreme SSD/zdjecia/zdjecia")
DISK_B = Path("/Volumes/bf_m1/zdjecia01-master")


def scan(root: Path) -> dict[str, int]:
    """Map relative path -> size for every file under root. Skips symlinks."""
    result: dict[str, int] = {}
    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        result[str(path.relative_to(root))] = path.stat().st_size
    return result


def compare(a: dict[str, int], b: dict[str, int]) -> tuple[list[str], list[str], list[tuple[str, int, int]]]:
    only_a = sorted(k for k in a if k not in b)
    only_b = sorted(k for k in b if k not in a)
    size_diff = sorted(
        (k, a[k], b[k]) for k in a if k in b and a[k] != b[k]
    )
    return only_a, only_b, size_diff


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python3 compare.py <folder-name>", file=sys.stderr)
        return 2

    folder = sys.argv[1]
    dir_a = DISK_A / folder
    dir_b = DISK_B / folder

    for d in (dir_a, dir_b):
        if not d.is_dir():
            print(f"Brak folderu: {d}", file=sys.stderr)
            return 1

    a = scan(dir_a)
    b = scan(dir_b)
    only_a, only_b, size_diff = compare(a, b)

    print(f"A: {dir_a}  ({len(a)} plikow)")
    print(f"B: {dir_b}  ({len(b)} plikow)")
    print()

    if only_a:
        print(f"Tylko w A ({len(only_a)}):")
        for k in only_a:
            print(f"  {k}")
    if only_b:
        print(f"Tylko w B ({len(only_b)}):")
        for k in only_b:
            print(f"  {k}")
    if size_diff:
        print(f"Rozny rozmiar ({len(size_diff)}):")
        for k, sa, sb in size_diff:
            print(f"  {k}  A={sa}  B={sb}")

    if not (only_a or only_b or size_diff):
        print("Identyczne (nazwy + rozmiary).")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
