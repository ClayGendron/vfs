# Output of `what_the_proof_finds_when_it_is_asked_late.py`

Captured on 2026-12-25 at `0b0dbfda`, with `uv run python`, once on a SQLite file and once on Postgres 16.16 in a schema of its own, dropped at the end.

### sqlite

| Between the read and the stop | The rule's answer | Questions | The id is the file's |
|---|---|---|---|
| nothing | proved by its vid | 1 | True |
| rewritten | proved at the version read | 2 | True |
| mode_changed | proved at the version read | 2 | True |
| moved | no live entry at the path | 1 | no id |
| moved_and_back | proved at the version read | 2 | True |
| deleted | no live entry at the path | 1 | no id |
| deleted_and_restored | proved at the version read | 2 | True |
| made_again | another entry stands there | 2 | no id |
| replaced_by_mv | another entry stands there | 2 | no id |
| replaced_by_cp | proved at the version read | 2 | True |

A file read in the trash: `cat` exits 0; its row has a vid: True, a version: 2, its path is /trash/w/t.

- looked for at /trash/w/t, with nothing changed since: no live entry at the path
- looked for at /.vfs/trash/w/t, with nothing changed since: no live entry at the path
- looked for at /w/t, with nothing changed since: no live entry at the path

### postgres 16

| Between the read and the stop | The rule's answer | Questions | The id is the file's |
|---|---|---|---|
| nothing | proved by its vid | 1 | True |
| rewritten | proved at the version read | 2 | True |
| mode_changed | proved at the version read | 2 | True |
| moved | no live entry at the path | 1 | no id |
| moved_and_back | proved at the version read | 2 | True |
| deleted | no live entry at the path | 1 | no id |
| deleted_and_restored | proved at the version read | 2 | True |
| made_again | another entry stands there | 2 | no id |
| replaced_by_mv | another entry stands there | 2 | no id |
| replaced_by_cp | proved at the version read | 2 | True |

A file read in the trash: `cat` exits 0; its row has a vid: True, a version: 2, its path is /trash/w/t.

- looked for at /trash/w/t, with nothing changed since: no live entry at the path
- looked for at /.vfs/trash/w/t, with nothing changed since: no live entry at the path
- looked for at /w/t, with nothing changed since: no live entry at the path
