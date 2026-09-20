from pathlib import Path

import pytest

from merge_photos import (
    Candidate,
    ConfigError,
    DedupeResult,
    dedupe_candidates,
    filter_by_date,
    format_problems_md,
    load_config,
    parse_exif_json,
)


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


def test_dedupe_keeps_largest_on_timestamp_collision():
    a = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    b = Candidate(Path("/b/1.ARW"), size=200, timestamp="2026:08:17 10:00:00", source_index=1)
    result = dedupe_candidates([a, b])
    assert result.kept == [b]
    assert result.duplicates_skipped == [(a, b)]


def test_dedupe_tie_break_prefers_earlier_source_index():
    a = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    b = Candidate(Path("/b/1.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=1)
    result = dedupe_candidates([a, b])
    assert result.kept == [a]
    assert result.duplicates_skipped == [(b, a)]


def test_dedupe_no_collision_keeps_both():
    a = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 09:00:00", source_index=0)
    b = Candidate(Path("/a/2.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    result = dedupe_candidates([a, b])
    assert result.duplicates_skipped == []
    assert result.kept == [a, b]


def test_dedupe_sorts_kept_by_timestamp_ascending():
    early = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 09:00:00", source_index=0)
    late = Candidate(Path("/a/2.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    result = dedupe_candidates([late, early])
    assert result.kept == [early, late]


def test_format_problems_md_all_empty():
    result = format_problems_md([], [], [], [])
    assert result == "# Problems log\n\nBrak problemow.\n"


def test_format_problems_md_includes_only_nonempty_sections():
    no_exif = [Candidate(Path("/a/1.ARW"), size=1, timestamp=None, source_index=0)]
    result = format_problems_md(no_exif, [], [], [])
    assert "## Brak EXIF DateTimeOriginal" in result
    assert "/a/1.ARW" in result
    assert "## Odrzucone przez filtr daty" not in result
    assert "## Duplikaty pominiete" not in result
    assert "## Bledy kopiowania" not in result


def test_format_problems_md_duplicates_show_kept_instead():
    dropped = Candidate(Path("/a/1.ARW"), size=100, timestamp="2026:08:17 10:00:00", source_index=0)
    kept = Candidate(Path("/b/1.ARW"), size=200, timestamp="2026:08:17 10:00:00", source_index=1)
    result = format_problems_md([], [], [(dropped, kept)], [])
    assert "## Duplikaty pominiete" in result
    assert "/a/1.ARW" in result
    assert "/b/1.ARW" in result


def test_format_problems_md_copy_failures_include_error_message():
    c = Candidate(Path("/a/1.ARW"), size=1, timestamp="2026:08:17 10:00:00", source_index=0)
    result = format_problems_md([], [], [], [(c, OSError("disk full"))])
    assert "## Bledy kopiowania" in result
    assert "/a/1.ARW" in result
    assert "disk full" in result
