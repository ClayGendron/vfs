# Every system studied keeps its fresh tier as one record per document or one small segment per transaction, and none keeps one table row per posting

This study asks how other systems make a document searchable when its write commits while keeping a compact main index. It read eighteen reference clones at the commits listed below. It also read the earlier vfs memos that ruled on the same question. No experiment was run for it.

READ means read in a file, cited by path and line in the named clone. INFERRED means reasoning from what was read. EXECUTED appears only where an earlier vfs study is quoted for a result it executed. Line numbers in the clones are for the commits in the first table.

## 1. The answer

- **Durable fresh tiers are document-ordered or already compact.** Three hold one record per document: the Postgres GIN pending list, the pg_textsearch memtable and the VectorChord-bm25 tape. Others write one small compact segment per transaction or refresh: SQLite FTS5, Manticore, and Lucene on reopen. Vespa and Milvus keep term-ordered structures, but in memory. No system read stores one durable table row per (term, document) pair, which is what the strawman proposes.
- **The bulk path has direct precedents.** ParadeDB switches at 1,000 rows in one statement. pg_textsearch switches at 100,000 terms in one transaction. "Over 100 files" is below both; "over 1,000 files" is in their range.
- **Nobody updates a shared totals row per document on a multi-writer engine.** Statistics are summed when the query runs.
- **vfs is already immediate for part of this.** Grep and the lexical leg read unindexed live bodies today, up to 25,000 rows. The gaps are the vector leg, the rows past that budget, and the cost of re-reading and re-tokenizing bodies on every call. A fresh tier must be judged against that baseline.

## 2. Terms

- **Main index:** the large compact structure. In vfs, the base epoch.
- **Fresh tier:** where a new document is findable before it reaches the main index.
- **Posting:** one (term, document) pair. A trigram, three consecutive characters, is a term here.
- **Inverted order:** postings grouped by term. **Forward order:** all of one document's terms kept together.
- **Segment:** a small, complete, read-only inverted index. A vfs delta epoch is one.
- **Fold:** moving fresh documents into a compact segment. **Merge:** combining segments.
- **Tombstone:** a mark that an indexed document is dead.
- **N, avgdl, df:** the BM25 ranking statistics: document count, mean document length, and documents holding a term.
- **Overlay:** the live-body scan of `NOT encoded` rows that vfs runs today.

## 3. Sources, commits and licences

All clones are shallow siblings of the checkout, read only. No code was copied. READ, from each clone's log and licence file.

| Clone | Commit, date | Licence |
|---|---|---|
| sqlite | 27b37bc, 2026-12-23 | public domain |
| postgres | 0035d01, 2026-12-23 | PostgreSQL |
| pg_textsearch | 794a198, 2026-12-22 | PostgreSQL |
| paradedb | 1757e2b, 2026-12-22 | AGPL-3.0 |
| VectorChord-bm25 | 14fc2a3, 2026-04-28 | AGPL-3.0 or ELv2 |
| pgvector | 097668d, 2026-12-22 | PostgreSQL |
| sqlite-vec | 04d28bd, 2026-05-17 | MIT or Apache-2.0 |
| tantivy | 472077a, 2026-12-23 | MIT |
| lucene | 022ac71, 2026-12-23 | Apache-2.0 |
| elasticsearch (partial checkout) | 6521233a, 2026-12-23 | AGPL-3.0, SSPL or ELv2 |
| manticoresearch | 57321f8, 2026-12-23 | GPL-3.0 |
| vespa (partial checkout) | c8ddfca, 2026-12-23 | Apache-2.0 |
| lance | fa62d02, 2026-12-23 | Apache-2.0 |
| lancedb | f9f6e75, 2026-12-23 | Apache-2.0 |
| milvus (partial checkout) | 0bd38e8, 2026-12-23 | Apache-2.0 |
| qdrant | 59dc45d, 2026-12-21 | Apache-2.0 |
| zoekt | 5405482, 2026-12-21 | Apache-2.0 |
| sourcegraph-public-snapshot (`sgp`, partial checkout) | c864f15, 2024-08-22 | Sourcegraph Enterprise; production use needs a subscription |

