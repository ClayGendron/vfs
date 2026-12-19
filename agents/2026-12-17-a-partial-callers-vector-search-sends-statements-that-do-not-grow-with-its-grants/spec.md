# A partial caller's vector search sends statements that do not grow with its grants

A draft, written on 2026-12-17 against `dev` at `29591618`. It is not reviewed, and nothing is built. It is a design question the code reviews of the scale performance changes left open twice. Its evidence is in the work directory `agents/2026-12-16-google-drive-scale-performance/`, which is on the open branches `perf/google-drive-scale-performance` at `8ec2fb58` and `perf/arch-1-grant-materialization` at `1b55afef`, and not yet on `dev`; paths below that begin `reviews/`, `specs/` or `results/` are in that directory.

## The outcome wanted

A vector `search` by a caller who sees part of the store sends a fixed number of statements and a number of bytes that does not grow with the caller's grants, on both engines, and returns the same rows as today.

How it is seen: the benchmark's vector ladder (the same search by callers of 1, 10, 100, 1,000 and 10,000 grants) sends the same number of statements at every rung on Postgres and on SQLite, counted by the harness.

## Builds on

- The grants read through the closure, on the open branch `perf/arch-1-grant-materialization` (`specs/grants-read-through-the-closure.md`). On Postgres a caller of more than 8 pieces is no longer sent its grants by `grep`, lexical search, `traverse` or a listing: the statement names the caller's principals and reads their grants itself. The vector leg was left out of that change by its decision 7. This spec waits for that branch to land.
- [A partial caller's search reads the vector index](../2026-12-04-a-partial-callers-search-reads-the-vector-index/spec.md), a draft on `dev`, not built. It asks when the leg should walk the vector index with the rights clause above it. The two specs change the same statement and are built together or in a stated order.
- The path-ordered chunk numbering on the open branch `perf/arch-3-path-ordered-search`, which changes what a visible range of chunks is. Its fate is ruled in [the statistics spec](../2026-12-17-the-statistics-a-callers-search-is-scored-under-are-ruled-before-the-chunk-numbering-is-repaired/spec.md).

## What the code does today

- The vector leg sends one statement per visibility clause (the "fan"). A caller of 10,000 grants on Postgres sends 122 statements carrying 5,934,008 bytes for one vector search (`results/7e3d8c75_postgres_small.json`, quoted in `specs/grants-read-through-the-closure.md`, "The problem").
- Five single-statement shapes were tried on PostgreSQL 16 at 1,000 and 10,000 grants (`reviews/2026-12-17-code-review-repair-of-the-first-change.md`, "Left as questions"). Four scan every chunk and write 1,800 to 2,700 temp blocks. One holds: the visible set driving a `LATERAL` subquery per entry, with no temp blocks and no scan of chunks and the same rows, at 20,560 buffers for 1,000 grants against the fan's 11 statements and 13,472 buffers, and 103,038 for 10,000 against 104 statements and 94,851. It pins a join order.
- The closure spec's own measurement (its choices table, row 7): reading only the grant clauses through the closure in one statement costs about 10 blocks per visible granted file; one statement for every leg costs 202,110 blocks where today's everyone clause reads 3,663.
- The vector ladder's shape check at 10,000 against 1,000 grants is an accepted entry of the benchmark gate on that branch (`bench/accepted.py`, `ladder_search_vector_10000_vs_1000`, bound 8.3).

## The problem

Every other read verb on Postgres now sends a statement count and a byte count that do not follow the caller's grants. The vector leg still does: 122 round trips at 10,000 grants is 2.4 to 6 seconds on a server 20 to 50 ms away, before any work. The shapes that fold it into one statement trade round trips for blocks, and the cheapest of them reads about 1.1 to 1.5 times the fan's blocks.

## Decisions

1. **The grant clauses are read through the closure in one statement; the everyone and owner clauses keep today's statement.** That is three statements whatever the grants, in place of one per clause. Reason: it is the shape the closure spec measured at about 10 blocks per visible granted file, and it avoids the 202,110 blocks of one statement for every leg.
2. **SQLite keeps the fan.** No bytes cross a network there, and the closure change kept SQLite on the bound statements for the same reason. The outcome's statement count on SQLite is then bounded by the clause budget, as today.
3. **The leg stays exact.** A partial caller's vector leg is a bounded sort over what it may see and never returns a short answer; the index walk under a filter is the other spec's question.

## Cost

Per verb call, `search` under a tenth of 150,000 calls a day. Statements: 3 against 1 per clause. Blocks: about 10 per visible granted file in the grant statement, so a caller who can see 100,000 files through grants reads about 1,000,000 blocks for an exact answer; that cost is today's and is the other spec's problem, not this one's.

## Tests

Written first, each seen failing:

- A counted test on the Postgres leg: a vector search by a caller of 9, 250 and 2,000 pieces sends the same number of statements, asserted by the statement spy.
- A differential test: the rows and scores equal the fan's on random grant worlds, on both sides of the 8-piece threshold.
- A plan test in the manner of the closure change's: no scan of `vfs_chunks` whole, no temp blocks, with statistics absent, fresh and stale, on every supported Postgres version.
- The benchmark's vector ladder, gated.

## Scope

In: the vector leg of `search` on Postgres. Out: the lexical leg; the index walk under a filter; SQLite's statements.

## Not checked

- The single statement on Postgres 15, 17, 18 and 19: the shapes were tried on 16 alone.
- Whether the path-ordered numbering makes a visible range of chunk numbers cheaper than a join through entries.
- Vector-only search under the closure read, which the review of that change did not reach.

## Choices to confirm

- **Three statements or one.** Taken: three (decision 1), the cheaper to reverse, since it reuses the closure read as built. The other option is the `LATERAL` shape for every leg in one statement: one round trip, about 1.1 to 1.5 times the fan's blocks at the two rungs measured, and a pinned join order to maintain.
- **Built before or with the index-walk spec.** Taken: with it, since both rewrite one statement.

## One line

A vector search by a caller of 10,000 grants sends 122 statements and 5.9 MB on Postgres; read its grant clauses through the closure in one statement so the count stops following the grants.
