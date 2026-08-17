# disk-mirror - Design

Data: 2026-08-17

## Cel

Narzędzie CLI w Pythonie do jednokierunkowej synchronizacji (mirror) katalogów
z dysku **master** (`bf_m1`, HDD) na dysk **copy** (`bf_zdj1_c`, HDD).
Kontekst: backup skończonych sesji fotograficznych. Master jest źródłem prawdy,
copy jest ślepym lustrem mastera.

Skrypt NIE obsługuje przenoszenia z SSD na master - to robi użytkownik ręcznie.

## Kontekst przepływu pracy (poza skryptem)

1. Skończona sesja: użytkownik przenosi RAW-y z SSD (`Extreme SSD`) na `bf_m1`.
2. Uruchamia `disk-mirror` → master leci na copy.
3. Na SSD zostają: katalog `.lrcat`, Smart Previews, bieżąca praca.
4. Lightroom: przeniesione foldery = offline, edycja dalej możliwa dzięki Smart Previews.

Zasada: **master = źródło prawdy, SSD = robocze, copy = mirror mastera.**

## Zakres

- Tylko kierunek **master → copy**.
- Wiele par katalogów w jednym pliku konfiguracyjnym.
- Mirror z usuwaniem po stronie copy **za potwierdzeniem** użytkownika.

## Nie-cele (YAGNI)

- Brak synchronizacji dwukierunkowej.
- Brak offloadu SSD → master.
- Brak zapisu stanu w JSON (diff skanuje na żywo, nie potrzebuje historii).
- Brak wznawiania przerwanych transferów na poziomie bloków (kopiujemy per plik).
- Brak detekcji przeniesień. Porównanie po ścieżce, nie po zawartości.
  Folder przeniesiony wewnątrz master = stare miejsce jako DELETE + nowe jako COPY
  (pełne przekopiowanie). Świadoma decyzja: użytkownik reorganizuje rzadko,
  dane pozostają bezpieczne, koszt to dodatkowe I/O przy okazjonalnej reorganizacji.

## Architektura

Moduły o jednej odpowiedzialności:

| Moduł | Odpowiedzialność |
|-------|------------------|
| `config` | Wczytanie `config.toml`; lista par `{name, master, copy}`; walidacja że ścieżki istnieją i są zamontowane. |
| `scanner` | Rekursywne przejście drzewa katalogu; zwraca index `relpath → (size, mtime)`. |
| `differ` | Porównanie indexu master vs copy; produkuje listę akcji: `COPY`, `DELETE`, opcjonalnie `VERIFY`. |
| `executor` | Wykonanie akcji: `shutil.copy2` (zachowuje mtime), usuwanie po potwierdzeniu. |
| `reporter` | Progres i podsumowania w terminalu przez `rich`. |
| `backup_info` | Zapis czytelnego `BACKUP_INFO.txt` na root copy. |
| `cli` | Parsowanie argumentów, orkiestracja przepływu. |

Stack: Python 3.11+, `rich` (progress/UI), reszta stdlib (`tomllib`, `pathlib`,
`shutil`, `hashlib`). Zarządzanie zależnościami przez `uv`.

## Przepływ (per para katalogów)

```
load config
for each pair (lub wybrana --pair):
    scan master  → index_m
    scan copy    → index_c
    diff         → actions {COPY[], DELETE[]}
    pokaż plan (liczba plików, rozmiar do skopiowania, liczba do usunięcia)
    jeśli --dry-run: stop tutaj
    wykonaj COPY z progresem
    jeśli DELETE niepuste:
        pokaż listę do usunięcia
        pytaj tak/nie
        jeśli tak: usuń
    zapisz BACKUP_INFO.txt na copy root
podsumowanie globalne
```

## Logika porównania (differ)

- Plik jest w master, brak w copy → `COPY`.
- Plik w obu, różny `size` LUB różny `mtime` (tolerancja 2s dla FS) → `COPY`.
- Plik w copy, brak w master → `DELETE` (wymaga potwierdzenia).
- Flaga `--verify`: dla plików uznanych za równe liczy SHA256 po obu stronach;
  niezgodność → `COPY` (wykrywa bit-rot).

## Progres w terminalu (wymaganie użytkownika)

`rich` z wieloma paskami / licznikami:

- Globalny: `katalog 2/5`.
- Aktualny katalog: nazwa.
- W katalogu: `pliki 34/120`, `MB pozostało`.
- Podsumowanie końcowe: skopiowano / skasowano / błędy.

## BACKUP_INFO.txt

Jeden plik na root każdego katalogu copy, nadpisywany po udanym runie.
Format czytelny dla człowieka:

```
Last backup:   2026-08-17 14:32
Source:        /Volumes/bf_m1/Foto
Files copied:  128
Files deleted: 0
Total files:   45210
Total size:    1.8 TB
Last verify:   2026-08-10 (SHA256 OK)
Errors:        0
```

## config.toml

```toml
[[pair]]
name   = "Foto"
master = "/Volumes/bf_m1/Foto"
copy   = "/Volumes/bf_zdj1_c/Foto"

[[pair]]
name   = "Sesje2024"
master = "/Volumes/bf_m1/Sesje2024"
copy   = "/Volumes/bf_zdj1_c/Sesje2024"
```

## Flagi CLI

- `--dry-run` - tylko plan, nic nie zapisuje ani nie kasuje.
- `--verify` - checksum SHA256 dla plików uznanych za równe.
- `--pair NAME` - przetwarza tylko jedną nazwaną parę.
- `--config PATH` - alternatywna ścieżka do configu (domyślnie `./config.toml`).

## Obsługa błędów

- Każda operacja na pliku w `try/except`; błąd → log, zliczenie, kontynuacja.
- Kolekcja błędów raportowana na końcu; exit code ≠ 0 jeśli wystąpiły.
- **Bezpieczeństwo usuwania:** DELETE po stronie copy nigdy nie może usunąć pliku,
  którego odpowiednik w master nie istnieje z powodu błędu odczytu - differ opiera się
  wyłącznie na udanym, pełnym skanie master. Jeśli skan master się nie powiódł,
  cała para jest pomijana (żadnych DELETE).
- Walidacja: jeśli ścieżka master lub copy nie istnieje / nie zamontowana → pomiń parę z ostrzeżeniem.

## Testy

- `pytest`, drzewa master/copy tworzone w `tmp_path`.
- Przypadki: nowy plik, zmieniony (size/mtime), identyczny (skip), plik-sierota na copy (DELETE),
  `--dry-run` nie rusza dysku, `--verify` wykrywa różny content przy równym size/mtime,
  pominięcie pary gdy master niedostępny.

## Struktura plików

```
disk-mirror/
  pyproject.toml
  config.toml            # user config (gitignore)
  config.example.toml
  src/disk_mirror/
    __init__.py
    config.py
    scanner.py
    differ.py
    executor.py
    reporter.py
    backup_info.py
    cli.py
  tests/
    test_differ.py
    test_scanner.py
    test_executor.py
    test_cli.py
```
