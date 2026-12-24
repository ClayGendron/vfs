# A caller who holds many single-file grants: what a verb call costs, and what would make it cheaper

Measured on 2026-12-15 against the working tree at `edf6924b` (branch `a-tool-is-a-file-a-grant-names-and-exec-runs`; no file under `src/` changed). Every number below is copied from a recorded output under `probes/`; the file is named beside each table. Wall times are medians on one laptop (10 cores, 32 GB) and are research figures only.

## The answer

A caller's rights do grow with its own grants, as `src/vfs/storage/grants.py:11-15` says, and for one-file grants that growth is linear and expensive. Point reads stay flat while the rights cache holds the caller: a warm `stat` or `read` of a shared file costs 3 statements and about 2 ms at every N up to 50,000 on SQLite. Everything else grows with N.

Four costs grow with N, from worst to mildest.

1. **The literal OR fan.** `grep` and `search` scan the rows not yet indexed, and `search`'s vector leg ranks chunks. Both carry the caller's rights as one OR term per piece, packed into many statements. On SQLite with 1,000,000 files, `grep needle` costs 16 ms at N=0, 357 ms at N=1,000, 2.7 s at N=5,000 and 9.1 s at N=10,000. At N=50,000 it reaches the wall-time budget and answers **0 rows** where ben can see 55 or more matching files. `search`'s vector leg on a 90,000-file corpus takes 3.3 s at N=1,000 and 16 s at N=5,000 (truncated). Degradation starts between N=100 and N=1,000.
2. **The road.** Every `ls` of a directory whose subdirectories are hidden fetches every one of the caller's grant roots by path. It then runs one `EXISTS` statement for each 50 pieces of the owner floor, and for a single caller the owner floor is the complement of all its grants. `ls` of a project directory costs 71 statements at N=1,000, 311 at N=5,000 and 3,012 (9 s) at N=50,000. Every write into ben's own home also fetches all N roots: 50,001 bind values and 213 ms warm at N=50,000.
3. **The cold compile and the cache.** A cold resolve costs about 12 ms at N=1,000, 55 ms at N=5,000, 105 ms at N=10,000 and 630 ms at N=50,000 on either engine. It runs inline on the event loop. One cached caller weighs 1.19 MB at N=1,000 and 59 MB at N=50,000, against a 64 MiB budget. With 1,000 callers at N=1,000 each, the cache's hit rate in replay is 14%. So most calls pay the cold compile.
4. **The visible set.** The bound piece list `search` joins to is 4N pieces: N exact paths, N empty subtree ranges, and about 2N owner-floor pieces. On SQLite at 1,000,000 rows the owner-floor branch walks most of the table, so the set costs 188 ms at N=1,000 where 2.5 ms would do.

Three changes keep every answer the same and remove most of the growth. All three ran here.

- **Filter the not-yet-indexed rows in Python.** At N=50,000 on SQLite the scan drops from 28.6 s to 14 ms.
- **Rank vectors over the joined visible set, not the OR fan.** At N=10,000 on SQLite this drops from 31.5 s to 129 ms. On Postgres at N=5,000 it drops from 1.74 s to 302 ms.
- **Draw the road from the owner's own prefixes plus a join to the grant rows.** At N=50,000 the project-directory road drops from 3,004 statements and 7.6 s to 3 statements and 2 ms.

The one-line version: point reads are fine; the OR fan, the road, the owner-floor complement and the cache budget each turn a Drive-like caller with a thousand shares into a slow caller, and three behaviour-preserving changes fix the first three.

## What was measured

