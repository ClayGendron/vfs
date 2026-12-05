# A partial caller's search reads the vector index

A draft, written on 2026-12-04 from a measurement made for [the vector leg's index on every Postgres version](../2026-12-04-the-vector-leg-reads-its-index-on-every-supported-postgres-version/spec.md), on the branch of that work, cut from `ace867a5`. It is not reviewed, and nothing is built.

## The outcome wanted

A `search` by a caller who reads part of the store, under row-level grants, costs on Postgres what it returns, as a search by the system actor does, and not what the caller can read.

## The problem

Run with [that spec's probe 1](../2026-12-04-the-vector-leg-reads-its-index-on-every-supported-postgres-version/probe-01-what-it-shows.py), [output recorded](../2026-12-04-the-vector-leg-reads-its-index-on-every-supported-postgres-version/probe-01-before.txt): 20,000 one-chunk files under 100 directories, analyzed; posture `none` at the root and `bob` granted `read` on the 50 even directories. Under that partial view the vector leg's statement (`search.py:634-635`, one statement per visibility clause) is planned on Postgres 15, 16 and 19 alike as a bitmap scan of the entries the rights clause admits, a nested loop to their chunks by entry id, and a top-N heapsort: 10,000 chunk rows read, every chunk `bob` can read, for a window of 100. The same search by the system actor reads 102 chunk rows through `ix_vfs_chunks_embedding` on Postgres 19. The inner-by-distance shape of the linked spec, tried on this statement, kept the plan driven from the entries and replaced the top-N heapsort with a full sort of every chunk the caller can read, held under the window by an outer cut; so the linked spec keeps this statement on its two-key `LIMIT`, and the bounded heapsort stands.

At the reference deployment a caller who can read half of 10,000,000 files sorts about 50,000,000 chunks per search. Every caller other than the system actor is judged against row-level grants, so this is the common case and not an edge.

## Decisions

1. **The plans are measured first at several shares of the store,** a tenth, a half and nine tenths readable, on Postgres 15, 16 and 19, with the rights clause as `rights.py` compiles it, to find where the planner prefers the index walk with the clause as a filter above it and where it prefers the entries.
2. **The leg then chooses its path from a fact vfs holds, not from the planner's estimate of the rights clause,** for example by asking the walk through the index with the clause above it once the caller's readable share passes a declared bound, with the iterative scan filling the window. The measurement decides the bound and the form.

## Tests

1. On every supported Postgres version, the plan of a partial caller's vector statement on an analyzed store past the size where the index wins names `ix_vfs_chunks_embedding` wherever the readable share is above the bound decision 2 declares.
2. A partial caller's search returns no row outside the caller's view, on every version, as the existing leak tests require.

## Scope

In: the vector leg's statement under a partial view on Postgres. Out: the system actor's path, which the linked spec covers; SQLite, whose vector leg is exact.

## Not checked

- Any readable share other than a half.
- Whether the lexical leg under a partial view has the same shape of cost; it scores visible chunks through `visible_lexicon` and was not measured here.

## One line

On Postgres a partial caller's search is planned from the rights clause and sorts every chunk the caller can read, on every version, so the leg should walk the index with the clause above it once the readable share makes that cheaper.
