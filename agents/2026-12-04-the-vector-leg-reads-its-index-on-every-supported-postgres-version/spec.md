# The vector leg reads its index on every supported Postgres version

A draft, written on 2026-12-04 from two probes run that day on Postgres 15.20, 16.16 and 19.0 with pgvector 0.8.7, on the branch `the-vector-leg-reads-its-index-on-every-supported-postgres-version`, cut from `ace867a5` (pull request 74), which was 9 commits ahead of `dev` and 0 behind it. It is decision 3 of [the draft on stable answers across `ANALYZE`](../2026-12-04-search-on-postgres-answers-the-same-before-and-after-the-store-is-analyzed/spec.md), taken out as a spec of its own; that draft's decision 2, exact against approximate by store size, is not part of this work. [Its review](reviews/2026-12-04-spec-review.md), made in the same work and not by a fresh reader, stands at fit to build. It is built on the same branch; see As built.

## The outcome wanted

A `search` on Postgres 15 or 16 reads the HNSW index `ix_vfs_chunks_embedding` wherever the same call on Postgres 17 to 19 reads it, so its cost follows the rows it returns and not the number of chunks in the store. On Postgres 17 to 19 every call returns the rows it returns today, in the same order. SQLite is untouched.

## Builds on

- The vector leg as it stands at `ace867a5`: `_vector_leg` in `src/vfs/storage/backends/database/search.py:578-677` and `cosine_distance` in `src/vfs/storage/backends/database/distance.py:27-35`. Read.
- [The hybrid ranking pin's spec](../2026-12-04-the-hybrid-ranking-pin-on-postgres-does-not-depend-on-an-approximate-index/spec.md), built on pull request 74's branch: `EXACT_VECTOR_SCAN` and `TestPostgresHnswRecall` with its floor of 340 of 400. Read.

## Terms

- **Window.** The number of chunks one vector statement is asked for: `max(10 × limit, 100)` (`VECTOR_DEPTH_FACTOR`, `VECTOR_DEPTH_FLOOR`), or four times that on the wide rung's second probe (`PROBE_DEEPEN`).
- **Two-key order.** `ORDER BY distance, chunk id`, the order of every vector statement today (`search.py:630`).
- **Inner read.** A statement ordered by the distance alone and cut at the window with `FETCH FIRST k ROWS WITH TIES`, which keeps every row whose distance equals the k-th row's.
- **Reference statement.** `SELECT id FROM vfs_chunks WHERE embedding IS NOT NULL ORDER BY embedding <=> q LIMIT 10`: the chunk table alone and one sort key, used to see whether the planner prefers the index at a size at all.

## What the code does today

Read at `ace867a5`. The vector leg builds one statement, the chunk table joined to the entry table, with `embedding IS NOT NULL`, `entry.chunked`, the kind predicate and the scope's pushdown terms in its `WHERE`, and the two-key order (`search.py:621-631`). The wide rung runs it with `LIMIT window`, gates the rows on the client, and runs it once more at four times the window when the gate leaves fewer entries than asked (`search.py:651-663`). A narrow allow-list of at most 5,000 entries runs it once per id chunk with `entry.id IN (...)` (`search.py:643-650`). Under a partial view each statement runs once per visibility clause (`search.py:632-633`). Every list is merged and cut by `_nearest`, which sorts by distance and chunk id on the client (`search.py:680-683`). On Postgres with pgvector 0.8 or later and the index provisioned, the backend issues `SET LOCAL hnsw.iterative_scan = relaxed_order` first (`backend.py:690-693`).

## The problem

Measured by [probe 1](probe-01-what-it-shows.py), whose output is [recorded](probe-01-before.txt): synthetic one-chunk files under 100 directories, written, rebuilt and analyzed; each of the leg's shapes run through the `search` verb with `limit=10` (a window of 100); every vector statement captured and planned with `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` under the leg's own prelude. Shapes: plain; narrow (`globs=("/d08/**",)`, 200 entries, the per-id-chunk path); wide (`ext=("txt",)`, no allow-list); each by the system actor and by `bob`, who reads the 50 even directories under posture `none`. Run, at 20,000 files:

| Shape and caller | Postgres 15 | Postgres 16 | Postgres 19 |
|---|---|---|---|
| plain, system | Seq Scan of the chunks, external merge sort; 20,000 chunk rows read; 1,734 buffers | the same; 20,000 rows; 1,924 buffers | HNSW index, incremental sort on the chunk id; 102 rows; 3,877 buffers |
| wide, system | as plain | as plain | as plain |
| narrow, system | entries by primary key, chunks by entry id, quicksort; 200 rows; 1,110 buffers | the same; 200 rows; 1,013 buffers | the same; 200 rows; 789 buffers |
| plain, bob | the rights bitmap over the entries, chunks by entry id, top-N heapsort; 10,000 rows; 36,304 buffers | the same; 10,000 rows; 33,302 buffers | the same; 10,000 rows; 40,029 buffers |
| narrow, bob | as narrow, system | as narrow, system | as narrow, system |
| wide, bob | as plain, bob | as plain, bob | as plain, bob |

The suspicion was true for the product's statement. On Postgres 15 and 16 the plain and wide statements by the system actor are planned as a sort of every chunk, never through the index, at a size where the reference statement reads the index on both. The smallest store that shows it, run: at 300 files every version sorts both statements; at 1,000 files Postgres 19 walks the index for the product's statement and Postgres 15 sorts; at 2,000 files the reference statement reads the index on all three, and the product's statement still sorts on 15 and 16. Postgres 16 behaves as 15 in every row.

The reason, read from the plans: on 19 the plan is an index walk ordered by distance with an incremental sort on the chunk id above it. Before Postgres 17 the planner walks an ordering-operator index only when the index answers every sort key, and the HNSW index answers the distance alone. Postgres 17 and 18 were not run; CI on pull request 74 planned the recall test's two-key statement through the index on 17 and 18 and not on 15, which fits.

At the reference deployment that path is ruled out. `search` is under a tenth of about 150,000 verb calls a day; a sort of 100,000,000 chunks per call is about 1.5 trillion row visits a day at 15,000 searches, and a caller waits on each. On Postgres 15 and 16 the leg is exact today only because it cannot reach its index.

Two rows of the table are not about the version. The narrow rung sorts the chunks of the allow-list's entries on every version, which costs what the scope holds and is the exact rung by design. A partial caller's statement is driven from the rights bitmap on every version, 19 included, and sorts every chunk the caller can read: that is a separate defect with [a draft of its own](../2026-12-04-a-partial-callers-search-reads-the-vector-index/spec.md), and this spec leaves it as it is.

## What the inner read was measured to do

Measured by [probe 2](probe-02-the-inner-shape-against-today.py), whose output is [recorded](probe-02-output.txt): 20,000 files, one in ten a `.md`; 50 random queries, each as a plain search and as one scoped to `ext=("md",)`, a filter above the index walk that removes nine rows in ten; each vector statement re-run three ways under the prelude: as built, as the inner read inside an outer two-key order cut at the window (`ties`), and the same with a plain inner `LIMIT` (`limit`). Run:

| Server, shape | As built: through HNSW; chunk rows read | `ties`: through HNSW; rows read; same rows and order as built | `limit`: same rows and order as built |
|---|---|---|---|
| 15, plain | 0 of 50; 1,000,000 | 50 of 50; 5,304; 0 of 50 | 0 of 50 |
| 15, `.md` | 0 of 50; 1,000,000 | 50 of 50; 52,165; 3 of 50 | 1 of 50 |
| 16, plain | 0 of 50; 1,000,000 | 50 of 50; 5,273; 0 of 50 | 0 of 50 |
| 16, `.md` | 0 of 50; 1,000,000 | 50 of 50; 52,345; 1 of 50 | 1 of 50 |
| 19, plain | 50 of 50; 5,256 | 50 of 50; 5,256; 50 of 50 | 22 of 50 |
| 19, `.md` | 50 of 50; 52,094 | 50 of 50; 52,094; 50 of 50 | 27 of 50 |

On 19, where today's statement reads the index, the inner read returns the same rows in the same order in 100 of 100 statements and reads the same chunk rows. A plain inner `LIMIT` does not: in 51 of 100 statements a tie in distance at the window's edge was cut by the index's order and not by the chunk id. On 15 and 16 the inner read is planned through the index in 100 of 100 statements; it differs from today's exact answer there because the index is approximate, which is the change this spec makes. The `.md` rows show the iterative scan keeps filling the window behind a filter in the inner read on 15 and 16 as it does on 19: about 1,040 chunk rows read per statement for 100 returned, on all three versions. A scratch run of the same comparison on the probe 1 store, at 20,000 files, planned the partial caller's inner read from the rights bitmap on 15, as today, reading 10,000 chunk rows, and returned the partial caller's rows unchanged on 15, 16 and 19; the narrow rung after the change is measured under As built. At 2,000 files, the size test 1 uses, the inner read of the plain and the wide statement was planned through `ix_vfs_chunks_embedding` on 15 and on 16, run, where today's statement sorts all 2,000 chunks.

## Decisions

1. **On an engine whose profile declares an approximate index, every vector statement is the inner read inside an outer statement that orders its rows by distance and chunk id and cuts them at the window.** The profile fact is `vector_distance == "ann"`, today Postgres alone (`dialects.py:430`). Reason: measured above, the inner read is planned through the HNSW index on 15, 16 and 19, and the two-key order is not on 15 and 16. pgvector's own guidance for `relaxed_order`, in its README, which was not read for this spec, is also to order the limited set again outside the index read. One statement shape serves every version, so the leg does not branch on the server version.
2. **The inner read is cut at the window with ties kept (`FETCH FIRST k ROWS WITH TIES`), and the outer statement is cut at the same window.** Reason: on 17 to 19 today the incremental sort above the index walk reads on past the window's edge until the distance changes, then orders that tied group by chunk id; the inner read with ties keeps the same rows, and the outer two-key order breaks the tie by chunk id as today. Run on 19: 100 of 100 statements the same. The outer cut keeps the rows sent to the client at the window, whatever the number of tied rows. Option not taken: a plain inner `LIMIT k`, which lets the index's order decide a tie at the edge and changed 51 of 100 statements on 19. Option not taken: an inner window wider than the outer, which reads more rows than today on 17 to 19 and can change which rows survive.
3. **Every path takes the same shape: both probes of the wide rung, each id chunk of the narrow rung, and each visibility clause's statement.** The window of each is the one it has today; the allow-list's `entry.id IN (...)` and each clause's predicate stay in the inner read's `WHERE`. Reason: one builder for every vector statement, and where the planner drives a statement from the entries (the narrow rung, the partial view, measured) the inner read is an exact sort with ties kept and the outer order is today's, so those answers do not change on any version.
4. **The scope's pushdown, the kind predicate, `entry.chunked` and the rights clause stay in the inner read, above the index walk and below the inner cut; the prelude `SET LOCAL hnsw.iterative_scan = relaxed_order` is kept as it is.** Reason: a filter above an approximate index scan can leave fewer rows than the window; the iterative scan keeps the walk going while the cut above the filter still asks for rows, up to pgvector's `hnsw.max_scan_tuples`. Run on 15, 16 and 19 with a filter that removes nine rows in ten: the inner read read about 1,040 chunk rows per statement for 100 returned, the same count on each version.
5. **SQLite's statement is not changed.** Its profile declares `vector_distance == "exact"`, so the leg builds today's two-key statement with `LIMIT`, unchanged. Reason: SQLite has no ordering index for vectors and no `WITH TIES`, and its answer is exact today.
6. **The builder is one function, `nearest(statement, distance, chunk_id, window, *, approximate)`, in `src/vfs/storage/backends/database/distance.py`.** It returns the two-key statement with `LIMIT window` when `approximate` is false, and the inner read inside the outer statement when it is true. `_vector_leg` builds its statements unordered and calls it at each execution with `approximate=profile.vector_distance == "ann"`. Reason: that module is where the leg's per-engine statement already varies, and `search.py` holds 990 of the 1,000 lines the module ceiling allows (`tests/lint/test_code_shape.py:83`).
7. **A tie in distance at the window's edge is decided as on 17 to 19 today, on every Postgres version.** Every row the index walk returns at the k-th row's distance, consecutively after it, is kept, and the chunk id orders them; a row at that distance which the approximate walk has not returned by then is not seen. Under `relaxed_order` the walk can return rows slightly out of distance order; the inner cut stops at the first row whose distance differs from the k-th row's, so a tied row returned after such a row is not kept; whether today's incremental sort keeps the same row in that case is under Not checked. On 15 and 16 this replaces today's exact rule, where the chunk id decides among every chunk at that distance in the store. Reason: it follows from decisions 1 and 2; the index decides membership, and only the index can make the read cost what it returns.
8. **The docstrings say what the shape costs.** `_vector_leg`'s docstring says the leg on an approximate engine reads its window through the index, ordered by distance with ties kept, and orders that set by distance and chunk id; the `distance` module's docstring says the module now varies the statement's order as well as the function's spelling. Neither names a Postgres version or this spec.

## Cost

Per verb call, about 15,000 searches a day at the reference deployment. Before, on Postgres 15 and 16: one sort of every chunk per plain or wide statement, 100,000,000 rows. After: the chunk rows the index walk returns until the window and its edge's ties are filled behind the filters, run 102 to 104 rows for a window of 100 unfiltered and about 1,040 behind a filter that removes nine in ten; bounded by `hnsw.max_scan_tuples` under the iterative scan. On 17 to 19 the rows read do not change, run on 19. The buffers read by the index walk at 20,000 chunks were higher than the sequential scan's (3,877 against 1,734, run); the walk's buffers grow with the graph's depth, not with the rows in the store, and the sort's grow with every row.

Per statement: the outer statement binds the window a second time, one bind more than today. Each allow-list chunk is sized by `membership_budget`, which holds back 32 binds for a statement's fixed predicates (`dialects.py:537-552`); the query vector, the inner cut and the outer cut take three of them. No list or statement grows with batch size or with the store.

## Tests

1. `tests/storage/test_conformance.py::TestPostgresVectorPlan::test_the_vector_statement_reads_the_hnsw_index`, marked `slow` and `postgres`: 2,000 one-chunk files written, rebuilt and analyzed; a plain search and one scoped by `ext` by the system actor; every captured vector statement planned under the leg's prelude names `ix_vfs_chunks_embedding`. Written first, and seen failing on 15 and 16 and passing on 19 before the change; passing on all three after.
2. `tests/storage/database/test_vector_leg.py::TestTheStatement::test_an_approximate_engine_reads_its_window_by_distance_with_ties`: `nearest` compiled on the Postgres dialect has an inner `ORDER BY distance` with `FETCH FIRST ... ROWS WITH TIES` and an outer `ORDER BY` distance and chunk id with `LIMIT`. No server; it keeps the Postgres branch covered under the SQLite-only coverage gate.
3. `tests/storage/database/test_vector_leg.py::TestTheStatement::test_an_exact_engine_keeps_its_two_key_order`: compiled on the SQLite dialect, the statement is `ORDER BY distance, <chunk id> LIMIT`, with no subquery and no `FETCH`.
4. `TestPostgresRankingPin`, both tests, and `TestPostgresHnswRecall` pass on 15, 16 and 19 after the change. The pin still needs `EXACT_VECTOR_SCAN`, more than before: after the change an analyzed store on 15 and 16 also reads the approximate index. It is not removed here.
5. Every existing test in `tests/storage/database/test_vector_leg.py` and the search tests on SQLite pass unchanged.

## Scope

In: `src/vfs/storage/backends/database/distance.py` (`nearest` and the module docstring), `src/vfs/storage/backends/database/search.py` (`_vector_leg` builds unordered statements and calls `nearest`; its docstring), the tests named above, and the sentence about Postgres 16 and the product's statement in [the draft on stable answers](../2026-12-04-search-on-postgres-answers-the-same-before-and-after-the-store-is-analyzed/spec.md). Out: exact against approximate by store size, that draft's decision 2; the partial caller's plan, [its own draft](../2026-12-04-a-partial-callers-search-reads-the-vector-index/spec.md); `hnsw.ef_search` and the index's build parameters; SQLite.

## As built

- `src/vfs/storage/backends/database/distance.py`: `nearest(statement, distance, chunk_id, window, *, approximate)`, as decision 6 states, and the module docstring. `src/vfs/storage/backends/database/search.py`: `_vector_leg` builds its statements unordered and runs each through `nearest` with `approximate=profile.vector_distance == "ann"`; its docstring. The module is 993 lines.
- Test 1 was committed first (`1b64078a`) and was seen failing on Postgres 15 and 16, the plan a Sort over the chunks, and passing on 19, run; after the change (`dc36b9af`) it passes on all three, run. Tests 2 and 3 failed at import before `nearest` existed and pass after, run.
- `TestPostgresRankingPin`, both tests, and `TestPostgresHnswRecall` pass on 15, 16 and 19 after the change, run; the recall count is 374 of 400 on each, against the floor of 340. The 17 other Postgres conformance tests whose names hold search, vector or ranking pass on each of the three, run. `EXACT_VECTOR_SCAN` is kept, as test 4 says.
- On SQLite, `tests/storage/database/test_vector_leg.py` and `tests/storage/database/test_search.py` pass, 108 tests, with `search.py` at 100% and `nearest` covered; `tests/ranking` passes, 21 passed and 6 skipped, run.

Measured after the change by probe 1, [output recorded](probe-01-after.txt), 20,000 files, run:

| Shape and caller | Postgres 15 | Postgres 16 | Postgres 19 |
|---|---|---|---|
| plain, system | HNSW index, inner cut, incremental sort on the chunk id; 101 chunk rows read; 4,017 buffers | the same; 103 rows; 3,792 buffers | the same; 101 rows; 3,838 buffers |
| wide, system | as plain | as plain | as plain |
| narrow, system | entries by id, chunks by entry id, sort, inner cut, sort; 200 rows; 1,169 buffers | the same with an incremental sort outside; 200 rows; 1,317 buffers | the same as 16; 200 rows; 746 buffers |
| plain, bob | the rights bitmap, sort, inner cut, sort; 10,000 rows; 38,895 buffers | the same; 10,000 rows; 44,002 buffers | the same; 10,000 rows; 36,822 buffers |
| narrow, bob | as narrow, system | as narrow, system | as narrow, system |
| wide, bob | as plain, bob | as plain, bob | as plain, bob |

Against the table before the change: on 15 and 16 the plain and wide statements read 101 and 103 chunk rows through the index where they sorted 20,000; on 19 they read 101 where they read 102, the same plan with one more Limit node. The narrow and the partial caller's statements read the same rows as before on every version and stay off the index, as decision 3 expects; the partial caller's plan is [its own draft](../2026-12-04-a-partial-callers-search-reads-the-vector-index/spec.md).

What changes for a caller. On 15 and 16 a plain or wide-scope search is now served by the HNSW index, as on 17 to 19: approximate, with the index's recall (374 of 400 golden chunks, run), a tie at the window's edge decided as in decision 7, and a cost that follows the window and not the store. Before, it was exact by accident and sorted every chunk. On 17 to 19 rows and order are unchanged (probe 2, 100 of 100 statements on 19) and the rows read are the same. Narrow scopes and partial callers answer as before on every version.

## Choices taken in the build

- The inner cut keeps ties (`WITH TIES`), which kept 17 to 19's rows and order in 100 of 100 statements on 19. Not taken: a plain inner `LIMIT`, which changed 51 of 100 there.
- The narrow rung and the partial view take the same shape as the wide rung, which keeps their answers on every version because their plans sort exactly. Not taken: leaving them on the two-key statement, which would keep two statement shapes in the leg for no change in answer.
- The inner and the outer cut are both the window. Not taken: a wider inner cut, which reads more than today on 17 to 19 and can change which rows survive.

## Not checked

- Postgres 17 and 18 were not run; CI on the pull request runs them.
- Whether today's incremental sort and the inner read can keep a different row at the window's edge when `relaxed_order` returns a row out of distance order across that edge. The two sort the rows past the edge differently in principle; in 100 statements on 19 they never differed.
- `scripts/docs.sh check` was not run: `bun` is not installed where the work was built; the two docstrings changed keep the shape of their neighbours.
- Stores past 20,000 chunks and real embeddings: the probes used the hashing embedder's 64 dimensions on synthetic text.
- The partial caller's plan at other shares of the store than half.

## One line

On Postgres 15 and 16 the vector leg's two-key order kept it off the HNSW index and sorted every chunk, so the leg reads its window through the index by distance alone with ties kept and orders that set by distance and chunk id outside, which leaves 17 to 19's answers as they are.
