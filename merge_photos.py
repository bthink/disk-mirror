#!/usr/bin/env python3
"""Merge .ARW photos from 4 SD-card folders into one, deduped by EXIF
DateTimeOriginal (not filename), renamed sequentially by capture time.
Parameters come from a TOML config file.

Usage:
  python3 merge_photos.py [--config PATH]
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class Candidate:
    path: Path
    size: int
    timestamp: str | None
    source_index: int


def parse_exif_json(raw: list[dict], source_index: int) -> list[tuple[Path, str | None]]:
    return [(Path(entry["SourceFile"]), entry.get("DateTimeOriginal")) for entry in raw]
