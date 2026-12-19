# SQLite merges a caller's reach in no more steps than it seeks

A draft, written on 2026-12-19 on the branch `perf/arch-3-path-ordered-search` during its repair under the rulings of 2026-12-19. It is not reviewed. It was built in part the same day, and its outcome is not met at 10,000 grants; see the last section.

## The outcome wanted

A lexical search by a caller of many grants costs, on SQLite, no more virtual-machine steps than on the base, as it now does in blocks on PostgreSQL.

## Terms

- **Reach.** The intervals of path-ordered chunk numbers a caller's spans cover (`visible_reach` in `src/vfs/storage/backends/database/lexical.py`).
- **Arms.** The parts of the reach statement that seek numbers: each span's first and last base number, and the stale rows inside each span.
- **Merge.** Folding the arms' intervals into one row a run of adjacent numbers, by a running maximum over number order and a running count of run starts (`_merged`).

## What the code does today

- EXECUTED by the benchmark on SQLite 3.53.1, the small snapshot, warm lexical search, steps of the whole search:

| Grants | Base `fced7269` | `bf4e125a` (merged in the client) | Head (merged in the engine) |
|---|---|---|---|
| 1 | 48,600 | 5,500 | 6,400 |
| 1,000 | 134,100 | 113,100 | 268,900 |
| 10,000 | 872,500 | 1,049,200 | 2,420,100 |
| 5,000, scattered | not measured | 529,100 | 1,305,100 |

- EXECUTED on a copy of the snapshot, the 10,000-grant caller, steps of the reach statement alone: 2,311,300 as built; 930,200 for the arms with no merge; 1,180,400 for the arms sorted; 1,640,300 with a single window and no grouping; 760,000 of the arms are the two correlated seeks a span, and 60,000 the stale seek a span.
- READ, the plan: the union of the arms is sorted into number order, the second window sorts again, and the grouping by run sorts a third time; together the merge adds 1,381,100 steps, about 138 a row of the arms.
- The rows the client receives fall from 10,007 to 8, and on SQLite those rows cross no network.

## The problem

At the reference deployment SQLite serves local and demo use, where a caller of thousands of grants is rare; but the gate holds both engines to one standard, and the merge makes the ladder's lexical search at 10,000 grants 2.8 times the base's steps, and the 1,000-grant search after a day's writes 1.8 times.

## Decisions

1. **On SQLite the arms are merged by the client.** The engine sends the arms' rows in number order, and the client folds them as `bf4e125a` did; PostgreSQL keeps the merge in the engine. Reason: on SQLite the rows cross no network, so the merge buys no bytes, and its sorts cost more steps than the arms.
2. **The span seeks read each span's bounds once.** The bounds are sent as two columns of one row a span rather than read from a JSON array four times a seek. Reason: the two correlated seeks are 76 steps a span, most of the arms.

## Cost

Per verb call on SQLite: about the arms' 93 steps a span with no merge, against the base's about 87 a grant at 10,000 grants. Nothing per write or per index visit.

## Tests

Written first, each seen failing on the branch:

- A counted test on SQLite: a lexical search by a caller of 1,000 single-file grants takes no more steps than the base's same search, measured by the progress handler, as the benchmark measures it.

## Scope

In: the reach statement on SQLite. Out: the reach on PostgreSQL, which is at or under the base in blocks.

## Not checked

- Whether decision 1 departs from the direction of 2026-12-19, which asked for the merge in the engine on both engines; it is a choice to confirm.
- The steps of decision 2.

## Choices to confirm

- Merge on the client on SQLite (decision 1), or keep the engine merge on both engines and accept the steps on SQLite.

## What was built on 2026-12-19

Built on `perf/arch-3-path-ordered-search` in `5eb2c775`, from `ba3831d1`, with the merge kept in the engine on both engines in the same SQL. Decision 1 was not built: it is a path for SQLite alone. Decision 2 was built in another form.

- **One sort.** The arms, with one sentinel row of each kind, are read in one window: each row carries the largest end among the earlier rows of its kind, and the statement returns only the rows that start a run, each with the end of the run before it. The client pairs each start with the next row's prior end (`_runs` in `lexical.py`). There is no grouping and no second window.
- **The span seeks.** On SQLite each span's first base number is sought once into a materialized table, and the last only for a span whose first seek found a row; an empty subtree costs one seek.
- **Test seen failing on `ba3831d1` first.** `test_the_reach_sorts_its_numbers_once_on_sqlite`: the reach statement's plan holds one temporary B-tree; it held 6 before.

Warm lexical search on SQLite 3.53.1, steps of the whole search, the small snapshot rebuilt at `ba3831d1`; statements are 17 in every column.

| Grants | Base `fced7269` | `73ee7cef`, same snapshot | Head `5eb2c775` |
|---|---|---|---|
| 1 | 48,600 | 6,400 | 6,700 |
| 1,000 | 134,100 | 268,900 | 138,200 |
| 10,000 | 872,500 | 2,420,100 | 1,210,300 |
| 5,000, scattered | not measured | 1,305,100 | 650,100 |

The outcome is not met: 1.03 times the base at 1,000 grants and 1.39 at 10,000. On PostgreSQL 16 the blocks are within 0.5% of `73ee7cef`'s on the same snapshot, and the sentinel rows add 288 bytes received.

- **A client merge, measured by a scratch script on a copy of the snapshot.** With the arms sent unmerged, the reach statement takes 560,234 steps at 10,000 grants against 1,051,652 merged, and 56,234 at 1,000 against 113,663. The whole search would then take about 695,000 steps at 10,000 grants, 0.80 of the base, and about 78,000 at 1,000, 0.58; the client would receive 10,000 and 1,000 rows where it receives about 12.

