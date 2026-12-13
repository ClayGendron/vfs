# Output of `part_4_what_saving_cut_output_costs_on_each_engine.py`

Run on 2026-12-13 on the branch `a-session-is-stored-under-its-owner-and-remembers-what-it-read` at `cfe2baa1`, whose `src/` equals `dev` at `63e83d8d`, with `uv run --no-sync python <the probe>` from the repository root: SQLite on a file in a temporary directory, and Postgres 16.16 in the schema `probe_part_4`, with pgvector installed inside that schema, dropped when done.

## SQLite, a file

- set-up: the folder, two grants and one warming write by ann -> ok, 1 rows

| save | statements | rows answered |
|---|---|---|
| first save, `output/` made, just past the reply, 40,000 characters | 27 (BEGIN 2, INSERT 7, PRAGMA 1, RELEASE 3, SAVEPOINT 3, SELECT 10, UPDATE 1) | ok, 1 rows |
| a later save, the measured mean, 108,129 characters | 30 (ANALYZE 3, BEGIN 2, INSERT 6, PRAGMA 2, RELEASE 2, SAVEPOINT 2, SELECT 12, UPDATE 1) | ok, 1 rows |
| a later save, 1 MiB | 30 (BEGIN 2, INSERT 6, PRAGMA 3, RELEASE 2, SAVEPOINT 2, SELECT 14, UPDATE 1) | ok, 1 rows |
| a later save, 16 MiB, the default output_bytes | 23 (BEGIN 1, INSERT 6, PRAGMA 1, RELEASE 2, SAVEPOINT 2, SELECT 10, UPDATE 1) | ok, 1 rows |
| a save to a name that stands, `if_absent=True` | 7 (BEGIN 1, SELECT 6) | vfs.exists |
| both streams, one call of two entries, 40,000 characters each | 23 (BEGIN 1, INSERT 6, PRAGMA 1, RELEASE 2, SAVEPOINT 2, SELECT 10, UPDATE 1) | ok, 2 rows |
| 40,000 characters with neither `if_absent` nor `parents` | 28 (ANALYZE 1, BEGIN 2, INSERT 6, PRAGMA 2, RELEASE 2, SAVEPOINT 2, SELECT 12, UPDATE 1) | ok, 1 rows |

- the 1 MiB save read back whole by ann: True
- what the 1 MiB save keeps: vfs_content 1,048,582 characters; vfs_versions live: 1 row, 0 characters
- grep of the rare word under `output/` by ann: ok, 7 rows

### search, before any index pass

- search 'quokkaword' as the system: ok, 7 rows; paths: ['/tmp/ann/thread-7/output/out_1048576.stdout.txt', '/tmp/ann/thread-7/output/out_108129.stdout.txt', '/tmp/ann/thread-7/output/out_16777216.stdout.txt', '/tmp/ann/thread-7/output/out_40000.stdout.txt', '/tmp/ann/thread-7/output/out_pair.stderr.txt', '/tmp/ann/thread-7/output/out_pair.stdout.txt', '/tmp/ann/thread-7/output/plain.stdout.txt']
- search 'quokkaword' as ann, the folder's own caller: ok, 7 rows; paths: ['/tmp/ann/thread-7/output/out_1048576.stdout.txt', '/tmp/ann/thread-7/output/out_108129.stdout.txt', '/tmp/ann/thread-7/output/out_16777216.stdout.txt', '/tmp/ann/thread-7/output/out_40000.stdout.txt', '/tmp/ann/thread-7/output/out_pair.stderr.txt', '/tmp/ann/thread-7/output/out_pair.stdout.txt', '/tmp/ann/thread-7/output/plain.stdout.txt']
- search 'quokkaword' as bob, who holds `/`: ok, 7 rows; paths: ['/tmp/ann/thread-7/output/out_1048576.stdout.txt', '/tmp/ann/thread-7/output/out_108129.stdout.txt', '/tmp/ann/thread-7/output/out_16777216.stdout.txt', '/tmp/ann/thread-7/output/out_40000.stdout.txt', '/tmp/ann/thread-7/output/out_pair.stderr.txt', '/tmp/ann/thread-7/output/out_pair.stdout.txt', '/tmp/ann/thread-7/output/plain.stdout.txt']

## Postgres 16

- set-up: the folder, two grants and one warming write by ann -> ok, 1 rows