- **World** (`probes/world.py`, `probes/build_the_corpus.py`): `/home/u000..u299/p<k>/s<k>/f<k>.md`, 10 projects × 10 subdirectories × 33 files per owner, so 990,000 corpus files and 33,309 directories. All of it was written through the public `write` verb in 10,000-entry batches and indexed by `rebuild`. The root posture is `none`. ben holds `read_write` on `/home/ben` and owns 50 files he wrote. His N grants are each `read` on one file, the first N of a fixed shuffle. At N=50,000 they sit in 24,535 directories (`probes/measure_what_the_compile_and_the_cache_cost_output.md`). Grants were made through the public `grant` verb.
- **Sizes reached**: 1,023,4xx rows on both SQLite 3.50.4 and Postgres 18.0 with pgvector 0.8.1. The Postgres server was the local Homebrew one (`shared_buffers` 128 MB, `work_mem` 4 MB), not the repository's container, because Docker's daemon was not running and a server was already reachable. The vector-leg worlds have 90,000 files embedded by the hashing embedder (64 dimensions) on both engines. Build times: SQLite 437 s write and 271 s rebuild; Postgres 591 s and 581 s (`probes/build_the_corpus_*_output.md`).
- **Calls** (`probes/measure_what_a_call_costs_a_caller_with_n_single_file_grants.py`): each call ran as ben. *Cold* empties the storage's rights cache first; *warm* follows a call that filled it. A SQLAlchemy listener counted statements, bind values, bind bytes and SQL bytes, leaving transaction control out. The time inside `resolve_authority` and `Visibility.road` was measured by wrapping both at run time.
- **Postgres caveats.** The Postgres baseline for N ≤ 1,000 ran while the Postgres vector world was being rebuilt on the same server. Its `search` cells at N=100 and N=1,000 are contaminated (137 ms cold against 2,788 ms warm at N=100), and a quiet rerun was stopped before it started. The Postgres run for N ≥ 5,000 used 2 cold and 2 warm runs. It was stopped by hand during N=10,000 at the call `search needle`, when the measurement was wrapped up, so **N=10,000 is partial and N=50,000 was not measured on Postgres** (`probes/measure_what_a_call_costs_a_caller_with_n_single_file_grants_postgres_output_part2.md`).

## Baseline

### SQLite, 1,000,000-file world

Cold ms / warm ms (statements in one cold run). From `probes/tabulate_the_baseline_sqlite_output.md`. At N=0 the shared file is not shared yet, so `stat`, `read` and both `ls` of its directories answer `not_found`.

| call | N=0 | N=10 | N=100 | N=1,000 | N=5,000 | N=10,000 | N=50,000 |
|---|---|---|---|---|---|---|---|
| stat shared file | 7.9 / 7.1 (11) | 4.0 / 1.7 (7) | 3.5 / 1.6 (7) | 13.3 / 1.7 (7) | 56.9 / 1.7 (7) | 106 / 1.7 (7) | 634 / 1.9 (7) |
| read shared file | 7.9 / 6.6 (11) | 3.1 / 1.8 (7) | 3.8 / 1.6 (7) | 13.3 / 1.8 (7) | 55.5 / 1.9 (7) | 107 / 1.7 (7) | 656 / 2.3 (7) |
| ls dir holding it | 10.0 / 9.0 (13) | 4.5 / 2.9 (9) | 5.4 / 3.0 (9) | 18.5 / 6.4 (9) | 76.2 / 21.5 (9) | 144 / 37.2 (9) | 862 / 193 (10) |
| ls its project dir | 11.1 / 8.5 (13) | 8.1 / 6.7 (11) | 24.0 / 22.3 (17) | 182 / 171 (71) | 941 / 867 (311) | 1,950 / 1,874 (611) | 8,978 / 8,096 (3,012) |
| ls /home | 573 / 562 (11) | 1,046 / 1,047 (11) | 3,993 / 3,947 (17) | 1,776 / 1,749 (71) | 87.7 / 29.6 (9) | 167 / 54.1 (9) | 859 / 248 (10) |
| ls /home/ben | 3.8 / 2.4 (8) | 4.0 / 2.7 (8) | 4.3 / 2.3 (8) | 13.6 / 2.0 (8) | 59.6 / 2.1 (8) | 116 / 2.1 (8) | 632 / 2.4 (8) |
| glob `**/s3/f0.md` | 116 / 114 (7) | 116 / 116 (7) | 119 / 114 (7) | 124 / 115 (7) | 171 / 116 (7) | 232 / 116 (7) | 726 / 117 (7) |
| grep needle | 16.2 / 14.8 (14) | 18.8 / 16.8 (14) | 34.6 / 28.5 (14) | 357 / 268 (18) | 2,690 / 2,522 (34) | 9,058 / 5,141 (55) | 12,279 / 10,432 (207), truncated, 0 rows |
| search needle | 536 / 527 (19) | 549 / 546 (19) | 581 / 578 (19) | 956 / 894 (23) | 3,748 / 3,638 (39) | 6,999 / 7,008 (60) | 11,676 / 10,773 (16), truncated |
| search needle lantern | 1,826 / 1,825 (31) | 1,871 / 1,867 (31) | 1,927 / 1,956 (31) | 2,322 / 2,347 (35) | 5,276 / 5,198 (51) | 8,444 / 8,646 (72) | 13,419 / 12,407 (28), truncated |
| write own home | 13.9 / 9.0 (22) | 13.4 / 9.0 (28) | 14.3 / 10.4 (22) | 28.4 / 12.7 (22) | 91.6 / 31.8 (22) | 160 / 47.4 (22) | 902 / 213 (23) |

Bind values in one cold run, same file:

- `write own home`: 99, 109, 199, 1,099, 5,099, 10,099, 50,099.
- `ls its project dir`: 47 at N=0, 6,766 at N=1,000, 312,030 at N=50,000.
- `grep needle`: 1,196 at N=0, 9,338 at N=1,000, 236,257 at N=50,000. Its SQL text is 6,925 bytes at N=0, 206,595 at N=1,000 and 5,813,234 at N=50,000.

`search needle lantern` costs 413,000 binds and 1.8 s even at N=0. Its query word `lantern` is in the shared vocabulary, so the lexical leg's candidate chunk list is corpus-sized whatever N is. That is the separate problem the placeholder `context/research/2026-11-13-how-the-index-side-cuts-are-bounded-over-the-visible-set.md` names, not a grants cost.

### Postgres, 1,000,000-file world

Cold ms / warm ms (statements). From `probes/tabulate_the_baseline_postgres_part1_output.md`, `probes/tabulate_the_baseline_postgres_part2_output.md` and the raw part-2 log for N=10,000. `*` marks the contaminated cells described above.

| call | N=0 | N=10 | N=100 | N=1,000 | N=5,000 | N=10,000 (partial) | N=50,000 |
|---|---|---|---|---|---|---|---|
| stat shared file | 14.9 / 8.0 (11) | 4.7 / 2.9 (7) | 5.4 / 2.6 (7) | 16.0 / 3.3 (7) | 75.0 / 4.2 (7) | 118 / 4.9 (7) | not measured |
| read shared file | 11.5 / 9.2 (11) | 5.6 / 3.2 (7) | 5.5 / 2.3 (7) | 15.2 / 2.9 (7) | 98.9 / 7.9 (7) | 142 / 2.0 (7) | not measured |
| ls dir holding it | 17.3 / 14.3 (13) | 8.7 / 5.5 (9) | 7.1 / 4.6 (9) | 23.7 / 11.5 (9) | 214 / 36.2 (9) | 357 / 88.1 (9) | not measured |
| ls its project dir | 19.8 / 13.4 (13) | 17.3 / 11.8 (11) | 35.7 / 32.9 (17) | 251 / 237 (71) | 1,478 / 1,356 (311) | 3,003 / 2,601 (611) | not measured |
| ls /home | 30.2 / 24.8 (11) | 33.1 / 27.0 (11) | 74.6 / 71.1 (17) | 247 / 235 (71) | 146 / 56.5 (9) | 269 / 87.1 (9) | not measured |
| ls /home/ben | 7.2 / 4.0 (8) | 6.2 / 4.9 (8) | 8.9 / 3.7 (8) | 15.7 / 2.9 (8) | 90.5 / 3.7 (8) | 113 / 3.2 (8) | not measured |
| glob `**/s3/f0.md` | 150 / 144 (7) | 151 / 152 (7) | 160 / 146 (7) | 169 / 161 (7) | 221 / 146 (7) | 347 / 158 (7) | not measured |
| grep needle | 33.1 / 30.1 (13) | 26.3 / 21.5 (14) | 38.7 / 30.8 (14) | 207 / 122 (18) | 1,458 / 1,079 (34) | 3,111 / 2,147 (55) | not measured |
| search needle | 299 / 304 (16) | 502 / 501 (19) | 138 / 2,788* (19) | 34,678* / 30,637* (16), truncated | 1,780 / 1,559 (39) | not measured (stopped here) | not measured |
| search needle lantern | 2,726 / 2,614 (28) | 2,835 / 2,894 (31) | 5,444* / 5,260* (31) | 50,000* / 27,247* (28), truncated | 127,396 / 126,778 (28), truncated | not measured | not measured |
| write own home | 19.7 / 11.5 (22) | 17.5 / 14.5 (22) | 21.9 / 18.4 (22) | 32.5 / 20.8 (22) | 231 / 44.4 (22) | not measured | not measured |

Statement counts match SQLite call for call at every N measured on both engines, so the code paths are the same. On Postgres the single slowest statement in `search` was the lexical leg's chunk count joined to the visible set (`_visible_corpus`, `src/vfs/storage/backends/database/lexical.py:563-599`). It was seen active for over 1 minute 48 seconds in `pg_stat_activity` at N=5,000. Its plan is a parallel hash join of every lexical document row against a union whose subtree-range branch the planner estimates at 7,046,818 rows when the true count is about 1,000 (the plan is recorded for the 30,000-file Postgres world while the probe was smoke-tested; that run's output was not kept, and the 1,000,000-file plan was not recorded). This statement, not the vector leg, is what made Postgres `search` take 127 s at N=5,000.

### One rights change, and the cache

From `probes/tabulate_the_baseline_sqlite_output.md` and `probes/measure_what_the_compile_and_the_cache_cost_output.md`.

| N | grant ms | next call ms (compile ms) | revoke ms | next call ms (compile ms) | one cached caller, bytes (`weight`) | tracemalloc bytes of one compile | callers the 64 MiB budget holds | hit rate, 1,000 callers at this N |
|---|---|---|---|---|---|---|---|---|
| 10 | 3.7 | 5.1 (3.7) | 4.5 | 5.1 (4.0) | 16,718 | 7,776 | 1,024 | 99.5% |
| 100 | 4.2 | 5.4 (4.0) | 9.1 | 6.1 (5.0) | 122,940 | 43,374 | 545 | 61.2% |
| 1,000 | 3.4 | 14.5 (13.0) | 4.4 | 14.6 (13.3) | 1,185,316 | 693,562 | 56 | 14.0% |
| 5,000 | 3.5 | 58.0 (56.3) | 14.1 | 62.7 (61.2) | 5,905,586 | 3,786,034 | 11 | 3.4% |
| 10,000 | 3.7 | 114 (112) | 14.9 | 122 (121) | 11,805,956 | 7,455,554 | 5 | 1.6% |
| 50,000 | 3.6 | 683 (681) | 15.4 | 678 (676) | 59,009,137 | 36,653,142 | 1 | 0.3% |

- **One grant or revoke stamps the grantee and throws away its whole compile.** The stamp is written at `src/vfs/storage/backends/database/rights.py:1103` and `:1144`; the cache drops the entry when its key no longer matches at `:298-307`. The next call then reads every grant row again and recompiles. The grant itself costs 7 statements and about 4 ms at every N. Revoke ranged from 4.4 to 15.4 ms, with no clear trend in N.
- **Where the cold compile goes at N=50,000, in Python alone.** `Resolution.compile` takes 361 ms, the pieces 68 ms and `weight` 213 ms. Fetching the 50,001 rows takes 82 ms (`probes/measure_what_the_visible_set_costs_by_strategy_sqlite_output.md`). The compile runs inline on the event loop at `rights.py:395`, and `weight` runs inside `RightsCache.put` at `rights.py:312`. So a cold call by one heavy caller also stalls every other call served by that process.
- **The pieces.** Each one-file grant compiles to an exact path and an empty subtree range (`cover`, `src/vfs/storage/grants.py:239-247`). A single subject's owner floor is the whole mount minus its spans, built by `resolve` at `grants.py:636-641` from `_meet_all_but_each` (`grants.py:684-692`) and subtracted at `grants.py:433`. So N grants become 2N span pieces plus 3N+5 owner pieces: 150,005 at N=50,000.
- **`Rights.admits` stays O(log N).** It costs 0.33 to 0.54 µs per row at every N.
- **Costed against the reference deployment.** Take 20 calls a second at peak and 1,000 people with about 1,000 shares each. About 86% of calls miss the cache, and each pays about 13 ms of event-loop time: about 0.22 s of loop time per second. At 5,000 shares each, 97% miss at about 55 ms each: about 1.07 s of loop time per second, which is more than one process's loop can supply. This is arithmetic on the measured rows above, not a measured load test.

