# Part 9: what the statements of the change record do on each engine

Run on 2026-12-13 against `dev` at `63e83d8d`, by [the probe beside this page](part_9_what_the_change_record_statements_do_on_each_engine.py), on SQLite 3.53.1 and on Postgres 16.16 at READ COMMITTED. A row names its session by the session's life, 26 characters, and the one index is on `(life, turn_number, id)`. A "step" on SQLite is one step of its virtual machine, counted by the progress handler. A "run" line on Postgres is `EXPLAIN (ANALYZE, BUFFERS)` cut to its scan, join and sort lines; `actual rows` is the rows a node produced. The Postgres plans were read on 1,210,000 rows after `ANALYZE`: one batch of 10,000, 2,000 lives of 500 rows, and one life of 200,000 rows in 2,000 turns. In the first two sections "waited" means a lock timeout of half a second fired. In the section on the confirm, a SQLite connection asks for the writer with a busy timeout of 0, so "waited" is SQLite's "database is locked"; a Postgres connection asks with no timeout on a thread of its own, and "waited" means its advisory lock was seen not granted in `pg_locks`; the store's `vfs_sessions` is a table of four columns in a second SQLite file, and in the Postgres schema beside the mount's table, read on a connection of its own. The life's point is `advisory_key("vfs.session_life:" + life)`, the function vfs keys its advisory locks with. This page replaces the run of the same day in which a row named its session by an owner id and an id.

## SQLite, the statements as text

- **SQLite: version:** 3.53.1
- **SQLite: columns a row binds:** 17
- **SQLite: rows one statement carries under the 32,700 budget:** 1923
- **SQLite: a 10,000-row batch in multi-row statements:** 6 statements, the widest with 32691 binds, under SQLite's 32,766
- **SQLite: rows the batch left:** 10000
- **SQLite: bytes a row of the batch, table and index together:** 218
- **SQLite: rows standing:** 410000
- **SQLite: bytes a standing row, table and index together:** 219
- **SQLite: the plan of the first page:** SEARCH vfs_session_changes USING INDEX ix_vfs_session_changes_life (life=? AND turn_number>?)
- **SQLite: the plan of the next page, keyset as a row value:** SEARCH vfs_session_changes USING INDEX ix_vfs_session_changes_life (life=? AND turn_number>? AND turn_number<?)
- **SQLite: the plan of the next page, keyset spelled out:** MULTI-INDEX OR; INDEX 1; SEARCH vfs_session_changes USING INDEX ix_vfs_session_changes_life (life=? AND turn_number>? AND turn_number<?); INDEX 2; SEARCH vfs_session_changes USING INDEX ix_vfs_session_changes_life (life=? AND turn_number=? AND id<?); USE TEMP B-TREE FOR ORDER BY
- **SQLite: the plan of the rejected order, by id alone:** SEARCH vfs_session_changes USING INDEX ix_vfs_session_changes_life (life=? AND turn_number>?); USE TEMP B-TREE FOR ORDER BY
- **SQLite: the first page of a life of 500 rows, from turn 0:** 500 rows in 7522 steps
- **SQLite: the first page of a life of 200,000 rows, from turn 0:** 501 rows in 7535 steps
- **SQLite: the same life from turn 1,998, which holds 200 rows at or after it:** 200 rows in 3022 steps
- **SQLite: a later page of it, keyset as a row value:** 501 rows in 10667 steps
- **SQLite: the same page, keyset spelled out:** 501 rows in 5590681 steps
- **SQLite: the rejected order from turn 1,998:** 200 rows in 5828 steps
- **SQLite: the first page of a life that holds no row:** 0 rows in 22 steps
- **SQLite: the plan of the ending of one life:** SEARCH vfs_session_changes USING INTEGER PRIMARY KEY (rowid=?); LIST SUBQUERY 1; SEARCH vfs_session_changes USING COVERING INDEX ix_vfs_session_changes_life (life=?)
- **SQLite: the ending of the life of 200,000 rows, 5,000 rows a commit:** 200000 rows in 41 statements, the last of which removed fewer than 5,000
- **SQLite: the plan of the read of which lives hold a row:** CO-ROUTINE asked; SCAN 5000 CONSTANT ROWS; SCAN asked; SEARCH c EXISTS USING COVERING INDEX ix_vfs_session_changes_life (life=?)
- **SQLite: 5,000 lives asked in one statement of 5,000 binds, 100 of which hold 500 rows each:** 100 lives found in 40311 steps
- **SQLite: the ending of the 100 lives found:** 50000 rows in 100 statements
- **SQLite: lives of the 5,000 that hold a row afterwards:** 0

