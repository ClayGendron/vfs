# Code review of the path-ordered search after its two fix passes: it does not land yet

Written on 2026-12-19. It covers `perf/arch-3-path-ordered-search` at `2aebf095` against its base `fced7269`, the change as a whole, after the review of `bf4e125a` and the two fix passes `82ab1619..73ee7cef` and `159e5102..2aebf095`. One independent lens on a quiet machine was given the diff and the specs, never the summary written with the change. Each finding below was executed on SQLite and on PostgreSQL 16.16 with pgvector 0.8.1 unless it says READING; some were also executed on PostgreSQL 19. The scripts are under [repro/rev140c](repro/rev140c); they name the scratch paths of the machine they ran on.

## Verdict

- **Security.** No hidden row, path, text, `df` or `n_docs` reached a caller other than the system in any probe, on SQLite and PostgreSQL 16 and 19, through the storage and through a file system of one and of two mounts.
- **Correctness.** Files moved out of a caller's span no longer crowd its answer, and the answer names only matched terms. A caller's own files outside its grants can still be crowded out by hidden files between them, and the answer comes back empty (critical 1).
- **Scale.** A caller of many grants reads fewer PostgreSQL blocks than on the base. Every search still pays for each stale row inside its spans (major 1). The index `ix_vfs_lex_df_term` costs more on each index pass than it saves on searches (major 2).
- **Design.** The numbering earns its place: a narrow caller reads 4,552 blocks on the base and 359 on the head. The stale-number table is written at one place for moves and deletes, and at one place for delta publishes.

## Critical

1. **A caller's own files outside its spans can be crowded out by hidden files in the same folder.** EXECUTED by `ownercrowd.py <engine> 4500`: bob writes 12 weak `alpha` files in `/drop`, the system writes 4,500 strong `alpha` files between them in path order, bob's grant on `/drop` is revoked while bob can still read his own files, then a full rebuild. The head returns 0 rows with a truncated record `{'window': 16000, 'found': 0}` on SQLite, PostgreSQL 16 and PostgreSQL 19; the base returns 10 rows; the head with 2,000 hidden files returns 10 rows. `ownerspy.py` shows the reach as one interval `((1, 4512),)` covering every hidden file. The cause, READING: `_beside_spans_stmt` in `lexical.py` takes `min(ord_lo)` and `max(ord_hi)` of the owner's files grouped by `parent_id` and epoch, an interval that holds every file between them. At ten chunks a file about 400 hidden files suffice, the failure persists after a rebuild, and the truncated record tells the caller that at least 4,000 hidden matching chunks lie among its own files. Direction: one interval per owned file, folded into runs by the merge, seeked through `ix_vfs_entries_owner_id (owner_id, path)`.

## Major

1. **Every search pays about 6 to 15 blocks for each stale row inside its hulls, until the next rebuild.** EXECUTED by `blockcost.py` on PostgreSQL 16 after `ANALYZE` and one warm search; bob holds `/team`; 17 statements in every case. At rest with 10,000 files present the head reads 106 blocks. After renaming 0, 1,000 and 10,000 files inside `/team` the head reads 67, 11,147 and 124,731 blocks against the base's 348, 981 and 4,994. After 1,000 and 10,000 overwrites and a partial pass the head reads 10,641 and 149,507 against 6,227 and 40,845. The rows received follow the merged runs, as the previous review asked; the rows read do not. At the reference deployment a folder of 100,000 files renamed writes 200,000 stale rows, about 1.2 million blocks on every search by every caller whose hull holds it, all day. The benchmark cannot see this: its moves and overwrites lie outside every ladder caller's spans. Direction: a directory move or trash recorded as one prefix row, since in path order the old subtree's base numbers are one contiguous interval; per-file overwrites stay per file.
2. **The index `ix_vfs_lex_df_term` costs more on each index pass than it saves on searches.** EXECUTED by the benchmark on PostgreSQL 16, base `fced7269`, then `33742422` before the index, then the head. Full rebuild: 4,756,137, 5,319,571 and 6,881,648 blocks; 538, 567 and 655 MB of WAL. A partial pass of 2 large files: 2,441,439, 2,450,084 and 4,322,285 blocks; 130, 135 and 200 MB. A partial pass of 200 files: 1,881,046, 1,890,841 and 1,994,447 blocks; 18.1, 18.4 and 22.4 MB. The index is 2,683 pages over 497,822 rows. It saves only beside many deltas: beside 32, the 1-grant search reads 663 → 396 blocks and the 1,000-grant search 9,677 → 8,434; beside one it saves nothing. About 15,000 searches a day save at most about 19 million blocks; the 96 daily passes and the rebuild at 10 million files add, by linear extrapolation, about 60 to 120 million and up to about 390 million blocks, and gigabytes of WAL. Direction: a term-led table of delta summary rows only, which the rebuild never writes.

## Minor

