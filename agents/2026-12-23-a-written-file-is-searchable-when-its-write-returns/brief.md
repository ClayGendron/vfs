# The brief every study received

Written on 2026-12-23 against `dev` at `87160619`. It states the request, the facts of the tree the studies start from, a strawman design to attack, and the rules every study follows. Each study adds its own questions.

## The request

Stated on 2026-12-23: a file written to vfs is searchable as soon as its write returns, with no wait for `refresh` or `rebuild`. The driving case is file upload: an uploaded file is found by `grep` and by `search` (BM25 and vector) at once. The write path derives what the indexes need (trigrams, BM25 terms, chunks, and vectors where an embedder is configured) and stores it in the database with the write. The stored form need not be compact. `refresh` then becomes a compaction of what writes already stored, and `rebuild` a compaction of every refresh and every write since. A write that carries many files (a threshold to be found: 100, 1,000, or another figure) writes its index rows in the compacted form directly, as a refresh of its own files. Added write latency is accepted. Expected cadences: a refresh every 1 to 10 minutes, a rebuild every 1 to 4 hours. Edits of one file many times, and edits while a refresh or a rebuild runs, must stay correct. The deliverable is research: prior art, table shapes, measured spikes, and a recommended design. No source under `src/` or `tests/` is edited.

## What the tree does today, checked at `87160619`

- A content write resets `chunked`, `encoded` and `indexable` on the entry row and touches no index table (`src/vfs/storage/backends/database/writes.py`, `_material_values`). The dirty set is `NOT encoded`, served by `ix_vfs_entries_index_pending`.
- `rebuild` (`maintenance.py`, `indexing.py`) holds a heartbeat lease on `vfs_index_state`, renders binaries, chunks dirty entries in slices, builds trigram postings (`vfs_grams_posting_list`, one row per `(epoch, gram_key)` holding a delta-varint blob of entry row ids) and the BM25 index (`vfs_lex_docs`, `vfs_lex_postings`, `vfs_lex_df`, `vfs_lex_stats`, keyed by epoch, over chunk ids) under a fresh epoch, publishes by flipping `encoded` on the covered `(entry, version)` pairs and compare-and-setting `current_gram_epoch`, then reclaims older epochs, then embeds chunks whose `embedding` is NULL.
- `refresh` builds a delta epoch (`gram_epochs.base_epoch` names its base) over the dirty entries no live segment holds and publishes it under the same lease. The live set is the base and its published deltas (`indexing.py`, `live_set`).
- Readers partition on `encoded`. `grep` (`grep.py`) nominates candidates from the posting blobs through the Rust kernel and verifies each against its live body; the `NOT encoded` rows are the scan tier, matched body by body, capped by `SCAN_TIER_BUDGET = 25_000` (`src/vfs/ops.py`). `search` (`search.py`) scores `NOT encoded` rows as an overlay: bodies fetched, tokenized and scored at query time with the epoch's statistics. The vector leg reads `vfs_chunks.embedding`, so an entry with no chunk rows is invisible to it until a pass chunks and embeds it.
- The Rust engine (`crates/vfs-core`, fronted by `src/vfs/native.py`) owns chunking, gram extraction, posting encode and decode, tokenizing and BM25 scoring.
- The earlier study of incremental refresh is `context/research/2026-10-31-incremental-index-refresh-measured-and-the-delta-segment-recommendation.md`, with its studies under `context/research/studies/2026-10-31-incremental-index-refresh/`. Its constraint that a write's cost must not grow is lifted by this request.

## The strawman to attack

This is a starting point, not a conclusion. A study that finds it wrong says so and proposes better.

1. A *fresh tier*: tables the write path fills in the write's own transaction. For grams, rows `(gram_key, entry row id)`. For BM25, rows `(term, chunk_id, tf)` and `(chunk_id, entry_id, dl)`. Chunk rows are written by the write as well.
2. An entry is in exactly one place a reader can find it: a live segment (`encoded`), the fresh tier, or the scan side (the correctness floor for what neither holds).
3. `refresh` folds the fresh tier into a delta epoch and removes what it folded. `rebuild` folds everything into one base.
4. A write of N files or more builds a delta epoch of its own files in place of fresh-tier rows.
5. Vectors are produced on the write or directly after it, and a provider failure never fails the write.

## Rules for every study

- Read `AGENTS.md` first, above all "Production posture", "The reference deployment" and "Per lock". Every idea is costed at the reference deployment: name the multiplier, then multiply.
- Both engines count. SQLite has one writer; Postgres is production. A finding measured on one engine says which, and says what is expected on the other and why.
- No file under `src/`, `tests/`, `crates/` or `documentation/` is edited. No git command that changes the tree, the index or a branch is run. Nothing is committed or pushed.
- Python runs as `uv run python ...` from `/home/user/vfs`. `uv sync` is not run: the environment is built and a bare sync strips the database drivers. The whole test suite is not run.
- Every shell command carries a timeout of about twice its estimate. A timeout that fires is diagnosed, not raised.
- A Postgres 19 server with pgvector listens on `localhost:15419` (user `vfs`, password `vfs`, database `vfs`). Its data directory is in memory. A study that needs Postgres creates a database of its own named `spike_<study number>`, keeps it under about 1.5 GB, and drops it at the end. The async URL form is `postgresql+asyncpg://vfs:vfs@localhost:15419/<database>`. The database `vfs` itself is left alone.
- The machine has 4 cores and 15 GB of memory and other studies run beside this one. Measurements count work first (statements, rows, bytes, WAL bytes, calls) and report seconds second, as indicative.
- A reference repository is cloned shallow as a sibling of the checkout (`/home/user/<name>`), its licence is checked at once and recorded with the commit read, and nothing is copied from it. Only hosts such as `github.com` are reachable; a page that cannot be fetched is said to be unread, never paraphrased from memory as if read.
- Spike code goes in `agents/2026-12-23-a-written-file-is-searchable-when-its-write-returns/spikes/<study number>-<name>/`, with a short `README.md` saying how to run it. A subdirectory holds at most 16 children. Large generated data stays in the session scratch directory, never in the repository.
- The study itself is one Markdown file at `agents/2026-12-23-a-written-file-is-searchable-when-its-write-returns/studies/<study number>-<name>.md`. Voice: objective and impersonal, no person's name, no "I", "we" or "you", nothing about who did what. One line per paragraph, short sentences, each term defined at first use. Every claim is marked READ (with `path:line`), EXECUTED (with the script that ran it) or INFERRED. What was not run or read is listed at the end under "Not checked".
- The study ends with a recommendation and the strongest argument against it.
