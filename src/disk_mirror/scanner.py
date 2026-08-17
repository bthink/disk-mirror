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
