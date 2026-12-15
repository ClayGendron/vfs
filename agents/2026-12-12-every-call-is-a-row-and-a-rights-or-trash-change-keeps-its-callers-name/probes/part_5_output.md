Output of `probes/part_5_what_the_subjects_and_the_lookups_cost.py`, run on 2026-12-12 at `dev` `e1a5c77f`, Python 3.13.18, SQLite as the interpreter ships it and PostgreSQL 16.16 on the same machine. Times are one machine's and are for comparison between layouts only.

Standing calls: 1,000,000 over 7 days; 1,000 callers, 10 of them making 15% of the calls.

## SQLite

### text id, subjects as JSON, key and time

- A flush of 1,024 calls into 1,000,000 standing: median 18 ms, 1 statements.
- Bytes for each call: 354 in all. `probe_calls` 274, `sqlite_autoindex_probe_calls_1` 40, `ix_probe_calls_started_at` 40.
- One day of an ordinary caller, by actor: 91 rows, 23.9 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?)
- One day of an ordinary caller, by subject: 119 rows, 28.9 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?)
- One day of a heavy caller, by actor: 1,487 rows, 24.6 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?)
- One day of a heavy caller, by subject: 2,131 rows, 29.1 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?)

### text id, child table, key and time

- A flush of 1,024 calls into 1,000,000 standing: median 21 ms, 2 statements.
- Bytes for each call: 443 in all. `probe_calls` 242, `sqlite_autoindex_probe_calls_1` 40, `ix_probe_calls_started_at` 40, `probe_call_subjects` 56, `sqlite_autoindex_probe_call_subjects_1` 65.
- One day of an ordinary caller, by actor: 91 rows, 19.2 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?)
- One day of an ordinary caller, by subject: 119 rows, 59.3 ms. Plan: SEARCH c USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?) / SEARCH s USING COVERING INDEX sqlite_autoindex_probe_call_subjects_1 (call_id=? AND principal_id=?)
- One day of a heavy caller, by actor: 1,487 rows, 25.2 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?)
- One day of a heavy caller, by subject: 2,131 rows, 59.6 ms. Plan: SEARCH c USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?) / SEARCH s USING COVERING INDEX sqlite_autoindex_probe_call_subjects_1 (call_id=? AND principal_id=?)

### text id, child table, actor and subject by id

- A flush of 1,024 calls into 1,000,000 standing: median 57 ms, 2 statements.
- Bytes for each call: 570 in all. `probe_calls` 242, `sqlite_autoindex_probe_calls_1` 40, `ix_probe_calls_started_at` 40, `ix_probe_calls_actor` 62, `probe_call_subjects` 56, `sqlite_autoindex_probe_call_subjects_1` 65, `ix_probe_call_subjects_principal` 65.
- One day of an ordinary caller, by actor: 91 rows, 0.6 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_actor (actor=? AND started_at>? AND started_at<?)
- One day of an ordinary caller, by subject: 119 rows, 3.3 ms. Plan: SEARCH s USING COVERING INDEX ix_probe_call_subjects_principal (principal_id=?) / SEARCH c USING INDEX sqlite_autoindex_probe_calls_1 (call_id=?)
- One day of a heavy caller, by actor: 1,487 rows, 3.8 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_actor (actor=? AND started_at>? AND started_at<?)
- One day of a heavy caller, by subject: 2,131 rows, 38.3 ms. Plan: SEARCH s USING COVERING INDEX ix_probe_call_subjects_principal (principal_id=?) / SEARCH c USING INDEX sqlite_autoindex_probe_calls_1 (call_id=?)

### text id, child table, actor and subject by time

- A flush of 1,024 calls into 1,000,000 standing: median 57 ms, 2 statements.
- Bytes for each call: 597 in all. `probe_calls` 242, `sqlite_autoindex_probe_calls_1` 40, `ix_probe_calls_actor` 62, `ix_probe_calls_started_at` 40, `probe_call_subjects` 84, `sqlite_autoindex_probe_call_subjects_1` 65, `ix_probe_call_subjects_principal` 65.
- One day of an ordinary caller, by actor: 91 rows, 0.6 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_actor (actor=? AND started_at>? AND started_at<?)
- One day of an ordinary caller, by subject: 119 rows, 0.8 ms. Plan: SEARCH s USING INDEX ix_probe_call_subjects_principal (principal_id=? AND started_at>? AND started_at<?) / SEARCH c USING INDEX sqlite_autoindex_probe_calls_1 (call_id=?)
- One day of a heavy caller, by actor: 1,487 rows, 3.9 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_actor (actor=? AND started_at>? AND started_at<?)
- One day of a heavy caller, by subject: 2,131 rows, 9.4 ms. Plan: SEARCH s USING INDEX ix_probe_call_subjects_principal (principal_id=? AND started_at>? AND started_at<?) / SEARCH c USING INDEX sqlite_autoindex_probe_calls_1 (call_id=?)

