# What the probes printed

The first two sections were run on 2026-12-05 against `dev` at `64179203`, on SQLite 3.53.1, SQLAlchemy 2.0.52 and Python 3.13.18, on four x86-64 cores. No Postgres server was reached: the Postgres statement in section 7 is compiled and never sent. Every time printed is a memo figure and moves from run to run; the counts and the plans do not.

## `probe_call_rows.py`

```text
== 1. a read, with and without a row put behind inside the call
   a read alone: 5 statements on the mount's engine, 0 on the store's
   a read that puts a row behind, counted before it returns: 5 and 0
== 2. flushes
   a flush of 1 row: [('BEGIN IMMEDIATE', '0 binds'), ('INSERT INTO vfs_calls (call_id, parent_call_', '26 binds')]
   a flush of 1024 rows: [('BEGIN IMMEDIATE', '0 binds'), ('INSERT INTO vfs_calls (call_id, parent_call_', '1024 rows of 26 binds')]
   1025 rows put at once: [('BEGIN IMMEDIATE', '0 binds'), ('INSERT INTO vfs_calls (call_id, parent_call_', '1024 rows of 26 binds'), ('BEGIN IMMEDIATE', '0 binds'), ('INSERT INTO vfs_calls (call_id, parent_call_', '26 binds')]
== 3. a flush sent twice
   3 rows put and flushed twice add 3 rows; dropped 0
== 4. one day, 150,000 rows
   filled by upsert_rows in 147 insert statements
   152,053 rows; table 55,656,448 bytes, indexes 12,156,928 bytes: {'ix_vfs_calls_started_at': 6078464, 'sqlite_autoindex_vfs_calls_1': 6078464, 'vfs_calls': 55656448}
   bytes a row: 446 (366 table, 80 indexes)
   30 days of 150,000: 1.87 GiB
   30 days of 200,000: 2.49 GiB
== 5. plans
   destroy chunk: ['SEARCH vfs_calls USING COVERING INDEX sqlite_autoindex_vfs_calls_1 (call_id=?)', 'LIST SUBQUERY 1', 'SEARCH vfs_calls USING INDEX ix_vfs_calls_started_at (started_at<?)']
   calls per actor in a day: ['SEARCH vfs_calls USING INDEX ix_vfs_calls_started_at (started_at>?)', 'USE TEMP B-TREE FOR GROUP BY']
   one caller's calls in a day: ['SEARCH vfs_calls USING INDEX ix_vfs_calls_started_at (started_at>?)']
   the calls of one line, by its window: ['SEARCH vfs_calls USING INDEX ix_vfs_calls_started_at (started_at>? AND started_at<?)']
   the calls of one line, with no window: ['SCAN vfs_calls']
== 6. times (memo figures)
   calls per actor in a day: 1001 rows in 50.7 ms
   one caller's calls in a day: 158 rows in 19.6 ms
   the calls of one line, by its window: 0 rows in 0.8 ms
   the calls of one line, with no window: 0 rows in 12.2 ms
   one destroy chunk removed 5000 rows in 15.3 ms with [('BEGIN IMMEDIATE', '0 binds'), ('DELETE FROM vfs_calls WHERE vfs_calls.call_i', '3 binds')]
== 7. the flush statement compiled for Postgres (no server)
   INSERT INTO vfs_calls (call_id, parent_call_id, started_at, elapsed_ns ... key_m1023)s) ON CONFLICT (call_id) DO NOTHING
   as upsert_rows would send it: 26,624 binds for 1024 rows
   as the spec decides it: INSERT INTO vfs_calls (call_id, parent_call_id, started_at ... d)s, %(job_id)s, %(request_key)s) ON CONFLICT (call_id) DO NOTHING
   26 binds, executed for each row of the flush by the driver
== 8. the interpreter's cost of one row (memo figure)
   building a row: 12.5 microseconds (the stand-in also draws random values)
   put_behind of one row: 1.9 microseconds; statements sent meanwhile: 0
```

## `probe_flush_forms.py`

```text
form                                rows   commit ms  loop pause ms
upsert_rows                            1         1.9            0.7
upsert_rows                           16         5.0            2.9
upsert_rows                           64        14.0           10.9
upsert_rows                          256        50.5           46.2
upsert_rows                         1024       214.0          199.6
insert_rows                            1         1.6            0.8
insert_rows                           16         1.9            0.8
insert_rows                           64         2.9            0.8
insert_rows                          256         4.9            1.3
insert_rows                         1024        12.1            4.5
one row a statement, executemany       1         2.8            0.9
one row a statement, executemany      16         3.3            0.9
one row a statement, executemany      64         3.6            0.9
one row a statement, executemany     256         6.4            1.6
one row a statement, executemany    1024        19.1           11.1
```

## `probe_line_lengths.py`

Run on 2026-12-05 over a directory of recorded sessions, 4.4 GB. The lines ran in an ordinary shell and not in vfs's. The recorder kept at most about 30,000 characters of an output and joined the two streams, so the outputs' tail is cut short and their figures are a floor. It prints lengths alone.

