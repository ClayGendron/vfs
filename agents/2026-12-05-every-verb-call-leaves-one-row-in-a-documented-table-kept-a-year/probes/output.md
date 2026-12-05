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
