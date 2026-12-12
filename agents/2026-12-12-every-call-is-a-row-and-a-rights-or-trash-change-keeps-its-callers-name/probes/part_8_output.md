Output of the three probes of part 8, run on 2026-12-12 at `dev` `e1a5c77f`, Python 3.13.18, SQLite as the interpreter ships it and PostgreSQL 16.16 on the same machine. Every time is one run on a shared four-core machine and is read for its size, not its last digit.

# `probes/part_8_what_removing_a_days_expired_calls_costs.py`

## SQLite

1,000,000 calls stand over 7 days, 142,857 a day, one subject row a call.

### parents after dependents

- One day removed in 58 chunks, 6.6 s in all: median 114 ms a chunk, longest 190 ms, 1 statements a chunk.
- Plan, delete subjects: SEARCH probe_call_subjects USING COVERING INDEX sqlite_autoindex_probe_call_subjects_1 (call_id=?) / LIST SUBQUERY 3 / SEARCH probe_call_subjects USING COVERING INDEX sqlite_autoindex_probe_call_subjects_1 (call_id=?) / LIST SUBQUERY 1 / SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at<?) / LIST SUBQUERY 2
- The plan is the first chunk's, which removes subject rows only; the calls go once those are gone.

### by time

- One day removed in 29 chunks, 2.5 s in all: median 88 ms a chunk, longest 118 ms, 2 statements a chunk.
- Plan, delete subjects: SEARCH probe_call_subjects USING COVERING INDEX sqlite_autoindex_probe_call_subjects_1 (call_id=?) / LIST SUBQUERY 1 / SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at<?)
- Plan, delete calls: SEARCH probe_calls USING COVERING INDEX sqlite_autoindex_probe_calls_1 (call_id=?) / LIST SUBQUERY 1 / SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at<?)

### by key

- One day removed in 29 chunks, 2.2 s in all: median 78 ms a chunk, longest 93 ms, 3 statements a chunk.
- Plan, select calls: SEARCH probe_calls USING COVERING INDEX sqlite_autoindex_probe_calls_1 (call_id<?)
- Plan, delete subjects: SEARCH probe_call_subjects USING INDEX sqlite_autoindex_probe_call_subjects_1 (call_id<?)
- Plan, delete calls: SEARCH probe_calls USING INDEX sqlite_autoindex_probe_calls_1 (call_id<?)

### One chunk held open, by key

- A chunk of 5,000 calls ran 40 ms and was held open, not committed.
- Beside it, a reader of one heavy caller's day returned 1,472 rows in 10.7 ms.
- Beside it, a reader still sees a call older than the cutoff: True.
- Beside it, a flush of 1,024 calls waited until the chunk committed, 399 ms in all.
- SQLite has one writer, so a flush waits for a chunk and never for a pass.

### Two removers at once

- Not run on SQLite: it has one writer, and the store takes it first, so two removers go in turn.

### A pass that finds nothing, by key

- Median 1.6 ms, 3 statements.

## Postgres

1,000,000 calls stand over 7 days, 142,857 a day, one subject row a call.

### parents after dependents

