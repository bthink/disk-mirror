#!/usr/bin/env python3
"""Merge .ARW photos from 4 SD-card folders into one, deduped by EXIF
DateTimeOriginal (not filename), renamed sequentially by capture time.
Parameters come from a TOML config file.

Usage:
  python3 merge_photos.py [--config PATH]
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass
class Candidate:
    path: Path
    size: int
    timestamp: str | None
    source_index: int


class ConfigError(Exception):
    pass


@dataclass
class MergeConfig:
    in_dirs: list[Path]
    out_dir: Path
    date_filter: str | None


def parse_exif_json(raw: list[dict], source_index: int) -> list[tuple[Path, str | None]]:
    return [(Path(entry["SourceFile"]), entry.get("DateTimeOriginal")) for entry in raw]


def load_config(path: Path) -> MergeConfig:
    try:
        raw = tomllib.loads(path.read_text())
    except FileNotFoundError as exc:
        raise ConfigError(f"Plik konfiguracyjny nie znaleziony: {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Blad parsowania TOML w {path}: {exc}") from exc

    in_dirs = raw.get("in_dirs")
    out_dir = raw.get("out_dir")
    date_filter = raw.get("date_filter")

    if (
        not isinstance(in_dirs, list)
        or len(in_dirs) != 4
        or not all(isinstance(d, str) for d in in_dirs)
    ):
        raise ConfigError("Config musi zawierac dokladnie 4 foldery w 'in_dirs'")
    if not isinstance(out_dir, str) or not out_dir:
        raise ConfigError("Config musi zawierac 'out_dir'")
    if date_filter is not None:
        try:
            date.fromisoformat(date_filter)
        except ValueError as exc:
            raise ConfigError(
                f"'date_filter' musi byc data w formacie YYYY-MM-DD, dostal: {date_filter!r}"
            ) from exc

    return MergeConfig(
        in_dirs=[Path(d) for d in in_dirs],
        out_dir=Path(out_dir),
        date_filter=date_filter,
    )


def filter_by_date(
    candidates: list[Candidate], date_filter: str | None
) -> tuple[list[Candidate], list[Candidate]]:
    if date_filter is None:
        return list(candidates), []

    kept: list[Candidate] = []
    filtered_out: list[Candidate] = []
    for c in candidates:
        exif_date = c.timestamp[:10].replace(":", "-")
        if exif_date == date_filter:
            kept.append(c)
        else:
            filtered_out.append(c)
    return kept, filtered_out


@dataclass
class DedupeResult:
    kept: list[Candidate]
    duplicates_skipped: list[tuple[Candidate, Candidate]]


def dedupe_candidates(candidates: list[Candidate]) -> DedupeResult:
    groups: dict[str, list[Candidate]] = {}
    for c in candidates:
        groups.setdefault(c.timestamp, []).append(c)

    kept: list[Candidate] = []
    duplicates_skipped: list[tuple[Candidate, Candidate]] = []
    for group in groups.values():
        group.sort(key=lambda c: (-c.size, c.source_index))
        winner = group[0]
        kept.append(winner)
        duplicates_skipped.extend((loser, winner) for loser in group[1:])

    kept.sort(key=lambda c: c.timestamp)
    return DedupeResult(kept=kept, duplicates_skipped=duplicates_skipped)


def format_problems_md(
    no_exif: list[Candidate],
    date_filtered_out: list[Candidate],
    duplicates_skipped: list[tuple[Candidate, Candidate]],
    copy_failures: list[tuple[Candidate, Exception]],
) -> str:
    sections: list[str] = []

    if no_exif:
        lines = [f"- `{c.path}`" for c in no_exif]
        sections.append("## Brak EXIF DateTimeOriginal\n\n" + "\n".join(lines))

    if date_filtered_out:
        lines = [f"- `{c.path}` (timestamp: {c.timestamp})" for c in date_filtered_out]
        sections.append("## Odrzucone przez filtr daty\n\n" + "\n".join(lines))

    if duplicates_skipped:
        lines = [f"- `{dropped.path}` (zachowano zamiast: `{kept.path}`)" for dropped, kept in duplicates_skipped]
        sections.append("## Duplikaty pominiete\n\n" + "\n".join(lines))

    if copy_failures:
        lines = [f"- `{c.path}`: {exc}" for c, exc in copy_failures]
        sections.append("## Bledy kopiowania\n\n" + "\n".join(lines))

    if not sections:
        return "# Problems log\n\nBrak problemow.\n"

    return "# Problems log\n\n" + "\n\n".join(sections) + "\n"


class ExiftoolNotFoundError(Exception):
    pass


def check_exiftool_available() -> None:
    if shutil.which("exiftool") is None:
        raise ExiftoolNotFoundError(
            "exiftool nie znaleziony w PATH. Zainstaluj: brew install exiftool"
        )


def scan_dir(dir_path: Path, source_index: int) -> list[Candidate]:
    proc = subprocess.run(
        ["exiftool", "-j", "-r", "-DateTimeOriginal", "-ext", "ARW", str(dir_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    raw = json.loads(proc.stdout) if proc.stdout.strip() else []
    entries = parse_exif_json(raw, source_index)
    return [
        Candidate(path=path, size=path.stat().st_size, timestamp=ts, source_index=source_index)
        for path, ts in entries
    ]
