# A hidden sibling under a grant's hull never crowds its caller's answer

A draft, written on 2026-12-19 on the branch `perf/arch-3-path-ordered-search` during its repair under the rulings of 2026-12-19. It is not reviewed. Its outcome was built the same day, in another form than decision 1; see the last section.

## The outcome wanted

A ranked search by a caller who holds a grant on `P` answers as fully as the base does, whatever files sit beside `P` in path order. Files the caller may not read never take the lexical leg's window from the files it may read.

## Terms

- **Hull.** The one path range a grant's reach is sought over: from the prefix `P` up to, and not including, `rtrim(P, '/') || '0'`. It holds `P`, its subtree `P/...`, and every sibling that sorts between them, such as `P-x`, `P.bak` and `P.old`, since `-` and `.` sort before `/`.
- **Resident sibling.** A file in such a sibling that was numbered at the last rebuild and has not changed since, so the stale-number table holds no row for it and nothing cuts its numbers out of the hull's interval.
- **Window.** The number of top lexical hits the leg ranks before judging them; it starts at `FUSION_K`, 1,000, and grows up to sixteen times before the answer is marked truncated.

## What the code does today

- READ: `_spanned_arm` in `src/vfs/storage/backends/database/lexical.py` seeks each hull's first base number and last base number, two index seeks a span. The interval between them holds every file numbered inside the hull, a resident sibling's included. `_hulls` builds the hulls from a caller's pieces, and `restated_hulls` in `ranges.py` builds them from the caller's grants on PostgreSQL.
- READ: numbers of files that left a span (moved out, trashed, purged, overwritten and posted) are cut by the stale-number table, so stale siblings are cut; the test `test_numbers_that_left_a_callers_span_never_crowd_its_answer` pins the moved-into-a-sibling and trashed-in-a-sibling forms on both engines.
- EXECUTED on 2026-12-19, a probe on SQLite in memory and PostgreSQL 16: bob holds a grant on `/team`, which holds eight weak matches of `alpha`; a sibling holds sixty strong matches numbered at the rebuild; `FUSION_K` is patched to 10, so the window tops out at 160 against sixty strong matches.

| Sibling | Window 10, head | Window 50, head | Window 10, base `fced7269` |
|---|---|---|---|
| `/team.bak` | lexical hits 0, truncated `{window: 160, found: 0}`; SQLite 5 rows from the vector leg, PostgreSQL 0 rows | 8 hits, 5 rows | 8 hits, 5 rows |
| `/team-x` | lexical hits 0, truncated; SQLite 5 rows, PostgreSQL 0 rows | 8 hits, 5 rows | 8 hits, 5 rows |
| `/teamz` | 8 hits, 5 rows | 8 hits, 5 rows | 8 hits, 5 rows |

- At the shipped window the same truncation needs more than 16,000 resident sibling chunks that each outrank every chunk the caller may read. Below that, the window still grows past what the base reads, and each hidden hit in the window is resolved and judged.

## The problem

At the reference deployment directories number about a million, and sibling names such as `P.bak`, `P-old` and `P.v2` are ordinary. A grant on `P` beside a large hidden `P.bak` with closer matches returns a truncated or empty lexical answer, where the base answered fully. A caller can also read a little about the sibling from the truncation: it says that hidden numbers inside the hull outranked every visible one.

## Decisions

1. **A grant's interval is sought exactly, still as one span.** The first seek finds the first base row at or after `P`. When that row is `P` itself, `P` is a file, it has no subtree, and its own numbers are the interval: one seek where there are two today. Otherwise a second seek, run only when the first row sorts before `P/`, finds the first row at or after `P/`, and the last seek is bounded below `rtrim(P, '/') || '0'` as today. Reason: a file grant then costs one seek and a folder grant two, as now, and a third seek is paid only beside a sibling; on PostgreSQL a condition on the first lateral's row alone gates the second seek as a one-time filter, so it reads no block when false.
2. **Merged hulls keep their grant heads.** `_hulls` and `restated_hulls` merge overlapping hulls, which loses the heads inside a merged range: grants on `/a` and `/a.bak` merge into one range that also holds `/a-x`. Each grant's hull stays a span of its own, and the engine's interval merge folds overlapping numbers as it already does. Reason: exactness needs the heads; the merge in the engine already makes overlapping spans cost one interval on the wire.
3. **The restated multirange keeps its operations exact.** Sealed and joined pieces are applied to the exact pieces rather than to hulls, so a sealed `P.bak` inside a granted `P`'s hull stays out. Reason: the same crowding through a seal.

## Cost

Per verb call: one index seek fewer for each file grant, the same for each folder grant, one more for a folder grant beside a sibling. Nothing per write or per index visit.

