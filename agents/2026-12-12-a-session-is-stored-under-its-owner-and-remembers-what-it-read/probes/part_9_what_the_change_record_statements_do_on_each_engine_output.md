# Part 9: what the statements of the change record do on each engine

Run on 2026-12-13 against `dev` at `63e83d8d`, by [the probe beside this page](part_9_what_the_change_record_statements_do_on_each_engine.py), on SQLite 3.53.1 and on Postgres 16.16. A row names its session by the session's life, 26 characters, binds 18 values with `context_before`, and the one index is on `(life, turn_number, id)`. A "step" on SQLite is one step of its virtual machine, counted by the progress handler. A "run" line on Postgres is `EXPLAIN (ANALYZE, BUFFERS)` cut to its scan, join and sort lines; `actual rows` is the rows a node produced. The Postgres plans were read on 1,210,000 rows after `ANALYZE`: one batch of 10,000, 2,000 lives of 500 rows, and one life of 200,000 rows in 2,000 turns. The first two sections run at READ COMMITTED, and in them "waited" means a lock timeout of half a second fired. In the section on the confirm, a change takes the life's point shared and confirms as the first two things of its transaction, then runs its body, whose first statement is the mount's lock row `FOR UPDATE` on a stand-in `vfs_lock` table; the ending's chunk runs once at READ COMMITTED and once at REPEATABLE READ; a SQLite connection asks for the writer with a busy timeout of 0, so "waited" is SQLite's "database is locked"; a Postgres connection asks the point with no timeout on a thread of its own, and "waited" there means its advisory lock was seen not granted in `pg_locks`, while "another caller's move" asks the lock row with a lock timeout of half a second; the store's `vfs_sessions` is a table of four columns in a second SQLite file, and in the Postgres schema beside the mount's table, read on a connection of its own. The life's point is `advisory_key("vfs.session_life:" + life)`, the function vfs keys its advisory locks with. The section on the confirm's time reads a clock, as a probe may and a test may not: each read is a transaction of its own through SQLAlchemy's async session, on aiosqlite and on asyncpg over the local socket, of one row by the name among 100,000 under a unique index; the stalled store is a second transaction that holds `LOCK TABLE vfs_sessions IN ACCESS EXCLUSIVE MODE` while the confirm runs under `asyncio.timeout` of 100 ms. The section on the confirm's own connection runs through vfs's `EngineCore`: the store's pool is built with one connection, no overflow and a checkout timeout of 2 seconds, in place of the default 30, so the run stays short, and that connection is held; the confirms' own core has one connection, and an `asyncio.Lock` admits one confirm at a time; the SQLite file there was not provisioned by a mount, so its journal is the default `delete` and not the WAL a mount's first touch sets; the Postgres part asks the point with `pg_try_advisory_xact_lock_shared`, and "another life whose key meets it" is a second session whose change asks the same key, as two lives whose 64-bit keys collide would. This page replaces the run made after the first review, which had no section on the confirm's own connection and labelled the point asked with a wait "as decided"; that run replaced the one before the first review, in which a change confirmed after its body, every ending ran at READ COMMITTED, and a row bound 17 values.

## SQLite, the statements as text

