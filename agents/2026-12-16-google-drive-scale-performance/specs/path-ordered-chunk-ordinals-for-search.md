# Path-ordered chunk ordinals keep rights-filtered search sub-25 ms at enterprise scale

A draft, written on 2026-12-16 against `dev` at `2959161` and branch `perf/google-drive-scale-performance` at `b2eb80e`. It is not reviewed, and nothing is built. It addresses the remaining visible-corpus materialization and vector over-fetch ceilings of `search` measured in [`../results.md`](../results.md).

## The outcome wanted

A hybrid lexical + vector `search` issued by a caller with 1,000 Google-Drive shares completes in under 25 ms with `O(spans * log N + k)` work rather than scaling linearly with the number of visible chunks in the caller's accessible directories.

## Builds on

- `perf/google-drive-scale-performance` (`b2eb80e`, open branch): combined single-CTE `_visible_corpus_and_chunks` (`src/vfs/storage/backends/database/lexical.py:585`), `visible_span_entries` (`src/vfs/storage/backends/database/ranges.py:124`), and single-pass `visible_lexicon` (`src/vfs/storage/backends/database/lexical.py:402`), which already accelerated `search_hybrid_unscoped_gdrive_1000` by 13.5× SQLite / 15.2× Postgres and `search_scoped_narrow_gdrive_1000` by 20.4× / 23.5×.
- [`server-side-visible-set-and-grant-materialization.md`](server-side-visible-set-and-grant-materialization.md) (draft, not built): supplies server-side normalized visibility spans without re-binding 1,000 paths per call.

## Terms

- **Path-ordered ordinal (`lex_ordinal`)**: a dense `BIGINT` assigned to each indexed chunk during an epoch rebuild in ascending `(entry.path, chunk.chunk_index)` order, so every contiguous subtree path range `[lo, hi)` maps to a single contiguous integer interval `[ord_lo, ord_hi]` in the posting lists.
- **Interval-pruned Block-Max WAND**: BM25 scoring that intersects query posting lists against a sorted list of visible ordinal intervals `[ord_lo, ord_hi]` directly inside the Rust scorer (`crates/vfs-core/src/lexical.rs`), skipping entire 128-doc blocks whose `[first_ord, last_ord]` does not overlap any visible interval.

## What the code does today

- `vfs_chunks.id` is an insertion-order `Identity()` key (`src/vfs/models/rows.py`). Chunks belonging to a single directory subtree `/teams/t01/**` or a user's home `/users/u0003/**` are scattered across the entire `id` space.
- Because visible chunk IDs are scattered, `visible_lexicon` (`src/vfs/storage/backends/database/lexical.py:402`) must materialize every visible chunk's `entry_id -> (chunk_id, dl)` via `vfs_lex_docs` and sum lengths across all visible chunks, and must check individual candidate chunk IDs against the visible entry set.
- On `small` (6,000 files), `search_hybrid_unscoped_gdrive_1000` runs in 153.8 ms SQLite / 187.0 ms Postgres (`search_lexical_only_gdrive_1000`: 113.6 ms / 144.6 ms). When the corpus grows 3.70× to `medium` (22,215 files), latency grows 1.69×–2.17× (`260.5 ms` SQLite / `340.1 ms` Postgres; `search_scoped_wide_gdrive_1000` visits 30,190 rows).
- `_vector_leg` (`src/vfs/storage/backends/database/search.py:593`) runs pgvector iterative HNSW scan (`hnsw.iterative_scan = relaxed_order`) or `sqlite-vec` KNN over the whole chunk table and post-filters against the caller's visibility predicate, visiting excessive hidden neighbors when the caller can see a small fraction of the 10,000,000-file corpus.

## The problem

At `AGENTS.md`'s reference deployment (10,000,000 files, 100,000,000 chunks, 1,000 callers), a caller who can read 1% of the corpus still owns ~1,000,000 visible chunks. Materializing or aggregating 1,000,000 `vfs_lex_docs` rows per `search` call cannot fit inside a sub-50 ms latency budget, and post-filtered HNSW scans degrade toward full-index traversal when selectivity falls below 1%.

## Decisions