## Tests

Written first, each seen failing on the branch:

- The crowding test above with a resident sibling `/team.bak` and `/team-x` of sixty strong matches at a window of 10, on both engines: five rows, every one under `/team/`, and no truncation.
- A counted test: a caller of 1,000 single-file grants seeks the range table once a grant, on both engines.
- The plans of the reach on PostgreSQL 16, 18 and 19 stay index-only with statistics gathered and absent.

## Scope

In: the spanned seek, the hulls a caller's pieces and grants make, and their tests. Out: the delta and cut arms, which already seek per stale row inside a span.

## Not checked

- The benchmark figures of decision 1; the ladder's file grants would read fewer blocks and its common-directory grant the same.
- Whether the restated path's widened, sealed and joined pieces can be kept per grant without growing the statement with the caller's grants.

## Choices to confirm

- Whether a truncation caused by hidden numbers should instead widen the window until visible hits fill it, as an alternative to exact seeks.

## What was built on 2026-12-19

Built on `perf/arch-3-path-ordered-search` in `159e5102` and `7c31e857`, from `73ee7cef`. The outcome holds on both engines. Decision 1 was built in another form, decisions 2 and 3 as written, and the counted test of one seek a grant was not written.

- **Exact pieces.** A caller's base numbers are sought over exactly what its grants cover: the granted path `P` by equality on the range table's `(epoch, entry_path)` key, and its subtree as the open range strictly between `P/` and `rtrim(P, '/') || '0'`. A sibling such as `P.bak` or `P-x` lies in neither. Stale rows are still sought over the hulls, since each stale row is cut or added by its own entry. On PostgreSQL a caller of more than eight open pieces is restated in the engine: `restated_pieces` in `ranges.py` applies the widened, sealed and joined pieces to the exact multirange, so a sealed piece inside a grant stays out, and `restated_hulls` keeps the hulls for the stale seeks.
- **Each grant keeps its head.** Overlapping hulls are no longer the bounds of a seek; each exact piece is a seek of its own, and the engine's merge folds overlapping numbers.
- **Tests seen failing on `73ee7cef` first.** The crowd test gained a resident sibling `/team.bak` and `/team-x` of sixty strong matches numbered at the rebuild, at a window of 10: its 8 new cases failed across both engines, and bob is now answered five rows under `/team/` with no truncation. `test_a_hidden_sibling_never_crowds_a_caller_whose_statements_read_its_grants` gives bob ten more grants, so PostgreSQL takes the restated path; it failed 4 of 4 on `73ee7cef`, and a mutant that raises in the restated arms fails only its PostgreSQL cases. The grants-read shape test pins the restated statement's exact pieces and hulls.
- **Cost.** A grant costs a point seek, a subtree seek and a stale seek over its hull, whether it names a file or a folder. Decision 1's single seek for a file grant was not built.

Warm lexical search on the benchmark's small snapshot, rebuilt at `ba3831d1`: blocks on PostgreSQL 16 and steps on SQLite. Every column issues 17 statements, and the head receives under 300 bytes more than `73ee7cef`.

| Grants | Base `fced7269` | `73ee7cef`, same snapshot | Head `5eb2c775` |
|---|---|---|---|
| 1, PostgreSQL | 4,552 | 327 | 359 |
| 1,000, PostgreSQL | 8,638 | 6,341 | 6,397 |
| 10,000, PostgreSQL | 71,942 | 60,645 | 60,853 |
| 5,000 scattered, PostgreSQL | not measured | 30,475 | 30,598 |
| 1, SQLite | 48,600 | 6,400 | 6,700 |

Not built: the counted test that a caller of 1,000 single-file grants seeks the range table once a grant, and a plan test of the exact pieces on PostgreSQL 18 and 19; the crowd and reach plan tests were run there.


## What was built on 2026-12-19, third pass

Built on `perf/arch-3-path-ordered-search` in `dcf2c2af`, from `36922886`, after the final review found the same crowding through a caller's own files (its critical 1). The outcome now holds for hidden files between them, on both engines; the caller's own trashed files still crowded it until the fourth pass, below.

