from __future__ import annotations
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Pair:
    name: str
    master: Path
    copy: Path


def load_config(path: Path) -> list[Pair]:
    with path.open("rb") as f:
        data = tomllib.load(f)
    raw_pairs = data.get("pair", [])
    if not raw_pairs:
        raise ValueError(f"No [[pair]] entries in {path}")
    pairs: list[Pair] = []
    for i, p in enumerate(raw_pairs):
        try:
            pairs.append(Pair(name=p["name"], master=Path(p["master"]), copy=Path(p["copy"])))
        except KeyError as e:
            raise ValueError(f"pair[{i}] missing key {e}") from e
    return pairs
