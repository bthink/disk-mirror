from pathlib import Path

from merge_photos import parse_exif_json


def test_parse_exif_json_extracts_path_and_timestamp():
    raw = [
        {"SourceFile": "/cards/a/IMG_0001.ARW", "DateTimeOriginal": "2026:08:17 10:00:00"},
    ]
    result = parse_exif_json(raw, source_index=0)
    assert result == [(Path("/cards/a/IMG_0001.ARW"), "2026:08:17 10:00:00")]


def test_parse_exif_json_missing_timestamp_is_none():
    raw = [{"SourceFile": "/cards/a/IMG_0002.ARW"}]
    result = parse_exif_json(raw, source_index=0)
    assert result == [(Path("/cards/a/IMG_0002.ARW"), None)]


def test_parse_exif_json_empty_list():
    assert parse_exif_json([], source_index=0) == []