### binary id, subjects as JSON, key and time

- A flush of 1,024 calls into 1,000,000 standing: median 22 ms, 1 statements.
- Bytes for each call: 325 in all. `probe_calls` 257, `sqlite_autoindex_probe_calls_1` 29, `ix_probe_calls_started_at` 40.
- One day of an ordinary caller, by actor: 91 rows, 24.3 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?)
- One day of an ordinary caller, by subject: 119 rows, 33.9 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?)
- One day of a heavy caller, by actor: 1,487 rows, 23.6 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?)
- One day of a heavy caller, by subject: 2,131 rows, 28.7 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_started_at (started_at>? AND started_at<?)

### binary id, child table, actor and subject by time

- A flush of 1,024 calls into 1,000,000 standing: median 85 ms, 2 statements.
- Bytes for each call: 551 in all. `probe_calls` 228, `sqlite_autoindex_probe_calls_1` 29, `ix_probe_calls_started_at` 40, `ix_probe_calls_actor` 62, `probe_call_subjects` 73, `sqlite_autoindex_probe_call_subjects_1` 54, `ix_probe_call_subjects_principal` 65.
- One day of an ordinary caller, by actor: 91 rows, 1.1 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_actor (actor=? AND started_at>? AND started_at<?)
- One day of an ordinary caller, by subject: 119 rows, 2.1 ms. Plan: SEARCH s USING INDEX ix_probe_call_subjects_principal (principal_id=? AND started_at>? AND started_at<?) / SEARCH c USING INDEX sqlite_autoindex_probe_calls_1 (call_id=?)
- One day of a heavy caller, by actor: 1,487 rows, 5.2 ms. Plan: SEARCH probe_calls USING INDEX ix_probe_calls_actor (actor=? AND started_at>? AND started_at<?)
- One day of a heavy caller, by subject: 2,131 rows, 11.4 ms. Plan: SEARCH s USING INDEX ix_probe_call_subjects_principal (principal_id=? AND started_at>? AND started_at<?) / SEARCH c USING INDEX sqlite_autoindex_probe_calls_1 (call_id=?)

## Postgres

### text id, subjects as JSON, key and time

- A flush of 1,024 calls into 1,000,000 standing: median 28 ms, 1 statements.
- Bytes for each call: 355 in all. `probe_calls` 282, `probe_calls_pkey` 50, `ix_probe_calls_started_at` 22.
- One day of an ordinary caller, by actor: 91 rows, 21.0 ms. Plan: Index Scan using ix_probe_calls_started_at on probe_calls  (cost=0.42..10063.66 rows=89 width=77) / Index Cond: ((started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at < '2026-12-05 00:00:00+00'::timestamp with time zone)) / Filter: ((actor)::text = 'user-0500@example.com'::text)
- One day of an ordinary caller, by subject: 119 rows, 27.2 ms. Plan: Index Scan using ix_probe_calls_started_at on probe_calls  (cost=0.42..10063.66 rows=127 width=77) / Index Cond: ((started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at < '2026-12-05 00:00:00+00'::timestamp with time zone)) / Filter: (subjects = '["user-0500@example.com"]'::text)
- One day of a heavy caller, by actor: 1,487 rows, 23.7 ms. Plan: Index Scan using ix_probe_calls_started_at on probe_calls  (cost=0.42..10063.66 rows=1470 width=77) / Index Cond: ((started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at < '2026-12-05 00:00:00+00'::timestamp with time zone)) / Filter: ((actor)::text = 'user-0003@example.com'::text)
- One day of a heavy caller, by subject: 2,131 rows, 30.0 ms. Plan: Index Scan using ix_probe_calls_started_at on probe_calls  (cost=0.42..10063.66 rows=2136 width=77) / Index Cond: ((started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at < '2026-12-05 00:00:00+00'::timestamp with time zone)) / Filter: (subjects = '["user-0003@example.com"]'::text)

### text id, child table, key and time

