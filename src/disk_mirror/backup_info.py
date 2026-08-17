from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

BACKUP_INFO_NAME = "BACKUP_INFO.txt"


@dataclass
class BackupInfo:
    source: str
    files_copied: int
    files_deleted: int
    total_files: int
    total_bytes: int
    last_verify: str
    errors: int


def human_size(num_bytes: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    size = float(num_bytes)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


def write_backup_info(copy_root: Path, info: BackupInfo, when: datetime) -> None:
    lines = [
        f"Last backup:   {when:%Y-%m-%d %H:%M}",
        f"Source:        {info.source}",
        f"Files copied:  {info.files_copied}",
        f"Files deleted: {info.files_deleted}",
        f"Total files:   {info.total_files}",
        f"Total size:    {human_size(info.total_bytes)}",
        f"Last verify:   {info.last_verify}",
        f"Errors:        {info.errors}",
        "",
    ]
    (copy_root / BACKUP_INFO_NAME).write_text("\n".join(lines))