## Postgres, the statements as text

- **Postgres: server:** 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)
- **Postgres: a 10,000-row batch in multi-row statements:** 6 statements, the widest with 32691 binds, under asyncpg's 32,767
- **Postgres: bytes a row of the batch:** 222 in the table and 94 in its two indexes
- **Postgres: bytes a row of the same batch in the split layout:** 174 in the table and 58 in its two indexes
- **Postgres: bytes a change of one entry, table and indexes, in the one table:** 327
- **Postgres: bytes the same change in the split layout, a head and an entry:** 427
- **Postgres: rows standing:** 1210000
- **Postgres: bytes a standing row:** 221 in the table and 138 in its two indexes
- **Postgres: the plan of the first page:** Limit; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes; Index Cond: (((life)::text = 'fa246d0262c3925617b0c72bb2'::text) AND (turn_number >= '1990'::smallint))
- **Postgres: the plan of the next page, keyset as a row value:** Limit; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes; Index Cond: (((life)::text = 'fa246d0262c3925617b0c72bb2'::text) AND (turn_number >= '0'::smallint) AND (ROW(turn_number, id) < ROW('1995'::smallint, 1209501)))
- **Postgres: the plan of the next page, keyset spelled out:** Limit; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes; Index Cond: (((life)::text = 'fa246d0262c3925617b0c72bb2'::text) AND (turn_number >= '0'::smallint)); Filter: ((turn_number < '1995'::smallint) OR ((turn_number = '1995'::smallint) AND (id < 1209501)))
- **Postgres: the first page of a life of 500 rows, run:** Buffers: shared hit=87 read=431 written=431; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=500 loops=1); Buffers: shared hit=87 read=431 written=431
- **Postgres: the first page of a life of 200,000 rows, run:** Buffers: shared hit=31; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=501 loops=1); Buffers: shared hit=31
- **Postgres: the same life from turn 1,998, run:** Buffers: shared hit=15; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=200 loops=1); Buffers: shared hit=15
- **Postgres: a later page of it, keyset as a row value, run:** Buffers: shared hit=34; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=501 loops=1); Buffers: shared hit=34
- **Postgres: the same page, keyset spelled out, run:** Buffers: shared hit=61; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=501 loops=1); Rows Removed by Filter: 500; Buffers: shared hit=61; Buffers: shared hit=4
- **Postgres: the rejected order from turn 1,998, run:** Buffers: shared hit=11; ->  Sort (actual rows=200 loops=1); Sort Key: id DESC; Sort Method: quicksort  Memory: 76kB; Buffers: shared hit=11; ->  Index Scan using ix_vfs_session_changes_life on vfs_session_changes (actual rows=200 loops=1); Buffers: shared hit=11
- **Postgres: the first page of a life that holds no row, run:** Buffers: shared hit=3; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=0 loops=1); Buffers: shared hit=3
- **Postgres: the plan of the ending of one life:** Delete on vfs_session_changes; ->  Nested Loop; ->  HashAggregate; Group Key: "ANY_subquery".id; ->  Subquery Scan on "ANY_subquery"; ->  Limit; ->  Index Only Scan using ix_vfs_session_changes_life on vfs_session_changes vfs_session_changes_1; Index Cond: (life = 'fa246d0262c3925617b0c72bb2'::text); ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes; Index Cond: (id = "ANY_subquery".id)
- **Postgres: the plan of the same ending with no order in its inner read, for the life of 200,000 rows:** Delete on vfs_session_changes; ->  Nested Loop; ->  HashAggregate; Group Key: "ANY_subquery".id; ->  Subquery Scan on "ANY_subquery"; ->  Limit; ->  Seq Scan on vfs_session_changes vfs_session_changes_1; Filter: ((life)::text = 'fa246d0262c3925617b0c72bb2'::text); ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes; Index Cond: (id = "ANY_subquery".id)
- **Postgres: the ending of a life of 500 rows, run and rolled back:** Delete on vfs_session_changes (actual rows=0 loops=1); Buffers: shared hit=2539 read=471 dirtied=425 written=471; ->  Nested Loop (actual rows=500 loops=1); Buffers: shared hit=2039 read=471 written=471; ->  HashAggregate (actual rows=500 loops=1); Buffers: shared hit=510; ->  Subquery Scan on "ANY_subquery" (actual rows=500 loops=1); Buffers: shared hit=510; Buffers: shared hit=510; ->  Index Only Scan using ix_vfs_session_changes_life on vfs_session_changes vfs_session_changes_1 (actual rows=500 loops=1); Buffers: shared hit=510; ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes (actual rows=1 loops=500); Buffers: shared hit=1529 read=471 written=471; Buffers: shared hit=8
- **Postgres: the ending of a life that holds no row, run:** Delete on vfs_session_changes (actual rows=0 loops=1); Buffers: shared hit=3; ->  Nested Loop (actual rows=0 loops=1); Buffers: shared hit=3; ->  HashAggregate (actual rows=0 loops=1); Buffers: shared hit=3; ->  Subquery Scan on "ANY_subquery" (actual rows=0 loops=1); Buffers: shared hit=3; Buffers: shared hit=3; ->  Index Only Scan using ix_vfs_session_changes_life on vfs_session_changes vfs_session_changes_1 (actual rows=0 loops=1); Buffers: shared hit=3; ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes (never executed); Buffers: shared hit=8
- **Postgres: the read of which of 5,000 lives hold a row, 100 of which hold 500 rows each, run:** Nested Loop Semi Join (actual rows=100 loops=1); Buffers: shared hit=14140 read=960 written=960; ->  Values Scan on "*VALUES*" (actual rows=5000 loops=1); ->  Index Only Scan using ix_vfs_session_changes_life on vfs_session_changes c (actual rows=0 loops=5000); Buffers: shared hit=14140 read=960 written=960; Buffers: shared hit=38
- **Postgres: lives it found:** 100
- **Postgres: the first page of the split layout's read, from turn 0, run:** Buffers: shared hit=45; ->  Incremental Sort (actual rows=501 loops=1); Sort Key: h.turn_number DESC, h.change_id DESC, e.id DESC; Full-sort Groups: 6  Sort Methods: top-N heapsort, quicksort  Average Memory: 33kB  Peak Memory: 33kB; Pre-sorted Groups: 6  Sort Methods: top-N heapsort, quicksort  Average Memory: 38kB  Peak Memory: 38kB; Buffers: shared hit=45; ->  Nested Loop (actual rows=601 loops=1); Buffers: shared hit=45; ->  Index Only Scan Backward using ix_split_heads_life on split_heads h (actual rows=7 loops=1); Buffers: shared hit=3; ->  Index Scan using ix_split_entries_change on split_entries e (actual rows=86 loops=7); Buffers: shared hit=42; Buffers: shared hit=95 read=6 written=3
- **Postgres: an ending of a life of 500 rows, not yet committed, removed:** 500 rows
- **Postgres: an insert under the same life by another transaction meanwhile:** did not wait, and committed
- **Postgres: rows under that life after the ending committed:** 1
- **Postgres: a read of another life of 500 rows then returns:** 500 rows, none of them that row
- **Postgres: the same ending sent again removes:** 1 row
- **Postgres: a read of a life's page while a change's row of that life is written and not committed:** did not wait, and read 500 rows
- **Postgres: a second change of the life that asks its point shared while a first holds it shared:** did not wait
- **Postgres: an ending that asks the point whole while a change holds it shared:** waited
- **Postgres: a read of the life's page while the point is held:** did not wait, and read 0 rows
- **Postgres: the ending of the life of 200,000 rows, 5,000 rows a commit:** 200000 rows in 41 statements, the last of which removed fewer than 5,000
- **Postgres: the ending of the lives found:** 50000 rows in 100 statements, for 100 lives
- **Postgres: lives of the 5,000 that hold a row afterwards:** 0

