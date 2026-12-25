# Output of `what_an_open_goes_on_in_when_its_record_is_bytes.py`

Captured on 2026-12-25 at `0b0dbfda`, with `uv run python`, on SQLite in memory.

| The file, and what happened to it after the first slice | The row the open saw | Told nothing | Told the row | Told the row, and the body's hash where the row had none |
|---|---|---|---|---|
| no session record: unchanged | 1, a hash | bytes of the body seen | bytes of the body seen | bytes of the body seen |
| no session record: written over | 1, a hash | BYTES OF ANOTHER BODY | error invalid | error invalid |
| no session record, no version, no hash: unchanged | None, no hash | bytes of the body seen | bytes of the body seen | bytes of the body seen |
| no session record, no version, no hash: written over | None, no hash | BYTES OF ANOTHER BODY | BYTES OF ANOTHER BODY | error invalid |
| in the trash: unchanged | 2, a hash | bytes of the body seen | bytes of the body seen | bytes of the body seen |
| in the trash: its path taken by another deleted file | 2, a hash | BYTES OF ANOTHER BODY | error invalid | error invalid |

| A script run by | Its read is refused with | The answer of the call | Facts of the line | The fallback ran |
|---|---|---|---|---|
| its path | vfs.unavailable.backend | refused 126 | vfs.unavailable.backend | yes |
| its path | vfs.timeout | refused 124 | vfs.timeout | yes |
| its path | vfs.internal | refused 126 | vfs.internal | yes |
| bash | vfs.unavailable.backend | refused 126 | vfs.unavailable.backend | yes |
| bash | vfs.timeout | refused 124 | vfs.timeout | yes |
| bash | vfs.internal | refused 126 | vfs.internal | yes |