## 4. The comparison

Each cell is READ unless marked. The evidence with line numbers is in section 5.

### 4.1 Questions 1 to 4: write, form, read, trigger

| System | 1. Synchronous work | 2. Form of the fresh tier | 3. Read | 4. Trigger, and who pays |
|---|---|---|---|---|
| SQLite FTS5 | tokenize, hash, write segment by commit | one compact segment per transaction, or per 1 MiB of hash | every segment | automerge at 4, crisis merge at 16; the committing writer |
| Postgres GIN | extract all keys, append | durable list, one document's keys together, unsorted | whole list first, then main index | 4 MB list; the crossing writer, or vacuum |
| pg_textsearch | tokenize, append one term vector | durable pages, one record per document | memtable plus all segments | 64 pages or 100,000 terms in a transaction; the writer |
| ParadeDB | append the row's address only | durable list of row addresses | index the rows from the heap, cached | 1,000 rows; 1 s idle sweep; background, foreground as backstop |
| VectorChord-bm25 | append one term vector | durable tape, one record per document | whole tape | vacuum only; no size trigger |
| pgvector HNSW | insert into the graph | none | one graph | none |
| sqlite-vec | write the vector into a chunk | none | brute-force scan | none |
| Lucene, tantivy | tokenize into memory | memory, invisible until reopen (Lucene) or commit and reload (tantivy) | sum over segments | Lucene 16 MB, stall past twice that |
| Elasticsearch | index plus durable log | Lucene memory | after a refresh, 1 s | refresh timer, `refresh=true`, merges in background |
| Manticore RT | tokenize, build a memory segment | one memory segment per transaction plus log | every segment | 128 MB chunk; writer waits at 32 segments |
| Vespa | log, then update memory index | mutable in-memory inverted index | one source per document | 1 GB per component; background |
| Lance and LanceDB | write the data fragment | none; unindexed fragments | index plus exact scan of the rest | the caller runs `optimize` |
| Milvus | log, growing segment | memory with an interim index | growing plus sealed | sealed at 12% of 1,024 MB, or idle 600 s |
| Qdrant | log, appendable segment | plain segment | brute force over unindexed part | 10,000 KB; background |
| zoekt with searcher | none | none; Git is the source of truth | index minus changed paths, plus scan of changed paths | reindex job |

### 4.2 Questions 5 to 8: delete, statistics, bulk, races

| System | 5. Old version made invisible | 6. BM25 statistics | 7. Bulk path | 8. Write during a merge |
|---|---|---|---|---|
| SQLite FTS5 | delete markers, or tombstones | one totals record rewritten per transaction | none; same path | cannot happen, one writer |
| Postgres GIN | heap row visibility | none | drop, load, recreate, by hand | tail remembered; later entries stay listed |
| pg_textsearch | heap row visibility | summed at query time | 100,000 terms spill at commit; index build writes segments | writers wait on a gate during a spill |
| ParadeDB | heap row visibility | summed over segments | row 1,001 of a statement starts a real segment | segment frozen, new one opened |
| VectorChord-bm25 | heap row visibility | frozen in the sealed segment | index build | lock during the rebuild |
| pgvector HNSW | heap row visibility | none | load first, index after | shared lock |
| sqlite-vec | validity bit | none | none | one writer |
| Lucene, tantivy | live-document bitmap | summed over segments | Lucene `addIndexes` takes built segments | deletes re-applied before publish |
| Elasticsearch | version map, Lucene delete | from Lucene | larger refresh interval | from Lucene |
| Manticore RT | dead-row map | dead documents counted until merge | plain index attached | kills tracked during a save |
| Vespa | per-document source pointer | length data from newest source | none read | goes to a new memory index |
| Lance and LanceDB | stale index rows masked | flat arm extends the indexed totals | build after load | next `optimize` |
| Milvus | delete log | live aggregate per growing segment | none read | goes to another segment |
| Qdrant | deleted flag, proxy segment | not studied | none read | goes to a temporary write segment |
| zoekt with searcher | path left out of the index query | not studied | full reindex | up to five retries |