```text
files read: 1,333; lines read: 709,592; stopped early: False
== shell lines: 119,656 measured
   p50: 260 chars
   p90: 960 chars
   p95: 1,800 chars
   p99: 5,640 chars
   p99.9: 15,486 chars
   max: 60,144 chars
   mean: 546 chars
   mean when cut at 4,096: 482 chars
   mean when cut at 8,192: 520 chars
   mean when cut at 16,384: 539 chars
   over  1,024:  11,159  (9.328%)
   over  2,048:   5,198  (4.345%)
   over  4,096:   2,019  (1.688%)
   over  8,192:     581  (0.486%)
   over 16,384:     101  (0.084%)
   over 32,768:      16  (0.013%)
   over 65,536:       0  (0.000%)
== shell lines holding a here-document: 13,627 measured
   p50: 1,546 chars
   p90: 5,241 chars
   p95: 7,714 chars
   p99: 14,957 chars
   p99.9: 32,910 chars
   max: 60,144 chars
   mean: 2,510 chars
   mean when cut at 8,192: 2,282 chars
   over  4,096:   2,008  (14.735%)
   over  8,192:     581  (4.264%)
   over 16,384:     101  (0.741%)
== outputs of shell lines (as the recorder kept them): 86,688 measured
   p50: 1,219 chars
   p90: 7,318 chars
   p95: 11,288 chars
   p99: 21,450 chars
   p99.9: 28,889 chars
   max: 29,984 chars
   mean: 2,806 chars
   mean when cut at 4,096: 1,763 chars
   mean when cut at 8,192: 2,313 chars
   mean when cut at 16,384: 2,690 chars
   over  4,096:  18,117  (20.903%)
   over  8,192:   7,319  (8.445%)
   over 16,384:   1,984  (2.289%)
```

The counts over each bound are of the first run, of 119,630 lines and 86,671 outputs; the means are of a second run minutes later, which read 26 more lines.

## `probe_decided_rows.py`: the tables as decided, with text, on SQLite and on Postgres

Run on 2026-12-05 on the branch `the-action-log-is-measured-as-decided`, cut from `a9867c86`, whose `src/` is the tree the first two probes read. The machine is not theirs: an Apple M1 Pro of ten cores under macOS 26.5, Python 3.13.11, SQLAlchemy 2.0.52, SQLite 3.50.4 as linked by Python, asyncpg 0.31.0 and psycopg 3.3.9. Postgres is 19.0 with pgvector 0.8.7, the image `pgvector/pgvector:pg19` of `docker/compose.test.yml`, run in a container of its own on a volume on Docker Desktop's disk rather than the compose file's memory-backed `tmpfs`, so that a commit pays a real `fsync` and a 30-day table fits; the server ran with the image's settings (`shared_buffers` 128 MB, `default_toast_compression` lz4, `synchronous_commit` on, `autovacuum_naptime` 1 min) in a VM of ten CPUs and 7.7 GiB.

What the probe builds: `vfs_calls` with the 36 columns, types and nullability of decision 5 and the one index of decision 15, `vfs_call_writers` and `vfs_call_losses` as decision 16 words them, and a stand-in of the kind of decision 14 registered on the real `KernelStore`, whose `write` runs the single-row `INSERT … ON CONFLICT (call_id) DO NOTHING` over the flush's rows and then upserts its writer's row in the same transaction. A share of the rows are shell lines, each followed by the verb calls it made, which name it as their parent: at a third, a line and two verb calls; at a half, a line and one. A line's text and its output are cut from the repository's own source and documents (2.67 million characters, some of them outside ASCII), at lengths drawn through the recorded quantiles of `probe_line_lengths.py`; the section `mix` shows the fit. The whole output of a line goes to `stdout`, since the recorder joined the two streams, and `stderr` is empty. Other verbs carry `arguments` of a few to a hundred characters, and one call in twenty is refused with a message. "Random text" is the same lengths drawn from random printable characters, which no engine can compress. The share of a day's calls that are shell lines is not known; a third and a half are the two shares run, and neither is a measurement of vfs.

Times are memo figures from one machine. The first SQLite run below ran beside a Postgres run for its `flush`, `cap` and `build` sections, and those three were run again alone; the quiet run is the one the spec cites. The draft's `probe_flush_forms.py` was run again on this machine so that the draft and the decided table can be compared on one machine.

### SQLite, the whole run

