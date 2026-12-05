# What the two probes printed

Run on 2026-12-05 against `dev` at `64179203`, on SQLite 3.53.1, SQLAlchemy 2.0.52 and Python 3.13.18, on four x86-64 cores. No Postgres server was reached: the Postgres statement in section 7 is compiled and never sent. Every time printed is a memo figure and moves from run to run; the counts and the plans do not.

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