## 5. The systems

### 5.1 SQLite FTS5

READ. The writer tokenizes inside its transaction and adds postings to a hash in memory. The hash becomes a new level-0 segment at sync (`ext/fts5/fts5_main.c:2184-2194`, `ext/fts5/fts5_index.c:5887-6105`). It is also written when row ids stop ascending or the hash passes 1 MiB (`fts5_index.c:7094-7100`, `fts5_config.c:23`). The stored form is never one row per posting.

READ. The committing writer pays for merging inside its own transaction (`fts5_index.c:6101-6102`). Automerge starts at 4 segments on a level and works in units of 64 pages (`fts5_config.c:20`, `fts5_index.c:47`). At 16 segments a crisis merge blocks and can cascade (`fts5_config.c:22`, `fts5_index.c:5161-5177`).

READ. One "averages" record holds the row count and token totals. It is rewritten once per transaction (`fts5_storage.c:664-700`). INFERRED: this is exact, and safe only because SQLite has one writer. On Postgres it is the hot row AGENTS.md rejects, at about 30 updates a second by day and 50 at night.

READ. An ordinary delete re-tokenizes the old row and writes markers (`fts5_storage.c:526-628`). The contentless mode writes tombstones instead (`fts5_storage.c:715-760`) and merges a segment at 10% dead (`fts5_config.c:25`). The trigram tokenizer uses the same machinery (`fts5_tokenize.c:1344-1416`).

### 5.2 Postgres GIN with fastupdate

READ. The writer extracts every key of the row and appends them together to a pending list (`src/backend/access/gin/gininsert.c:901-913`, `ginfast.c:210-217`). The list is therefore grouped by document, not by key. Each insert briefly locks one metadata page (`ginfast.c:289-309`).

READ. A search scans the whole list first, then the main index (`ginget.c:1831-1957`). The order matters. List-first can see an entry twice, which a bitmap tolerates. Index-first could miss an entry moved between the two reads. The planner charges the whole list as start-up cost (`src/backend/utils/adt/selfuncs.c:8734-8747`).

READ. `gin_pending_list_limit` is 4,096 kB (`src/backend/utils/misc/guc_parameters.dat:1213-1220`). The writer that crosses it cleans up in the foreground (`ginfast.c:448-471`). It gives up at once if another cleaner is running (`ginfast.c:820-829`). The manual warns that a large list slows searches "significantly" and that the crossing update is "much slower" (`doc/src/sgml/gin.sgml:527-537`).

READ. Cleanup remembers the tail at its start, so it ends even while inserts continue (`ginfast.c:845-890`). It adds postings to the main index first and unlinks list pages after (`ginfast.c:922-975`). A crash in between repeats work and loses nothing.

### 5.3 pg_textsearch

READ. This is the closest precedent: BM25 with a durable fresh tier in ordinary Postgres pages. Each insert appends one record holding the row address, the document length and the full term vector (`src/memtable/log.c:1043-1177`, `src/memtable/log.h:60-85`). A reader rebuilds per-term postings from the records. The present form arrived in release 1.3.0, with a shared-memory cache that can be discarded (`README.md:750`).

READ. Two thresholds spill the memtable to a segment. One is 64 pages of 8 KiB, about 512 KiB (`src/constants.h:117-123`). The other is **100,000 terms added in one transaction, spilled just before commit** (`src/constants.h:101`, `src/index/state.c:1373-1428`). A separate lower bound avoids tiny segments at vacuum (`src/constants.h:125-130`).

READ. N and total length are the segment totals plus the memtable totals. df is summed at query time (`src/scoring/bm25.c:54-81`, `:554-632`). The totals row changes at a spill or merge, not per document.

READ. Eight segments on a level start a compaction, and segments at least 50% dead are rewritten (`README.md:472`, `:524`). The build phase of a spill blocks writers but not readers (`ARCHITECTURE.md:416-436`). The README calls its compaction reader non-blocking, "not foreground-writer non-blocking" (`README.md:477`).

### 5.4 ParadeDB pg_search

READ. A "mutable segment" holds row addresses only. Nothing is tokenized on write. Each query indexes those rows from the heap. INFERRED: this is the design vfs has now.

READ. ParadeDB later added a 64 MB shared cache for that work, naming issues where many queries repeated it (`storage/src/postgres/storage/mutable_cache/mod.rs:18-46`). INFERRED: repeated query-time work was a real cost there, and moving it to the write is one answer. Caching it is the other.

READ. `mutable_segment_rows` is 1,000 by default and 10,000 at most (`storage/src/postgres/options.rs:74-75`). **A statement buffers up to 1,000 rows. On the next row it switches to writing a real segment directly**, on the assumption that more rows are coming (`index_write/src/postgres/insert.rs:323-355`). The first 1,000 still go to the mutable segment. The count is not known in advance there; in vfs it is.

READ. A background worker flushes idle mutable segments every second (`index_write/src/postgres/mutable_sweep.rs`, `docs/operate/performance-tuning/writes.mdx:51-52`). With no free worker, a writer merges in the foreground once more than two mutable segments are eligible (`index_write/src/postgres/merge.rs:313-336`).

### 5.5 VectorChord-bm25, the warning case

READ. An insert appends one term vector to a tape (`crates/bm25/src/insert.rs:22-79`), and every query scans the whole tape (`crates/bm25/src/search.rs:97-155`). Only vacuum folds it (`src/index/bm25/am/am_vacuumcleanup.rs:39`). There is no size limit.

READ. N, avgdl and df come only from the sealed segment (`crates/bm25/src/search.rs:46-75`). A term that exists only in fresh documents scores zero until vacuum. INFERRED: for an upload feature this is the worst case, because an uploaded file's rare words are what a person searches for. vfs already avoids it by counting df in the overlay.

### 5.6 pgvector and sqlite-vec

READ. A pgvector HNSW insert searches the graph and links the row in the same transaction, with `ef_construction` 64 and `m` 16 (`src/hnsw.h:65-71`). It takes a shared update lock, and an exclusive one only when the entry point may change (`src/hnswinsert.c:772-805`). There is no fresh tier. Its README advises building the index after the first load (`README.md:321`).

READ. sqlite-vec scans fixed chunks with a validity bitmap (`sqlite-vec.c:4675-4677`). INFERRED: on both engines a vector is searchable when its row commits. The vector gap in vfs is the time to obtain the embedding, not the index.

### 5.7 Lucene, Elasticsearch and tantivy

READ. Lucene buffers in memory, 16 MB by default (`lucene/core/src/java/org/apache/lucene/index/IndexWriterConfig.java:75-83`). Buffered documents are not searchable until a reader reopen flushes them (`IndexWriter.java:476-600`). Writers stall when memory passes twice the buffer (`DocumentsWriterFlushControl.java:114-119`). `addIndexes` accepts already built segments (`IndexWriter.java:3071-3102`).

READ. Elasticsearch refreshes each second, or five seconds in serverless (`server/src/main/java/org/elasticsearch/index/IndexSettings.java:332-345`). `refresh=true` gives read-after-write, and its page warns that it creates tiny segments whose cost is paid at index, search and merge time (`docs/reference/elasticsearch/rest-apis/refresh-parameter.md`). The page also offers `wait_for`, which delays the reply until the next refresh.

READ. tantivy documents are searchable after a commit and a reader reload (`README.md:144`). Both libraries re-apply deletes that arrived during a merge before publishing it (Lucene `IndexWriter.java:4505-4551`; tantivy `src/indexer/segment_updater.rs:654-683`). That is the job of the `(entry, version)` guard in vfs.

### 5.8 Manticore real-time tables

READ. Each transaction builds one memory segment, searchable when the insert returns (`manual/english/Securing_and_compacting_a_table/RT_table_structure.md`). At 32 segments the writer waits (`src/sphinxrt.cpp:89`, `:4307-4314`). The memory limit is 128 MB. An idle flush is skipped below 8,192 documents (`manual/english/Creating_a_table/Local_tables/Plain_and_real-time_table_settings.md:61`, `:663-669`). The manual recommends inserts of hundreds or thousands of documents.

READ. Replacing a document kills the old row and then adds the new one, and a comment says this is not atomic (`src/sphinxrt.cpp:4324-4327`). INFERRED: vfs gets this free from one SQL transaction.

### 5.9 Vespa

READ. A mutable in-memory index is visible on commit, with a default visibility delay of zero (`configdefinitions/src/vespa/proton.def:290-291`). A selector records, for each document, which index owns it (`searchcore/src/vespa/searchcorespi/index/indexmaintainer.cpp:1036-1070`). At a flush a new memory index takes the writes while the old one is written out (`indexmaintainer.cpp:363-405`). Flush is at 1 GB per component (`proton.def:54-74`).

INFERRED: the selector is the strawman's "an entry is in exactly one place". The swap of active index is the clean answer to a write during a fold.

### 5.10 Lance, Milvus and Qdrant

READ. Lance does not index on append. A query joins the index with an exact scan of unindexed fragments, and `fast_search` skips the scan (`docs/src/guide/indexing.md:136-161`). The scan arm adds its documents to the indexed totals and shares one scorer with the index arm (`rust/lance/src/io/exec/fts/corpus.rs:55-58`). It warns at 1 GiB scanned (`rust/lance-index/src/scalar/inverted/index/flat_search.rs:252`). LanceDB advises `optimize` after 100,000 records or 20 operations (`python/python/lancedb/table.py:6138-6143`).

READ. Milvus searches growing segments and builds an interim index as rows arrive (`configs/milvus.yaml:726-745`). It seals at 12% of 1,024 MB (`:937-949`) or after 600 idle seconds (`:954-955`). Its design document keeps BM25 statistics as a sealed baseline plus live counts per growing segment, fixed for one query (`docs/design-docs/design_docs/qviews/snview/idf_oracle_runtime.md`).

READ. Qdrant scans an appendable segment until 10,000 KB (`config/config.yaml:225-230`). During optimization a proxy wraps the old segment and new writes go to a temporary one (`lib/shard/src/proxy_segment/mod.rs:23-37`).

### 5.11 zoekt with Sourcegraph's searcher

READ. The searcher compares the indexed commit with the requested one. It removes changed paths from the index query and scans only those files (`sgp/cmd/searcher/internal/search/hybrid.go:37-175`). If the index moves during the search it retries, then falls back to a full unindexed search (`hybrid.go:175-200`). INFERRED: this is the scan side of vfs, with the same redrive.

## 6. Patterns and failure modes

### 6.1 Common patterns

1. **The derivation is done once, on write, and stored per document.** GIN and pg_textsearch do this. INFERRED: it supports the request's central idea. Tokenize once on write, not on every query.
2. **A fresh tier is bounded by size as well as time.** VectorChord is the exception and the warning.
3. **Folding fixes its input set first, publishes second and removes last.**
4. **Each document has one owner at a time.** Heap visibility, a source selector or a dead-row map enforces it.
5. **Statistics are sums taken at query time.**

### 6.2 Known failure modes

| Failure | Seen in | Consequence for vfs (INFERRED) |
|---|---|---|
| Fresh tier grows until reads are slow | GIN manual; VectorChord | needs a size bound, not only a cadence |
| One unlucky writer pays for the fold | GIN, FTS5, pg_textsearch | no fold inside a single-file write |
| Writers stall when the tier is full | Lucene, Manticore | past the bound, rows fall to the scan side; never a stall |
| Many tiny segments | Elasticsearch `refresh=true`; pg_textsearch and Manticore lower bounds | no epoch per small write |
| Dead rows distort statistics | pg_textsearch, Manticore | already accepted as ghosts until rebuild |
| New terms score zero | VectorChord | df must include the fresh tier |
| Queries repeat the same derivation | ParadeDB | the cost vfs pays now |
| Merge backlog | Elasticsearch throttling, ParadeDB backpressure | bulk epochs need a cap or a cheap merge |

### 6.3 Numbers

| Purpose | Value | Source |
|---|---|---|
| Fresh tier limit | 512 KiB | pg_textsearch |
| Fresh tier limit | 1 MiB of hash | FTS5 |
| Fresh tier limit | 1,000 rows | ParadeDB |
| Fresh tier limit | 4 MB | GIN |
| Fresh tier limit | 10 MB | Qdrant |
| Fresh tier limit | 16 MB | Lucene |
| Fresh tier limit | 128 MB; about 123 MB | Manticore; Milvus |
| Fresh tier limit | 1 GB | Vespa |
| Advice to fold | 100,000 rows or 20 operations | LanceDB |
| Bulk switch | 1,000 rows in a statement | ParadeDB |
| Bulk switch | 100,000 terms in a transaction | pg_textsearch |
| Smallest worthwhile flush | 8,192 documents | Manticore |
| Merge fan-in | 4 and 16; 8; 8 | FTS5; pg_textsearch; tantivy |
| Dead share that forces a rewrite | 10%; 20%; 50% | FTS5; Qdrant; pg_textsearch |

INFERRED: 100,000 terms is roughly 100 to 400 files of 4 KB, if such a file holds 250 to 1,000 terms. The two bulk precedents therefore bracket about 100 to 1,000 files.

## 7. The baseline vfs must beat

READ. Grep verifies unindexed rows against live bodies, and search tokenizes and scores them, both up to `SCAN_TIER_BUDGET` of 25,000 rows (`src/vfs/ops.py:418`, `src/vfs/storage/backends/database/search.py:425-463`). A file written alone is already findable by grep and by words when its write returns.

EXECUTED in an earlier study on Postgres: grep costs about 65 µs per unindexed row, of which 56 to 58 µs is body transfer (`context/research/2026-11-09-the-dirty-row-budgets-of-grep-and-glean.md`, section 3). The kernel spike in the same folder projected about 110 µs per row for search on Postgres. That was a projection, not a measurement there.

INFERRED, by the partial-pass multiplier:

| Unindexed files | Grep, 65 µs a row | Search, 110 µs a row |
|---|---|---|
| 2,500, the high daytime pass | 0.16 s | 0.28 s |
| 25,000, the budget | 1.6 s | 2.8 s |

INFERRED: the night is worse. One hundred batches of 10,000 files in six hours is about 42,000 files per 15 minutes. That is past the budget, so files are left out of answers. Past the budget the rows dropped are those whose paths sort last. **The bulk path closes this gap; the per-file fresh tier does not.**

## 8. The strawman, point by point

### 8.1 Point 1: one row per gram and one per (term, chunk)

**Contradicted on shape, supported on timing.** Every durable forward tier read stores a document's terms together. INFERRED costs, by the per-file-write multiplier, assuming about 1,000 distinct trigrams in a 4 KB file:

| Shape | Rows per file | Rows a day at 1,050,000 writes |
|---|---|---|
| One row per gram | about 1,000 | about 1 billion inserted, then as many deleted |
| One gram blob per entry | 1 | about 1 million |
| One term blob per chunk, 10 chunks a file | 10 | about 10 million |

INFERRED: with bulk writes sent to the compact path, the first row falls to 50 to 100 million inserts a day, and as many deletes. An earlier vfs draft already found deleting index rows at that scale harmful (`agents/2026-11-21-an-old-index-epoch-is-dropped-as-a-table/spec.md`).

The shape that fits the precedents is one row per entry version holding its sorted distinct grams as a blob, and one row per chunk holding its terms, counts and length as a blob. A kernel in the Rust crate reads them. The cost is that a reader visits every fresh row, as in GIN.

### 8.2 Point 2: an entry is in exactly one place

**Supported.** pg_textsearch keeps each live row in at most one segment, and Vespa keeps a selector. Two details carry over. The owner must be an (entry, version) pair. A reader must see the move atomically: a Postgres snapshot gives this, and elsewhere GIN's fresh-first order or the existing generation check does.

### 8.3 Point 3: refresh folds the tier and rebuild folds everything

**Supported.** The safe order is GIN's: fix the input set, build, publish, remove. Only the exact (entry, version) rows that were folded are removed. A file edited during the fold keeps its new fresh row. The existing guarded flip already has this shape.

A refresh that reads stored grams and terms does less work, as the request expects. INFERRED: the saving is bounded, because an earlier study measured a delta over 2,000 documents at 0.15 s when built from bodies, on a synthetic corpus outside the vfs verbs and without chunking (`context/research/2026-10-31-incremental-index-refresh-measured-and-the-delta-segment-recommendation.md`). A simpler refresh is not by itself a reason for the change.

### 8.4 Point 4: a large write builds its own delta epoch

**Supported, with three conditions.** First, measure work and not only files: pg_textsearch counts terms. Second, build outside the write's locks, since pg_textsearch blocks writers during a spill and AGENTS.md rejects that. Third, bound the number of epochs. INFERRED: one hundred nightly batches make one hundred deltas before the daily rebuild, and an earlier study found bytes and rows per query grow linearly with the delta count. Either refresh merges bulk deltas or several batches share one.

A bulk epoch also needs the shared pointer row at publish. One publish per batch is about 100 a night and is harmless. One publish per file would be the hot row.

### 8.5 Point 5: vectors on or just after the write

**No precedent for the hard part.** pgvector, Milvus, Qdrant and Lance make a vector searchable on or near its insert, but the caller supplies the vector. None was seen calling an external provider inside the write. Embedding after the commit, with failure leaving the chunk pending, is a vfs decision and not a borrowed one. AGENTS.md also rules out holding a write transaction open for a provider call.

## 9. Earlier vfs rulings this request would reverse

| Ruling | Stated reason | Effect |
|---|---|---|
| Chunking stays off the write path (`context/research/2026-08-25-semantic-chunking-write-vs-reindex.md`) | about double the latency of a 26 KB edit; a 10,000-file batch went from 1.92 s to 22.78 s of work; large files block the event loop | **Reversed** if chunk rows are written with the file. Its measurements must be repeated on the present chunker |
| No write-time term buffer yet (`context/research/studies/2026-08-26-glean/lexical-leg.md:147`, `:226`) | puts a tokenizer on the write path the bulk contract measures, and the overlay covers the agent case | **Reversed**, though it named a pending term table a "legitimate future fork" |
| No memtable, tombstone or segment compaction (`context/research/2026-08-26-bm25-storage-design.md`) | the epoch rebuild is the alternative | **Partly reversed.** Refresh deltas already moved from it |
| Postings are written in batches only (`context/research/2026-07-14-database-storage-posting-storage.md`) | per-row insertion is the anti-pattern GIN's pending list exists to avoid | **Reversed by per-posting rows; kept by one blob per document** |
| No flat pending table (`context/research/2026-10-31-incremental-index-refresh-measured-and-the-delta-segment-recommendation.md`, option B) | the write path must not change, and GIN's cleanup is the same as a delta fold | **Reversed**, because the write-path constraint is what the request lifts |
| A refresh adds no statement to a write (`context/specifications/archive/2026-10-31-refresh-the-incremental-index-verb.md`, line 35 and criterion 2) | the write never touches the index | **Reversed.** Criterion 2 as worded still holds, since it compares counts with and without live deltas |
| Storage owns no background work (`context/research/2026-07-17-write-path-prior-art-and-scaling.md:110`) | a recorded ruling; maintenance stays inside verbs | **Not reversed, but it binds.** ParadeDB's one-second sweep and Elasticsearch's timer are not available; the size trigger must be a caller's `refresh` |

