# `search` on Postgres gives the same top ten before and after the store is analyzed

A draft, written on 2026-12-04 from the measurement behind the hybrid ranking pin's fix. It is not reviewed, and nothing is built.

## The outcome wanted

A caller who runs the same `search` twice over the same files gets the same documents, whether or not Postgres has gathered statistics on the chunk table in between. Where the answer is approximate, the caller is told so on the result.

## The problem

Measured on Postgres 19 with pgvector 0.8.7, on the 400-chunk golden corpus under `tests/ranking/`, 25 runs each on a fresh schema ([the pin's spec](../2026-12-04-the-hybrid-ranking-pin-on-postgres-does-not-depend-on-an-approximate-index/spec.md), "What was measured"). On a fresh store the planner answers the vector leg by sorting every chunk by distance, which is exact. After `ANALYZE` the planner switches to the HNSW index `ix_vfs_chunks_embedding`, which is approximate, and three of forty golden queries each lose one document from their top ten: for q16 a chunk at distance 0.8034 is left out and one at 0.8194 is returned.

Nothing in vfs decides which of the two a call gets. Autovacuum's autoanalyze runs on its own schedule, so the same call over the same rows can change its answer from one minute to the next with no write in between. The pin's fix made the test exact; it changed nothing a caller sees.

A second fact, seen in CI and not run locally. The vector leg orders by two keys, the distance and then the chunk id (`search.py`, `.order_by(distance, chunks.c.id)`). On Postgres 15, a statement of that shape with `enable_seqscan` off was planned as a sort over a sequential scan, never as a scan of `ix_vfs_chunks_embedding`: the recall test's plan assertion failed there with that plan in its message. The same statement was planned through the index on Postgres 17 and 19. This fits a change Postgres 17 made: before it, the planner walks an ordering-operator index only when the index answers every sort key, and from 17 it may walk the index for the first key and sort the rest incrementally. Postgres 16 was not seen. If it holds for the product's own statement, which also joins the entry table and was not planned on 15, then on Postgres 15 and 16 the vector leg never reads the HNSW index at any size: the answer is exact and each search sorts every chunk, 100,000,000 at the reference deployment. The recall test now orders its index side by distance alone, which every version serves from the index.

At the reference deployment the index is the only affordable path: an exact scan of 100,000,000 chunks per search is ruled out by the per-verb-call multiplier. So the question is not whether the answer is approximate at scale, but that a small store flips between exact and approximate by timing, and that no result says which it was.

## Decisions

1. **The size of the effect is measured at three corpus sizes first:** the golden 400 chunks, about 100,000, and about 10,000,000, as recall of the index's top ten against the exact top ten at the settings vfs pins (`hnsw.iterative_scan = relaxed_order`, the default `hnsw.ef_search`), and as the count of queries whose top ten changes across an `ANALYZE`.
2. **A choice for the owner, not taken here.** (a) Recommended: the vector leg always reads through the index once the index exists, by a setting vfs applies with the query, so the answer does not depend on the planner's statistics, and `hnsw.ef_search` is raised to a declared value that the measurement shows recovers the golden top tens. (b) The vector leg reads exactly below a declared chunk count and through the index above it, decided by vfs from a count it already keeps, never by the planner. (c) Left as it is, and the result carries a fact that says the vector leg was approximate.
3. **The vector leg's statement is one the index can serve on every supported version.** The product's own statement is planned on Postgres 15 to 19 first, on a store large enough that the planner prefers the index, and the plan is recorded per version. Where 15 and 16 keep it off the index, the leg reads its candidates ordered by distance alone and limited, and orders that limited set by distance and chunk id outside it; a tie in distance at the limit is then decided by the index, and the spec says what a caller sees there.
4. **Whichever is taken, the hybrid pin runs against the product's own path again,** so the pin tests what a caller gets, and the test-only exact scan is removed or kept as the referee beside it.

## Tests

1. The top ten of every golden query is the same on a fresh store and after `ANALYZE`, on every supported Postgres version.
2. The recall floor that the pin's fix added holds at the setting chosen.
3. On every supported Postgres version, the plan of the product's vector statement on an analyzed store past the size where the index wins names `ix_vfs_chunks_embedding`.

## Scope

In: the vector leg's read in the Postgres dialect and the settings it sets with the query. Out: SQLite, whose vector leg through sqlite-vec is exact; the lexical leg; the index's build parameters, unless decision 1 shows they matter more than the read-side setting.

## Not checked

- Postgres 15 to 18: the measurement ran on 19 alone, and the plans on 15 and 17 were read from CI's output, for the recall test's statement and not the product's.
- Postgres 16's plan for a two-key order.
- Whether a forced index read is slower than the exact sort on a small store by enough to matter to a caller.
- What `hnsw.ef_search` costs per call at 100,000,000 chunks.
- Whether a filter by rights or by subtree, which is where iterative scan matters, changes recall further.

## One line

On Postgres the same search can change its answer when the planner gathers statistics, and vfs should decide the path itself and say when the answer is approximate.