## Strategies

Each strategy ran against the same 1,000,000-file SQLite world, as subclasses or standalone statements against the real schema. Every variant's answer was compared with the shipped answer: the paths, the chunk ids, the counts or the doors. Unless a table says otherwise, every variant agreed. On Postgres only the vector-leg strategies ran. The visible-set, road and overlay-scan strategies were queued for Postgres and stopped before they started, so **they were not measured on Postgres**. Three probe scripts gained a statement timeout, a Postgres `UUID` column type and one extra recorded plan after their SQLite outputs were recorded; those edits do not touch the SQLite code paths that produced the outputs.

### 1. The rows awaiting the index: filter in Python instead of the OR fan (build)

From `probes/measure_what_the_overlay_scan_costs_by_strategy_sqlite_output.md`. 1,980 corpus files were marked as awaiting the index inside a transaction that was rolled back; 2,118 rows awaited it in all. The reference deployment has 1,250 to 2,500 per 15-minute pass.

| N | shipped `entries_for_scan` with the view | python filter (no pushdown, `Rights.admits`) | visible join |
|---|---|---|---|
| 1,000 | 352 ms, 5 st, 8,118 binds | 11.7 ms, 1 st, 9 binds | 198 ms, 1 st |
| 10,000 | 5,921 ms, 42 st, 80,991 binds | 13.5 ms, 1 st, 9 binds | 259 ms, 1 st |
| 50,000 | 28,599 ms, 206 st, 404,867 binds, 9.9 MB SQL | 14.5 ms, 1 st, 9 binds | 488 ms, 1 st |

- **Why the shipped scan grows.** It carries `view.clauses()` packed into groups (`src/vfs/storage/backends/database/scope.py:324-326`). Each clause holds up to 200 units (`dialects.py:698`, `rights.py:503`), and each owner unit holds 50 pieces (`rights.py:1427-1431`). The docstring already names the direction: "a predicate over a bound list of the caller's spans is the direction that stops that work growing" (`scope.py:314-316`).
- **Why the filter is cheaper still.** The scan is already bounded by the rows awaiting the index, so no rights predicate is needed in SQL at all.
- **Engines, writes and locks.** It works the same on both engines and changes nothing on the write path or a rights change. It reads no new lock.
- **In `src/`.** `entries_for_scan` would take no rights predicate under a view. It would fetch the awaiting rows, which a pass bounds, and keep the existing `view.holds` backstop as the judge, paging until `limit` rows are kept.
- **Not measured.** How many rows await the index in a mount whose index pass falls far behind was not measured.

### 2. The vector leg: one statement over the visible set, not one per clause (build)

From `probes/measure_what_the_vector_leg_costs_by_strategy_sqlite_output.md` and `probes/measure_what_the_vector_leg_costs_by_strategy_postgres_output.md`, on the 90,000-file embedded worlds. The table shows the 100 nearest chunks among those ben may read.

| engine, N | clause fan (shipped shape) | visible join | nearest 1,000 unfiltered, then `Rights.admits` |
|---|---|---|---|
| SQLite, 1,000 | 3,096 ms, 11 st | 82.7 ms, 1 st | 64.2 ms; 64 of the exact 100 |
| SQLite, 5,000 | 15,291 ms, 52 st | 108 ms, 1 st | 65.5 ms; 100 of 100 |
| SQLite, 10,000 | 31,534 ms, 104 st | 129 ms, 1 st | 63.6 ms; 100 of 100 |
| Postgres, 1,000 | 264 ms, 11 st | 223 ms, 1 st | 17.6 ms (HNSW); 64 of 100 |
| Postgres, 5,000 | 1,743 ms, 52 st | 302 ms, 1 st | 24.6 ms (HNSW); 90 of 100 |