- **The fault.** A caller's own files beside its spans were summed in the engine to one interval a folder and epoch, from the first file's number to the last's, which held every file numbered between them. EXECUTED by the review's `ownercrowd.py <engine> 4500` at `36922886`: bob owns twelve weak matches in `/drop`, 4,500 strong hidden ones sort between them, his grant is revoked; the head answered 0 rows and a truncated record on SQLite, PostgreSQL 16 and 19, where the base answered 10.
- **The fix.** Each owned file lends its own interval, sought through `ix_vfs_entries_owner_id (owner_id, path)`, and the engine's merge folds adjacent numbers into one run, so no hidden file lies inside an interval sent. `ownercrowd.py 4500` now answers 10 rows with no truncation on SQLite and PostgreSQL 16, and the reach is `((1, 6), (4507, 4512))`, twelve numbers, where it was `((1, 4512),)`. On PostgreSQL 16 with 20,000 hidden files the own-files statement is an index scan of `ix_vfs_entries_owner_id` and an index-only scan of the range table's entry key.
- **Test seen failing on `36922886` first.** `test_hidden_files_between_a_callers_own_files_never_crowd_its_answer`, SQLite and PostgreSQL: twelve owned files around sixty strong hidden ones at a window of 10; bob is answered ten rows of his own and no truncation, and a count over every number his reach sends finds none that is not one of his files. On `36922886` it truncated, `{window: 160, found: 0}`, on both engines.
- **Cost, EXECUTED by `ownercost.py` on PostgreSQL 16 and SQLite.** Bob owns 1,000 and then 10,000 files beside his grant, each followed in path order by a hidden file, in 50 folders. The own-files statement reads 385 and 3,843 blocks on PostgreSQL where `36922886` read 385 and 3,842: it already joined every owned file before summing. It returns 1,004 and 10,004 rows where `36922886` returned 54, on both engines: the rows received follow the runs of the caller's own numbers, one a file where every owned file has a hidden neighbour, and no longer the folders. The benchmark's ladder shows no cost from it: 17 statements and bytes received within 12 of `2aebf095`'s at 1, 1,000, 10,000 and 5,000 scattered grants, on both engines.

## What was built on 2026-12-19, fourth pass

Built on `perf/arch-3-path-ordered-search` from `f96fef58`, after the review of the third pass found a caller's own trashed files still crowding its answer (its major 1).

- **The fault.** The own-files statement added the numbers of every entry the caller owns outside its spans, trashed ones included, and nothing cut them, since stale numbers are cut only inside span hulls. EXECUTED by the review's `ownerstale.py <engine> 4500` at `f96fef58`: bob owns 12 weak matches and 4,500 strong ones in `/drop`, his grant is revoked, the store is rebuilt and the system trashes the strong ones; he was answered 1 row and a truncated record on SQLite and PostgreSQL 16, where 10 are due. The base answered the same.
- **The fix.** The own-files statement keeps only entries that are not trashed. A file trashed after a partial pass numbered it in a delta lends no chunk id either, as the spans' added files do. `ownerstale.py 4500` now answers 10 rows with no truncation on SQLite and PostgreSQL 16, before and after a partial pass. On PostgreSQL 16 with 40,000 hidden and 5,000 owned files the statement is still an index scan of `ix_vfs_entries_owner_id`, the condition a filter on it, reading 14,206 blocks where `f96fef58` read 14,044.
- **Test seen failing on `f96fef58` first.** `test_a_callers_own_trashed_files_never_crowd_its_answer`, SQLite and PostgreSQL: twelve owned weak matches and sixty owned strong ones in `/drop/m`, numbered by the rebuild or by a partial pass, trashed after the grant is revoked, at a window of 10, before and after a partial pass. All 8 cases truncated on `f96fef58`, `{window: 40, found: 0}`; bob is now answered ten rows of his own and no truncation.

## Remainder: the own-files seek's cost

- **The cost.** The own-files statement reads each file the caller owns outside its spans, and where hidden files interleave them in path order each owned file is a run of its own and a row received, whatever the search returns. The multiplier is per verb call, for a caller that owns files outside its grants. EXECUTED by the review of the third pass, `ownerscale.py` on PostgreSQL 16, one warm search, each owned file followed in path order by a strong hidden file, 2,000 to a folder: at 1,000, 10,000 and 100,000 owned files the statement returns 1,004, 10,004 and 100,004 rows, and the search receives 2,038, 11,179 and 102,585 rows (153 KB, 579 KB and 5.0 MB) over 866, 6,936 and 35,455 blocks in 13 statements. The base `fced7269` receives 3,034, 21,175 and 202,581 rows (476 KB, 1.4 MB and 10.9 MB) over 4,073, 25,132 and 442,497 blocks. SQLite's rows grow alike. No statement binds more than about 4,665 placeholders. The docstring of `_beside_spans_stmt` states the linear cost; it was not redesigned.
- **Two directions, neither built.** A table of each owner's number runs, written by the rebuild and kept by the partial passes, so the statement reads and returns one row a run of the owner's numbers, which interleaved hidden files still split. Or the owner carried beside each number in the postings, so the lexical leg filters a caller's own hits as it reads them and the reach sends no row for them. The first adds a write per owned file a partial pass touches; the second widens every posting read by every caller. Neither was measured.