1. **SQLite, many grants.** EXECUTED by the benchmark: `ladder_search_lexical_g10000_warm` reads 872,500 → 1,210,300 steps (1.39×). The shape check of 1,000 over 100 grants is 2.22 → 6.03 on SQLite and 3.74 → 6.72 on PostgreSQL. Its spec is written and its outcome is not met.
2. **A wasted reach statement.** READING `search.py:362-367`: the reach runs on every partial search, even when no query term is in the index. EXECUTED by the benchmark: the vector search with words no file holds (`aftersearch_*_vector_g00001`) goes from 13 to 14 statements, 14 to 15 round trips, and 2,772 to 5,234 bytes sent.
3. **A flaky test.** `test_a_rebuild_leaves_a_callers_reach_reading_its_indexes_alone` failed 1 run of 4 on PostgreSQL 18 under concurrent load: one scan was an `Index Only Scan` with 1 heap fetch, one a plain `Index Scan`. It asserts a visibility-map state that other transactions in the shared database can hold back.
4. **The system caller's search.** EXECUTED: `search_hybrid_unscoped_system` reads 5,441 → 7,263 blocks.
5. **Writes of a directory rename.** EXECUTED by `renamewal.py 20000` on PostgreSQL 16: the head reads 1,644,668 blocks, writes 59.2 MB of WAL and 40,002 stale rows; the base reads 1,389,958 blocks and writes 47.0 MB. Statements are 20,025 against 20,020; the one-statement-per-file shape is older than this change. The stale-row insert stays under the bind caps, READING.
6. **The full rebuild.** EXECUTED: statements 121 → 155, round trips 563 → 606, blocks 1.45×; on SQLite 65.5 → 68.7 million steps.

## Nit

- The truncated record reports `window: 16000` where the last probe ran at 4,000. The same loop is in the base.

## The previous review's findings

- Critical 1, files moved out crowd the answer: resolved. `crowd.py moved 4500` and `crowd.py trashed 4500` return 10 rows on both engines, after the change, after a partial pass and after a rebuild.
- Major 1, terms only hidden files hold: resolved. `termsleak.py` returns `['common']` for both queries on both engines; the mutant that names every term is killed.
- Major 2, cost follows moves in a span: partly resolved. Moved out, chunks ranked 1,000, 1,000 and 12, as on the base. Renamed inside, rows received are fixed and rows read are open (major 1 above).
- Major 3, a score reveals a graded count: accepted by the ruling, whose spec now states it.
- Major 4, the exact vector path: resolved; it is removed.
- Minor 1, many grants: resolved on PostgreSQL (1,000 grants 8,638 → 6,397 blocks; 10,000 grants 71,942 → 60,853), open on SQLite.
- Minor 2, the read of sealed rows unpinned: resolved; the mutant `in_([0])` is killed by `test_a_search_during_a_rebuild_reaches_a_file_moved_in_before_it_began`.
- Minor 3, the system caller: open.
- Minor 4, rebuild page plans: bounded; `pageplan.py` on PostgreSQL 16 and 19 shows an incremental sort of 2,759 to 4,810 buffers a page.
- Minor 5, SQLite of Python 3.14: not reproduced on this machine, whose 3.14 uses SQLite 3.53.1 as 3.13 does.

## Clean

- A randomized differential probe, `diff.py`, ran 8 seeds of 25 random operations on SQLite, PostgreSQL 16 and 19, with a 14-grant caller on the restated path: file and directory moves, deletes, restores elsewhere, overwrites, copy with replace and new files, with partial passes and rebuilds between them, beside `P.bak` and `P0` siblings and a posture hole, at limits 3, 10 and 500. No row leaked, no answer was short, the top-k equalled the system's answer kept to the caller's rows, every named term was held by a returned row, and `lexical_stats` was absent every time.
- The file-system faces, `faces.py`, on both engines with one and two mounts: `lexical_stats` is `None`, the terms are `['common']`, the merge legs carry no `df`, and nothing names the hidden term.
- The `MATERIALIZED` hint is a planner hint inside one shared statement; PostgreSQL inlines the CTE; SQLite 3.45.1 returns the same rows with the same plan shape as 3.53.1.
- Mutants of the matched terms, `record_indexed`, `record_trashed_beneath`, the sealed epoch, the `held` filter and the stale-row reclaim are all killed. No new test reads a clock or is skipped by hand. All 18 `aftersearch` shape checks pass on both engines.

## Strict gate

Both engines fail against the base. The ruling causes the 50 fingerprint lines on each engine. This change's cost causes the partial passes' blocks (1.58× to 1.77×) and WAL (1.42× to 1.60×, major 2), the rebuild's statements, round trips and blocks, one more statement on vector and gdrive searches, bytes received at 1,000 grants (PostgreSQL 150,159 → 187,060), three to four times the bytes on the 1,000-grant `aftersearch` lexical search, and the lexical shape checks. The machine and the snapshot cause the `different snapshot` lines and SQLite's skipped statistics passes. The comparisons are under [repro/rev140c](repro/rev140c).

## Not checked

PostgreSQL 15 and 17; how long a writer waits behind the seal; a move racing a rebuild under load; random heap reads of the rebuild at 100,000,000 chunks; the plans of the exact pieces on PostgreSQL 18 and 19; the CI's SQLite on Python 3.14; the HNSW flake in `test_rows`, which this change does not touch.