```text
engine sqlite; SQLite 3.50.4; Python 3.13.11; sections ['mix', 'sizes', 'flush', 'cap', 'build', 'complete', 'year']
== mix: the lengths the row maker draws (200,000 draws each), against the recorded ones
   shell line: p50 259, p90 961, p99 5,589, mean cut at 8,192: 519, over 8,192: 0.478%   (recorded: p50 260, p90 960, p99 5,640, mean cut at 8,192: 520, over 8,192: 0.486%)
   output: p50 1,213, p90 7,325, p99 21,771, mean cut at 8,192: 2,296, over 8,192: 8.482%   (recorded: p50 1,219, p90 7,318, p99 21,450, mean cut at 8,192: 2,313, over 8,192: 8.445%)
   corpus the text is cut from: 2,669,688 characters
   (mix: 0 s)
== sizes: one day of 150,000 rows a variant, bytes a row
   text, a third are lines: 1,639 bytes a row (time index 40, primary key 40, table 1,559); text characters a row 979
      a year at 150,000 a day (arithmetic): 83.6 GiB
      a year at 200,000 a day (arithmetic): 111.4 GiB
   text, a half are lines: 2,196 bytes a row (time index 40, primary key 40, table 2,116); text characters a row 1,448
      a year at 150,000 a day (arithmetic): 112.0 GiB
      a year at 200,000 a day (arithmetic): 149.3 GiB
   log_text=False, a third are lines: 445 bytes a row (time index 40, primary key 40, table 365); text characters a row 0
      a year at 150,000 a day (arithmetic): 22.7 GiB
      a year at 200,000 a day (arithmetic): 30.2 GiB
   (sizes: 23 s)
== flush: the rows' single-row statement and the writer's upsert in one transaction (sqlite, aiosqlite)
   rows                        size   flush ms  loop pause ms   (median of 7)
   text, a third are lines        1        9.2            1.2
      sent: [('BEGIN IMMEDIATE', '0 binds'), ('INSERT INTO vfs_calls (call_id, parent_c', '36 binds'), ('INSERT INTO vfs_call_writers (writer, ho', '9 binds')]
   text, a third are lines       64        3.7            1.1
   text, a third are lines     1024       47.5           17.6
      sent: [('BEGIN IMMEDIATE', '0 binds'), ('INSERT INTO vfs_calls (call_id, parent_c', '1024 rows of 36 binds'), ('INSERT INTO vfs_call_writers (writer, ho', '9 binds')]
   log_text=False                 1        7.5            2.3
   log_text=False                64        6.4            1.5
   log_text=False              1024       70.7           22.9
   (flush: 2 s)
== cap: the 36-column multi-row form of 1,024 rows on SQLite
   SQLITE_LIMIT_VARIABLE_NUMBER of the linked SQLite 3.50.4: 32,766
   one multi-row statement: 36,864 binds
   sent whole: refused, OperationalError: too many SQL variables
   the store's upsert_rows, budget 32,700 binds: 2 statements, ['32688 binds', '4176 binds']; 658.8 ms, loop paused 583.9 ms
   (cap: 2 s)
== build: the interpreter's cost of one row, and what a waiting row holds
   a read, small arguments: 8.6 microseconds
   a grep, a 20,000-character pattern: 76.4 microseconds
   a line, three clips of 8,192 and its arguments: 45.0 microseconds
   a line row, three clips of 8,192, ASCII: 25,764 bytes held
   a line row, three clips of 8,192, one character of U+0100 to U+FFFF in each clip, as an em dash: 50,391 bytes held
   a line row, three clips of 8,192, one character past U+FFFF in each clip, as an emoji: 99,549 bytes held
   the widest row without text (16 paths, three 1 KB paths): 6,235 bytes held
   a read row with text: 1,017 bytes held
   a full buffer, 1,024 rows of 'a line row, three clips of 8,192, ASCII' and 15,360 widest without text (arithmetic): 116 MiB
   a full buffer, 1,024 rows of 'a line row, three clips of 8,192, one character of U+0100 to U+FFFF in each clip, as an em dash' and 15,360 widest without text (arithmetic): 141 MiB
   a full buffer, 1,024 rows of 'a line row, three clips of 8,192, one character past U+FFFF in each clip, as an emoji' and 15,360 widest without text (arithmetic): 189 MiB
   (build: 3 s)
== complete: the reader's query of decision 16
   8 writers, 5 losses, a window of one day: 0 rows; first 0.03 ms, then median 0.00 ms
      plan: ['COMPOUND QUERY', 'LEFT-MOST SUBQUERY', 'SCAN vfs_call_losses', 'UNION ALL', 'SCAN vfs_call_writers']
   10,000 writers, 200 losses, a window of one day: 496 rows; first 1.56 ms, then median 1.30 ms
      plan: ['COMPOUND QUERY', 'LEFT-MOST SUBQUERY', 'SCAN vfs_call_losses', 'UNION ALL', 'SCAN vfs_call_writers']
   (complete: 0 s)
== year: a table of 30 days of 150,000 rows, a third of them lines, with text
   filled 5 days in 45 s
   filled 10 days in 81 s
   filled 15 days in 99 s
   filled 20 days in 116 s
   filled 25 days in 133 s
   filled 30 days in 150 s
   4,500,000 rows, 6.85 GiB: 1,634 bytes a row (time index 40, primary key 40, table 1,554)
   calls per actor in a day: 182 rows; first 67.6 ms, then median 66.4 ms
      plan: ['SEARCH vfs_calls USING INDEX ix_vfs_calls_started_at (started_at>? AND started_at<?)', 'USE TEMP B-TREE FOR GROUP BY']
   the slowest verbs in a day, mean and max: 9 rows; first 120.2 ms, then median 64.5 ms
      plan: ['SEARCH vfs_calls USING INDEX ix_vfs_calls_started_at (started_at>? AND started_at<?)', 'USE TEMP B-TREE FOR GROUP BY', 'USE TEMP B-TREE FOR ORDER BY']
   refusals by error_kind in a week: 4 rows; first 238.2 ms, then median 234.2 ms
      plan: ['SEARCH vfs_calls USING INDEX ix_vfs_calls_started_at (started_at>? AND started_at<?)', 'USE TEMP B-TREE FOR GROUP BY']
   one caller's calls in a day: 140 rows; first 37.9 ms, then median 33.9 ms
      plan: ['SEARCH vfs_calls USING INDEX ix_vfs_calls_started_at (started_at>? AND started_at<?)']
   every call of one line, by its window: 2 rows; first 0.0 ms, then median 0.0 ms
      plan: ['SEARCH vfs_calls USING INDEX ix_vfs_calls_started_at (started_at>? AND started_at<?)']
   every call of one line, with no window: 2 rows; first 839.7 ms, then median 840.8 ms
      plan: ['SCAN vfs_calls']
   one line's own row and what it printed: 1 rows; first 0.1 ms, then median 0.0 ms
      plan: ['SEARCH vfs_calls USING INDEX sqlite_autoindex_vfs_calls_1 (call_id=?)']
   destroy chunk plan: ['SEARCH vfs_calls USING COVERING INDEX sqlite_autoindex_vfs_calls_1 (call_id=?)', 'LIST SUBQUERY 1', 'SEARCH vfs_calls USING INDEX ix_vfs_calls_started_at (started_at<?)', 'CREATE BLOOM FILTER']
   destroy chunk 1: 13.3 ms, loop paused 1.0 ms, [('DELETE FROM vfs_calls WHERE vfs_calls.ca', '3 binds')]
   destroy chunk 2: 11.0 ms, loop paused 0.1 ms, [('DELETE FROM vfs_calls WHERE vfs_calls.ca', '3 binds')]
   destroy chunk 3: 10.7 ms, loop paused 0.1 ms, [('DELETE FROM vfs_calls WHERE vfs_calls.ca', '3 binds')]
   destroy chunk 4: 10.8 ms, loop paused 0.1 ms, [('DELETE FROM vfs_calls WHERE vfs_calls.ca', '3 binds')]
   destroy chunk 5: 31.4 ms, loop paused 0.1 ms, [('DELETE FROM vfs_calls WHERE vfs_calls.ca', '3 binds')]
   (year: 158 s)
```