- **SQLite: version:** 3.53.1
- **SQLite: columns a row binds:** 18
- **SQLite: rows one statement carries under the 32,700 budget:** 1816
- **SQLite: a 10,000-row batch in multi-row statements:** 6 statements, the widest with 32688 binds, under SQLite's 32,766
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
- **Postgres: a 10,000-row batch in multi-row statements:** 6 statements, the widest with 32688 binds, under asyncpg's 32,767
- **Postgres: bytes a row of the batch:** 222 in the table and 94 in its two indexes
- **Postgres: bytes a row of the same batch in the split layout:** 174 in the table and 58 in its two indexes
- **Postgres: bytes a change of one entry, table and indexes, in the one table:** 327
- **Postgres: bytes the same change in the split layout, a head and an entry:** 427
- **Postgres: rows standing:** 1210000
- **Postgres: bytes a standing row:** 221 in the table and 138 in its two indexes
- **Postgres: the plan of the first page:** Limit; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes; Index Cond: (((life)::text = 'fa246d0262c3925617b0c72bb2'::text) AND (turn_number >= '1990'::smallint))
- **Postgres: the plan of the next page, keyset as a row value:** Limit; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes; Index Cond: (((life)::text = 'fa246d0262c3925617b0c72bb2'::text) AND (turn_number >= '0'::smallint) AND (ROW(turn_number, id) < ROW('1995'::smallint, 1209501)))
- **Postgres: the plan of the next page, keyset spelled out:** Limit; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes; Index Cond: (((life)::text = 'fa246d0262c3925617b0c72bb2'::text) AND (turn_number >= '0'::smallint)); Filter: ((turn_number < '1995'::smallint) OR ((turn_number = '1995'::smallint) AND (id < 1209501)))
- **Postgres: the first page of a life of 500 rows, run:** Buffers: shared hit=75 read=443 written=443; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=500 loops=1); Buffers: shared hit=75 read=443 written=443
- **Postgres: the first page of a life of 200,000 rows, run:** Buffers: shared hit=31; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=501 loops=1); Buffers: shared hit=31
- **Postgres: the same life from turn 1,998, run:** Buffers: shared hit=15; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=200 loops=1); Buffers: shared hit=15
- **Postgres: a later page of it, keyset as a row value, run:** Buffers: shared hit=34; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=501 loops=1); Buffers: shared hit=34
- **Postgres: the same page, keyset spelled out, run:** Buffers: shared hit=61; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=501 loops=1); Rows Removed by Filter: 500; Buffers: shared hit=61; Buffers: shared hit=4
- **Postgres: the rejected order from turn 1,998, run:** Buffers: shared hit=11; ->  Sort (actual rows=200 loops=1); Sort Key: id DESC; Sort Method: quicksort  Memory: 76kB; Buffers: shared hit=11; ->  Index Scan using ix_vfs_session_changes_life on vfs_session_changes (actual rows=200 loops=1); Buffers: shared hit=11
- **Postgres: the first page of a life that holds no row, run:** Buffers: shared hit=3; ->  Index Scan Backward using ix_vfs_session_changes_life on vfs_session_changes (actual rows=0 loops=1); Buffers: shared hit=3
- **Postgres: the plan of the ending of one life:** Delete on vfs_session_changes; ->  Nested Loop; ->  HashAggregate; Group Key: "ANY_subquery".id; ->  Subquery Scan on "ANY_subquery"; ->  Limit; ->  Index Only Scan using ix_vfs_session_changes_life on vfs_session_changes vfs_session_changes_1; Index Cond: (life = 'fa246d0262c3925617b0c72bb2'::text); ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes; Index Cond: (id = "ANY_subquery".id)
- **Postgres: the plan of the same ending with no order in its inner read, for the life of 200,000 rows:** Delete on vfs_session_changes; ->  Nested Loop; ->  HashAggregate; Group Key: "ANY_subquery".id; ->  Subquery Scan on "ANY_subquery"; ->  Limit; ->  Seq Scan on vfs_session_changes vfs_session_changes_1; Filter: ((life)::text = 'fa246d0262c3925617b0c72bb2'::text); ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes; Index Cond: (id = "ANY_subquery".id)
- **Postgres: the ending of a life of 500 rows, run and rolled back:** Delete on vfs_session_changes (actual rows=0 loops=1); Buffers: shared hit=2528 read=483 dirtied=438 written=483; ->  Nested Loop (actual rows=500 loops=1); Buffers: shared hit=2028 read=483 written=483; ->  HashAggregate (actual rows=500 loops=1); Buffers: shared hit=511; ->  Subquery Scan on "ANY_subquery" (actual rows=500 loops=1); Buffers: shared hit=511; Buffers: shared hit=511; ->  Index Only Scan using ix_vfs_session_changes_life on vfs_session_changes vfs_session_changes_1 (actual rows=500 loops=1); Buffers: shared hit=511; ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes (actual rows=1 loops=500); Buffers: shared hit=1517 read=483 written=483; Buffers: shared hit=8
- **Postgres: the ending of a life that holds no row, run:** Delete on vfs_session_changes (actual rows=0 loops=1); Buffers: shared hit=3; ->  Nested Loop (actual rows=0 loops=1); Buffers: shared hit=3; ->  HashAggregate (actual rows=0 loops=1); Buffers: shared hit=3; ->  Subquery Scan on "ANY_subquery" (actual rows=0 loops=1); Buffers: shared hit=3; Buffers: shared hit=3; ->  Index Only Scan using ix_vfs_session_changes_life on vfs_session_changes vfs_session_changes_1 (actual rows=0 loops=1); Buffers: shared hit=3; ->  Index Scan using vfs_session_changes_pkey on vfs_session_changes (never executed); Buffers: shared hit=8
- **Postgres: the read of which of 5,000 lives hold a row, 100 of which hold 500 rows each, run:** Nested Loop Semi Join (actual rows=100 loops=1); Buffers: shared hit=15017 read=84 written=84; ->  Values Scan on "*VALUES*" (actual rows=5000 loops=1); ->  Index Only Scan using ix_vfs_session_changes_life on vfs_session_changes c (actual rows=0 loops=5000); Buffers: shared hit=15017 read=84 written=84; Buffers: shared hit=38
- **Postgres: lives it found:** 100
- **Postgres: the first page of the split layout's read, from turn 0, run:** Buffers: shared hit=45; ->  Incremental Sort (actual rows=501 loops=1); Sort Key: h.turn_number DESC, h.change_id DESC, e.id DESC; Full-sort Groups: 6  Sort Methods: top-N heapsort, quicksort  Average Memory: 33kB  Peak Memory: 33kB; Pre-sorted Groups: 6  Sort Methods: top-N heapsort, quicksort  Average Memory: 38kB  Peak Memory: 38kB; Buffers: shared hit=45; ->  Nested Loop (actual rows=601 loops=1); Buffers: shared hit=45; ->  Index Only Scan Backward using ix_split_heads_life on split_heads h (actual rows=7 loops=1); Buffers: shared hit=3; ->  Index Scan using ix_split_entries_change on split_entries e (actual rows=86 loops=7); Buffers: shared hit=42; Buffers: shared hit=106 read=1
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

