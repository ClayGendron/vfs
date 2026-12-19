# A caller's reach costs no more than the blocks it skips

A draft, written on 2026-12-18 on the branch `perf/arch-3-path-ordered-search` after its repair under the whole-corpus ruling, ruled on 2026-12-19 and built in part the same day; "What was built" says which part. It is not reviewed. It is finding 7 of the review record `reviews/2026-12-17-code-review-path-ordered-search.md` in the work directory `agents/2026-12-16-google-drive-scale-performance/`, measured again on the repaired change as [the statistics spec](../2026-12-17-the-statistics-a-callers-search-is-scored-under-are-ruled-before-the-chunk-numbering-is-repaired/spec.md) asks.

## The outcome wanted

A ranked search by a caller with many grants costs no more, in rows received, bytes received and blocks read, than the same search with the reach left out, which is what the base does. The reach is a filter that lets the lexical leg skip posting blocks; it is worth reading only when it skips more than it costs.

## Terms

- **Reach.** The intervals of path-ordered chunk numbers a caller's spans cover, read from `vfs_lex_entry_ranges` (`visible_reach` in `lexical.py`). It may hold more than the caller may read: every hit is judged against the view after it.
- **Span.** One path range a caller may read: a grant, a posture, an owner's folder.

## What the code does today

- READ: the reach statement returns one row a span for the base epoch (the first and last number inside it), one row a delta file inside a span, and one row a moved file inside a span. The rows reach the client, which merges them into intervals.
- EXECUTED by the benchmark on PostgreSQL 16, the small snapshot, a lexical search at rest, warm, by the ladder's rungs. Rows the engine returned, bytes received and blocks read:

| Grants | Base `fced7269` | Repaired head |
|---|---|---|
| 1 | 174 rows, 150,159 bytes, 4,552 blocks | 91 rows, 144,029 bytes, 357 blocks |
| 1,000 | 174 rows, 150,159 bytes, 8,638 blocks | 1,090 rows, 199,109 bytes, 11,368 blocks |
| 10,000 | 174 rows, 150,159 bytes, 71,942 blocks | 10,090 rows, 695,452 bytes, 110,672 blocks |

- At 1 grant the reach saves 92% of the blocks. At 1,000 grants it costs 32% more blocks than the base, and at 10,000 grants 54% more, with 4.6 times the bytes. About 11 blocks and 50 bytes a grant are read to find a span's first and last numbers.
- After a partial pass the reach also seeks each span's delta rows and moved rows, two more seeks a span, so the 1,000-grant rung's lexical search after the benchmark's day of change (`aftersearch_0_lexical_g01000`) read 17,290 blocks at rest and 21,314 after 1,000 moves, where the repaired head before those seeks were made lateral read 11,278 and the base 8,748; the 1-grant rung read 284 at rest, 290 after 1,000 overwrites and 312 after 1,000 moves, where the base read 2,744 to 2,996.
- The rows and blocks are the same at the merge head `6416a3fe` before the repair, and its bytes at 10,000 grants were 775,726: the repair did not cause the growth and did not remove it.

## The problem

At the reference deployment a caller's grants are not bounded, and the top 1% of identities issue 10 to 20% of calls. A search whose reach costs a seek pair per grant pays for the reach on every call, whether or not it skips anything, and receives a row per grant on a verb whose cost must follow its answer.

## Decisions

1. **The reach is read only when it can pay for itself.** The leg reads the query terms' statistics, with their posting block counts (`vfs_lex_df.blocks`), before the reach statement. When the caller's span count exceeds a budget derived from those block counts, the leg reads every block of the query terms, as the system caller does, and judges each hit against the view, as it already does. Reason: the reach is a superset filter, so leaving it out changes no answer, only which blocks are fetched.
2. **The reach's rows are merged in the engine where the engine can.** On PostgreSQL the span rows are folded into disjoint intervals with `range_agg` before they are sent, so a caller of many neighbouring folders receives one row per run of numbers. SQLite folds them with a window over the ordered rows. Reason: the rows on the wire then follow the intervals, not the grants.