- One day removed in 58 chunks, 14.0 s in all: median 227 ms a chunk, longest 461 ms, 1 statements a chunk.
- Plan, delete subjects: Delete on probe_call_subjects  (cost=4808.42..29467.67 rows=0 width=0) / ->  Hash Semi Join  (cost=4808.42..29467.67 rows=5000 width=68) / Hash Cond: ((probe_call_subjects.call_id = "ANY_subquery".call_id) AND ((probe_call_subjects.principal_id)::text = ("ANY / ->  Seq Scan on probe_call_subjects  (cost=0.00..19348.00 rows=1000000 width=44) / ->  Hash  (cost=4733.42..4733.42 rows=5000 width=100) / ->  Subquery Scan on "ANY_subquery"  (cost=0.85..4733.42 rows=5000 width=100)
- The plan is the first chunk's, which removes subject rows only; the calls go once those are gone.

### by time

- One day removed in 29 chunks, 2.8 s in all: median 101 ms a chunk, longest 119 ms, 2 statements a chunk.
- Plan, delete subjects: Delete on probe_call_subjects  (cost=402.44..22431.07 rows=0 width=0) / ->  Hash Semi Join  (cost=402.44..22431.07 rows=5000 width=46) / Hash Cond: (probe_call_subjects.call_id = "ANY_subquery".call_id) / ->  Seq Scan on probe_call_subjects  (cost=0.00..19348.00 rows=1000000 width=22) / ->  Hash  (cost=339.94..339.94 rows=5000 width=56) / ->  Subquery Scan on "ANY_subquery"  (cost=0.42..339.94 rows=5000 width=56)
- Plan, delete calls: Delete on probe_calls  (cost=352.87..33031.19 rows=0 width=0) / ->  Nested Loop  (cost=352.87..33031.19 rows=5000 width=46) / ->  HashAggregate  (cost=352.44..402.44 rows=5000 width=56) / Group Key: "ANY_subquery".call_id / ->  Subquery Scan on "ANY_subquery"  (cost=0.42..339.94 rows=5000 width=56) / ->  Limit  (cost=0.42..289.94 rows=5000 width=24)

### by key

- One day removed in 29 chunks, 1.4 s in all: median 49 ms a chunk, longest 64 ms, 3 statements a chunk.
- Plan, select calls: Limit  (cost=312.04..312.10 rows=1 width=16) / ->  Index Only Scan using probe_calls_pkey on probe_calls  (cost=0.42..26492.91 rows=424999 width=16) / Index Cond: (call_id < '01a23e59-c400-0000-0000-000000000000'::uuid)
- Plan, delete subjects: Delete on probe_call_subjects  (cost=0.00..21848.00 rows=0 width=0) / ->  Seq Scan on probe_call_subjects  (cost=0.00..21848.00 rows=285000 width=6) / Filter: (call_id <= '01a23961-8bd3-83d2-23e0-a581bb306074'::uuid)
- Plan, delete calls: Delete on probe_calls  (cost=0.42..17769.92 rows=0 width=0) / ->  Index Scan using probe_calls_pkey on probe_calls  (cost=0.42..17769.92 rows=285000 width=6) / Index Cond: (call_id <= '01a23961-8bd3-83d2-23e0-a581bb306074'::uuid)

### One chunk held open, by key

- A chunk of 5,000 calls ran 45 ms and was held open, not committed.
- Beside it, a reader of one heavy caller's day returned 1,472 rows in 20.7 ms.
- Beside it, a reader still sees a call older than the cutoff: True.
- Beside it, a flush of 1,024 calls returned in 62 ms, before the chunk committed.

### Two removers at once

- Two removers at once, by key: 142,857 expired before, 0 after, 1366 ms; 29 chunks; 0 chunks.
- Two removers at once, by time: 142,857 expired before, 0 after, 1590 ms; 1 chunks; 28 chunks.

### A pass that finds nothing, by key

- Median 9.6 ms, 3 statements.

## A call's id with no row

- The clock read, the id made, and the current call set, read and reset: 3.39 µs a call.

# `probes/part_8_which_plan_postgres_picks_when_its_statistics_are_stale.py`

The first column is the share of the table that lies at or below the bound when the statistics were gathered. Each line is the scan Postgres plans for `DELETE ... WHERE call_id <= :bound` on that table.

```
  0.5% probe_call_subjects  ->  Index Scan using probe_call_subjects_pkey on probe_call_subjects  (cost=0.42..7163.80 rows=
  0.5% probe_calls          ->  Index Scan using probe_calls_pkey on probe_calls  (cost=0.42..318.93 rows=5000 width=6)
  2.0% probe_call_subjects  ->  Bitmap Heap Scan on probe_call_subjects  (cost=548.67..10467.82 rows=15000 width=6)
  2.0% probe_calls          ->  Index Scan using probe_calls_pkey on probe_calls  (cost=0.42..1564.92 rows=25000 width=6)
  5.0% probe_call_subjects  ->  Bitmap Heap Scan on probe_call_subjects  (cost=1645.17..11555.67 rows=45000 width=6)
  5.0% probe_calls          ->  Index Scan using probe_calls_pkey on probe_calls  (cost=0.42..3431.93 rows=55000 width=6)
 10.0% probe_call_subjects  ->  Bitmap Heap Scan on probe_call_subjects  (cost=3468.68..14004.17 rows=95000 width=6)
 10.0% probe_calls          ->  Index Scan using probe_calls_pkey on probe_calls  (cost=0.42..6549.93 rows=105000 width=6)
 15.0% probe_call_subjects  ->  Bitmap Heap Scan on probe_call_subjects  (cost=5292.18..16452.67 rows=145000 width=6)
 15.0% probe_calls          ->  Index Scan using probe_calls_pkey on probe_calls  (cost=0.42..9041.92 rows=145000 width=6)
 20.0% probe_call_subjects  ->  Bitmap Heap Scan on probe_call_subjects  (cost=7115.68..18901.17 rows=195000 width=6)
 20.0% probe_calls          ->  Index Scan using probe_calls_pkey on probe_calls  (cost=0.42..12780.92 rows=205000 width=6)
 30.0% probe_call_subjects  ->  Seq Scan on probe_call_subjects  (cost=0.00..21848.00 rows=295000 width=6)
 30.0% probe_calls          ->  Index Scan using probe_calls_pkey on probe_calls  (cost=0.42..19015.92 rows=305000 width=6)
```

With the rows below 20% really removed and the statistics left as they were, the next chunk's two deletes, as planned and then with sequential scans turned off:

```
stale 20% probe_call_subjects Delete on probe_call_subjects  (cost=7477.18..19387.67 rows=0 width=0) (actual time=29.470..29.471 rows=0 loop / ->  Bitmap Heap Scan on probe_call_subjects  (cost=7477.18..19387.67 rows=205000 width=6) (actual time=27.515. / Recheck Cond: (call_id <= '01a2364a-8880-0000-0000-000000000000'::uuid) / Execution Time: 29.496 ms
stale 20% probe_calls Delete on probe_calls  (cost=0.42..12780.92 rows=0 width=0) (actual time=30.254..30.255 rows=0 loops=1) / ->  Index Scan using probe_calls_pkey on probe_calls  (cost=0.42..12780.92 rows=205000 width=6) (actual time=2 / Index Cond: (call_id <= '01a2364a-8880-0000-0000-000000000000'::uuid) / Execution Time: 30.294 ms
no seqscan probe_call_subjects Delete on probe_call_subjects  (cost=7477.18..19387.67 rows=0 width=0) (actual time=10.105..10.106 rows=0 loop / ->  Bitmap Heap Scan on probe_call_subjects  (cost=7477.18..19387.67 rows=205000 width=6) (actual time=8.438.. / Recheck Cond: (call_id <= '01a2364a-8880-0000-0000-000000000000'::uuid) / Execution Time: 10.128 ms
no seqscan probe_calls Delete on probe_calls  (cost=0.42..12780.92 rows=0 width=0) (actual time=3.326..3.327 rows=0 loops=1) / ->  Index Scan using probe_calls_pkey on probe_calls  (cost=0.42..12780.92 rows=205000 width=6) (actual time=1 / Index Cond: (call_id <= '01a2364a-8880-0000-0000-000000000000'::uuid) / Execution Time: 3.342 ms
```

With the rows below 40% really removed and the statistics left as they were, the next chunk's deletes as a range below the bound, and as a range from the oldest standing id to the bound:

```
stale 40%, one-sided       probe_call_subjects  Seq Scan on probe_call_subjects (cost=0.00..21848.00 rows=405000)  Execution Time: 49.711 ms
stale 40%, from the oldest probe_call_subjects  Index Scan using probe_call_subjects_pkey (cost=0.42..8.45 rows=1)  Execution Time: 3.059 ms
stale 40%, one-sided       probe_calls          Index Scan using probe_calls_pkey (cost=0.42..25246.92 rows=405000)  Execution Time: 6.239 ms
stale 40%, from the oldest probe_calls          Index Scan using probe_calls_pkey (cost=0.42..8.45 rows=1)  Execution Time: 3.475 ms
```

# `probes/part_8_what_a_log_in_memory_costs.py`

- first touch of a kernel store in memory: median 8.9 ms, longest 15.6 ms
- the two tables and five indexes made in memory: 5.0 ms
- a flush of 1,024 calls in memory: median 37 ms; first 30 ms
- 102,400 calls with no text take 56 MB, 549 bytes a call
- a flush of one call in memory: median 1.70 ms
