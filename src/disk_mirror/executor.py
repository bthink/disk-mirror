from __future__ import annotations
import shutil
from pathlib import Path


def copy_file(master_root: Path, copy_root: Path, relpath: str) -> None:
    src = master_root / relpath
    dst = copy_root / relpath
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def delete_file(copy_root: Path, relpath: str) -> None:
    target = copy_root / relpath
    target.unlink(missing_ok=True)
    parent = target.parent
    while parent != copy_root and parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent
