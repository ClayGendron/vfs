# Code review of the scale performance stack: no leak found, none of the three changes lands yet

Written on 2026-12-16. It covers three stacked changes: `perf/google-drive-scale-performance` at `1bc11eba` (17 commits onto `dev` at `29591618`), `perf/arch-1-grant-materialization` at `39e0e731` (schema 41 to 42), and `perf/arch-2-recursive-cte-traverse` at `fc2cb009` (schema 42 to 43). Each was checked out and built beside `dev`, and every finding below was executed on SQLite and on PostgreSQL 16.16 with pgvector 0.8.1 unless it is labelled READ. The machine had 4 cores and 15 GiB. The scripts are under [repro/](repro/README.md), one folder per lens.

## Verdict

- **Security.** No path was found by which a caller reads or lists what its grants do not allow, on any of the three changes, on either engine.
- **Correctness.** Answers match `dev` everywhere they were compared, with two exceptions: the stale-row sweep of the second change deletes rows that are current, and the `meet` verb of the third change returns a truncated answer on a dense graph.
- **Scale.** Each change is faster on the common case and slower, sometimes by orders of magnitude, on a case the reference deployment contains. The benchmark that accompanied the changes could not see those cases.
- **Remote PostgreSQL.** Round trips fall on every verb (a ranked search from 23 to 14, a depth-6 traversal from 19 to 5). The losses are bytes per call, work inside the server, and settings that outlive a transaction.

None of the three lands yet.

## How it was checked

- Twelve independent lenses, each with its own database and scripts: rights compile, read and write builders, glob and grep, ranked search, index build, materialization security, materialization scale, traversal security, traversal scale, the tests and the published claims, and a remote-server lens.
- The remote lens put a TCP proxy between vfs and the server ([repro/lead/latency_proxy.py](repro/lead/latency_proxy.py)). The proxy delays each direction and counts round trips and bytes, so a round-trip count is read off the wire and never inferred from a statement count.
- Differential runs compared each head with the one below it: 3,000 random grant worlds, 344 glob and grep queries under awkward grants, about 6,000 rights parity queries, and about 130,000 traversals across four heads and both engines.

## First change: `perf/google-drive-scale-performance`

### Major

1. **Ranked search scans every chunk for a caller with more than 8 grant ranges.** `src/vfs/storage/backends/database/search.py:656-659` and `ranges.py:222-271`. EXECUTED, [repro/search137/explain.py](repro/search137/explain.py): on 62,789 chunks the vector leg is `Parallel Seq Scan on vfs_chunks`, 20,930 rows in each of 3 workers, and the sort spills to disk (7,200 kB, 4,360 kB and 7,272 kB). `dev` does not do this. It grows with the corpus: 100,000,000 chunks at the reference deployment.
2. **The term interner's hash has no finalizer, so chosen tokens collide.** `crates/vfs-core/src/lexical.rs:588-637`. EXECUTED, [repro/index137/hashdos_indexable.py](repro/index137/hashdos_indexable.py) and [repro/index137/e2e_flood.py](repro/index137/e2e_flood.py): one hostile file indexes in 1.02 s, two in 7.30 s, two ordinary files of the same size in 0.30 s; `dev` takes 0.39 s for the two hostile files. A rebuild of 8 files took 177 s against 28 s. Any caller that can write a file can do this.
3. **Planner settings moved from the transaction to the connection.** `dialects.py:565`, `core.py:387-400`. EXECUTED, [repro/remote-pg/pgbleak.py](repro/remote-pg/pgbleak.py) and [repro/remote-pg/pgbconverse.py](repro/remote-pg/pgbconverse.py): through a transaction-mode pooler 20 of 20 foreign clients inherited `jit = off` and `plan_cache_mode = force_custom_plan` on asyncpg (4 of 20 on psycopg), and 11 of 30 of vfs's own transactions ran without them after a server reconnect. Each new connection costs 6 more round trips (a cold call went from 36 to 42).
4. **The visible-set statement picks the wrong index.** `ranges.py:164-168`. EXECUTED, [repro/rights137/explain_fence.py](repro/rights137/explain_fence.py): 5,516,414 buffers at 800,000 entries, against 59,692 on `dev`.
5. **Statements grow with the caller's grants and with the candidate set.** `ranges.py:234`, `237`, `449`; `lexical.py:574-580`. EXECUTED, [repro/globgrep137/bindsize.py](repro/globgrep137/bindsize.py) and [repro/globgrep137/grant10k.py](repro/globgrep137/grant10k.py): the grant list travels with every statement, 64 KB at 1,000 grants and 640 KB at 10,000 (double on SQLite), and is planned again each time at 9.5 to 15 ms because of `force_custom_plan`. The search candidate list, chunked on `dev`, is now one array.
6. **On SQLite a glob with a literal prefix walks every child of the directory.** `reads.py:991-1000`. EXECUTED, [repro/readwrite137/glob_shortcut.py](repro/readwrite137/glob_shortcut.py): 600,800 virtual-machine steps against about 100.
7. **A page of vectors is one statement.** `embed.py:389-392`. EXECUTED, [repro/index137/unnest_probe.py](repro/index137/unnest_probe.py): 4,096 rows at 1,536 dimensions is one 133.8 MB message, peak Python memory 401.8 MB against 136.4 MB, and the whole page fails under a statement timeout.
8. **The rights cache counts entries, and bytes fill first.** `rights.py:181`. EXECUTED, [repro/rights137/weigh_all.py](repro/rights137/weigh_all.py): the entry cap rose from 1,024 to 16,384, but the 64 MiB byte cap holds 22 to 48 callers of 1,000 grants.
9. **The lexical statistics read scans all of `vfs_lex_docs` and lost its parallel plan.** EXECUTED: 2,265,024 rows, 4,284 ms, against 829 ms in parallel on `dev`. The scan itself is older than this change.

### Minor

The body-join guard switches off at 255 covered targets (`reads.py:1228-1250`). The ULID decoder no longer checks for 16 bytes. The filtered nearest-neighbour prelude has no effect (`search.py:725-733`). `_SCAN_YIELD_ROWS` rose from 256 to 1,024. The Rust pool takes every core. The pin in `test_statistics.py` was loosened. The glob pushdown is unpinned: a mutant survived 324 tests. The cache weight under-counts by about 1.23 times.

### Checked and found clean

Revocation is seen on the next call on both engines. 3,000 random grant worlds compile to the same rights as `dev`. `row_visible` agrees with `Rights.admits` on 500 rights per engine. The ULID codec agrees with the old one on 250,022 inputs. The BLAKE2b kernel agrees with `hashlib` on 4,611 inputs. Stored embeddings are compatible. Ranking is identical on 6 queries for 5 callers. A 10,000-file batch peaks at 32,676 bind parameters. The zero-norm guard fixes a real crash on `dev`.

## Second change: `perf/arch-1-grant-materialization`

### Major

1. **The stale-row sweep deletes current rows.** `rights_materialization.py`, `sweep_stale_caller_spans`. The inner subquery is not correlated: the compiled statement reads `FROM vfs_principal_closure, vfs_rights_span_state`. EXECUTED, [repro/lead/sweep_sql.py](repro/lead/sweep_sql.py) prints the statement and [repro/matscale138/p8_sweep_overreach.py](repro/matscale138/p8_sweep_overreach.py) runs it: two materialized callers before a rebuild, one after, and the other is queued again.
2. **Production code detects whether a test replaced a function.** `rights.py:588`, `folded = read_revision is _DEFAULT_READ_REVISION and _grant_rows is _DEFAULT_GRANT_ROWS`. The folded path is the one production runs, and no test reaches its torn-compile check. EXECUTED, a mutant of `_sealed_resolution` with `closed = opened` after the cold fetch: 184 tests of rights, authorization, races and labels pass.
3. **On SQLite the background writer starves callers.** `engine.py:438-499`. EXECUTED, [repro/matscale138/p2_sqlite_contend.py](repro/matscale138/p2_sqlite_contend.py): write p99 from 92 ms to 1,579 ms, and a batch from 178 writes in 8 s to 16 in 12 s.
4. **The sweep is one transaction and the only cleanup.** EXECUTED, [repro/matscale138/p9_sqlite_sweep.py](repro/matscale138/p9_sqlite_sweep.py): 733,000 rows held the SQLite writer for 30.3 s and a concurrent write failed after 20.5 s. A grant to a group rewrites every member's rows: 20 members went from 40,000 to 80,040 span rows. One caller of 1,000 grants is 6,111 rows and about 2.6 MB stored.
5. **The queue holds whole resolutions and drops errors silently.** `engine.py`, `request_rights_materialization` and `_materialize_rights_loop`. READ and EXECUTED: 256 entries of 1.34 MB is up to 343 MB, and the loop catches two exception types with `continue` and no log.
6. **The SQLite owner skip scan does not skip.** EXECUTED, [repro/matscale138/p18_sqlite_skip.py](repro/matscale138/p18_sqlite_skip.py): 1,802,000 steps for 5 rows.

