from io import StringIO
from rich.console import Console
from disk_mirror.reporter import Reporter

def _make():
    buf = StringIO()
    return Reporter(console=Console(file=buf, width=100)), buf

def test_pair_start_emits_name():
    r, buf = _make()
    r.pair_start("Foto", 1, 3)
    assert "Foto" in buf.getvalue()
    assert "1/3" in buf.getvalue()

def test_summary_emits_counts():
    r, buf = _make()
    r.summary(copied=5, deleted=2, errors=0)
    out = buf.getvalue()
    assert "5" in out and "2" in out
    assert "skopiowano" in out

def test_summary_dry_run_wording():
    r, buf = _make()
    r.summary(copied=570, deleted=0, errors=0, dry_run=True)
    out = buf.getvalue()
    assert "dry-run" in out
    assert "do skopiowania" in out
    assert "skopiowano 570" not in out
