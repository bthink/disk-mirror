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