### SQLite, `flush`, `cap` and `build` again, alone

```text
engine sqlite; SQLite 3.50.4; Python 3.13.11; sections ['flush', 'cap', 'build']
== flush: the rows' single-row statement and the writer's upsert in one transaction (sqlite, aiosqlite)
   rows                        size   flush ms  loop pause ms   (median of 15)
   text, a third are lines        1        1.3            0.1
      sent: [('BEGIN IMMEDIATE', '0 binds'), ('INSERT INTO vfs_calls (call_id, parent_c', '36 binds'), ('INSERT INTO vfs_call_writers (writer, ho', '9 binds')]
   text, a third are lines       64        3.1            1.0
   text, a third are lines     1024       18.0            8.4
      sent: [('BEGIN IMMEDIATE', '0 binds'), ('INSERT INTO vfs_calls (call_id, parent_c', '1024 rows of 36 binds'), ('INSERT INTO vfs_call_writers (writer, ho', '9 binds')]
   log_text=False                 1        1.3            0.1
   log_text=False                64        2.6            0.8
   log_text=False              1024       15.4            8.2
   (flush: 1 s)
== cap: the 36-column multi-row form of 1,024 rows on SQLite
   SQLITE_LIMIT_VARIABLE_NUMBER of the linked SQLite 3.50.4: 32,766
   one multi-row statement: 36,864 binds
   sent whole: refused, OperationalError: too many SQL variables
   the store's upsert_rows, budget 32,700 binds: 2 statements, ['32688 binds', '4176 binds']; 253.2 ms, loop paused 212.3 ms
   (cap: 1 s)
== build: the interpreter's cost of one row, and what a waiting row holds
   a read, small arguments: 5.6 microseconds
   a grep, a 20,000-character pattern: 35.6 microseconds
   a line, three clips of 8,192 and its arguments: 20.7 microseconds
   a line row, three clips of 8,192, ASCII: 25,764 bytes held
   a line row, three clips of 8,192, one character of U+0100 to U+FFFF in each clip, as an em dash: 50,391 bytes held
   a line row, three clips of 8,192, one character past U+FFFF in each clip, as an emoji: 99,549 bytes held
   the widest row without text (16 paths, three 1 KB paths): 6,235 bytes held
   a read row with text: 1,017 bytes held
   a full buffer, 1,024 rows of 'a line row, three clips of 8,192, ASCII' and 15,360 widest without text (arithmetic): 116 MiB
   a full buffer, 1,024 rows of 'a line row, three clips of 8,192, one character of U+0100 to U+FFFF in each clip, as an em dash' and 15,360 widest without text (arithmetic): 141 MiB
   a full buffer, 1,024 rows of 'a line row, three clips of 8,192, one character past U+FFFF in each clip, as an emoji' and 15,360 widest without text (arithmetic): 189 MiB
   (build: 2 s)
```

