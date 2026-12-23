# Epoch-partitioned index tables, sparse delta builders, and decoupled HNSW maintenance scale indexing to ten million files

A draft, written on 2026-12-16 against `dev` at `2959161` and branch `perf/google-drive-scale-performance` at `b2eb80e`. It is not reviewed, and nothing is built. It addresses the remaining `refresh` and `rebuild` ceilings measured in [`../results.md`](../results.md).

## The outcome wanted

An incremental `refresh` of 200–2,500 changed files completes in under 500 ms on both SQLite and Postgres without blocking on per-vector pgvector HNSW graph updates or allocating 64 MB per delta pass, and a daily full `rebuild` reclaims retired epochs in O(1) time without multi-million-row `DELETE`s and scales across all available CPU cores.

## Builds on

- `perf/google-drive-scale-performance` (`b2eb80e`, open branch): zero-dependency Rust RFC 7693 BLAKE2b `hash_embedding_batch` (`crates/vfs-core/src/hashing.rs`), parallel `PostingsAccumulator::add_raw_docs` (`crates/vfs-core/src/postings.rs:159`), zero-copy row-tuple draining and `bulk_insert_tuples` (`src/vfs/storage/backends/database/bulk.py:152`), and `ULIDBytes()` drift scans (`segments.py`, `edges.py`). The 2-bind `unnest` form of `write_vectors` that the branch held at `b2eb80e` was reverted in `1e925e1b`, because a page of 4,096 vectors at 1,536 dimensions was one 133.8 MB message; nothing here rests on it.
- `src/vfs/models/rows.py:151` (`SCHEMA_FORMAT_VERSION = 41`).

## What the code does today

- **Incremental pgvector HNSW maintenance dominates `refresh` and initial `rebuild` on Postgres.** `ix_vfs_chunks_embedding` (`src/vfs/models/rows.py:1171`) is a live HNSW index directly on `vfs_chunks`. `write_vectors` (`src/vfs/storage/backends/database/embed.py:362`) lands a page of vectors as one executemany of `UPDATE vfs_chunks SET embedding = ... WHERE id = ... AND embedding IS NULL`, one vector to a row on both engines, and each updated row is inserted into that graph. The figures that follow were measured at `b2eb80e`, where the write was still a single 2-bind `UPDATE ... FROM unnest(...)`, reverted since in `1e925e1b`; they have not been measured again for the executemany, which inserts the same vectors into the same graph. On `small` (`index_refresh_200_files`), that statement over 1,245 chunks spent 2,489 ms of the 2,850–3,151 ms total inside Postgres HNSW graph insertion (~2.0 ms/vector); on `medium` (22,215 files), `index_refresh_200_files` rose to 4,055 ms and initial `rebuild()` took 382.2 s on Postgres vs 108.0 s on SQLite.
- **Full-epoch `DELETE`s dominate reclaim at scale.** `reclaim_epochs` (`src/vfs/storage/backends/database/indexing.py:661`) executes `DELETE FROM vfs_lex_postings WHERE epoch < :live`, `DELETE FROM vfs_lex_df WHERE epoch < :live`, `DELETE FROM vfs_grams_posting_list WHERE epoch < :live`, and `DELETE FROM vfs_lex_docs WHERE epoch < :live`. On `small` (6,000 files), these deletes already cost 560 ms SQLite / 1,320 ms Postgres and generate massive WAL + dead-tuple bloat (`VACUUM` pressure) at 10,000,000 files (~100M lexical rows per epoch).
- **Dense 64 MB gram-slot array per delta pass.** `PostingsAccumulator::new()` (`crates/vfs-core/src/postings.rs:120`) allocates `vec![-1i32; 16_777_216]` (64 MB) plus 2 MB per rayon worker thread (`GramExtractor`) even for a 200-file delta pass touching only ~40,000 distinct trigrams (~54 ms page-fault tax per `refresh` on `small`, and high RSS pressure under concurrent mounts).
- **Single-threaded lexical accumulation.** `LexicalAccumulator::add_doc` (`crates/vfs-core/src/lexical.rs:803`) tokenizes and interns sequentially on one thread inside `build_lexical_epoch`, taking ~3.0 s on `small` (67k chunks) while remaining CPU cores sit idle.

