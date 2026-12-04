# The hybrid ranking pin on Postgres does not depend on an approximate index

A draft, written on 2026-12-04 from two failed checks on pull request 65. It is not reviewed, and nothing is built.

## The outcome wanted

`TestPostgresRankingPin::test_ordered_top10_matches_the_pin` gives the same answer on every run of the same tree, on every supported Postgres version.

## The problem

Seen twice, in GitHub Actions run 47264099415 on commit `38b97f05` of the deletes branch: job `conformance (postgres 18)` and job `conformance (postgres 17)`, each 1 failed, 715 passed. On Postgres 17 only q39 differed. The failing line is `tests/ranking/pins.py:87`, the hybrid pin, where the ordered top ten of every golden query through the `search` verb is compared with `TOP10_HYBRID`. Three of forty queries, q16, q27 and q39, each returned one document the pin does not hold.

The failure is not a change's own. The commit before it, `9969ad3e`, passed the same job, and the only file `38b97f05` adds is a review under `context/reviews/`. The corpus is frozen under `tests/ranking/`, so that file is not read. On `38b97f05` itself the Postgres 19 job passed.

Read, not run: the vector leg on Postgres goes through pgvector's HNSW index with `SET LOCAL hnsw.iterative_scan = relaxed_order` (`PGVECTOR_ITERATIVE_SCAN` in `src/vfs/storage/backends/database/dialects.py`). An HNSW index is approximate, its graph is built with random levels, and relaxed order lets rows come back slightly out of distance order. A pin of an exact ordered top ten over an approximate index can therefore differ from run to run. The lexical pin at `tests/ranking/pins.py:79` is exact and did not fail.

## Decisions

1. **The rate is measured first.** A probe runs the hybrid pin 50 times on each of Postgres 15 to 19 and records how many runs differ and in which queries.
2. **The pin keeps comparing an exact ordered top ten, and the vector leg it reads is made exact for the test.** Recommended: the pin's storage answers the vector leg by a sequential scan, by a setting the test fixture applies to its own connection, so the pin tests fusion and ordering and not the index's recall. Refused: loosening the pin to a set overlap, which would hide a real regression in fusion order.
3. **The index's recall is pinned by a test of its own,** as a counted lower bound on overlap with the exact answer, not as an equality.

## Tests

1. The hybrid pin passes 50 of 50 runs on each supported Postgres version.
2. A recall test: over the golden queries, the HNSW leg's top ten shares at least a stated number of documents with the exact leg's top ten.

## Scope

In: `tests/ranking/pins.py`, the pin's fixture, and a recall test. Out: the production scan setting, unless the measurement shows the product's own answers are unstable enough to matter to a caller, which would be a spec of its own.

## Not checked

- The failure was seen twice on one commit and not reproduced locally: the test run alone twelve times on the deletes branch against Postgres 19 passed twelve times. Postgres 17 and 18 were not run locally.
- Whether the planner's choice between the index and an exact scan depends on the background statistics pass having finished, which would make the answer a matter of timing; the pin's docstring says it must hold whether or not the store is analyzed.
- Whether `relaxed_order` or the graph's random levels is the larger cause.
- Whether SQLite's vector leg, which is exact, has ever differed.

## One line

The hybrid pin compares an exact order, so the vector leg it reads must be exact in the test, and the index's recall gets a bound of its own.