### The draft's `probe_flush_forms.py`, again on this machine

The 26-column draft with no text, for comparison with the quiet run above.

```text
form                                rows   commit ms  loop pause ms
upsert_rows                            1         1.0            0.1
upsert_rows                           16         3.0            2.0
upsert_rows                           64        10.5            8.6
upsert_rows                          256        38.8           35.5
upsert_rows                         1024       169.7          161.1
insert_rows                            1         0.8            0.1
insert_rows                           16         1.0            0.0
insert_rows                           64         1.4            0.2
insert_rows                          256         3.4            0.9
insert_rows                         1024        10.6            4.2
one row a statement, executemany       1         1.0            0.1
one row a statement, executemany      16         1.1            0.1
one row a statement, executemany      64         2.0            0.6
one row a statement, executemany     256         4.1            1.8
one row a statement, executemany    1024        12.1            6.8
```

### Postgres 19, asyncpg, the whole run

`writer upserts sent 7,814` counts every statement that named `vfs_call_writers`, the probe's own 14 reads of `pg_stat_user_tables` among them: the upserts were 7,800, one for each flush. In the table of the `writer` section, `hot` is `n_tup_hot_upd`, `newpage` is `n_tup_newpage_upd` (an update that left the page and so was not heap-only), `dead` is `n_dead_tup`, and the two byte columns are `pg_relation_size` of the table and of its primary key; the snapshot was held from second 180 to second 300 by a `REPEATABLE READ` transaction that had read the table once.

