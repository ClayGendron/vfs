# A hidden sibling under a grant's hull never crowds its caller's answer

A draft, written on 2026-12-19 on the branch `perf/arch-3-path-ordered-search` during its repair under the rulings of 2026-12-19. It is not reviewed, and nothing is built.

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
