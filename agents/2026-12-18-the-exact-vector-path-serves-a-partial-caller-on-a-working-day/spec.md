# The exact vector path serves a partial caller on a working day

A draft, written on 2026-12-18 on the branch `perf/arch-3-path-ordered-search` after its repair under the whole-corpus ruling. It is not reviewed, and nothing is built. It is finding 6 of the review record `reviews/2026-12-17-code-review-path-ordered-search.md` in the work directory `agents/2026-12-16-google-drive-scale-performance/`, measured again on the repaired change as [the statistics spec](../2026-12-17-the-statistics-a-callers-search-is-scored-under-are-ruled-before-the-chunk-numbering-is-repaired/spec.md) asks.

## The outcome wanted

A partial caller whose grants reach few chunks has its vector leg ranked by exact cosine over those chunks on a working day, after files have been written and a partial index pass has run, and not only between a full rebuild and the first write; or the exact path is removed, if it cannot serve a working day, so that one vector statement shape remains.

## What the code does today

- READ: `search.py`, the vector leg. The exact path runs only when the overlay is empty (no file written since the last pass), exactly one epoch is live (no partial pass since the last full rebuild), the caller is not narrow, and the base numbers its spans reach are at most the dialect's `exact_vector_threshold` (4,000 on PostgreSQL) within the wire-byte cap.
- The repair removed one condition: a moved file no longer turns the path off, because the moved table is read inside the caller's spans.
- EXECUTED on PostgreSQL 16, the benchmark's small snapshot, the 1-grant rung, at rest: the reach holds 3,367 base numbers, under the threshold, but the snapshot holds 60 files written after its rebuild, so the overlay is not empty and the path does not run. The vector statement read 9,098 blocks.
- The base's snapshot holds the same 60 files, so no benchmark search on either head exercises the exact path, at rest or after a day's change. Which state the review's figures for it were taken on was not traced.
- On the reference deployment a partial pass runs every 15 minutes in working hours and files are written all day, so the path's window is the minutes between the nightly rebuild and the first write.

## The problem

A fast path that runs only on a state a working store is never in costs code and a test matrix and buys nothing; or, if the path is worth having, the conditions that turn it off are not the ones its correctness needs.

## Decisions

1. **What the exact path needs is stated from its correctness, then the conditions are cut to that.** The path ranks base chunks by their numbers. A delta chunk and an overlay file are not in the base, so the path needs them ranked beside it, not absent: the delta chunks inside the caller's spans (the reach already holds their intervals) and the overlay files the caller may read (the overlay tier already nominates them). Reason: the condition should follow what the ranking reads, not the store's state.
2. **The decision is taken on a measurement.** The benchmark gains a vector search by the 1-grant rung after the day's change, which it already has (`aftersearch_*_vector_g00001`), and the exact path is either extended to that state or removed. Reason: the path is only worth its code where it runs.

## Cost

Per verb call: when extended, one read of the delta chunks' vectors inside the spans, bounded by the threshold like the base read. When removed, nothing. Nothing per write or per index visit.

## Tests

Written first:

- A counted test on both engines: a caller of one folder, after one file elsewhere is written and a partial pass runs, has its vector leg answered by the exact path (one statement reading its reached chunks), and the answer equals the system's answer kept to the caller's rows.
- Or, if the path is removed, the tests that pin it are rewritten to the remaining shape.

## Scope

In: the exact vector path of the database storage. Out: the vector statement's shape for wide callers, which is [its own spec](../2026-12-17-a-partial-callers-vector-search-sends-statements-that-do-not-grow-with-its-grants/spec.md).

## Not checked

- SQLite: the probe ran on PostgreSQL alone; the conditions are shared code.
- How many callers of the reference deployment reach fewer than 4,000 chunks.

## Choices to confirm

- **Extend or remove.** Not taken: it waits on the measurement of decision 2.

## One line

The exact vector path runs only with an empty overlay and one live epoch, which a working store never has and the benchmark's snapshot never has either, so it is extended to deltas and the overlay or removed, on a measurement.
