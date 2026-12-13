# Part 9: what the statements of the change record do on each engine

Run on 2026-12-13 against `dev` at `63e83d8d`, by [the probe beside this page](part_9_what_the_change_record_statements_do_on_each_engine.py), on SQLite 3.53.1 and on Postgres 16.16 at READ COMMITTED. A "step" on SQLite is one step of its virtual machine, counted by the progress handler. A "run" line on Postgres is `EXPLAIN (ANALYZE, BUFFERS)` cut to its scan, join and sort lines; `actual rows` is the rows a node produced. The Postgres plans were read on 1,210,000 rows after `ANALYZE`: one batch of 10,000, 2,000 sessions of 500 rows, and one session of 200,000 rows in 2,000 turns. "Waited" means a lock timeout of half a second fired.

## SQLite, the statements as text

- **SQLite: version:** 3.53.1
- **SQLite: columns a row binds:** 18
- **SQLite: rows one statement carries under the 32,700 budget:** 1816
- **SQLite: a 10,000-row batch in multi-row statements:** 6 statements, the widest with 32688 binds, under SQLite's 32,766
- **SQLite: rows the batch left:** 10000
- **SQLite: bytes a row of the batch, table and index together:** 316
- **SQLite: rows standing:** 410000
- **SQLite: the plan of the first page:** SEARCH vfs_session_changes USING INDEX ix_vfs_session_changes_session (owner_id=? AND session_id=? AND turn_number>?)
- **SQLite: the plan of the next page, keyset as a row value:** SEARCH vfs_session_changes USING INDEX ix_vfs_session_changes_session (owner_id=? AND session_id=? AND turn_number>? AND turn_number<?)
- **SQLite: the plan of the next page, keyset spelled out:** MULTI-INDEX OR; INDEX 1; SEARCH vfs_session_changes USING INDEX ix_vfs_session_changes_session (owner_id=? AND session_id=? AND turn_number>? AND turn_number<?); INDEX 2; SEARCH vfs_session_changes USING INDEX ix_vfs_session_changes_session (owner_id=? AND session_id=? AND turn_number=? AND id<?); USE TEMP B-TREE FOR ORDER BY
- **SQLite: the plan of the rejected order, by id alone:** SEARCH vfs_session_changes USING INDEX ix_vfs_session_changes_session (owner_id=? AND session_id=? AND turn_number>?); USE TEMP B-TREE FOR ORDER BY
- **SQLite: the first page of a session of 500 rows, from turn 0:** 500 rows in 7532 steps
- **SQLite: the first page of a session of 200,000 rows, from turn 0:** 501 rows in 7545 steps
- **SQLite: the same session from turn 1,998, which holds 200 rows at or after it:** 200 rows in 3032 steps
- **SQLite: a later page of it, keyset as a row value:** 501 rows in 10701 steps
- **SQLite: the same page, keyset spelled out:** 501 rows in 5989802 steps
- **SQLite: the rejected order from turn 1,998:** 200 rows in 5845 steps
- **SQLite: the plan of the ending of one name:** SEARCH vfs_session_changes USING INTEGER PRIMARY KEY (rowid=?); LIST SUBQUERY 1; SEARCH vfs_session_changes USING COVERING INDEX ix_vfs_session_changes_session (owner_id=? AND session_id=?)
- **SQLite: the ending of the session of 200,000 rows, 5,000 rows a commit:** 200000 rows in 41 statements, the last of which removed fewer than 5,000
- **SQLite: the plan of the read of which names hold a row:** CO-ROUTINE asked; SCAN 5000 CONSTANT ROWS; SCAN asked; SEARCH c EXISTS USING COVERING INDEX ix_vfs_session_changes_session (owner_id=? AND session_id=?)
- **SQLite: 5,000 names asked in one statement of 10,000 binds, 100 of which hold 500 rows each:** 100 names found in 55411 steps
- **SQLite: the ending of the 100 names found:** 50000 rows in 100 statements
- **SQLite: names of the 5,000 that hold a row afterwards:** 0

## Postgres, the statements as text

