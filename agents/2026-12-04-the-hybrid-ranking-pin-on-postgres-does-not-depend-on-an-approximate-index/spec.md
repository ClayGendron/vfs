# The hybrid ranking pin on Postgres does not depend on an approximate index

Written on 2026-12-04 from two failed checks on pull request 65, then measured and built the same day on the branch `the-hybrid-ranking-pin-on-postgres-does-not-depend-on-an-approximate-index`. Status: built. Not reviewed.

## The outcome wanted

`TestPostgresRankingPin::test_ordered_top10_matches_the_pin` gives the same answer on every run of the same tree, on every supported Postgres version.

## The problem

Seen twice, in GitHub Actions run 47264099415 on commit `38b97f05` of the deletes branch: job `conformance (postgres 18)` and job `conformance (postgres 17)`, each 1 failed, 715 passed. On Postgres 17 only q39 differed. The failing line is `tests/ranking/pins.py:87`, the hybrid pin, where the ordered top ten of every golden query through the `search` verb is compared with `TOP10_HYBRID`. Three of forty queries, q16, q27 and q39, each returned one document the pin does not hold.

The failure is not a change's own. The commit before it, `9969ad3e`, passed the same job, and the only file `38b97f05` adds is a review under `context/reviews/`. The corpus is frozen under `tests/ranking/`, so that file is not read. On `38b97f05` itself the Postgres 19 job passed.

## What was measured

The probe is `probe.py` in this directory. Each run loads the golden corpus into a fresh schema, so the HNSW graph is built anew, and answers every golden query through the `search` verb twice: on the fresh store, and again after `ANALYZE`. Each answer is taken on five handles to the same schema: the planner as built; an exact scan (`enable_indexscan = off` on the connection); and the HNSW index forced (`enable_seqscan = off`) under each value of `hnsw.iterative_scan`: `relaxed_order`, `strict_order` and `off`.

Only Postgres 19 (pgvector 0.8.7) was measured. Starting the Postgres 17 and 18 services failed twice: Docker Hub refused the image pulls with 429 Too Many Requests.

Counts over 25 runs on Postgres 19, as the number of runs that differ from the pin and the queries that differ:

| Handle | Fresh store | After `ANALYZE` |
|---|---|---|
| as built | 3 of 25: q16, q27 and q39 in 2, q27 and q39 in 1 | 25 of 25: q16, q27 and q39 |
| exact scan | 0 of 25 | 0 of 25 |
| HNSW, `relaxed_order` | 9 of 25: q16, q27 and q39 in 8, q39 in 1 | 24 of 25: q16, q27 and q39 |
| HNSW, `strict_order` | 11 of 25: 6 to 14 queries | 25 of 25: 13 to 15 queries |
| HNSW, iteration `off` | 12 of 25: 15 to 39 queries | 25 of 25: 38 to 40 queries |

The cause is which access path the planner takes for the vector statement, and that depends on whether the store has planner statistics. On a fresh store the planner walks the live entries and sorts every chunk by distance, which is exact, and the pin holds. Once the store is analyzed, the planner reads `ix_vfs_chunks_embedding`, the HNSW index. The index is approximate. It leaves out one near chunk in each of q16, q27 and q39, and each of those queries loses one document from its top ten. In the run that was traced, q16's vector statement left out a chunk at distance 0.8034 and returned one at 0.8194.

The fresh-store column shows the same switch happening by itself. The probe ran beside other jobs on four shared cores, so a run lasted about a minute, and in some runs autovacuum had analyzed the tables before the queries were read: the as-built plan on the fresh store was a sequential scan of the chunks in 8 runs and a walk of the entries in 17, and the as-built answer differed in 3 runs. In one of those only q27 and q39 differed, which is the planner switching to the index partway through the forty queries. The forced-HNSW handles on a fresh store differ only in the runs where the planner can already cost the index.

Nothing in the test analyzes the store, so on the CI runner the statistics come from autovacuum's autoanalyze, which runs on its own schedule (`autovacuum_naptime` is one minute). A run that reads the golden queries before autoanalyze passes. A run that reads them after it fails. That fits twelve quick local runs passing and two CI jobs failing on a commit that changed no code; the probe reproduced the same failure on a fresh store in 3 of 25 runs. On Postgres 17 only q39 differed: an autoanalyze that landed between q27 and q39 fits that, but it was read from the order of the queries and not run.