## Cost

Per verb call: at most the base's reads plus one statement for the block counts, which the leg already issues. Nothing per write or per index visit.

## Tests

Written first, each seen failing on the branch:

- A counted test on both engines: a lexical search by a caller of 1,000 folders receives no more rows from the range table than a caller of one folder, and reads no more posting blocks than the system caller's same search.
- The oracle property test of the statistics spec still passes with the reach left out above the budget.

## Scope

In: the reach statement and the decision to read it. Out: the vector leg, whose statements per grant are [their own spec](../2026-12-17-a-partial-callers-vector-search-sends-statements-that-do-not-grow-with-its-grants/spec.md).

## Not checked

- SQLite's figures on the ladder; the table holds PostgreSQL alone.
- Where the budget of decision 1 lies; a constant or a ratio of spans to blocks are both open.
- Cold figures; only the warm run is quoted.

## Choices to confirm

- **Budget by span count or by an estimate of numbers reached.** Taken: span count, known before any statement. The other needs the reach to be read first, which is the cost it would avoid.

## What was built

Ruled on 2026-12-19: the reach is read for every caller, with no budget, since a narrow caller's search without it judges the top 1,000 and then 4,000 whole-corpus hits and truncates its answer, so decision 1 is not built and its choice is withdrawn. Decision 2 is built on both engines, with three more changes from the same direction:

- Each grant is one hull, from its prefix up to the prefix with `0` for its trailing `/`, sought by two index seeks; the hulls are merged in the engine by a running maximum over number order and a running count of run starts, so the client receives one row a run of numbers. The reach row's always-null columns are gone: `(k, prefix, n1, n2)`.
- On PostgreSQL both keys of `vfs_lex_entry_ranges` carry `ord_lo` and `ord_hi` (`INCLUDE`), and the full rebuild runs `VACUUM (TRUNCATE false)` on the table after it reclaims old epochs (`DialectProfile.rebuild_settling`, run by `EngineHost.settle_rebuilt` outside a transaction; a failure is a warning in the rebuild's answer), so the seeks are index-only. `test_a_rebuild_leaves_a_callers_reach_reading_its_indexes_alone` pins it on PostgreSQL 16, 18 and 19 with statistics absent and gathered; it fails on a heap fetch with the vacuum removed.
- The stale-number table is sought once a span, whatever the delta epochs (the statistics spec's decision 4).

EXECUTED by the benchmark at `33742422` on PostgreSQL 16, warm lexical search: blocks, bytes received.

| Grants | Base `fced7269` | `bf4e125a` | Head |
|---|---|---|---|
| 1 | 4,552, 150,159 | 333, 144,029 | 328, 143,745 |
| 1,000 | 8,638, 150,159 | 11,368, 199,109 | 6,342, 186,772 |
| 10,000 | 71,942, 150,159 | 110,672, 695,452 | 60,646, 143,745 |
| 5,000 scattered | not measured | 45,494, 419,703 | 30,476, 359,277 |

The blocks are at or under the base at every rung. The bytes at 1,000 single-file grants, and on the scattered rung, follow the runs: those grants never merge, so the client receives one row a grant, about 37 bytes each. On SQLite the merge costs more steps than it saves; that is [its own spec](../2026-12-19-sqlite-merges-a-callers-reach-in-no-more-steps-than-it-seeks/spec.md). A hull also holds the siblings between a prefix and its subtree; that is [its own spec](../2026-12-19-a-hidden-sibling-under-a-grants-hull-never-crowds-its-callers-answer/spec.md).

## One line

The reach seeks two numbers a grant and sends a row a grant, so above a budget of spans it is left out and every hit is judged instead, and below it its rows are folded into intervals in the engine.
