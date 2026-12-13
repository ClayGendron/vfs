# Part 6: what naming a session and a turn costs on a call's row

Run on 2026-12-13 against `dev` at `63e83d8d`, by [the probe beside this page](part_6_what_naming_a_session_and_a_turn_costs_on_a_calls_row.py), on SQLite 3.53.1 and on Postgres 16.16. `vfs_calls` was built twice with 1,000,000 calls on each engine: once with the 36 columns and the two indexes the branch of spec 2 gives that table at `5cb56242`, and once with `session_owner_id`, `turn_number` and the index `ix_vfs_calls_session` on `(session_owner_id, session_id, turn_id)` where `session_id` is not null. Every call was made through a session, which is the dearest case for the index: about 24,400 sessions of 41 calls each over seven days, 10 calls a turn, 1,000 owners, a session id and a turn id of 36 characters, and an owner id of 18 to 20. The milliseconds are one machine's and are evidence for the spec's cost section alone; no test may assert one. The bytes are the engines' own counts.

- **SQLite: bytes of the file at 1,000,000 calls, as spec 2 builds it:** 390,639,616, 391 a call
- **SQLite: a flush of 1,024 calls, the median of 15, as spec 2 builds it:** 7.24 ms
- **SQLite: the calls of one session inside a known day, by the time index:** 41 rows in 20.35 ms; SEARCH vfs_calls USING INDEX ix_vfs_calls_started_at (started_at>? AND started_at<?)
- **SQLite: the calls of one session with no window:** 41 rows in 142.80 ms; SCAN vfs_calls USING INDEX ix_vfs_calls_started_at
- **SQLite: bytes of the file at 1,000,000 calls, with the two columns and the index:** 579,297,280, 579 a call
- **SQLite: of which the index ix_vfs_calls_session, grown a row at a time:** 129,429,504, 129 a call
- **SQLite: a flush of 1,024 calls, the median of 15, with the two columns and the index:** 9.35 ms
- **SQLite: the calls of one session and turn:** 10 rows in 0.01 ms; SEARCH vfs_calls USING INDEX ix_vfs_calls_session (session_owner_id=? AND session_id=? AND turn_id=?); USE TEMP B-TREE FOR ORDER BY
- **SQLite: the calls of one session, turn by turn:** 41 rows in 0.03 ms; SEARCH vfs_calls USING INDEX ix_vfs_calls_session (session_owner_id=? AND session_id=?); USE TEMP B-TREE FOR ORDER BY
- **SQLite: bytes a call of an index on the key the spec takes, built in one pass:** 105
- **SQLite: bytes a call of an index on the owner id, the session id, the turn id and the time:** 141
- **SQLite: bytes a call of an index on the owner id, the session id and the turn number:** 68
- **SQLite: bytes a call of an index on the session id and the turn number:** 47
- **SQLite: bytes a call the two columns and the index add:** 189
- **Postgres: server:** 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)
- **Postgres: bytes of the table and its indexes at 1,000,000 calls, as spec 2 builds it:** 351,019,008, 351 a call, of which the rows are 256
- **Postgres: a flush of 1,024 calls, the median of 15, as spec 2 builds it:** 18.89 ms
- **Postgres: the calls of one session inside a known day, by the time index:** 41 rows in 22.30 ms; Index Scan using ix_calls_base_started_at on calls_base
- **Postgres: the calls of one session with no window:** 41 rows in 58.54 ms; ->  Sort; Sort Key: started_at; ->  Parallel Seq Scan on calls_base
- **Postgres: bytes of the table and its indexes at 1,000,000 calls, with the two columns and the index:** 450,871,296, 451 a call, of which the rows are 328
- **Postgres: of which the index ix_vfs_calls_session, grown a row at a time:** 28,393,472, 28 a call
- **Postgres: a flush of 1,024 calls, the median of 15, with the two columns and the index:** 23.23 ms
- **Postgres: the calls of one session and turn:** 10 rows in 0.09 ms; Sort; Sort Key: started_at; ->  Index Scan using ix_vfs_calls_session on calls_new
- **Postgres: the calls of one session, turn by turn:** 41 rows in 0.14 ms; Sort; Sort Key: turn_number, started_at; ->  Index Scan using ix_vfs_calls_session on calls_new
- **Postgres: bytes a call of an index on the key the spec takes, built in one pass:** 22
- **Postgres: bytes a call of an index on the owner id, the session id, the turn id and the time:** 133
- **Postgres: bytes a call of an index on the owner id, the session id and the turn number:** 19
- **Postgres: bytes a call of an index on the session id and the turn number:** 15
- **Postgres: bytes a call the two columns and the index add:** 100