## The problem

At `AGENTS.md`'s reference deployment (10,000,000 files, 100,000,000 chunks, 50,000–100,000 organic writes/day, 1,000,000 nightly batch writes, 15-minute partial index passes of 1,250–2,500 files, daily full rebuild of 11,000,000 index visits/day):

1. At ~2–4 ms/vector for live HNSW updates, embedding 10,000 nightly batch files (~100,000 chunks) takes 3–7 minutes per batch (5–11 hours for 100 batches), missing the 6-hour nightly window.
2. Deleting 100,000,000+ rows from `vfs_lex_postings` / `vfs_lex_df` / `vfs_grams_posting_list` on every daily rebuild doubles table size via MVCC dead tuples and triggers multi-hour autovacuum storms.
3. Single-threaded lexical tokenization caps rebuild throughput at ~15–20 MB/s per core instead of scaling across multi-core build hosts.

## Decisions

1. **Partition Postgres epoch tables by `LIST (epoch)` (`SCHEMA_FORMAT_VERSION` bump).** Define `vfs_lex_df`, `vfs_lex_postings`, `vfs_lex_docs`, and `vfs_grams_posting_list` as declarative `PARTITION BY LIST (epoch)` tables on Postgres. `build_epoch` / `build_delta` creates a dedicated child partition `CREATE TABLE ... PARTITION OF ... FOR VALUES IN (:epoch)` (with its primary key built *after* `COPY` loads the rows, avoiding B-tree maintenance per row during bulk load), and `reclaim_epochs` drops retired partitions via `DROP TABLE` — O(1) metadata reclaim with zero WAL bloat and zero dead tuples. On SQLite, keep flat tables with bounded chunked deletes or optional shadow-table swap on rebuild.
2. **Add a sparse `PostingsAccumulator::new_sparse()` mode for delta passes.** For incremental `refresh` (`build_delta`) where the dirty batch is under a declared byte/doc threshold (e.g. `< 4,000` docs), use a seeded `FxMap<u32, u32>` instead of the 64 MB dense `slots` array and a small per-doc hash set instead of the 2 MB `GramExtractor` bitmap, cutting delta memory from ~68 MB to `< 4 MB` and eliminating the 54 ms page-fault cost while keeping the dense path for full-corpus rebuilds.
3. **Parallelize `LexicalBuilder::add_docs` tokenization via rayon.** Split batches of `>= 32` chunks across rayon workers to tokenize and compute per-doc `(dl, Vec<(term, tf)>)` maps in parallel, then merge sequentially into the interner in strict ascending `doc_id` order (preserving `add_doc` untouched for `builder_allocations.rs` steady-state guarantees and producing byte-identical posting blocks).
4. **Decouple pgvector HNSW updates from synchronous per-batch `refresh` via a two-tier staging + HNSW layout (or deferred bulk index build).** Store newly embedded delta vectors in an unindexed small staging partition (`vfs_chunk_vectors_delta`, exact-scanned in `< 1 ms` alongside the main HNSW index during `search` via `UNION ALL` / two-arm cosine merge) and fold staging vectors into the main HNSW table during scheduled compaction/rebuild (where bulk `CREATE INDEX CONCURRENTLY ... USING hnsw` runs parallelized in Postgres `maintenance_work_mem` with 5–10× higher vectors/sec than row-by-row HNSW `UPDATE`s).

## Cost