- **SQLite: a change's confirm, first inside its writer, while its session stands:** the life it filed under
- **SQLite: the ending's writer while that change is not committed:** waited (database is locked)
- **SQLite: a read of the life's page meanwhile, on a third connection:** did not wait, and read 0 rows
- **SQLite: the ending once the change committed:** removed 3 rows; 0 rows stand under the life
- **SQLite: a change's writer while an ending's chunk is not committed:** waited (database is locked)
- **SQLite: the confirm of a change whose writer began after the close:** no life, so the change rolls back before its body
- **SQLite: rows under that life afterwards:** 0
- **SQLite: the same change with no confirm, after the ending:** 3 rows stand under a life no marker keeps
- **SQLite: the confirm read through another connection of the same file while the change holds its writer:** did not wait, and read the life
- **Postgres: [ending at READ COMMITTED] a change's confirm, after the shared point and before its body:** the life it filed under
- **Postgres: [ending at READ COMMITTED] the ending, which asks the point whole while the change's body runs:** waited, seen not granted in pg_locks
- **Postgres: [ending at READ COMMITTED] a read of the life's page meanwhile:** did not wait, and read 0 rows
- **Postgres: [ending at READ COMMITTED] the ending once the change committed:** removed 3 rows; 0 rows stand under the life
- **Postgres: [ending at REPEATABLE READ] a change's confirm, after the shared point and before its body:** the life it filed under
- **Postgres: [ending at REPEATABLE READ] the ending, which asks the point whole while the change's body runs:** waited, seen not granted in pg_locks
- **Postgres: [ending at REPEATABLE READ] a read of the life's page meanwhile:** did not wait, and read 0 rows
- **Postgres: [ending at REPEATABLE READ] the ending once the change committed:** removed 0 rows; 3 rows stand under the life
- **Postgres: [the point first, asked with a wait] a change that asks the point shared while an ending holds it whole:** waited, seen not granted in pg_locks
- **Postgres: [the point first, asked with a wait] another caller's move, its lock row asked while that change waits:** did not wait
- **Postgres: [the point first, asked with a wait] the change's confirm once the ending committed:** no life, so the change rolled back before its body
- **Postgres: [the point first, asked with a wait] rows under that life afterwards:** 0
- **Postgres: [the body's lock row first, the order of the first draft] a change that asks the point shared while an ending holds it whole:** waited, seen not granted in pg_locks
- **Postgres: [the body's lock row first, the order of the first draft] another caller's move, its lock row asked while that change waits:** waited past 500 ms
- **Postgres: [the body's lock row first, the order of the first draft] the change's confirm once the ending committed:** no life, so the change rolled back
- **Postgres: [the body's lock row first, the order of the first draft] rows under that life afterwards:** 0
- **Postgres: a change of another life while an ending holds one life's point:** did not wait

## How long a healthy confirm takes, and a confirm under its deadline when the store stalls

- **SQLite: a healthy confirm through aiosqlite, among 100,000 sessions:** median 572 µs, 99th 1373 µs, most 3226 µs over 1000 reads
- **Postgres: a healthy confirm through asyncpg over the local socket, among 100,000 sessions:** median 440 µs, 99th 1348 µs, most 6834 µs over 1000 reads
- **Postgres: a confirm under a 100 ms deadline while the store's table is held:** was cut off after 106 ms
- **Postgres: statements of that confirm still waiting on the server half a second later:** 0

## The confirm's own connection, and the point asked without a wait

- **SQLite: a confirm through the store's pool, its every connection held, under 100 ms (pool timeout 2000 ms):** cut off after 2003 ms
- **SQLite: the same confirm through the confirms' own connection, behind its lock, the store's pool still held:** read the life after 8 ms
- **SQLite: a confirm while another confirm holds the lock:** cut off after 100 ms
- **SQLite: a healthy confirm through the confirms' own connection:** median 896 µs, 99th 2000 µs, most 3860 µs over 1000 reads
- **SQLite: the confirm while a writer of the same file, journal delete, holds its writer:** read the life after 3 ms
- **Postgres: a confirm through the store's pool, its every connection held, under 100 ms (pool timeout 2000 ms):** cut off after 101 ms
- **Postgres: the same confirm through the confirms' own connection, behind its lock, the store's pool still held:** read the life after 11 ms
- **Postgres: a confirm while another confirm holds the lock:** cut off after 100 ms
- **Postgres: a healthy confirm through the confirms' own connection:** median 401 µs, 99th 1083 µs, most 2728 µs over 1000 reads
- **Postgres: [its own life, closed] a second change of the life while an ending waits behind the first change's body:** the try answered false, the confirm read no life, refused after 2 ms with no wait
- **Postgres: [its own life, closed] the ending:** removed 3 rows; 0 stand
- **Postgres: [another life whose key meets it] the second change, its life standing, while an ending waits behind a change's body:** waited for the point, seen not granted in pg_locks
- **Postgres: [another life whose key meets it] the second change once the ending committed:** the try answered false, the confirm read the life, so it waited for the point; then confirmed the life under the point, 54 ms after it asked
- **Postgres: [another life whose key meets it] the ending:** removed 3 rows; 0 stand

## Through vfs's own column types and bulk_insert

- **SQLite: the table as vfs's column types make it:** `CREATE TABLE vfs_session_changes ( id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, life VARCHAR(26) NOT NULL, turn_number BIGINT NOT NULL, call_id BINARY(16), what VARCHAR(16) NOT NULL, kind VARCHAR(32) NOT NULL, entry_id BINARY(16) NOT NULL, path VARCHAR(1024) NOT NULL, path_before VARCHAR(1024), version_before BIGINT, version_after BIGINT, mime_before VARCHAR(255), executable_before BOOLEAN, target_id BINARY(16), edge_type VARCHAR(255), weight_before FLOAT, distance_before FLOAT, provenance_before VARCHAR(16), context_before VARCHAR(256) )`
- **SQLite: its index:** `CREATE INDEX ix_vfs_session_changes_life ON vfs_session_changes (life, turn_number, id)`
- **SQLite: the live dialect's insertmanyvalues_max_parameters:** 32700
- **SQLite: a 10,000-row batch through vfs's bulk_insert:** mode driver: 6 executemany calls of one single-row statement of 18 binds, at most 1816 rows a call
- **SQLite: rows it left:** 10000
- **Postgres: the table as vfs's column types make it:** `CREATE TABLE probe_part_9.vfs_session_changes ( id BIGINT GENERATED BY DEFAULT AS IDENTITY, life VARCHAR(26) COLLATE "C" NOT NULL, turn_number BIGINT NOT NULL, call_id UUID, what VARCHAR(16) NOT NULL, kind VARCHAR(32) NOT NULL, entry_id UUID NOT NULL, path VARCHAR(1024) COLLATE "C" NOT NULL, path_before VARCHAR(1024) COLLATE "C", version_before BIGINT, version_after BIGINT, mime_before VARCHAR(255), executable_before BOOLEAN, target_id UUID, edge_type VARCHAR(255), weight_before FLOAT, distance_before FLOAT, provenance_before VARCHAR(16), context_before VARCHAR(256), PRIMARY KEY (id) )`
- **Postgres: its index:** `CREATE INDEX ix_vfs_session_changes_life ON probe_part_9.vfs_session_changes (life, turn_number, id)`
- **Postgres: the live dialect's insertmanyvalues_max_parameters:** 32700
- **Postgres: a 10,000-row batch through vfs's bulk_insert:** mode copy: 6 binary COPY pages of at most 1816 rows, and 0 INSERT statements
- **Postgres: rows it left:** 10000