| save | statements | rows answered |
|---|---|---|
| first save, `output/` made, just past the reply, 40,000 characters | 22 (INSERT 7, RELEASE 2, SAVEPOINT 2, SELECT 10, UPDATE 1) | ok, 1 rows |
| a later save, the measured mean, 108,129 characters | 19 (INSERT 6, RELEASE 1, SAVEPOINT 1, SELECT 10, UPDATE 1) | ok, 1 rows |
| a later save, 1 MiB | 19 (INSERT 6, RELEASE 1, SAVEPOINT 1, SELECT 10, UPDATE 1) | ok, 1 rows |
| a later save, 16 MiB, the default output_bytes | 19 (INSERT 6, RELEASE 1, SAVEPOINT 1, SELECT 10, UPDATE 1) | ok, 1 rows |
| a save to a name that stands, `if_absent=True` | 6 (SELECT 6) | vfs.exists |
| both streams, one call of two entries, 40,000 characters each | 19 (INSERT 6, RELEASE 1, SAVEPOINT 1, SELECT 10, UPDATE 1) | ok, 2 rows |
| 40,000 characters with neither `if_absent` nor `parents` | 19 (INSERT 6, RELEASE 1, SAVEPOINT 1, SELECT 10, UPDATE 1) | ok, 1 rows |

- the 1 MiB save read back whole by ann: True
- what the 1 MiB save keeps: vfs_content 1,048,582 characters; vfs_versions live: 1 row, 0 characters
- grep of the rare word under `output/` by ann: ok, 7 rows

### search, before any index pass

- search 'quokkaword' as the system: ok, 7 rows; paths: ['/tmp/ann/thread-7/output/out_1048576.stdout.txt', '/tmp/ann/thread-7/output/out_108129.stdout.txt', '/tmp/ann/thread-7/output/out_16777216.stdout.txt', '/tmp/ann/thread-7/output/out_40000.stdout.txt', '/tmp/ann/thread-7/output/out_pair.stderr.txt', '/tmp/ann/thread-7/output/out_pair.stdout.txt', '/tmp/ann/thread-7/output/plain.stdout.txt']
- search 'quokkaword' as ann, the folder's own caller: ok, 7 rows; paths: ['/tmp/ann/thread-7/output/out_1048576.stdout.txt', '/tmp/ann/thread-7/output/out_108129.stdout.txt', '/tmp/ann/thread-7/output/out_16777216.stdout.txt', '/tmp/ann/thread-7/output/out_40000.stdout.txt', '/tmp/ann/thread-7/output/out_pair.stderr.txt', '/tmp/ann/thread-7/output/out_pair.stdout.txt', '/tmp/ann/thread-7/output/plain.stdout.txt']
- search 'quokkaword' as bob, who holds `/`: ok, 7 rows; paths: ['/tmp/ann/thread-7/output/out_1048576.stdout.txt', '/tmp/ann/thread-7/output/out_108129.stdout.txt', '/tmp/ann/thread-7/output/out_16777216.stdout.txt', '/tmp/ann/thread-7/output/out_40000.stdout.txt', '/tmp/ann/thread-7/output/out_pair.stderr.txt', '/tmp/ann/thread-7/output/out_pair.stdout.txt', '/tmp/ann/thread-7/output/plain.stdout.txt']

The schema probe_part_4 was dropped.

## Read across five runs

- On SQLite a save was 23 statements in every run, whatever the size of its body from 40,000 characters to 16 MiB, and the first save, which also made `output/`, was 26 or 27. The storage's statistics step (a second `BEGIN IMMEDIATE` with reads of `sqlite_stat1`, a `PRAGMA optimize`, and at times `ANALYZE` of a few tables) ran beside one to three saves of each run, at different saves in different runs, and added 4 to 15 statements each time it ran.
- On Postgres every run gave 22 statements for the first save and 19 for each later one, whatever the size of the body.
- A save to a name that stands, with `if_absent=True`, was refused `vfs.exists` in 6 statements on Postgres and 7 on SQLite, and wrote nothing.
- A body is kept once, in `vfs_content`; its first version row is `live` and holds no copy.
- A write of two entries in one call cost what a write of one does, on both engines.
- On both engines, before any index pass, `search` returned every saved file beneath `/tmp` to the system, to `ann`, and to `bob`, who holds a grant at `/` and none at the folder.