- A flush of 1,024 calls into 1,000,000 standing: median 37 ms, 2 statements.
- Bytes for each call: 490 in all. `probe_calls` 256, `probe_calls_pkey` 50, `ix_probe_calls_started_at` 22, `probe_call_subjects` 84, `probe_call_subjects_pkey` 77.
- One day of an ordinary caller, by actor: 91 rows, 20.7 ms. Plan: Index Scan using ix_probe_calls_started_at on probe_calls  (cost=0.42..9468.07 rows=88 width=77) / Index Cond: ((started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at < '2026-12-05 00:00:00+00'::timestamp with time zone)) / Filter: ((actor)::text = 'user-0500@example.com'::text)
- One day of an ordinary caller, by subject: 119 rows, 29.1 ms. Plan: Gather  (cost=1000.42..19695.45 rows=125 width=77) / Workers Planned: 2 / ->  Nested Loop  (cost=0.42..18682.95 rows=52 width=77)
- One day of a heavy caller, by actor: 1,487 rows, 18.4 ms. Plan: Index Scan using ix_probe_calls_started_at on probe_calls  (cost=0.42..9468.07 rows=1627 width=77) / Index Cond: ((started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at < '2026-12-05 00:00:00+00'::timestamp with time zone)) / Filter: ((actor)::text = 'user-0003@example.com'::text)
- One day of a heavy caller, by subject: 2,131 rows, 101.2 ms. Plan: Gather  (cost=16818.80..25449.69 rows=2214 width=77) / Workers Planned: 2 / ->  Parallel Hash Join  (cost=15818.80..24228.29 rows=922 width=77)

### text id, child table, actor and subject by id

