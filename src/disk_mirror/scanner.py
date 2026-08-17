from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path

BACKUP_INFO_NAME = "BACKUP_INFO.txt"


class ScanError(OSError):
    pass


@dataclass(frozen=True)
class FileEntry:
    size: int
    mtime: float


def _onerror(err: OSError) -> None:
    raise err


def scan_tree(root: Path) -> dict[str, FileEntry]:
    index: dict[str, FileEntry] = {}
    try:
        for dirpath, _dirnames, filenames in os.walk(root, followlinks=False, onerror=_onerror):
            for name in filenames:
                full = Path(dirpath) / name
                if full.is_symlink():
                    continue
                rel = full.relative_to(root).as_posix()
                if rel == BACKUP_INFO_NAME:
                    continue
                try:
                    st = full.stat()
                except OSError as e:
                    raise ScanError(f"nie można odczytać {full}: {e}") from e
                index[rel] = FileEntry(size=st.st_size, mtime=st.st_mtime)
    except OSError as e:
        if isinstance(e, ScanError):
            raise
        raise ScanError(f"skan {root} nieudany: {e}") from e
    return index
