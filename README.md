# disk-mirror

One-way mirror of photo directories from master HDD to copy HDD.

## Setup

    uv sync
    cp config.example.toml config.toml   # edit paths

## Usage

    uv run disk-mirror --dry-run     # preview
    uv run disk-mirror               # copy + confirm deletions
    uv run disk-mirror --verify      # add SHA256 integrity check
    uv run disk-mirror --pair Foto   # only one configured pair

Deletions on copy always require interactive confirmation.
Each copy directory gets a `BACKUP_INFO.txt` with the last backup summary.