1. **Assign dense path-ordered ordinals per full rebuild epoch (`vfs_lex_docs.lex_ordinal` and `vfs_lex_entry_ranges (epoch, path, ord_lo, ord_hi, chunk_count, total_dl)`).** During `build_lexical_epoch` (`src/vfs/storage/backends/database/lexical.py:142`), stream covered chunks in ascending `(entry.path, chunk.chunk_index)` order and emit compact prefix-sum range records per directory / entry so any path span `[path_lo, path_hi)` resolves to `(ord_lo, ord_hi, visible_chunk_count, visible_total_dl)` in `O(log N)` using two index seeks — zero scan of `vfs_lex_docs`.
2. **Decode and prune posting blocks against sorted ordinal intervals in Rust.** Extend `crates/vfs-core/src/lexical.rs` (`select_blocks` and `score`) to accept `visible_intervals: &[(i64, i64)]` (the caller's resolved ordinal intervals, plus individual IDs for post-rebuild delta epochs). Any 128-doc block whose `[first_ord, last_ord]` falls outside all visible intervals is skipped without fetching `vfs_lex_postings` blobs from the database.
3. **Preserve exact BM25 corpus statistics over the caller's visible set.** Compute visible `n_docs` and `avg_dl` by summing `(ord_hi - ord_lo + 1)` and prefix-summed `total_dl` across the caller's disjoint ordinal intervals (plus delta chunks), matching the current `visible_lexicon` score formula identically without touching `vfs_lex_docs`.
4. **Add an exact brute-force / narrow-scope vector bypass and filtered ANN strategy.** When the caller's total visible chunk count is below a declared threshold (e.g. `<= 4,000` chunks for narrow scopes or isolated users), evaluate exact cosine top-k via the existing Rust `crates/vfs-core/src/vectors.rs` kernel directly over the visible chunks rather than walking a 100M-row HNSW graph; above the threshold, keep pgvector `iterative_scan` with `max_scan_tuples` bounded and push the ordinal-interval filter `lex_ordinal BETWEEN lo AND hi` (or server-side span join) directly into the scan predicate.
5. **Keep delta epochs on insertion-order IDs until the daily rebuild folds them.** Delta epochs hold at most 15 minutes to 24 hours of changed chunks (~1,250–1,000,000 chunks); checking delta chunks via the existing `visible_span_entries` path keeps incremental `refresh` O(dirty) without renumbering the base epoch.

## Changed by the ruling of 2026-12-18

Every caller is scored under the whole live index's statistics, as ruled in [the statistics spec](../../2026-12-17-the-statistics-a-callers-search-is-scored-under-are-ruled-before-the-chunk-numbering-is-repaired/spec.md), whose "What was built" records the repair. Four parts of this spec are superseded by it.

- Decision 1: `vfs_lex_entry_ranges` holds `(epoch, entry_path, entry_id, ord_lo, ord_hi)`, one row a file for the base and for each delta epoch, with no chunk count, length or prefix sum; a span resolves to its first and last numbers by two seeks.
- Decision 3: no statistics are counted over the caller's visible set. A caller's `n_docs`, `avg_dl` and `df` are the system caller's; `lexical_stats` is sent only to the system caller and to a file system merging its mounts in the process.
- Decision 5: a delta epoch's files are reached by their path inside the caller's spans, through their rows in `vfs_lex_entry_ranges`, and a file moved since the base is reached by its new path through `vfs_lex_drift`; `visible_span_entries` is not read by search.
- Choice 1: taken as neither; entry-level rows without prefix sums, keyed by `(epoch, entry_path)`.

The full rebuild reads chunks joined to their entries in path order by keyset pages and holds no map of paths.

## Changed by the rulings of 2026-12-19

Four more parts are superseded; the statistics spec's decision 4 and its "What was built" record the repair.

- Decision 4: the exact vector bypass is removed. It ran only between a full rebuild and the first partial pass, and no benchmark search took it; [its spec](../../2026-12-18-the-exact-vector-path-serves-a-partial-caller-on-a-working-day/spec.md) records what would make it worth building. The `exact_vector_threshold` dialect field goes with it, and choice 2 with it.
- Decision 5: `vfs_lex_drift` is the one path-keyed record of every file whose base numbers are stale: moved in and moved out (old and new path), trashed, and posted by a partial pass under a new body. A span seeks the stale rows inside it once, cuts each one's base numbers out of the span's interval, and adds back the newest numbers of a file live there, so the seeks a span costs do not grow with the delta epochs.
- Decision 1: a span is one hull a grant, from the prefix up to the prefix with `0` for its trailing `/`, sought by two index seeks; on PostgreSQL both of the range table's keys cover `ord_lo` and `ord_hi`, so the seeks read no heap, and the full rebuild vacuums the table after it reclaims old epochs. The intervals are merged in the engine by a window over number order on both engines.
- The lexical leg's `legs["lexical"]["terms"]` names, for a caller other than the system, only the query terms some row it was sent holds.

A hull also holds the siblings that sort between a prefix and its subtree, such as `P.bak`; their files numbered at the rebuild are not cut, and enough strong matches among them truncate the caller's answer. That is [its own spec](../../2026-12-19-a-hidden-sibling-under-a-grants-hull-never-crowds-its-callers-answer/spec.md).

## Cost

- **Per verb call (search is <10% of 150,000 calls/day ≈ 15,000/day)**: `visible_lexicon` drops from `O(visible_chunks)` `vfs_lex_docs` rows to `O(spans * log N)` seeks on `vfs_lex_entry_ranges` (~1,000 spans -> 1 SQL statement reading `<= 2,000` boundary rows instead of 1,000,000 chunk rows); block fetches drop proportionally to visible selectivity.
- **Per full rebuild (once/day, 10,000,000 files)**: `build_lexical_epoch` scans chunks ordered by `(entry.path, chunk.chunk_index)` using an index join on `vfs_entries(path)` -> `vfs_chunks(entry_id, chunk_index)`, trading one ordered scan for eliminating per-query `vfs_lex_docs` aggregation across 15,000 daily searches.
- **Storage footprint**: one `BIGINT` ordinal per chunk (`~800 MB` at 100M chunks) plus prefix-sum metadata on `vfs_lex_entry_ranges` (`~400 MB` at 10M files).
- **Locks**: read-only `SELECT`s during `search`; rebuild builds into a new epoch without blocking concurrent searches.

## Left as it is

- BM25 formula (`k1=1.2`, `b=0.75`), tokenizer (`crates/vfs-core/src/lexical.rs`), RRF / linear fusion (`src/vfs/storage/ranking.py`), and hidden-row leak invariants stay unchanged.
- Overlay scoring of unindexed dirty chunks (`overlay_postings`) stays untouched.

## Tests

- Parity tests in `tests/storage/database/test_search.py` and `tests/test_native.py` proving interval-pruned Rust `select_blocks` + `score` produces scores and rankings identical to `PureLexicalBuilder` across multi-span callers, posture-narrowing holes, and mixed base + delta epochs.
- Operation-count test in `tests/storage/database/test_search.py` proving `visible_lexicon` visits `O(spans)` rows (constant as visible chunks grow 4× under a shared team directory).
- Security leak test on SQLite and Postgres verifying chunks inside a posture-narrowing (`none`) or sealed (`/tmp`) hole carved out of a shared directory (splitting one ordinal interval into two) are never scored and never alter `n_docs`, `avg_dl`, or IDF.

## Scope

In: `crates/vfs-core/src/lexical.rs`, `crates/vfs-core/src/python.rs`, `src/vfs/models/rows.py`, `src/vfs/storage/backends/database/lexical.py`, `src/vfs/storage/backends/database/search.py`, and search unit + Postgres conformance tests.

Out: `vfs_caller_spans` server-side materialization (`server-side-visible-set-and-grant-materialization.md`), HNSW index build strategy (`scalable-index-refresh-and-rebuild.md`), and reranker models.

## What the docs must say

Update the lexical search architecture notes and `search` docstrings to describe path-ordered epoch ordinals and interval-pruned block skipping.

## Not checked

- Sequential I/O cost on Postgres of scanning 100M `vfs_chunks` rows in `(entry.path, chunk.chunk_index)` order vs clustering `vfs_chunks` periodically during rebuild.
- Exact selectivity crossover point between Rust exact cosine scan and pgvector `iterative_scan` on 100M 64–1536d vectors.

## Choices to confirm

1. **Prefix-sum granularity (`entry`-level vs `directory`-level summary rows).** Recommended: per-entry `(epoch, path, ord_lo, ord_hi, prefix_chunks, prefix_dl)` indexed by `(epoch, path)`, because two `B-tree` seeks per open span `[lo, hi)` compute exact chunk count and total doc length by subtracting endpoint prefix sums with zero directory hierarchy maintenance.
2. **Exact-cosine vector bypass threshold (`4,000` visible chunks).** Recommended: make it a profile constant calibrated by measurement on SQLite (`sqlite-vec`) and Postgres (`pgvector` 0.8) during build.

## One line

Order full-rebuild lexical postings by `(entry.path, chunk_index)` with prefix-summed range metadata so rights-filtered BM25 and vector searches resolve visible statistics and prune blocks in `O(spans * log N)` rather than scanning visible chunks.
