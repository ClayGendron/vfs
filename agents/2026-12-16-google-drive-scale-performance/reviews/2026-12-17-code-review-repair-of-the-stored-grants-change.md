# Code review of the repair of the stored-grants change: no leak, three fixes made after it, and a design to be specified again

Written on 2026-12-17. It covers the repair of `perf/arch-1-grant-materialization` between `39e0e731` and `5d77a860`, which merges the repaired first change (`8ec2fb58`) and answers the "Second change" section of [the 2026-12-16 review](2026-12-16-code-review.md). Against its base the branch changes 11 files under `src` (1,471 lines added, 60 removed). Every figure below was executed at `5d77a860` on SQLite and on PostgreSQL 16.16 with pgvector 0.8.1, unless a line says it comes from a benchmark file. The scripts are in [repro/rev138b](repro/rev138b).

## Verdict

- **Security.** No leak was found. 2,475 comparisons per engine, each against an oracle that never stores rows, gave 0 mismatches across `stat`, `read`, `ls` whole and paged, `glob`, `grep`, hybrid `search` and `traverse`, for a cold caller, a warm caller and a caller below the threshold, after each of: a grant, a revoke, a group grant two levels up, the removal of a nested and of a direct member, a posture opened and closed, a move of a granted directory, trash, restore, destroy and an owner change.
- **Correctness.** No wrong answer was found. Each fix of the repair is pinned: nine source mutants, one per fix, each fail at least one test.
- **Scale.** It does not land as repaired. On PostgreSQL two stored reads could cost in proportion to the caller's roads or to the whole corpus, depending on what the planner's statistics had seen; both are fixed on the branch and listed below. What remains is the design's own cost: one grant to a group rewrites the stored rows of every stored member.
- **Design.** The change adds three tables, a background writer, a queue, a stamp and a sweep to store, per caller, a copy of facts the grants table and the closure table already hold per principal. A SQL prototype that reads the grants table through the closure served the same reads in the same order of blocks with none of that machinery. The recommendation is to specify the change again on that shape before it lands.

## The findings of the first review, as they stand

| Finding of 2026-12-16 | Status | The count that shows it |
|---|---|---|
| The sweep deletes current rows | fixed | the mutant that drops `.correlate(st)` fails 2 tests; the current stamp survived a rebuild on both engines |
| Production code detects a test's replacement of a function | fixed | the identity check is gone and a named seam replaces it; the mutant that closes the window fails 2 tests |
| The background writer starves SQLite callers | mostly fixed | write p99 is 51 ms with the writer on and 28 ms with it off, where it was 1,579 ms; 553 writes against 717 in 12 seconds; the longest stall 214 ms |
| The sweep is one transaction and the only cleanup | fixed | the sweep runs in bounded slices (the mutant that removes the limit fails 2 tests); rows of an interrupted write were not swept, which is fixed below |
| The queue holds whole resolutions and drops errors | fixed | the queue holds names; the mutant that silences the log fails 1 test |
| The SQLite owner skip scan | fixed | about 2,000 VM steps for a directory of 100,000 children, where it took 1,802,000 |
| The pins were loosened | fixed | they are equalities again and passed 5 runs of 5 alone |
| `remove_member` round trips | better | one `DELETE … RETURNING`; the mutant that narrows the closure repair fails its test |
| Two background writers storing one caller drop it on PostgreSQL | fixed (found by the repair) | slices run at READ COMMITTED; the mutant that restores the write isolation fails its test |

Not measured again: the extra closure row, the size of the owner index, the threshold of 32.

## What the stored path costs and saves

The figures are PostgreSQL, warm, from the benchmark files of `5d77a860` and of the base `7e3d8c75`, for a caller with 10,000 grants.

| Call | Bytes sent, base | Bytes sent, stored | Blocks, base | Blocks, stored |
|---|---|---|---|---|
| `grep` | 661,811 | 2,090 | 151 | 845 |
| `traverse` | 660,695 | 974 | 25 | 504 |
| lexical `search` | 3,023,692 | 1,683,918 | 37,578 | 73,493 |
| vector `search` | 5.93 MB in 122 statements | 4.59 MB in 122 statements | | |

- The stored path removes the grant list from the wire for `grep`, `glob`, `ls` and `traverse`. That is its gain, and over a network it is a real one.
- It reads more blocks than the bound list does at the same grant count, on every verb measured.
- Ranked search still binds the grant list. The vector leg sends 19, 19, 20, 29 and 122 statements at 1, 10, 100, 1,000 and 10,000 grants, the same as the base. Two prototypes of a vector statement that joins the stored spans were run: a plain join read 30.5 million blocks at 1,000 grants, and a join with its order pinned read 9,682 blocks at 1,000 grants and 73,139 at 10,000 with an external merge sort of 386 temp blocks. The statement fan staying is defensible.
- On SQLite the stored path saves engine work: `grep` at 10,000 grants takes 6,500 VM steps where the base takes 209,100.

## Findings