```text
engine postgres; SQLite 3.50.4; Python 3.13.11; sections ['sizes', 'flush', 'complete', 'writer', 'year']
PostgreSQL 19.0 (Debian 19.0-1.pgdg12+1)
   shared_buffers = 128MB
   default_toast_compression = lz4
   autovacuum_naptime = 1min
   synchronous_commit = on
== sizes: one day of 150,000 rows a variant, bytes a row
   text, a third are lines: 1,184 bytes a row (table 670, TOAST 435, TOAST index 6, primary key 50, time index 23); text characters a row 979
      a year at 150,000 a day (arithmetic): 60.4 GiB
      a year at 200,000 a day (arithmetic): 80.5 GiB
   text, a half are lines: 1,511 bytes a row (table 776, TOAST 654, TOAST index 9, primary key 50, time index 23); text characters a row 1,448
      a year at 150,000 a day (arithmetic): 77.0 GiB
      a year at 200,000 a day (arithmetic): 102.7 GiB
   random text, a third are lines: 1,552 bytes a row (table 618, TOAST 851, TOAST index 11, primary key 50, time index 23); text characters a row 981
      a year at 150,000 a day (arithmetic): 79.2 GiB
      a year at 200,000 a day (arithmetic): 105.5 GiB
   log_text=False, a third are lines: 457 bytes a row (table 384, TOAST 0, TOAST index 0, primary key 50, time index 23); text characters a row 0
      a year at 150,000 a day (arithmetic): 23.3 GiB
      a year at 200,000 a day (arithmetic): 31.1 GiB
   (sizes: 22 s)
== flush: the rows' single-row statement and the writer's upsert in one transaction (postgres, asyncpg)
   rows                        size   flush ms  loop pause ms   (median of 15)
   text, a third are lines        1        3.1            0.3
      sent: [('INSERT INTO vfs_m_df465cdd4d.vfs_calls (', '36 binds'), ('INSERT INTO vfs_m_df465cdd4d.vfs_call_wr', '9 binds')]
   text, a third are lines       64        5.9            0.8
   text, a third are lines     1024       42.3            8.8
      sent: [('INSERT INTO vfs_m_df465cdd4d.vfs_calls (', '1024 rows of 36 binds'), ('INSERT INTO vfs_m_df465cdd4d.vfs_call_wr', '9 binds')]
   log_text=False                 1        2.7            0.2
   log_text=False                64        4.9            0.7
   log_text=False              1024       33.0            8.5
   (flush: 2 s)
== complete: the reader's query of decision 16
   8 writers, 5 losses, a window of one day: 0 rows; first 1.83 ms, then median 1.34 ms
      plan: ['Append (actual time=0.018..0.018 rows=0.00 loops=1)', 'Seq Scan on vfs_call_losses (actual time=0.015..0.015 rows=0.00 loops=1)', 'Seq Scan on vfs_call_writers (actual time=0.002..0.002 rows=0.00 loops=1)', 'Execution Time: 0.027 ms']
   10,000 writers, 200 losses, a window of one day: 496 rows; first 3.09 ms, then median 2.27 ms
      plan: ['Append (actual time=0.103..0.805 rows=496.00 loops=1)', 'Seq Scan on vfs_call_losses (actual time=0.103..0.120 rows=2.00 loops=1)', 'Seq Scan on vfs_call_writers (actual time=0.067..0.626 rows=494.00 loops=1)', 'Execution Time: 0.852 ms']
   (complete: 0 s)
== writer: one writer's row upserted at every flush, 20 flushes a second; 180 s alone, 120 s beside a transaction that holds a snapshot open, 90 s after it ends
   seconds  flushes  inserts  updates  hot  newpage  dead  live  autovacuums  table bytes  key bytes
         0        0  0  0  0  0  0  0  0  0  8192
        30      600  1  593  593  0  43  1  0  8192  16384
        60     1200  1  1190  1190  0  44  1  0  8192  16384
        90     1800  1  1789  1789  0  38  1  0  8192  16384
       120     2400  1  2385  2385  0  34  1  0  8192  16384
       150     3000  1  2985  2985  0  29  1  0  8192  16384
       180     3600  1  3589  3589  0  24  1  0  8192  16384
       210     4200  1  4184  4175  9  595  1  0  81920  16384
       240     4800  1  4786  4767  19  1200  1  1  163840  16384
       270     5400  1  5384  5355  29  1798  1  1  245760  16384
       300     6000  1  5990  5951  39  0  1  2  327680  16384
       330     6600  1  6589  6550  39  49  1  2  327680  16384
       360     7200  1  7185  7146  39  45  1  2  327680  16384
       391     7800  1  7784  7745  39  39  1  2  327680  16384
   flushes 7,800 in 391 s; writer upserts sent 7,814; rows written 7,800
   (writer: 391 s)
== year: a table of 30 days of 150,000 rows, a third of them lines, with text
   filled 5 days in 26 s
   filled 10 days in 53 s
   filled 15 days in 79 s
   filled 20 days in 109 s
   filled 25 days in 143 s
   filled 30 days in 168 s
   4,500,000 rows, 4.95 GiB: 1,180 bytes a row (table 669, TOAST 433, TOAST index 6, primary key 50, time index 22)
   calls per actor in a day: 182 rows; first 35.3 ms, then median 26.0 ms
      plan: ['Finalize GroupAggregate (actual time=43.288..45.084 rows=182.00 loops=1)', 'Gather Merge (actual time=43.283..44.989 rows=546.00 loops=1)', 'Sort (actual time=41.110..41.123 rows=182.00 loops=3)', 'Partial HashAggregate (actual time=41.022..41.038 rows=182.00 loops=3)', 'Parallel Index Scan using ix_vfs_calls_started_at on vfs_calls (actual time=0.045..32.818 rows=50000.00 loops=3)', 'Execution Time: 45.138 ms']
   the slowest verbs in a day, mean and max: 9 rows; first 27.8 ms, then median 24.0 ms
      plan: ['Sort (actual time=23.703..26.577 rows=9.00 loops=1)', 'Finalize GroupAggregate (actual time=23.680..26.565 rows=9.00 loops=1)', 'Gather Merge (actual time=23.646..26.523 rows=27.00 loops=1)', 'Sort (actual time=21.827..21.828 rows=9.00 loops=3)', 'Partial HashAggregate (actual time=21.784..21.786 rows=9.00 loops=3)', 'Parallel Index Scan using ix_vfs_calls_started_at on vfs_calls (actual time=0.013..13.315 rows=50000.00 loops=3)', 'Execution Time: 26.619 ms']
   refusals by error_kind in a week: 4 rows; first 204.1 ms, then median 201.3 ms
      plan: ['Finalize GroupAggregate (actual time=240.609..242.794 rows=4.00 loops=1)', 'Gather Merge (actual time=240.604..242.788 rows=12.00 loops=1)', 'Sort (actual time=238.747..238.747 rows=4.00 loops=3)', 'Partial HashAggregate (actual time=238.730..238.730 rows=4.00 loops=3)', 'Parallel Index Scan using ix_vfs_calls_started_at on vfs_calls (actual time=0.137..234.002 rows=25632.00 loops=3)', 'Execution Time: 242.825 ms']
   one caller's calls in a day: 140 rows; first 37.8 ms, then median 37.7 ms
      plan: ['Index Scan using ix_vfs_calls_started_at on vfs_calls (actual time=0.200..36.356 rows=140.00 loops=1)', 'Execution Time: 36.392 ms']
   every call of one line, by its window: 2 rows; first 2.0 ms, then median 1.3 ms
      plan: ['Index Scan using ix_vfs_calls_started_at on vfs_calls (actual time=0.009..0.010 rows=2.00 loops=1)', 'Execution Time: 0.019 ms']
   every call of one line, with no window: 2 rows; first 272.0 ms, then median 281.0 ms
      plan: ['Gather (actual time=493.216..495.068 rows=2.00 loops=1)', 'Parallel Seq Scan on vfs_calls (actual time=489.607..490.929 rows=0.67 loops=3)', 'Execution Time: 495.077 ms']
   one line's own row and what it printed: 1 rows; first 2.6 ms, then median 1.8 ms
      plan: ['Index Scan using vfs_calls_pkey on vfs_calls (actual time=0.044..0.044 rows=1.00 loops=1)', 'Execution Time: 0.053 ms']
   destroy chunk plan: ['Delete on vfs_calls', 'Nested Loop', 'HashAggregate', 'Subquery Scan on unnamed_subquery', 'Limit', 'Index Scan using ix_vfs_calls_started_at on vfs_calls vfs_calls_1', 'Index Scan using vfs_calls_pkey on vfs_calls']
   destroy chunk 1: 28.3 ms, loop paused 1.8 ms, [('DELETE FROM vfs_m_72a4fdfb51.vfs_calls W', '2 binds')]
   destroy chunk 2: 28.0 ms, loop paused 0.3 ms, [('DELETE FROM vfs_m_72a4fdfb51.vfs_calls W', '2 binds')]
   destroy chunk 3: 26.8 ms, loop paused 0.3 ms, [('DELETE FROM vfs_m_72a4fdfb51.vfs_calls W', '2 binds')]
   destroy chunk 4: 26.9 ms, loop paused 0.3 ms, [('DELETE FROM vfs_m_72a4fdfb51.vfs_calls W', '2 binds')]
   destroy chunk 5: 29.6 ms, loop paused 0.2 ms, [('DELETE FROM vfs_m_72a4fdfb51.vfs_calls W', '2 binds')]
   (year: 178 s)
```