- **Per 15-minute `refresh` (1,250–2,500 files, ~15,000 chunks)**: writing delta embeddings to the unindexed staging partition takes ~30–60 ms (vs ~30–60 s updating a 100M-row HNSW graph); sparse `PostingsAccumulator` cuts memory by 95% and eliminates page-fault startup latency.
- **Per daily `rebuild` (10,000,000 files, 100,000,000 chunks)**: `COPY` into unindexed epoch partitions + post-load `CREATE INDEX` cuts Postgres load time by 2–3×; `DROP TABLE` partition reclaim drops multi-hour `DELETE` + `VACUUM` to `< 10 ms`; parallel rayon lexical tokenization scales linearly with cores (`2–8×` on production hosts).
- **Per search call (15,000/day)**: vector leg merges main HNSW top-k with exact cosine over the bounded delta staging set (`<= 15 min` to `24 h` of dirty chunks, scored by `crates/vfs-core/src/vectors.rs`), adding `< 2 ms` while keeping newly written files immediately vector-searchable.
- **Locks**: creating and attaching a new epoch partition takes no lock on existing partitions; `DETACH PARTITION CONCURRENTLY` + `DROP TABLE` leaves plain reads running without waiting (matching `AGENTS.md`'s read-never-waits-on-writer rule).

## Left as it is

- Index format version, varint posting codec, lexical scoring semantics, refusal caching (`vfs_embed_refusals`), and `HashEmbeddingProvider` determinism stay unchanged.
- SQLite remains a single-file local/demo backend without declarative partitioning; sparse `PostingsAccumulator` and parallel `LexicalBuilder::add_docs` accelerate SQLite identically.

## Tests

- Rust unit and allocation tests (`crates/vfs-core/src/postings.rs`, `crates/vfs-core/src/lexical.rs`, `crates/vfs-core/tests/builder_allocations.rs`) verifying bit-for-bit parity between sparse and dense `PostingsAccumulator`, and between parallel `add_docs` and sequential `add_doc`.
- Postgres partition lifecycle tests (`tests/storage/test_conformance.py`) verifying `build_epoch`, `build_delta`, concurrent reads during `publish_epoch`, and O(1) partition drop in `reclaim_epochs` leaving zero orphan child tables in `pg_inherits`.
- Vector staging recall & visibility tests on Postgres proving a chunk embedded during `refresh` appears immediately in hybrid `search` (respecting grants and tombstones) and survives compaction into the main HNSW index without duplicate hits.

## Scope

In: `crates/vfs-core/src/{postings.rs,lexical.rs,python.rs}`, `src/vfs/models/rows.py`, `src/vfs/storage/backends/database/{indexing.py,lexical.py,embed.py,search.py,maintenance.py}`, and unit + Postgres conformance tests.

Out: path-ordered lexical ordinals (`path-ordered-chunk-ordinals-for-search.md`), external hosted vector databases, and streaming/incremental compaction of base lexical segments (separate follow-on once epoch partitioning lands).

## What the docs must say

Update the storage architecture and Postgres tuning guides (`maintenance_work_mem`, `max_parallel_maintenance_workers`, HNSW compaction cadence) and schema version notes.

## Not checked

- Exact `DETACH PARTITION CONCURRENTLY` behavior under Postgres 15–19 when a long-running read transaction holds a snapshot on a retired epoch (must defer `DROP TABLE` until no live transaction references the detached partition, or retry on the next `reclaim_epochs`).
- Optimal HNSW `m` and `ef_construction` parameters for 64d vs 1536d vectors at 100,000,000 chunks.

## Choices to confirm

1. **Unindexed staging partition vs deferred HNSW rebuild in-place.** Recommended: unindexed staging partition (`vfs_chunk_vectors_delta`) merged on rebuild, because freshly refreshed files remain immediately vector-searchable with exact recall while keeping `refresh` latency flat and reversible.
2. **Partitioning granularity on Postgres (one partition per epoch vs rolling base + delta pair).** Recommended: one partition per epoch created on `build_epoch`/`build_delta` and dropped via `DETACH PARTITION CONCURRENTLY` on `reclaim_epochs` (clean isolation, zero `DELETE` bloat, bounded to active epochs).

## One line

Partition Postgres index tables by epoch for O(1) reclaim, use a sparse Rust gram accumulator for delta passes, parallelize lexical tokenization, and decouple live pgvector HNSW maintenance via a delta staging tier.