- **The shipped `search` at the call level.** On SQLite the vector leg went from 113 ms at N=0 to 3,334 ms at N=1,000 and 16,002 ms (truncated) at N=5,000. On Postgres it went from 24.9 ms to 5,936 ms at N=1,000, and that call is dominated by the `_visible_corpus` statement above (`probes/measure_what_the_vector_leg_costs_a_caller_with_n_grants_*_output.md`).
- **Why the visible join is the change to build.** The vector leg runs one statement per clause and never takes the approximate index under a partial view (`src/vfs/storage/backends/database/search.py:628-631`). The visible join is exact, uses the existing `Visibility.narrow`, and has a counterpart on both engines.
- **Nearest-then-filter is not a replacement for it.** It is not exact: its recall depends on the window and on how many of the nearest chunks the caller may read. Those figures come from hashing vectors, in which many documents tie, and say nothing about real embeddings.

### 3. The road: the owner's own prefixes, and the roots by a join to the grant rows (build the first; build the second for single-subject callers)

From `probes/measure_what_the_road_costs_by_strategy_sqlite_output.md`.

| candidates, N | shipped | owner prefixes | + paged roots (64 a page, per candidate) | + grants join |
|---|---|---|---|---|
| children of `/home`, 1,000 | 1,764 ms, 63 st, 6,753 binds | 18.9 ms, 3 st | 92.0 ms, 293 st | 14.4 ms, 3 st, 328 binds |
| children of `/home`, 50,000 | 192 ms, 2 st, 50,001 binds | 196 ms, 2 st | 128 ms, 300 st | 1.6 ms, 1 st, 301 binds |
| subdirectories of a project, 10,000 | 1,526 ms, 603 st | 38.8 ms, 3 st | 4.2 ms, 7 st | 2.2 ms, 3 st |
| subdirectories of a project, 50,000 | 7,630 ms, 3,004 st, 312,017 binds | 184 ms, 4 st | 9.4 ms, 11 st | 2.1 ms, 3 st, 22 binds |
| `/home` alone (every write into the home), 50,000 | 197 ms, 2 st, 50,001 binds | 203 ms | 5.0 ms, 1 st, 64 binds | 0.28 ms, 1 st, 2 binds |

- **Owner prefixes.** The owner step (`src/vfs/storage/backends/database/rights.py:653-658`, `_owned_beneath` at `:1446-1464`) tests the arm minus the caller's spans: for one subject, 3N+5 pieces in chunks of 50. Only the disjoint `UNION ALL` of the visible set needs that subtraction. For a hidden candidate directory, any span row beneath it has its root beneath it, so the roots step already names it. Testing the arm's own prefixes, a single `owner_id` test for one subject, names the same doors, and did so in every case measured. The argument covers live rows; the trashed side was not tested.
- **Grants join.** This replaces the N-path fetch of `_existing_roots` (`rights.py:678-685`) with one `EXISTS` per chunk of candidates, joining the caller's grant rows to the entry table. Its binds stay constant. As prototyped it reads grant rows rather than compiled roots. That is equivalent only for a single-subject caller with no relabel in flight; a multi-subject meet needs the compiled roots, for example bound as one array. **That array variant was not run.**
- **Paged roots.** It is exact with no new SQL shape, but costs one statement per candidate on wide listings: 300 statements for `ls /home`.
- **Engines, writes and locks.** None of the three touches the write path. The grants join reads `vfs_grants`, which the grant verbs write under the admin revision, and a plain read there waits on no lock. These strategies were not run on Postgres.

### 4. The visible set: drop the owner-floor complement (build); exact-file grants, grants join, share table (measured, not recommended now)

From `probes/measure_what_the_visible_set_costs_by_strategy_sqlite_output.md`. "count" is `count(*)` of the visible set; "join" is the `_visible_corpus` shape.