### Postgres 19, asyncpg, `year` on one day of rows

Run for the plans a small table is given: with one day standing, the planner reads the whole table where the 30-day table used the time index.

```text
== year: a table of 1 days of 150,000 rows, a third of them lines, with text
   filled 1 days in 5 s
   150,000 rows, 0.16 GiB: 1,178 bytes a row (table 670, TOAST 430, TOAST index 6, primary key 50, time index 23)
   calls per actor in a day: 182 rows; first 24.5 ms, then median 22.6 ms
      plan: ['Finalize GroupAggregate (actual time=22.396..23.922 rows=182.00 loops=1)', 'Gather Merge (actual time=22.376..23.848 rows=546.00 loops=1)', 'Sort (actual time=20.664..20.679 rows=182.00 loops=3)', 'Partial HashAggregate (actual time=20.571..20.586 rows=182.00 loops=3)', 'Parallel Seq Scan on vfs_calls (actual time=0.122..13.169 rows=50000.00 loops=3)', 'Execution Time: 23.959 ms']
   the slowest verbs in a day, mean and max: 9 rows; first 24.2 ms, then median 21.4 ms
      plan: ['Sort (actual time=20.595..22.409 rows=9.00 loops=1)', 'Finalize GroupAggregate (actual time=20.576..22.398 rows=9.00 loops=1)', 'Gather Merge (actual time=20.566..22.383 rows=27.00 loops=1)', 'Sort (actual time=18.990..18.991 rows=9.00 loops=3)', 'Partial HashAggregate (actual time=18.958..18.960 rows=9.00 loops=3)', 'Parallel Seq Scan on vfs_calls (actual time=0.099..11.956 rows=50000.00 loops=3)', 'Execution Time: 22.440 ms']
   refusals by error_kind in a week: 4 rows; first 19.4 ms, then median 19.0 ms
      plan: ['Finalize GroupAggregate (actual time=13.378..15.144 rows=4.00 loops=1)', 'Gather Merge (actual time=13.374..15.139 rows=12.00 loops=1)', 'Sort (actual time=11.923..11.924 rows=4.00 loops=3)', 'Partial HashAggregate (actual time=11.906..11.907 rows=4.00 loops=3)', 'Parallel Seq Scan on vfs_calls (actual time=0.133..11.395 rows=3699.00 loops=3)', 'Execution Time: 15.168 ms']
   one caller's calls in a day: 146 rows; first 18.6 ms, then median 17.4 ms
      plan: ['Gather Merge (actual time=12.665..15.119 rows=146.00 loops=1)', 'Sort (actual time=11.183..11.186 rows=48.67 loops=3)', 'Parallel Seq Scan on vfs_calls (actual time=0.765..11.131 rows=48.67 loops=3)', 'Execution Time: 15.146 ms']
   every call of one line, by its window: 2 rows; first 2.7 ms, then median 1.9 ms
      plan: ['Index Scan using ix_vfs_calls_started_at on vfs_calls (actual time=0.010..0.012 rows=2.00 loops=1)', 'Execution Time: 0.022 ms']
   every call of one line, with no window: 2 rows; first 23.4 ms, then median 21.6 ms
      plan: ['Seq Scan on vfs_calls (actual time=11.343..21.778 rows=2.00 loops=1)', 'Execution Time: 21.793 ms']
   one line's own row and what it printed: 1 rows; first 2.0 ms, then median 1.6 ms
      plan: ['Index Scan using vfs_calls_pkey on vfs_calls (actual time=0.036..0.036 rows=1.00 loops=1)', 'Execution Time: 0.047 ms']
   destroy chunk plan: ['Delete on vfs_calls', 'Hash Semi Join', 'Seq Scan on vfs_calls', 'Hash', 'Subquery Scan on unnamed_subquery', 'Limit', 'Index Scan using ix_vfs_calls_started_at on vfs_calls vfs_calls_1']
   destroy chunk 1: 42.6 ms, loop paused 0.4 ms, [('DELETE FROM vfs_m_3bb34bc71d.vfs_calls W', '2 binds')]
   destroy chunk 2: 35.9 ms, loop paused 0.1 ms, [('DELETE FROM vfs_m_3bb34bc71d.vfs_calls W', '2 binds')]
   destroy chunk 3: 35.7 ms, loop paused 0.1 ms, [('DELETE FROM vfs_m_3bb34bc71d.vfs_calls W', '2 binds')]
   destroy chunk 4: 34.6 ms, loop paused 0.2 ms, [('DELETE FROM vfs_m_3bb34bc71d.vfs_calls W', '2 binds')]
   destroy chunk 5: 38.4 ms, loop paused 0.1 ms, [('DELETE FROM vfs_m_3bb34bc71d.vfs_calls W', '2 binds')]
   (year: 6 s)
```