### 1. PostgreSQL read every road of the caller to list one directory (major, scale; fixed below)

The road leg of the listing filters on `principal_id, stamp, keeps_folders, parent_path`, a prefix of the primary key of `vfs_rights_roads`. A second index, on `child_path`, shares the first three columns. When the stamp was new to the planner's statistics, which is the state after every rights change, PostgreSQL chose the second index and filtered `parent_path` row by row: `Rows Removed by Filter: 40115`. At 10,000 grants `ls` of a directory of 10 rows read about 21,000 blocks where the bound list reads 46, and `glob` read 21,017 where it reads 11. At 1,000 grants they read 899 and 916. With the stamp in the statistics `ls` read 85. The plan is [plan_ls_new_stamp_10000_grants.txt](repro/rev138b/plan_ls_new_stamp_10000_grants.txt). The repair's fix of this, in `5d77a860`, held on SQLite only.

### 2. PostgreSQL could scan the whole corpus for a stored caller's lexical search (major, scale; fixed below)

The stored range arm joins `path > lo AND path < hi` with nothing holding the join order. With current statistics at 1,000 grants PostgreSQL planned a parallel sequential scan of `vfs_entries` with a probe of the spans for every row: 893,061 blocks and 1.9 seconds for the visible-corpus aggregate where the bound list reads 7,728, and 1,110,252 blocks for the whole search where the base reads 224,919. At 10,000 grants the plan happened to stay bounded (71,342 blocks against 40,239). The plan is [plan_search_stored_1000_grants.txt](repro/rev138b/plan_search_stored_1000_grants.txt). A read must cost in proportion to what it returns; this one cost in proportion to the corpus.

### 3. One grant to a group rewrites every stored member (major, scale; a property of the design, not fixed)

A caller's stored rows are keyed by a stamp that moves when any group above the caller changes. So one grant to a group makes every stored member's rows stale, and the background writer writes each member's whole set again. Measured with members holding 1,000 grants each (`b8.py`):

| Members | WAL | Rows inserted | Writer transactions | All members current again after | The sweep that follows |
|---|---|---|---|---|---|
| 20 | 56 MB | 104,000 | 55 | 3.7 s | 21 s, 12 MB of WAL |
| 100 | 286 MB | 600,000 | 292 | 18.2 s | 19.9 s, 78 MB of WAL |
| 500, of which 310 rewritten | 952 MB | 1,870,000 | 949 | 55 s | 25.6 s, 440 MB of WAL, 1,248 transactions |

- The largest slice was 4,112 rows and the longest writer transaction 225 ms. No reader waits on it. The cost is volume, not lock time.
- At the reference deployment a grant to a group of 1,000 people of that weight is about 6.1 million rows and about 2.9 GB of WAL, with a sweep of the same order behind it. Rights change a few times a day, so one grant to all staff can write more WAL than the day's organic writes.
- A group whose members are all below the threshold writes nothing.
- Past 256 queued callers the rest are served from the bound list until they read again: of 500 members, 310 were rewritten and 190 stayed inline. Answers stayed correct.

### 4. Rows of an interrupted background write were never swept (minor, resource; fixed below)

The writer puts a caller's state row last, and the sweep looked at state rows only. A writer stopped between the two left rows no reader joins and no sweep removed: 188 span rows and 79 road rows outlived a rebuild on both engines (`probe_b.py`). The writer is cancelled on every close, so this is ordinary operation.

## The design question

What a resolved caller holds was read against what rows per principal, joined through the closure at read time, can express.

- Grants carry no deny, so the union over a caller's principals is the same set as the merged spans. A statement that counts must count each entry once.
- "The largest `lo` below the path" finds the covering range only among disjoint ranges. Nested grants of one principal break it; the target's ancestors (about 15 a path at most) or one seek per principal replace it.
- Levels are a stored rank and a filter. Holes and relabel marks already turn the stored path off. The owner's road is already read inline. The folder rule is already applied at read time.
- Acting for several principals is natural with rows per principal. Stored rows serve only a caller of one subject today.
- The rows per principal are the rows of the grants table: one row of principal, prefix and level is a point and its descendant range.

The prototype (`setup.sql`, `pp.sql`, `pp2.sql`: one caller in two groups, its grants split three ways, 200,000 unrelated grant rows beside them), PostgreSQL, blocks:

| Statement | Rows per principal, 1,000 / 10,000 grants | Stored rows, 1,000 / 10,000 | Bound list, 1,000 / 10,000 |
|---|---|---|---|
| `grep` candidate filter | 158 / 158 | 165 / 424 (whole verb) | 124 / 124 |
| `ls`, a page of 7 | 120 / 120 | 85 with the good plan; 899 / 21,000 before the fix | 46 / 46 |
| visible-corpus aggregate | 7,554 / 70,920 | 893,061 before the fix / 71,342 | 7,728 / 40,239 |