- A flush of 1,024 calls into 1,000,000 standing: median 44 ms, 2 statements.
- Bytes for each call: 706 in all. `probe_calls` 256, `probe_calls_pkey` 50, `ix_probe_calls_started_at` 22, `ix_probe_calls_actor` 81, `probe_call_subjects` 84, `probe_call_subjects_pkey` 77, `ix_probe_call_subjects_principal` 135.
- One day of an ordinary caller, by actor: 91 rows, 0.5 ms. Plan: Bitmap Heap Scan on probe_calls  (cost=5.53..341.39 rows=87 width=77) / Recheck Cond: (((actor)::text = 'user-0500@example.com'::text) AND (started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at  / ->  Bitmap Index Scan on ix_probe_calls_actor  (cost=0.00..5.51 rows=87 width=0)
- One day of an ordinary caller, by subject: 119 rows, 3.7 ms. Plan: Nested Loop  (cost=67.66..9705.14 rows=124 width=77) / ->  Bitmap Heap Scan on probe_call_subjects s  (cost=67.23..2691.40 rows=862 width=27) / Recheck Cond: ((principal_id)::text = 'user-0500@example.com'::text)
- One day of a heavy caller, by actor: 1,487 rows, 1.9 ms. Plan: Bitmap Heap Scan on probe_calls  (cost=84.17..5172.12 rows=1549 width=77) / Recheck Cond: (((actor)::text = 'user-0003@example.com'::text) AND (started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at  / ->  Bitmap Index Scan on ix_probe_calls_actor  (cost=0.00..83.79 rows=1549 width=0)
- One day of a heavy caller, by subject: 2,131 rows, 44.3 ms. Plan: Hash Join  (cost=12503.99..22015.93 rows=2201 width=77) / Hash Cond: ((c.call_id)::text = (s.call_id)::text) / ->  Index Scan using ix_probe_calls_started_at on probe_calls c  (cost=0.42..9127.65 rows=146561 width=77)

### text id, child table, actor and subject by time

- A flush of 1,024 calls into 1,000,000 standing: median 46 ms, 2 statements.
- Bytes for each call: 665 in all. `probe_calls` 256, `probe_calls_pkey` 50, `ix_probe_calls_started_at` 22, `ix_probe_calls_actor` 81, `probe_call_subjects` 93, `probe_call_subjects_pkey` 77, `ix_probe_call_subjects_principal` 86.
- One day of an ordinary caller, by actor: 91 rows, 0.8 ms. Plan: Bitmap Heap Scan on probe_calls  (cost=5.53..341.39 rows=87 width=77) / Recheck Cond: (((actor)::text = 'user-0500@example.com'::text) AND (started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at  / ->  Bitmap Index Scan on ix_probe_calls_actor  (cost=0.00..5.51 rows=87 width=0)
- One day of an ordinary caller, by subject: 119 rows, 1.5 ms. Plan: Nested Loop  (cost=10.44..1524.49 rows=125 width=77) / ->  Bitmap Heap Scan on probe_call_subjects s  (cost=10.02..473.18 rows=125 width=27) / Recheck Cond: (((principal_id)::text = 'user-0500@example.com'::text) AND (started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (star
- One day of a heavy caller, by actor: 1,487 rows, 2.1 ms. Plan: Bitmap Heap Scan on probe_calls  (cost=74.07..4678.26 rows=1384 width=77) / Recheck Cond: (((actor)::text = 'user-0003@example.com'::text) AND (started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at  / ->  Bitmap Index Scan on ix_probe_calls_actor  (cost=0.00..73.72 rows=1384 width=0)
- One day of a heavy caller, by subject: 2,131 rows, 8.5 ms. Plan: Gather  (cost=1115.27..16071.93 rows=2072 width=77) / Workers Planned: 1 / ->  Nested Loop  (cost=115.27..14864.73 rows=1219 width=77)

### binary id, subjects as JSON, key and time

- A flush of 1,024 calls into 1,000,000 standing: median 33 ms, 1 statements.
- Bytes for each call: 318 in all. `probe_calls` 264, `probe_calls_pkey` 32, `ix_probe_calls_started_at` 22.
- One day of an ordinary caller, by actor: 91 rows, 21.7 ms. Plan: Index Scan using ix_probe_calls_started_at on probe_calls  (cost=0.42..9579.42 rows=88 width=66) / Index Cond: ((started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at < '2026-12-05 00:00:00+00'::timestamp with time zone)) / Filter: ((actor)::text = 'user-0500@example.com'::text)
- One day of an ordinary caller, by subject: 119 rows, 27.2 ms. Plan: Index Scan using ix_probe_calls_started_at on probe_calls  (cost=0.42..9579.42 rows=125 width=66) / Index Cond: ((started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at < '2026-12-05 00:00:00+00'::timestamp with time zone)) / Filter: (subjects = '["user-0500@example.com"]'::text)
- One day of a heavy caller, by actor: 1,487 rows, 22.1 ms. Plan: Index Scan using ix_probe_calls_started_at on probe_calls  (cost=0.42..9579.42 rows=1529 width=66) / Index Cond: ((started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at < '2026-12-05 00:00:00+00'::timestamp with time zone)) / Filter: ((actor)::text = 'user-0003@example.com'::text)
- One day of a heavy caller, by subject: 2,131 rows, 29.3 ms. Plan: Index Scan using ix_probe_calls_started_at on probe_calls  (cost=0.42..9579.42 rows=2277 width=66) / Index Cond: ((started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at < '2026-12-05 00:00:00+00'::timestamp with time zone)) / Filter: (subjects = '["user-0003@example.com"]'::text)

### binary id, child table, actor and subject by time

- A flush of 1,024 calls into 1,000,000 standing: median 54 ms, 2 statements.
- Bytes for each call: 597 in all. `probe_calls` 241, `probe_calls_pkey` 32, `ix_probe_calls_actor` 81, `ix_probe_calls_started_at` 22, `probe_call_subjects` 77, `probe_call_subjects_pkey` 59, `ix_probe_call_subjects_principal` 86.
- One day of an ordinary caller, by actor: 91 rows, 0.7 ms. Plan: Bitmap Heap Scan on probe_calls  (cost=5.55..344.76 rows=88 width=66) / Recheck Cond: (((actor)::text = 'user-0500@example.com'::text) AND (started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at  / ->  Bitmap Index Scan on ix_probe_calls_actor  (cost=0.00..5.52 rows=88 width=0)
- One day of an ordinary caller, by subject: 119 rows, 1.0 ms. Plan: Nested Loop  (cost=10.46..1532.44 rows=126 width=66) / ->  Bitmap Heap Scan on probe_call_subjects s  (cost=10.03..472.68 rows=126 width=16) / Recheck Cond: (((principal_id)::text = 'user-0500@example.com'::text) AND (started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (star
- One day of a heavy caller, by actor: 1,487 rows, 2.7 ms. Plan: Bitmap Heap Scan on probe_calls  (cost=89.19..5365.22 rows=1629 width=66) / Recheck Cond: (((actor)::text = 'user-0003@example.com'::text) AND (started_at >= '2026-12-04 00:00:00+00'::timestamp with time zone) AND (started_at  / ->  Bitmap Index Scan on ix_probe_calls_actor  (cost=0.00..88.79 rows=1629 width=0)
- One day of a heavy caller, by subject: 2,131 rows, 8.4 ms. Plan: Gather  (cost=1125.51..16429.84 rows=2248 width=66) / Workers Planned: 1 / ->  Nested Loop  (cost=125.51..15205.04 rows=1322 width=66)
