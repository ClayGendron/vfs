# A fresh PostgreSQL store is searched under statistics

A draft, written on 2026-12-18 on the branch `perf/arch-3-path-ordered-search` after its repair under the whole-corpus ruling. It is not reviewed, and nothing is built. It is finding 8 of the review record `reviews/2026-12-17-code-review-path-ordered-search.md` in the work directory `agents/2026-12-16-google-drive-scale-performance/`, measured again on the repaired change as [the statistics spec](../2026-12-17-the-statistics-a-callers-search-is-scored-under-are-ruled-before-the-chunk-numbering-is-repaired/spec.md) asks.

## The outcome wanted

A search on a PostgreSQL store that has just been built or rebuilt costs what it costs once the engine has statistics, and the vector leg's count of hits does not depend on whether it has them.

## What the code does today

- EXECUTED on PostgreSQL 16 and pgvector 0.8.1, a clone of the benchmark's small snapshot at the repaired head, the system caller's unscoped hybrid search (`search_hybrid_unscoped_system`), 10 rows returned each time:
  - with the snapshot's statistics: 7,355 blocks, the vector leg reports 86 hits;
  - with every row of `pg_statistic` for the store's tables deleted: 213,383 blocks, 29 times as many, and the vector leg reports 91 hits;
  - after `ANALYZE`: 7,355 blocks and 86 hits again.
- The review's 85 against 86 is not reproduced: the repaired head reports 86, the base's count. The benchmark's own figures show the vector statement's work moving with each build of the snapshot while the code is unchanged: the 1-grant rung's warm vector search read 8,381, 12,340, 4,184, 9,455 and 4,158 blocks on five builds, and the system's unscoped hybrid answer differed on one build of five. An approximate (HNSW) index built in parallel need not be the same graph twice.
- READ: no step of `rebuild` or of the first touch of a store runs `ANALYZE`; the engine's autovacuum gathers statistics later, on its own schedule.

## The problem

At the reference deployment a rebuild runs every night. Until autovacuum analyzes the tables it wrote, every search pays about 29 times the reads, on the verb whose cost must follow its answer, and the vector leg's answer differs from the one it gives a moment later.

## Decisions

1. **A rebuild that publishes an epoch analyzes the tables it wrote, on PostgreSQL.** `ANALYZE` of the lexical and range tables of the new epoch runs after the publish, outside its transaction, so it holds no lock a reader waits on. Reason: the statistics the planner needs then exist before the first search, and `ANALYZE` takes only a lock that leaves reads and writes running.
2. **The vector leg's count is stated as approximate where the tier is approximate.** The `native_ann` tier's `hits` is the number of rows the index returned at the probe's depth, which can change with the index's build and the plan. Reason: a count that can change between two equal stores should say so.

## Cost

Per index visit: one `ANALYZE` per rebuild, a sample of each table, about 30,000 rows a table whatever its size. Nothing per verb call or per write.

## Tests

Written first: on PostgreSQL, a store rebuilt and searched at once reads its range and posting tables through their indexes (the plan names no sequential scan of `vfs_lex_postings` or `vfs_lex_entry_ranges`), counted as plan nodes, not as time.

## Scope

In: the statistics a rebuilt PostgreSQL store is searched under; the wording of the vector leg's count. Out: SQLite, whose planner reads no sampled statistics unless `ANALYZE` is run, measured separately if needed.

## Not checked

- Which statements carry the 213,383 blocks; no plan was read.
- Whether a partial index pass, which writes a delta epoch, needs the same.
- PostgreSQL 15, 17, 18 and 19.

## One line

A PostgreSQL store searched before its statistics exist reads 29 times the blocks and its vector leg counts differently, so the rebuild analyzes what it wrote; the review's 85 against 86 is the approximate index's build, not the change.