- **Postgres: server:** 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)
- **Postgres: a 10,000-row batch in multi-row statements:** 6 statements, the widest with 32688 binds, under asyncpg's 32,767
- **Postgres: bytes a row of the batch:** 274 in the table and 152 in its two indexes
- **Postgres: bytes a row of the same batch in the split layout:** 174 in the table and 58 in its two indexes
- **Postgres: rows standing:** 1210000
- **Postgres: bytes a standing row:** 273 in the table and 210 in its two indexes
- **Postgres: the plan of the first page:** Limit; ->  Index Scan Backward using ix_vfs_session_changes_session on vfs_session_changes; Index Cond: (((owner_id)::text = 'user-0000000000000000000000000009999'::text) AND ((session_id)::text = 'thread-00000000000000000000000009999'::text) AND (turn_number >= '1990'::smallint))
- **Postgres: the plan of the next page, keyset as a row value:** Limit; ->  Index Scan Backward using ix_vfs_session_changes_session on vfs_session_changes; Index Cond: (((owner_id)::text = 'user-0000000000000000000000000009999'::text) AND ((session_id)::text = 'thread-00000000000000000000000009999'::text) AND (turn_number >= '0'::smallint) AND (ROW(turn_number, id) < ROW('1995'::smallint, 1209501)))
- **Postgres: the plan of the next page, keyset spelled out:** Limit; ->  Index Scan Backward using ix_vfs_session_changes_session on vfs_session_changes; Index Cond: (((owner_id)::text = 'user-0000000000000000000000000009999'::text) AND ((session_id)::text = 'thread-00000000000000000000000009999'::text) AND (turn_number >= '0'::smallint)); Filter: ((turn_number < '1995'::smallint) OR ((turn_number = '1995'::smallint) AND (id < 1209501)))
- **Postgres: the first page of a session of 500 rows, run:** Buffers: shared hit=51 read=477 written=424; ->  Index Scan Backward using ix_vfs_session_changes_session on vfs_session_changes (actual rows=500 loops=1); Buffers: shared hit=51 read=477 written=424
- **Postgres: the first page of a session of 200,000 rows, run:** Buffers: shared hit=36; ->  Index Scan Backward using ix_vfs_session_changes_session on vfs_session_changes (actual rows=501 loops=1); Buffers: shared hit=36
- **Postgres: the same session from turn 1,998, run:** Buffers: shared hit=18; ->  Index Scan Backward using ix_vfs_session_changes_session on vfs_session_changes (actual rows=200 loops=1); Buffers: shared hit=18
- **Postgres: a later page of it, keyset as a row value, run:** Buffers: shared hit=38; ->  Index Scan Backward using ix_vfs_session_changes_session on vfs_session_changes (actual rows=501 loops=1); Buffers: shared hit=38
- **Postgres: the same page, keyset spelled out, run:** Buffers: shared hit=69; ->  Index Scan Backward using ix_vfs_session_changes_session on vfs_session_changes (actual rows=501 loops=1); Rows Removed by Filter: 500; Buffers: shared hit=69; Buffers: shared hit=4
- **Postgres: the rejected order from turn 1,998, run:** Buffers: shared hit=14; ->  Sort (actual rows=200 loops=1); Sort Key: id DESC; Sort Method: quicksort  Memory: 76kB; Buffers: shared hit=14; ->  Index Scan using ix_vfs_session_changes_session on vfs_session_changes (actual rows=200 loops=1); Buffers: shared hit=14
- **Postgres: the plan of the ending of one name:** Delete on vfs_session_changes; ->  Nested Loop; ->  HashAggregate; Group Key: "ANY_subquery".id; ->  Subquery Scan on "ANY_subquery"; ->  Limit; ->  Index Only Scan using ix_vfs_session_changes_session on vfs_session_changes vfs_session_changes_1; Index Cond: ((owner_id = 'user-0000000000000000000000000009999'::text) AND (session_id = 'thread-00000000000000000000000009999'::text)); ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes; Index Cond: (id = "ANY_subquery".id)
- **Postgres: the plan of the same ending with no order in its inner read, for the name of 200,000 rows:** Delete on vfs_session_changes; ->  Nested Loop; ->  HashAggregate; Group Key: "ANY_subquery".id; ->  Subquery Scan on "ANY_subquery"; ->  Limit; ->  Seq Scan on vfs_session_changes vfs_session_changes_1; Filter: (((owner_id)::text = 'user-0000000000000000000000000009999'::text) AND ((session_id)::text = 'thread-00000000000000000000000009999'::text)); ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes; Index Cond: (id = "ANY_subquery".id)
- **Postgres: the ending of a name of 500 rows, run and rolled back:** Delete on vfs_session_changes (actual rows=0 loops=1); Buffers: shared hit=2532 read=483 dirtied=465 written=482; ->  Nested Loop (actual rows=500 loops=1); Buffers: shared hit=2032 read=483 written=482; ->  HashAggregate (actual rows=500 loops=1); Buffers: shared hit=515; ->  Subquery Scan on "ANY_subquery" (actual rows=500 loops=1); Buffers: shared hit=515; Buffers: shared hit=515; ->  Index Only Scan using ix_vfs_session_changes_session on vfs_session_changes vfs_session_changes_1 (actual rows=500 loops=1); Buffers: shared hit=515; ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes (actual rows=1 loops=500); Buffers: shared hit=1517 read=483 written=482; Buffers: shared hit=8
- **Postgres: the ending of a name that holds no row, run:** Delete on vfs_session_changes (actual rows=0 loops=1); Buffers: shared hit=4; ->  Nested Loop (actual rows=0 loops=1); Buffers: shared hit=4; ->  HashAggregate (actual rows=0 loops=1); Buffers: shared hit=4; ->  Subquery Scan on "ANY_subquery" (actual rows=0 loops=1); Buffers: shared hit=4; Buffers: shared hit=4; ->  Index Only Scan using ix_vfs_session_changes_session on vfs_session_changes vfs_session_changes_1 (actual rows=0 loops=1); Buffers: shared hit=4; ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes (never executed); Buffers: shared hit=8
- **Postgres: the read of which of 5,000 names hold a row, 100 of which hold 500 rows each, run:** Nested Loop Semi Join (actual rows=100 loops=1); Buffers: shared hit=20031 read=69 written=69; ->  Values Scan on "*VALUES*" (actual rows=5000 loops=1); ->  Index Only Scan using ix_vfs_session_changes_session on vfs_session_changes c (actual rows=0 loops=5000); Buffers: shared hit=20031 read=69 written=69; Buffers: shared hit=29
- **Postgres: names it found:** 100
- **Postgres: the first page of the split layout's read, from turn 0, run:** Buffers: shared hit=45; ->  Incremental Sort (actual rows=501 loops=1); Sort Key: h.turn_number DESC, h.change_id DESC, e.id DESC; Full-sort Groups: 6  Sort Methods: top-N heapsort, quicksort  Average Memory: 33kB  Peak Memory: 33kB; Pre-sorted Groups: 6  Sort Methods: top-N heapsort, quicksort  Average Memory: 38kB  Peak Memory: 38kB; Buffers: shared hit=45; ->  Nested Loop (actual rows=601 loops=1); Buffers: shared hit=45; ->  Index Only Scan Backward using ix_split_heads_session on split_heads h (actual rows=7 loops=1); Buffers: shared hit=3; ->  Index Scan using ix_split_entries_change on split_entries e (actual rows=86 loops=7); Buffers: shared hit=42; Buffers: shared hit=101 read=2
- **Postgres: an ending of a name of 500 rows, not yet committed, removed:** 500 rows
- **Postgres: an insert under the same name by another transaction meanwhile:** did not wait, and committed
- **Postgres: rows under that name after the ending committed:** 1
- **Postgres: a read of the name's page while a change's rows are written and not committed:** did not wait, and read 1 row
- **Postgres: the ending of the session of 200,000 rows, 5,000 rows a commit:** 200000 rows in 41 statements, the last of which removed fewer than 5,000
- **Postgres: the ending of the names found:** 50000 rows in 100 statements
- **Postgres: names of the 5,000 that hold a row afterwards:** 0