## A change confirms its life under the life's point, and an ending takes the point whole

- **SQLite: a change's confirm while its session stands:** the life it filed under
- **SQLite: the ending's writer while that change is not committed:** waited (database is locked)
- **SQLite: a read of the life's page meanwhile, on a third connection:** did not wait, and read 0 rows
- **SQLite: the ending once the change committed:** removed 3 rows; 0 rows stand under the life
- **SQLite: a change's writer while an ending's chunk is not committed:** waited (database is locked)
- **SQLite: the confirm of a change whose writer began after the close:** no life, so the change rolls back
- **SQLite: rows under that life afterwards:** 0
- **SQLite: the same change with no confirm, after the ending:** 3 rows stand under a life no marker keeps
- **SQLite: the confirm read through another connection of the same file while the change holds its writer:** did not wait, and read the life
- **Postgres: a change's confirm under the shared point while its session stands:** the life it filed under
- **Postgres: the ending, which asks the point whole while that change holds it:** waited, seen not granted in pg_locks
- **Postgres: a read of the life's page meanwhile:** did not wait, and read 0 rows
- **Postgres: the ending once the change committed:** removed 3 rows; 0 rows stand under the life
- **Postgres: a change that asks the point shared while an ending holds it whole:** waited, seen not granted in pg_locks
- **Postgres: its confirm once the ending committed:** no life, so the change rolled back
- **Postgres: rows under that life afterwards:** 0
- **Postgres: a change of another life while an ending holds one life's point:** did not wait

