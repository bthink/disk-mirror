from __future__ import annotations

from rich.console import Console

from disk_mirror.backup_info import human_size


class Reporter:
    def __init__(self, console: Console | None = None) -> None:
        self.console = console or Console()

    def pair_start(self, name: str, index: int, total: int) -> None:
        self.console.print(f"[bold cyan]== {name} ==[/] (katalog {index}/{total})")

    def file_progress(self, current: int, total: int, remaining_bytes: int) -> None:
        self.console.print(
            f"  pliki {current}/{total}  |  zostało {human_size(remaining_bytes)}",
            end="\r",
        )

    def info(self, msg: str) -> None:
        self.console.print(msg)

    def summary(self, copied: int, deleted: int, errors: int) -> None:
        self.console.print(
            f"[bold]Podsumowanie:[/] skopiowano {copied}, skasowano {deleted}, błędy {errors}"
        )
