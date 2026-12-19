# SQLite merges a caller's reach in no more steps than it seeks

A draft, written on 2026-12-19 on the branch `perf/arch-3-path-ordered-search` during its repair under the rulings of 2026-12-19. It is not reviewed, and nothing is built.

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