### Minor

An extra closure row is trusted and never repaired. A mutant of closure completeness survived 201 tests. The composite owner index is 15.5 times larger (7.2 MB to 109 MB at 1,000,000 rows). The threshold of 32 is unmeasured, and a materialized `ls` was slower locally (26 ms to 44 ms). `remove_member` went from 8 to 14 round trips inside the admin lock. Several pins were loosened from equality to a bound. `tests/support/statements.py` now drops the background statements from every count. The spec describes one table and a global revision; the code has three tables and a per-caller stamp.

### Checked and found clean

Eighteen kinds of rights change are seen on the next call. About 6,000 parity queries match the first change. The closure is exact after 150 random and 150 concurrent edits. No statement is built from a string. The state row is written last.

## Third change: `perf/arch-2-recursive-cte-traverse`

### Major

1. **`meet` is a nested loop over the recursion.** `traverse.py:872-880`. EXECUTED, [repro/travscale139/probe.py](repro/travscale139/probe.py): 51,990,219 rows removed by the join filter, 36.5 s, and the answer is truncated to 2 nodes where the change below returns 7 in about 1 s.
2. **SQLite builds the whole recursion before the limit applies.** `traverse.py:794`, `1066`. EXECUTED, [repro/travscale139/sqlite_limit.py](repro/travscale139/sqlite_limit.py): depth 6 with limit 128 went from 102 ms to between 19 s and 68 s.
3. **A small limit ships everything.** `traverse.py:588-592`, `740-747`. EXECUTED: depth 2 with limit 128 from 0.96 MB to 7.76 MB; depth 6 with limit 10 from 44 KB to 9.18 MB.
4. **The overflow marker is the last row.** `traverse.py:1072-1078`. Every row is transferred before the fallback is chosen, and then the iterative walk runs as well.
5. **Deduplication on `(entry_id, depth)` expands a node once per depth.** `traverse.py:793`.
6. **The per-row rights check became an `assert`.** `traverse.py:1080-1084`, `1180-1184`. No divergence was found in about 70,000 restricted traversals, but `python -O` removes the check.

### Minor

The edge indexes are 58% larger, heap-only updates fell from 85,417 to 0, and write-ahead log rose from 42 MB to 108 MB on weight updates. The statement cache thrashes past 32 callers and raised `KeyError` 6 times in 3,200 forced races across threads. There is no schema upgrade path. Three published claims (a 330-case fuzz, a 720-case bind test and an independent audit) have no artifact in the tree.

### Checked and found clean

About 130,000 differential traversals agree across four heads and both engines. The bind estimate was never under in 5,280 configurations. The cache key cannot cross callers.

## The benchmark and its gate

EXECUTED and READ under [bench/](../bench/) at `1bc11eba`. The gate compares statement count, bytes retrieved and a shallow fingerprint. It does not compare bytes sent, which rose 170 to 370 times on globs (`glob_users_c_files` from 261 B to 97,565 B on SQLite), nor control statements, nor work inside the engine. The fingerprint reads the first 50 rows, a count and one path. Read workloads read different files at different scales. The rights ladder (3,910 grants, 2,500 users) is the same at every scale. One caller is measured. Results carry no commit, machine or engine version. The tables for the second and third changes rest on no committed result file. The corpus path is a directory on one machine.

## Remote PostgreSQL

EXECUTED, [repro/remote-pg/drive.py](repro/remote-pg/drive.py) and [repro/remote-pg/table.py](repro/remote-pg/table.py), a caller of 1,000 grants, warm, round trips on `dev` and the three heads in order: `stat` 6, 4, 4, 4; `ls` 8, 6, 5, 5; `grep` 12, 10, 10, 10; `search` 23, 14, 14, 14; traverse at depth 6 19, 11, 11, 5; `write` 27, 19, 19, 19; a 10,000-file batch 68, 61, 63, 63. At 10 ms each way a search fell from 1,099 ms to 363 ms. No read waited on a lock at 50 ms. Fifty callers at 20 calls a second for 60 s raised no error and peaked at 16 server connections. Two things are older than these changes: asyncpg behind a transaction pooler fails under concurrency on `dev` too, and a refresh is bound by round trips (551 for 10,000 files).

## Not checked

PostgreSQL 15 and 19. A corpus above about 1,000,000 rows. More than one host process. The conformance file was not run against the mutants.

## One line

No leak was found, each change wins the common case, and each carries at least one case at the reference deployment where it is far slower or wrong, which the benchmark as built cannot see.
