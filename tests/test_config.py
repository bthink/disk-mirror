from pathlib import Path
import pytest
from disk_mirror.config import load_config, Pair

def test_load_config_parses_pairs(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        '[[pair]]\n'
        'name = "Foto"\n'
        'master = "/m/Foto"\n'
        'copy = "/c/Foto"\n'
    )
    pairs = load_config(cfg)
    assert pairs == [Pair(name="Foto", master=Path("/m/Foto"), copy=Path("/c/Foto"))]

def test_load_config_missing_key_raises(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('[[pair]]\nname = "X"\nmaster = "/m"\n')
    with pytest.raises(ValueError):
        load_config(cfg)

def test_load_config_empty_raises(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text("")
    with pytest.raises(ValueError):
        load_config(cfg)