| variant | N=1,000 count / join ms | N=10,000 | N=50,000 | bind bytes at 50,000 |
|---|---|---|---|---|
| shipped `visible_entries` | 188 / 558 | 232 / 625 | 363 / 807 | 11,229,681 |
| no complement (owner branch as `owner_id`, `UNION` over the caller's own branches) | 2.5 / 3.9 | 26.3 / 36.6 | 103 / 137 | 4,204,866 |
| exact files (no subtree range for a file grant) | 1.6 / 3.0 | 16.3 / 26.9 | 63.4 / 97.6 | 1,334,984 |
| grants join (no pieces bound) | 2.6 / 369 | 28.1 / 423 | 120 / 562 | 0 |
| share table (per-row label by `entry_id`) | 1.8 / 367 | 15.1 / 410 | 57.5 / 499 | 43 |

- **Why the shipped set walks the table.** The owner branch (`src/vfs/storage/backends/database/ranges.py:112-113`) seeks the complement's open ranges, and they span most of the path index. So on 1,000,000 rows the visible set costs 188 ms at N=1,000. The "no complement" variant keeps the branches disjoint by deduplicating only the caller's own branches, a set the caller's grants and owned rows bound, not the everyone leg. It is the one to build. It also removes the owner-floor units from the clause fan.
- **Exact files** halves the span pieces again. But it changes what a grant on a file covers if a directory later takes that path, so it needs a decision first.
- **Grants join and share table** are cheapest to count. Joined to the chunk rows on SQLite, they planned worse than the bound pieces (about 370 to 560 ms). The share table also changes semantics: a share would follow a move.
- **`any array`** (Postgres `path = ANY(:paths)`) ran only in a smoke test on a 30,000-file Postgres world whose output was not recorded. **It is not measured here.**

### 5. Incremental cache update (measured in Python; drop for now)

From `probes/measure_what_the_compile_and_the_cache_cost_output.md`. Folding one grant into the compiled spans and recomputing the pieces takes 92 ms at N=50,000, against 363 ms for a full recompile; at N=1,000 it is 1.2 ms against 4.5 ms. The spans were checked equal to a recompile. It stays O(N) because the pieces are rebuilt whole. It leaves the 59 MB weight and the cache thrash as they are. A delta read keyed on the grant rows' `revision` and the rights history was not run.

### 6. Coalescing sibling one-file grants (drop)

Two cases were considered.

- **Merging grants into their directory.** It would admit files created there later. That changes rights, so it is not lawful.
- **Merging adjacent points into one range.** This is lawful only while no unshared row sits between them. At N=50,000 at most 5.1% of the points have a shared neighbour with no corpus file between, and at N≤1,000 none do (`probes/measure_what_the_compile_and_the_cache_cost_output.md`). Any write between them would also have to invalidate the merge.

### Not run

- **Postgres multirange** (one bound `multirange` over a `text COLLATE "C"` range type, tested per row with `@>`). It was written into the overlay-scan probe but never ran on Postgres. It needs a type in the schema and has no SQLite counterpart.
- **A temp-table piece source.**
- **A compile in the Rust crate.**
- **A larger or caller-aware cache budget.**

## What was not checked

- **Postgres at N=50,000** for every call, and Postgres `search`, `write` and the rights-change row at N=10,000.
- **The Postgres strategies** for the visible set, the road and the overlay scan.
- **A clean Postgres rerun** of `search` for N ≤ 1,000.
- **Concurrency.** No load test of many callers at once was run. The event-loop stall described above is arithmetic on measured compile times.
- **Memory of 1,000 real cached callers.** It was replayed through the shipped `RightsCache` with each entry's measured weight, not by holding 1,000 real compiles.
- **`glob`.** It carries no rights predicate at all: one statement scans every corpus row the pattern matches, and Python judges each. Its warm cost stays about 115 ms at every N and grows with the corpus matches, not with N, so it was not studied further.
- **EXPLAIN on the 1,000,000-file worlds.** Plans were recorded only for the SQLite visible-set statements at N=50,000. The Postgres plan quoted above comes from the 30,000-file world, and that output was not kept.
- **The `db_ms` field.** Per-statement time sums in the outputs are unreliable (they can exceed the call's own wall time) and are not cited.
- **Interleaved runs.** Part of the SQLite baseline ran while the Postgres world was being built on the same machine. The CPU-bound cells may carry that noise; the statement and bind counts do not.
