from pathlib import Path

import pytest

from merge_photos import Candidate, ConfigError, filter_by_date, load_config, parse_exif_json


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


def _write_config(tmp_path, body: str) -> Path:
    config_path = tmp_path / "merge_config.toml"
    config_path.write_text(body)
    return config_path


def test_load_config_parses_valid_file(tmp_path):
    config_path = _write_config(
        tmp_path,
        """
        in_dirs = ["/a", "/b", "/c", "/d"]
        out_dir = "/out"
        date_filter = "2026-08-17"
        """,
    )
    config = load_config(config_path)
    assert config.in_dirs == [Path("/a"), Path("/b"), Path("/c"), Path("/d")]
    assert config.out_dir == Path("/out")
    assert config.date_filter == "2026-08-17"


def test_load_config_date_filter_optional(tmp_path):
    config_path = _write_config(
        tmp_path,
        """
        in_dirs = ["/a", "/b", "/c", "/d"]
        out_dir = "/out"
        """,
    )
    config = load_config(config_path)
    assert config.date_filter is None


def test_load_config_missing_file_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "does_not_exist.toml")


def test_load_config_wrong_number_of_in_dirs_raises(tmp_path):
    config_path = _write_config(
        tmp_path,
        """
        in_dirs = ["/a", "/b", "/c"]
        out_dir = "/out"
        """,
    )
    with pytest.raises(ConfigError):
        load_config(config_path)


def test_load_config_non_string_in_dirs_element_raises(tmp_path):
    config_path = _write_config(
        tmp_path,
        """
        in_dirs = ["/a", 1, "/c", "/d"]
        out_dir = "/out"
        """,
    )
    with pytest.raises(ConfigError):
        load_config(config_path)


def test_load_config_invalid_date_filter_raises(tmp_path):
    config_path = _write_config(
        tmp_path,
        """
        in_dirs = ["/a", "/b", "/c", "/d"]
        out_dir = "/out"
        date_filter = "17-08-2026"
        """,
    )
    with pytest.raises(ConfigError):
        load_config(config_path)


def test_filter_by_date_none_keeps_all():
    a = Candidate(Path("/a/1.ARW"), size=1, timestamp="2026:08:17 10:00:00", source_index=0)
    b = Candidate(Path("/a/2.ARW"), size=1, timestamp="2026:08:18 10:00:00", source_index=0)
    kept, filtered_out = filter_by_date([a, b], None)
    assert kept == [a, b]
    assert filtered_out == []


def test_filter_by_date_keeps_matching_day_only():
    a = Candidate(Path("/a/1.ARW"), size=1, timestamp="2026:08:17 10:00:00", source_index=0)
    b = Candidate(Path("/a/2.ARW"), size=1, timestamp="2026:08:18 10:00:00", source_index=0)
    kept, filtered_out = filter_by_date([a, b], "2026-08-17")
    assert kept == [a]
    assert filtered_out == [b]
