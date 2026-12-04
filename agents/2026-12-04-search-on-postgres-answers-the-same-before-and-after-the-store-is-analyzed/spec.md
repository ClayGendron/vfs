# `search` on Postgres gives the same top ten before and after the store is analyzed

A draft, written on 2026-12-04 from the measurement behind the hybrid ranking pin's fix. It is not reviewed, and nothing is built.

## The outcome wanted

A caller who runs the same `search` twice over the same files gets the same documents, whether or not Postgres has gathered statistics on the chunk table in between. Where the answer is approximate, the caller is told so on the result.

## The problem

Measured on Postgres 19 with pgvector 0.8.7, on the 400-chunk golden corpus under `tests/ranking/`, 25 runs each on a fresh schema ([the pin's spec](../2026-12-04-the-hybrid-ranking-pin-on-postgres-does-not-depend-on-an-approximate-index/spec.md), "What was measured"). On a fresh store the planner answers the vector leg by sorting every chunk by distance, which is exact. After `ANALYZE` the planner switches to the HNSW index `ix_vfs_chunks_embedding`, which is approximate, and three of forty golden queries each lose one document from their top ten: for q16 a chunk at distance 0.8034 is left out and one at 0.8194 is returned.

Nothing in vfs decides which of the two a call gets. Autovacuum's autoanalyze runs on its own schedule, so the same call over the same rows can change its answer from one minute to the next with no write in between. The pin's fix made the test exact; it changed nothing a caller sees.

At the reference deployment the index is the only affordable path: an exact scan of 100,000,000 chunks per search is ruled out by the per-verb-call multiplier. So the question is not whether the answer is approximate at scale, but that a small store flips between exact and approximate by timing, and that no result says which it was.

## Decisions

1. **The size of the effect is measured at three corpus sizes first:** the golden 400 chunks, about 100,000, and about 10,000,000, as recall of the index's top ten against the exact top ten at the settings vfs pins (`hnsw.iterative_scan = relaxed_order`, the default `hnsw.ef_search`), and as the count of queries whose top ten changes across an `ANALYZE`.
2. **A choice for the owner, not taken here.** (a) Recommended: the vector leg always reads through the index once the index exists, by a setting vfs applies with the query, so the answer does not depend on the planner's statistics, and `hnsw.ef_search` is raised to a declared value that the measurement shows recovers the golden top tens. (b) The vector leg reads exactly below a declared chunk count and through the index above it, decided by vfs from a count it already keeps, never by the planner. (c) Left as it is, and the result carries a fact that says the vector leg was approximate.
3. **Whichever is taken, the hybrid pin runs against the product's own path again,** so the pin tests what a caller gets, and the test-only exact scan is removed or kept as the referee beside it.

## Tests

1. The top ten of every golden query is the same on a fresh store and after `ANALYZE`, on every supported Postgres version.
2. The recall floor that the pin's fix added holds at the setting chosen.

## Scope

In: the vector leg's read in the Postgres dialect and the settings it sets with the query. Out: SQLite, whose vector leg through sqlite-vec is exact; the lexical leg; the index's build parameters, unless decision 1 shows they matter more than the read-side setting.

## Not checked

- Postgres 15 to 18: the measurement ran on 19 alone.
- Whether a forced index read is slower than the exact sort on a small store by enough to matter to a caller.
- What `hnsw.ef_search` costs per call at 100,000,000 chunks.
- Whether a filter by rights or by subtree, which is where iterative scan matters, changes recall further.

## One line

On Postgres the same search can change its answer when the planner gathers statistics, and vfs should decide the path itself and say when the answer is approximate.