## Through vfs's own column types and bulk_insert

- **SQLite: the table as vfs's column types make it:** `CREATE TABLE vfs_session_changes ( id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, owner_id VARCHAR(255) NOT NULL, session_id VARCHAR(255) NOT NULL, turn_number BIGINT NOT NULL, call_id BINARY(16), what VARCHAR(16) NOT NULL, kind VARCHAR(32) NOT NULL, entry_id BINARY(16) NOT NULL, path VARCHAR(1024) NOT NULL, path_before VARCHAR(1024), version_before BIGINT, version_after BIGINT, mime_before VARCHAR(255), executable_before BOOLEAN, target_id BINARY(16), edge_type VARCHAR(255), weight_before FLOAT, distance_before FLOAT, provenance_before VARCHAR(16) )`
- **SQLite: its index:** `CREATE INDEX ix_vfs_session_changes_session ON vfs_session_changes (owner_id, session_id, turn_number, id)`
- **SQLite: the live dialect's insertmanyvalues_max_parameters:** 32700
- **SQLite: a 10,000-row batch through vfs's bulk_insert:** mode driver: 6 executemany calls of one single-row statement of 18 binds, at most 1816 rows a call
- **SQLite: rows it left:** 10000
- **Postgres: the table as vfs's column types make it:** `CREATE TABLE probe_part_9.vfs_session_changes ( id BIGINT GENERATED BY DEFAULT AS IDENTITY, owner_id VARCHAR(255) COLLATE "C" NOT NULL, session_id VARCHAR(255) COLLATE "C" NOT NULL, turn_number BIGINT NOT NULL, call_id UUID, what VARCHAR(16) NOT NULL, kind VARCHAR(32) NOT NULL, entry_id UUID NOT NULL, path VARCHAR(1024) COLLATE "C" NOT NULL, path_before VARCHAR(1024) COLLATE "C", version_before BIGINT, version_after BIGINT, mime_before VARCHAR(255), executable_before BOOLEAN, target_id UUID, edge_type VARCHAR(255), weight_before FLOAT, distance_before FLOAT, provenance_before VARCHAR(16), PRIMARY KEY (id) )`
- **Postgres: its index:** `CREATE INDEX ix_vfs_session_changes_session ON probe_part_9.vfs_session_changes (owner_id, session_id, turn_number, id)`
- **Postgres: the live dialect's insertmanyvalues_max_parameters:** 32700
- **Postgres: a 10,000-row batch through vfs's bulk_insert:** mode copy: 6 binary COPY pages of at most 1816 rows, and 0 INSERT statements
- **Postgres: rows it left:** 10000