- The reads send no grant list, as the stored path's do.
- A group grant writes one row, in the transaction that makes it. There is nothing to rewrite, queue, stamp or sweep.
- About 1,000 of the 1,471 source lines go: the materialization module, the three stored tables, the writer, the queue, the slices, the sweep, the stamp probes, and about 1,060 test lines with them. The folded cold resolution (6 statements where the base sends 9) is independent and stays.
- What gets worse: a caller in dozens of groups pays a seek per group per row, and the grants index must carry the level. Not verified: SQLite's engine work on that shape.

Recommendation: the stored rows per caller should not be the design that lands. The change should be specified again as the grants table read through the closure, measured on both engines on the benchmark before it is built.

## Clean, executed

- A writer that resolved before a revoke and wrote after it stored its rows under the older stamp; no reader at the newer stamp joined them.
- The sweep run inside an open read, after the read had chosen its stamp, lost the read no rows: 46 = 46 for `ls` and 48 = 48 for `grep`, on PostgreSQL REPEATABLE READ and on SQLite WAL.
- Two rights states cannot share a key: a stamp is the greatest revision over the caller and the groups above it, every grant, revoke and membership write stamps a principal in that set with a fresh revision under the admin lock, and only grants and the closure feed the stored rows.
- 300 callers queued against the cap of 256: 257 stored after the first pass, all 300 after the second.
- The seam added for tests is an `await` of nothing where no handler is installed.
- The merge: `search.py`, `lexical.py`, `embed.py` and `dialects.py` are byte-identical to the base, and planner settings stay scoped to the transaction.
- No test asserts elapsed time.

## Not reached

A relabel run during a read; `traverse` plans at scale; SQLite plans for finding 2; PostgreSQL 15, 17, 18 and 19; the size of the owner index; a measured threshold. The first call of a fresh connection was read from the benchmark file only: `fresh_stat` sends 542 KB and writes 1.17 MB of WAL in the background on PostgreSQL.

## Fixed on the branch

Made after the review, each with a test seen failing first, between `c4030d3f` and `6ba232be` (4 files under `src`, 96 lines added and 39 removed). The benchmark files of the head are `results/6ba232be_*`; the two schema 42 snapshots were built again, because the child index is gone from the schema while the schema number is unchanged.

- **Finding 1.** The road lookup names the whole primary key, with the parent path computed from the entry's path and name, and the child index, its constant and its SQLite hint are removed (10 lines added, 13 removed). PostgreSQL, a stamp the statistics have not seen: `ls` reads 90 to 99 blocks at 1,000 and at 10,000 grants where it read 915 and 21,016, and `glob` 106 to 115 where it read 933 and 21,032. The bound list reads 47 and 12. The test holds the plan on both engines with statistics taken before any road is stored, before the stamp moves and after.
- **Finding 2.** On PostgreSQL the stored point and range rows are read as a subquery the planner plans alone (`OFFSET 0`), so the entries cannot be scanned with a probe of the spans for each row; SQLite's statement is unchanged. At 1,000 grants with fresh statistics the aggregate reads 7,564 to 7,700 blocks where it read 857,600, against 7,542 for the bound list. At 10,000 grants on a stamp the statistics have not seen it reads about 71,200 where it read about 40,000: the point arm is now about 10,000 seeks where it was one scan of 80,000 entries, which is the cheaper plan at this corpus and the wrong one at ten million files. The test holds the shape under two cost settings; the bad plan did not appear at test size without one.
- **Finding 4.** Once no state row is stale the sweep looks for one caller whose oldest stored stamp is below its live stamp and removes a bounded slice of it, each slice its own transaction; rows at the live stamp are kept, and a mutant that sweeps them fails the test. A full rebuild sends 2 more statements for it.
- **The cost of a group change** is stated in the module's docstring, with the direction: write only what a change touched.
- After the fixes the parity probe gave 2,475 comparisons and 0 mismatches on each engine again.

Against the head before the fixes the comparison shows three regression lines, each read: the 2 statements above; a ratio between two rungs of lexical search that rose because the smaller rung fell further (5,659 to 2,462 blocks, and 14,755 to 8,858); and 33 more bytes sent by a SQLite `ls` for the parent path's bound values.

## Left as found, and why

- **A stored point check can be hashed.** PostgreSQL sometimes plans the stored point `EXISTS` of the row filter as a hashed subplan that reads every stored point of the caller: a stored `grep` at 10,000 grants read 148, 417 and 623 blocks across runs. It is the third plan on this path that changes with the planner's estimate.
- **A stored listing costs about twice the bound list** after the fix: about 90 blocks against 47 for `ls`, about 106 against 12 for `glob`.
- **A caller that has left both the revisions table and the closure** has neither its stale rows nor its orphan rows swept.
- **Finding 3** is the design.

Each of these is a reason for the recommendation above, and none is worth a further fix on a mechanism that is to be replaced. The decision taken on 2026-12-17 is to specify the change again: the design that replaces the stored rows gets a spec of its own in this work directory, written from spikes on both engines before anything is built.