## 10. Which designs fit vfs

| Design | Fit | Reason (INFERRED) |
|---|---|---|
| One record per document in the write's transaction (GIN, pg_textsearch) | **Best for small writes** | ordinary rows on both engines, no shared row, readers do not wait |
| Compact segment per large write (ParadeDB, pg_textsearch) | **Best for bulk** | reuses delta epochs |
| Compact segment per small write (FTS5, Manticore) | Poor | 50,000 to 100,000 publishes a day through one row, and as many live epochs between folds |
| Row addresses only (ParadeDB, Lance) | Today's design | simple, but bodies are fetched and tokenized on every call |
| Memory index (Lucene, Vespa, Milvus) | Does not fit | several processes share one database, and state would not be shared or durable |
| Totals row per write (FTS5) | Does not fit Postgres | hot row |

## 11. Recommendation

1. Keep small writes in a **forward fresh tier**: one gram blob per entry version and one term blob per chunk, in the write's transaction.
2. Send large writes **straight to a delta epoch**. Start at 1,000 files, with a second trigger on total text size, and set both by measurement. Do not start at 100 files.
3. **Sum statistics at query time.** Write no totals row on a small write.
4. **Bound the tier by size and never stall a writer.** Past the bound, a row uses the scan side, which stays as the correctness floor.
5. **Fold in GIN's order**, removing only the (entry, version) rows that were folded.
6. **Embed after the commit.**
7. If only one part is built, build the bulk path first. It closes the one gap where text files are missing from answers today.

### The strongest argument against it

The small-write tier may not earn its place. A single written file is already found by grep and by words when its write returns. At the daytime pass the overlay costs an estimated 0.16 to 0.28 s a call. The fresh tier removes part of that and adds work to every write, two tables, and a new consistency rule. Its reads are still linear in the fresh set, just as the overlay's are.

A smaller change could meet the stated goal: the bulk path, embedding soon after the write, and a one-minute refresh cadence, which holds the daytime overlay to about 170 files or fewer. The fresh tier should be built only if the measured saving per call, across about 40,000 grep and search calls a day, outweighs its cost on 50,000 to 100,000 organic writes. The 40,000 is an assumption, about a quarter of the 150,000 daily calls. Grep gains least: it must fetch bodies to verify candidates, so grams save only the bodies they rule out.

## 12. Not checked

- **turbopuffer: unread.** Its site was refused by the network proxy, and nothing about it is stated here.
- **Meilisearch and Typesense: unread.** Neither was cloned.
- Nothing was measured for this study. All vfs timings come from earlier studies on another machine.
- The trigram count per file and terms per file are assumptions. The distribution spikes in this work directory should replace them.
- pg_trgm's own source was not opened in depth; only the GIN machinery under it was.
- Milvus was read through its configuration and a design document, not its search code.
- Lance's experimental write-ahead tier was read only as a format page.
- Elasticsearch's request layer, and Qdrant's and zoekt's ranking statistics, were not read.
- Only decisions and cited lines of the archived refresh spec were read, not its whole text.
- No system's published limits were tested under load.
