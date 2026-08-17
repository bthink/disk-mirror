from datetime import datetime
from pathlib import Path
from disk_mirror.backup_info import human_size, write_backup_info, BackupInfo

def test_human_size():
    assert human_size(0) == "0 B"
    assert human_size(1536) == "1.5 KB"
    assert human_size(1024 ** 4) == "1.0 TB"

def test_write_backup_info(tmp_path):
    info = BackupInfo(
        source="/Volumes/bf_m1/Foto", files_copied=128, files_deleted=0,
        total_files=45210, total_bytes=1024 ** 4 * 2, last_verify="never", errors=0,
    )
    write_backup_info(tmp_path, info, datetime(2026, 8, 17, 14, 32))
    text = (tmp_path / "BACKUP_INFO.txt").read_text()
    assert "Last backup:   2026-08-17 14:32" in text
    assert "/Volumes/bf_m1/Foto" in text
    assert "Files copied:  128" in text
    assert "2.0 TB" in text