The background statistics pass in the storage (`settle_statistics`) is not a factor on Postgres. It is SQLite's own pass, and the Postgres profile declares none.

`relaxed_order` is not the cause. With the index forced, `relaxed_order` differs only in q16, q27 and q39; `strict_order` differs in 13 to 15 queries and iteration `off` in 38 to 40, on an analyzed store. The relaxed setting is the closest of the three to the exact answer, because the verb asks for 100 chunks and the index's default search list holds 40.

The graph's random build changes the index's recall but did not change the failing queries. Over five fresh graphs, the index returned 374, 375, 375, 377 and 399 of the 400 chunks in the golden queries' exact top tens. The as-built handle differed in the same three queries in all 25 analyzed runs; the forced `relaxed_order` handle held the pin in 1 of 25, on a graph that happened to find all three chunks.

## Decisions

1. **The rate was measured first.** It was run on Postgres 19 only, as recorded above; the other versions' images could not be pulled.
2. **The pin keeps comparing an exact ordered top ten, and the vector leg it reads is exact.** The pin's storage on Postgres is built with `EXACT_VECTOR_SCAN`, engine arguments that turn index scans off on its own connections. pgvector's HNSW index orders rows only through an index scan, so every statement then reads its rows exactly. The pin then tests fusion and order and not the index's recall. Refused: loosening the pin to a set overlap, which would hide a real regression in fusion order. Refused: pinning the store unanalyzed, because autovacuum can analyze it at any moment of a run.
3. **The index's recall is pinned by a test of its own,** as a counted lower bound on overlap with the exact answer, not as an equality.
4. **The pin is also asked after `ANALYZE`.** That is the state CI reached by chance, and the pin's docstring already says the pin holds whether or not the store is analyzed.

## As built

- `tests/ranking/pins.py`: `EXACT_VECTOR_SCAN`, the engine arguments `{"connect_args": {"server_settings": {"enable_indexscan": "off"}}}`, with a docstring that gives the reason. The setting covers every statement on the pin's storage, not the vector leg alone: on an analyzed store the non-vector statements also run without plain index scans, which was run and changes plans and no answer. A listener that sets it for the vector statement alone was run in the code review and gives the same pins; it was not taken, because it recognises the statement by its text.
- `tests/storage/test_conformance.py`: `_ranking_pin` builds its Postgres storage with `EXACT_VECTOR_SCAN` and takes `analyzed`. `TestPostgresRankingPin` gains `test_ordered_top10_matches_the_pin_with_statistics`, which analyzes the store before the pin is read. It was committed first and failed on the storage as it was built before, at `tests/ranking/pins.py:87`, with q16, q27 and q39 differing.
- `tests/storage/test_conformance.py`: `TestPostgresHnswRecall` loads the golden corpus and, for each golden query, reads the ten nearest chunks twice: through the HNSW index under the product's `relaxed_order` prelude, with the index path forced and proved by the plan; and by an exact scan. It asserts that the two share at least `HNSW_RECALL_FLOOR` = 340 of the 400 chunks. That is 85%, below the lowest of the five measured builds, 374.
- No change under `src/`.

Run on Postgres 19 with the fix: the pin passed 20 of 20 runs after `ANALYZE` and 20 of 20 on a fresh store, in one process; the pin, the analyzed pin and the recall test passed together under pytest.

## Tests

1. The hybrid pin passes on every run, analyzed or not, on each supported Postgres version. Run 20 times each way on Postgres 19; the other versions are left to CI's matrix.
2. A recall test: over the golden queries, the HNSW leg's top ten shares at least 340 of 400 chunks with the exact leg's top ten.

## Scope

In: `tests/ranking/pins.py`, the pin's fixture, and a recall test. Out: the production scan setting. The product's `search` on Postgres answers from the approximate index once a store is analyzed, which is what an ANN index is for. Whether a caller needs those answers to be steadier is a spec of its own, not this one.

## Not checked

- Postgres 15 to 18 were not run locally; the image pulls were refused. The fix does not depend on the version, because the setting is in core Postgres and the HNSW index is the same pgvector extension.
- Whether autoanalyze landed inside the failed CI jobs: their logs were not read.
- Whether SQLite's vector leg, which is exact, has ever differed.

## One line

The hybrid pin on Postgres failed once autovacuum analyzed the store and the planner switched to the approximate HNSW index, so the pin now reads an exact vector leg and the index's recall has a floor of its own.