## Through vfs's own column types and bulk_insert

- **SQLite: the table as vfs's column types make it:** `CREATE TABLE vfs_session_changes ( id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, life VARCHAR(26) NOT NULL, turn_number BIGINT NOT NULL, call_id BINARY(16), what VARCHAR(16) NOT NULL, kind VARCHAR(32) NOT NULL, entry_id BINARY(16) NOT NULL, path VARCHAR(1024) NOT NULL, path_before VARCHAR(1024), version_before BIGINT, version_after BIGINT, mime_before VARCHAR(255), executable_before BOOLEAN, target_id BINARY(16), edge_type VARCHAR(255), weight_before FLOAT, distance_before FLOAT, provenance_before VARCHAR(16) )`
- **SQLite: its index:** `CREATE INDEX ix_vfs_session_changes_life ON vfs_session_changes (life, turn_number, id)`
- **SQLite: the live dialect's insertmanyvalues_max_parameters:** 32700
- **SQLite: a 10,000-row batch through vfs's bulk_insert:** mode driver: 6 executemany calls of one single-row statement of 17 binds, at most 1923 rows a call
- **SQLite: rows it left:** 10000
- **Postgres: the table as vfs's column types make it:** `CREATE TABLE probe_part_9.vfs_session_changes ( id BIGINT GENERATED BY DEFAULT AS IDENTITY, life VARCHAR(26) COLLATE "C" NOT NULL, turn_number BIGINT NOT NULL, call_id UUID, what VARCHAR(16) NOT NULL, kind VARCHAR(32) NOT NULL, entry_id UUID NOT NULL, path VARCHAR(1024) COLLATE "C" NOT NULL, path_before VARCHAR(1024) COLLATE "C", version_before BIGINT, version_after BIGINT, mime_before VARCHAR(255), executable_before BOOLEAN, target_id UUID, edge_type VARCHAR(255), weight_before FLOAT, distance_before FLOAT, provenance_before VARCHAR(16), PRIMARY KEY (id) )`
- **Postgres: its index:** `CREATE INDEX ix_vfs_session_changes_life ON probe_part_9.vfs_session_changes (life, turn_number, id)`
- **Postgres: the live dialect's insertmanyvalues_max_parameters:** 32700
- **Postgres: a 10,000-row batch through vfs's bulk_insert:** mode copy: 6 binary COPY pages of at most 1923 rows, and 0 INSERT statements
- **Postgres: rows it left:** 10000