### Postgres 19, psycopg, `flush`

```text
engine postgres; SQLite 3.50.4; Python 3.13.11; sections ['flush']
PostgreSQL 19.0 (Debian 19.0-1.pgdg12+1)
   shared_buffers = 128MB
   default_toast_compression = lz4
   autovacuum_naptime = 1min
   synchronous_commit = on
== flush: the rows' single-row statement and the writer's upsert in one transaction (postgres, psycopg)
   rows                        size   flush ms  loop pause ms   (median of 15)
   text, a third are lines        1        4.0            0.2
      sent: [('INSERT INTO vfs_m_87d28f7d61.vfs_calls (', '36 binds'), ('INSERT INTO vfs_m_87d28f7d61.vfs_call_wr', '9 binds')]
   text, a third are lines       64        8.4            2.0
   text, a third are lines     1024       52.9           14.8
      sent: [('INSERT INTO vfs_m_87d28f7d61.vfs_calls (', '1024 rows of 36 binds'), ('INSERT INTO vfs_m_87d28f7d61.vfs_call_wr', '9 binds')]
   log_text=False                 1        3.1            0.4
   log_text=False                64        6.5            2.3
   log_text=False              1024       48.9           14.8
   (flush: 3 s)
```

The SQLite run's `flush` printed "median of 7" because it ran before the probe's repeats were raised to fifteen; every other run is the probe as committed.

## `probe_buffer_bytes.py`: what a waiting row holds at its widest, and the buffer with the flush in flight

Run on 2026-12-05 against `dev` at `64179203` (the branch holds `origin/dev` at that commit and is not behind it), on Python 3.13.11 and the ten-core machine, with no database reached. The rows are the decided shape with the column `entry_id` added (37 values), every text column at its full width. The bytes are measured with `tracemalloc` over 256 rows and move a little from run to run; the buffer totals are arithmetic from them.

```text
== bytes held by one waiting row at its widest, measured over 256 rows
   ASCII, without text, subjects shared: 7,854 bytes
   ASCII, with five values of 8,192, subjects shared: 48,999 bytes
   ASCII, without text, its own subjects: 24,388 bytes
   ASCII, with five values of 8,192, its own subjects: 65,553 bytes
   one character of U+0100 to U+FFFF in each value (an em dash), without text, subjects shared: 14,382 bytes
   one character of U+0100 to U+FFFF in each value (an em dash), with five values of 8,192, subjects shared: 96,592 bytes
   one character of U+0100 to U+FFFF in each value (an em dash), without text, its own subjects: 47,467 bytes
   one character of U+0100 to U+FFFF in each value (an em dash), with five values of 8,192, its own subjects: 129,677 bytes
   one character past U+FFFF in each value (an emoji), without text, subjects shared: 27,190 bytes
   one character past U+FFFF in each value (an emoji), with five values of 8,192, subjects shared: 191,330 bytes
   one character past U+FFFF in each value (an emoji), without text, its own subjects: 93,303 bytes
   one character past U+FFFF in each value (an emoji), with five values of 8,192, its own subjects: 257,443 bytes
== the buffer's worst case (arithmetic from the rows above)
   ASCII, one caller: 17,408 rows, 1,024 with text: 171 MiB
   ASCII, every row a different caller: 17,408 rows, 1,024 with text: 445 MiB
   one character of U+0100 to U+FFFF in each value (an em dash), one caller: 17,408 rows, 1,024 with text: 319 MiB
   one character of U+0100 to U+FFFF in each value (an em dash), every row a different caller: 17,408 rows, 1,024 with text: 868 MiB
   one character past U+FFFF in each value (an emoji), one caller: 17,408 rows, 1,024 with text: 612 MiB
   one character past U+FFFF in each value (an emoji), every row a different caller: 17,408 rows, 1,024 with text: 1,709 MiB
== the same with no row shed, every one of the 17,408 rows with text (arithmetic)
   ASCII, one caller: 0.79 GiB
   ASCII, every row a different caller: 1.06 GiB
   one character of U+0100 to U+FFFF in each value (an em dash), one caller: 1.57 GiB
   one character of U+0100 to U+FFFF in each value (an em dash), every row a different caller: 2.10 GiB
   one character past U+FFFF in each value (an emoji), one caller: 3.10 GiB
   one character past U+FFFF in each value (an emoji), every row a different caller: 4.17 GiB
```
