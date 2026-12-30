# How others rank by BM25, and how the recommended shape compares

This belongs to `memo.md`, which recommends the shape called ranges. It puts that shape beside the engines others use for the same job, with Databricks Lakebase as the main comparison.

Claims are marked as in the memo. EXECUTED means a probe ran it and its output is saved in `probes/13-other-engines-on-the-same-corpora`. READ means it was read in source, documentation or a search result. INFERRED means it was worked out from the other two. A mark covers the paragraph or table it stands in.

## The answer

1. **For a caller who reads everything, ParadeDB and pg_textsearch are faster in every search that was run.** Three words that each stand in one chunk in ten, `k` = 1,000, 100,000,000 chunks, one core: the ranges shape takes 2.6 s and ParadeDB takes 406 ms. VectorChord takes 928 ms, and it is slower than the ranges shape in 3 of the 10 searches at that size. EXECUTED
2. **For a caller who reads one large unbroken part of the tree, only ParadeDB with a partitioned index is faster.** The same search over 1% of the chunks, side by side, takes the ranges shape 81 ms. ParadeDB takes 304 ms as it comes, and 38 ms with its index partitioned by folder. Its documentation advises that and calls it a beta. VectorChord takes 10.5 s. EXECUTED
3. **For a caller with scattered grants, it depends on how many.** Over 1,000 folders ParadeDB is 4.7 to 6.0 times faster at 10,000,000 chunks. At 100,000,000 the two are about level: 700 ms against 588 ms. Over 10,000 folders at that size ParadeDB is 4.9 to 6.5 times faster. EXECUTED
4. **For a caller who reads one folder, the ranges shape is far ahead of ParadeDB.** It takes 2.9 ms. ParadeDB takes 577 ms, or 72 ms with partitions. The other engines leave their word index alone there and are as quick as the ranges shape. EXECUTED
5. **None of them gives the answer vfs requires from one shared index.** Each one counts how rare a word is over every chunk, hidden ones too. On real files that alone changes 8% to 14% of the first ten chunks for a caller with grants. EXECUTED
6. **Lakebase is of the same kind as the engines that were run.** Its documentation names the same method, the same statistics over the whole index, and a filter that is applied after the ranking unless it is told otherwise. READ. It runs only as Databricks' own service, so it could not be measured here. The closest engine that can be run was measured in its place. For the search of the first two answers it took 993 ms for a caller of everything and 13.1 s for 1% of the chunks. EXECUTED
7. **The recommendation stands, on two rules and not on speed.** The bar asks for statistics of what each caller may read, and for nothing beyond pgvector on any Postgres. Only the ranges shape meets both. On speed alone no engine wins for every caller. ParadeDB with a partitioned index comes closest: it is ahead or about level for nearly every caller, except one who may read very little.

## Lakebase

Lakebase is Databricks' managed Postgres, and Neon is the same service under its own name. Its search feature is called Lakebase Search. It came out as a beta on 2026-06-16 and as a finished product on 2026-09-18. It has three parts. `lakebase_text` ranks by words with an index type called `lakebase_bm25`. `lakebase_vector` ranks by vectors. `lakebase_tokenizer` is optional and decides how text is cut into words. The pages were read on 2026-12-30, when `lakebase_text` was at version 0.1.3.

| | Lakebase `lakebase_bm25`, READ | The ranges shape, EXECUTED |
|---|---|---|
| Where it runs | Databricks Lakebase and Neon only, Postgres 16 to 19 | Any Postgres 15 to 19 with pgvector 0.8 |
| What it needs | Lakebase Search turned on for the project, which cannot be undone | One function and its tables |
| How it finds the best `k` | Block-Max WAND: it skips blocks whose best possible score is too low | It skips ranges of 16,000 chunks the same way, then adds vectors of bounds |
| Statistics | Over every row of the index | Over exactly what the caller may read |
| When the statistics change | At the build and at `VACUUM`. A small batch can stay out of them until enough new rows gather or the index is rebuilt. They are not part of a transaction's snapshot, so a ranking can change inside one transaction | With each index pass, in the caller's snapshot |
| A filter such as a folder or a tenant | Applied after the ranking, unless `lakebase_bm25.prefilter` is turned on. Off by default. Neon's guide says to turn it on for a tenant filter, and the index can store the setting. Conditions that need a join are always applied after | Part of the statement |
| Most rows it returns | `default_limit`: 1,000 unless changed, 65,535 at most | `k` |
| Row security | The pages do not say how it meets the index or its statistics | Grants are the function's own arguments |
| New rows | Found as soon as they are written | Found after the next index pass, up to 15 minutes later, like every word search in vfs today |

### What Databricks and Neon publish about speed

READ. No page gives a time for word ranking alone on a large corpus.

- Neon's documentation search ranks by words alone: 8.6 ms in the middle and 11.5 ms at the 95th of 100. Its corpus is one website.
- A Databricks post of late 2026 measured words and vectors in one statement, over 1,000,000 to 4,000,000 passages. With a cache about as large as the vector index the statement took about 276 ms, and the vector half alone took 11 to 23 ms. With a larger cache the statement took 33 ms, and the vector half 4 ms. So the word half takes tens of milliseconds once its pages are cached. INFERRED
- The same post counted about 0.3 ms for each page that has to come from storage. A statement over 23,000 rows with 1,000 candidates touched 28,972 pages. It took 740 ms with an empty cache and 35 ms when repeated.
- Over 4,000,000 passages the service answered 4 such statements a second at 2 compute units, 15 at 8 and 65 at 16. Those searches repeat each other. When none repeats, 16 units answered 30.
- The 100,000,000-row benchmark, with 71 ms at the 99th of 100, is of the vector index. One customer is said to run words and vectors over more than 100,000,000 rows, with no time given.

One public report tested the filter. On 200,000 rows, a search limited to one owner got 0 of the 20 rows due while `prefilter` was off. With it on, the rows came back in about 249 ms. READ, from a search result about a discussion in the LobeHub project

### The vector half

`lakebase_vector` is outside this question, which is about words. It keeps pgvector's types, operators and queries, so vfs's vector search would run on it with another index in place of today's. INFERRED. A distance between two vectors does not depend on the rest of the corpus, so requirement 5 is no obstacle there.

### The ranges shape on Lakebase

Lakebase offers pgvector 0.8.7 and PL/pgSQL on Postgres 16 to 19. READ. The ranges shape needs nothing else, so it should run there as it is. INFERRED. A cold search would be slow. Three common words at 100,000,000 chunks read 490 MB from disk with nothing cached, by the memo. That is about 60,000 pages, or about 18 seconds if each one costs 0.3 ms, and vfs stops a search after 10. INFERRED. A vfs on Lakebase would not have to choose one ranking for every caller. For a caller who reads everything, everybody's statistics are the caller's own, so Lakebase's index would meet requirement 5 for that caller alone, apart from the one-byte lengths described below.

### The engine measured in its place

VectorChord-bm25 is an open extension by TensorChord. Its newest source, of 2026-04-28, matches most of what Lakebase documents. EXECUTED for the left column and READ for the right

| VectorChord-bm25, newest source | Lakebase |
|---|---|
| `bm25.prefilter`, off by default | `lakebase_bm25.prefilter`, off by default |
| `bm25.enable_scan` | `lakebase_bm25.enable_scan` |
| `bm25.limit` | `lakebase_bm25.default_limit` |
| The session's setting wins over the index's own | The same |
| Indexes a `tsvector` with the operator class `bm25_ops` | Indexes a `tsvector` with `tsvector_bm25_ops` |
| `to_bm25query(tsvector, regclass)` | The same |
| Statistics change at `VACUUM` | The same |
| No limit until one is set: a search without one stops with an error | A limit of 1,000 until another is set |
| The operator `<&>` | The operator `<@>` |

The vector halves match too. `lakebase_vector` has the `lists`, `probes`, `epsilon`, `rabitq8` and `rabitq4` of TensorChord's VectorChord, with the same 1.9 and the same highest value of 4 for `epsilon`. READ. An engineer's own page says Databricks acquired TensorChord, and TensorChord's profile says it was acquired. No announcement was found. So Lakebase's index probably grew out of this one. INFERRED. Its storage is Databricks' own, and its code may have changed since, so the figures below are a guide to its kind and not a measurement of Lakebase.

What the stand-in did, EXECUTED:

- **With `prefilter` off, as shipped, a caller with a filter gets too few rows.** The index gives its best rows, and the filter then drops the ones the caller may not read. The three common words were asked over 1% of 10,000,000 chunks, side by side. With the index's limit at 1,000, which is Lakebase's default, a search for 10 got 10 of the 10 rows due, and a search for 1,000 got 16 of 1,000. With the limit set to `k`, a search for 10 got 0. The pages of Databricks and Neon warn of this, and say to raise the limit or to turn `prefilter` on.
- **With `prefilter` on, `k` rows come back and the search is slow.** The same searches took 888 ms and 1.1 s. The ranges shape took 8.0 ms and 29 ms. The engine asks Postgres about each candidate row one at a time.
- **At 100,000,000 chunks the default limit is not enough for some.** With the limit at 1,000 and `prefilter` off, a search for 10 got 6 of 10 for the 1%, and 0 of 10 for 1,000 folders.
- **For one folder of 100 chunks it does not use its index.** Postgres takes the ordinary index on `folder`, scores the 100 chunks and sorts them, in 4.0 ms. The ranges shape takes 5.1 ms.
- **`VACUUM` and `ANALYZE` spoil its scores.** Both rebuild the index's lengths, and the source adds 1 for each different word where it should add the word's count. The index then believed that chunks of 239 words held 2. After it, 130 of a search's first 1,000 chunks were different ones, at 200,000 chunks. Autovacuum does the same work, so it should do the same harm. INFERRED. Whether Lakebase has the fault is not known. The timings here were made on an index that was built and left alone.

## How others do it

READ, in the reference clones named in the memo, in documentation and in search results.

| Engine | Where it runs | How it skips work | Statistics cover | A caller's filter | Fresh after a write |
|---|---|---|---|---|---|
| Lakebase `lakebase_text` | Databricks and Neon | Block-Max WAND | The whole index, as of the last `VACUUM` | After the ranking, or before it if asked | At once |
| VectorChord-bm25 | An extension, AGPLv3 or ELv2 | Block-Max WAND, blocks of 128 postings | The whole index, as of the last `VACUUM` | The same choice. The released 0.3.0 filters before | At commit |
| pg_textsearch | An extension, PostgreSQL licence, Postgres 17 to 19 | Block-Max WAND | The whole index. Its documentation names hidden rows | After the ranking, and it looks deeper until `k` rows are found. An `@@` filter on words is applied inside the index | At commit |
| ParadeDB `pg_search` | An extension, AGPL-3.0 | Block-Max WAND or MaxScore, chosen for each search | The whole index. Its documentation names hidden rows | Inside the index, when the column is in it | At commit |
| PlanetScale TIN | PlanetScale | Not found | Not found | Not found | In the transaction itself |
| Elasticsearch and Lucene | A server of its own | Block-Max MaxScore over windows of 4,096 documents | One shard, or all shards with one more round trip. Document security does not change them | Inside the index | Within a second, unless set otherwise |
| turbopuffer | A hosted service on object storage | A vectorised MaxScore | Not found | Not found | Not found |
| Hierarchical BM25, a paper of 2026 | Research | Splits the corpus into about 1,000 topics and reads a few | Not found | Not found | Not found |

Four things are common to nearly all of them.

- **Postings packed in small blocks, each with its best score.** A search keeps the `k`-th best score so far and skips a block that cannot beat it. The block is 128 postings, or 256 in Lucene. The ranges shape does the same with 16,000 chunks at a time, because that is what plain Postgres can add in one step.
- **Lengths kept in one byte.** It saves room, and it moves scores a little. In a search over everything it changed about 5% of the first ten rows on real files, and 1% to 4% of longer lists. EXECUTED
- **Small segments merged in the background.** New rows go to a small part, and parts are merged later. vfs's base and partial passes are the same idea, with the daily rebuild as the merge.
- **One set of statistics for everybody.** ParadeDB's documentation says that a score can depend on rows the reader may not see, and advises a table for each audience. pg_textsearch's and Elastic's documentation say much the same.

**An index for each audience is the way out they offer.** A partial index, a partition or a table holds only what one audience may read, so its statistics are that audience's own. pg_textsearch and ParadeDB document partial indexes. It works for a few fixed audiences, such as tenants. It does not fit vfs, where any set of grants is possible and each new file would be written to every index that covers it. INFERRED. It was not measured.

## What was measured

EXECUTED unless marked. The made corpora of the memo were written again as documents, so each engine indexed the same words, counts and lengths. All ran on the same four-core machine with 2 GB of shared buffers, one core a search, and warm caches. Every search ran once first, and the middle of the next runs is given. The indexes were freshly built. The memo gives the ranges shape's cost after a day's and a night's changes, and it is higher.

- The ranges shape on Postgres 18.7 with pgvector 1.0.0.
- ParadeDB `pg_search` 0.28.5 and pg_textsearch 1.6.1 on Postgres 18.7. VectorChord-bm25 0.3.0 on Postgres 17.9. The newest VectorChord-bm25 on Postgres 18.7, called the stand-in below, with `prefilter` on.
- Milliseconds, or seconds where marked. The words "common" stand in one chunk in ten, and "rare" in about a hundred chunks.

### A caller who reads everything

10,000,000 chunks:

| Words | `k` | Ranges | ParadeDB | pg_textsearch | VectorChord 0.3.0 | Stand-in for Lakebase |
|---|---|---|---|---|---|---|
| One rare | 10 | 6.7 | 1.9 | 0.7 | 0.8 | 2.8 |
| One rare | 1,000 | 24 | 2.2 | 0.8 | 0.9 | 4.6 |
| One common | 10 | 9.6 | 2.1 | 4.4 | 12 | 11 |
| One common | 1,000 | 204 | 13 | 18 | 316 | 252 |
| A rare and two common | 10 | 32 | 6.0 | 3.9 | 25 | 13 |
| A rare and two common | 1,000 | 315 | 33 | 43 | 205 | 227 |
| Three common | 10 | 179 | 23 | 54 | 76 | 91 |
| Three common | 1,000 | 381 | 43 | 68 | 232 | 222 |
| Seven, three of them common | 10 | 295 | 10 | 29 | 26 | 40 |
| Seven, three of them common | 1,000 | 602 | 43 | 69 | 187 | 196 |

100,000,000 chunks. The ranges shape was run again beside each engine, and its figure is from the first of those runs. Its slowest run of a search was about a sixth slower than its fastest in the middle case, and four fifths slower in the worst. So two figures that differ by a quarter or less are about level. pg_textsearch was not built at this size: its build for a tenth of it took 299 seconds.

| Words | `k` | Ranges | ParadeDB | VectorChord 0.3.0 | Stand-in for Lakebase |
|---|---|---|---|---|---|
| One rare | 10 | 8.2 | 2.2 | 1.0 | 3.2 |
| One rare | 1,000 | 31 | 2.8 | 1.2 | 5.2 |
| One common | 10 | 28 | 4.6 | 18 | 22 |
| One common | 1,000 | 411 | 27 | 778 | 618 |
| A rare and two common | 10 | 54 | 32 | 161 | 126 |
| A rare and two common | 1,000 | 1.9 s | 222 | 3.7 s | 4.6 s |
| Three common | 10 | 1.7 s | 190 | 728 | 922 |
| Three common | 1,000 | 2.6 s | 406 | 928 | 993 |
| Seven, three of them common | 10 | 2.9 s | 77 | 103 | 164 |
| Seven, three of them common | 1,000 | 3.9 s | 145 | 643 | 1.2 s |

pg_textsearch's maker reports 40.6 ms in the middle for 138,000,000 short passages on a larger machine, for searches of 1 to 8 words and small `k`. READ, from a search result

### A caller with grants

A folder here is 100 chunks. "1% in one place" is an unbroken run of folders: 1,000 of them at 10,000,000 chunks and 10,000 at 100,000,000. "1,000 folders" are spread at random. "By folder" is ParadeDB with its index partitioned by the folder's number, in 16 parts.

10,000,000 chunks:

| Caller | Words | `k` | Ranges | ParadeDB | ParadeDB, by folder | pg_textsearch | VectorChord 0.3.0 | Stand-in for Lakebase |
|---|---|---|---|---|---|---|---|---|
| One folder | A rare and two common | 10 | 5.1 | 72 | 9.3 | 8.9 | 1.0 | 3.8 |
| One folder | A rare and two common | 1,000 | 3.0 | 74 | 8.8 | 8.7 | 0.9 | 3.8 |
| One folder | Three common | 10 | 5.1 | 94 | 9.5 | 8.5 | 0.7 | 4.0 |
| One folder | Three common | 1,000 | 2.8 | 101 | 11 | 8.6 | 0.9 | 3.9 |
| 1% in one place | A rare and two common | 10 | 7.8 | 52 | 5.0 | 47 | 520 | 742 |
| 1% in one place | A rare and two common | 1,000 | 30 | 50 | 7.6 | 613 | 960 | 1.3 s |
| 1% in one place | Three common | 10 | 8.0 | 42 | 6.1 | 84 | 633 | 888 |
| 1% in one place | Three common | 1,000 | 29 | 64 | 8.7 | 311 | 790 | 1.1 s |
| 1,000 folders | A rare and two common | 10 | 190 | 40 | 66 | 44 | 162 | 209 |
| 1,000 folders | A rare and two common | 1,000 | 309 | 51 | 94 | 647 | 1.0 s | 1.3 s |
| 1,000 folders | Three common | 10 | 226 | 44 | 84 | 76 | 211 | 284 |
| 1,000 folders | Three common | 1,000 | 375 | 64 | 114 | 338 | 928 | 1.1 s |
| 10,000 folders | A rare and two common | 10 | 390 | 60 | 279 | 43 | 164 | 161 |
| 10,000 folders | A rare and two common | 1,000 | 634 | 83 | 294 | 85 | 270 | 357 |
| 10,000 folders | Three common | 10 | 510 | 74 | 292 | 61 | 85 | 109 |
| 10,000 folders | Three common | 1,000 | 785 | 105 | 317 | 124 | 430 | 535 |

100,000,000 chunks:

| Caller | Words | `k` | Ranges | ParadeDB | ParadeDB, by folder | VectorChord 0.3.0 | Stand-in for Lakebase |
|---|---|---|---|---|---|---|---|
| One folder | A rare and two common | 10 | 5.1 | 348 | 48 | not run | 4.1 |
| One folder | A rare and two common | 1,000 | 2.7 | 472 | 52 | not run | 4.0 |
| One folder | Three common | 10 | 5.2 | 362 | 52 | not run | 4.0 |
| One folder | Three common | 1,000 | 2.9 | 577 | 72 | not run | 4.0 |
| 1% in one place | A rare and two common | 10 | 23 | 97 | 16 | 7.4 s | 10.7 s |
| 1% in one place | A rare and two common | 1,000 | 63 | 213 | 29 | 7.6 s | 9.2 s |
| 1% in one place | Three common | 10 | 28 | 307 | 27 | 8.2 s | 10.2 s |
| 1% in one place | Three common | 1,000 | 81 | 304 | 38 | 10.5 s | 13.1 s |
| 1,000 folders | A rare and two common | 10 | 288 | 299 | 345 | 3.1 s | 4.4 s |
| 1,000 folders | A rare and two common | 1,000 | 590 | 498 | 581 | not run | 14.5 s |
| 1,000 folders | Three common | 10 | 413 | 440 | 536 | not run | 2.4 s |
| 1,000 folders | Three common | 1,000 | 700 | 588 | 746 | not run | 10.9 s |
| 10,000 folders | A rare and two common | 10 | 1.7 s | 262 | 465 | not run | 4.4 s |
| 10,000 folders | A rare and two common | 1,000 | 2.4 s | 450 | 613 | not run | 5.2 s |
| 10,000 folders | Three common | 10 | 2.4 s | 410 | 609 | not run | 1.1 s |
| 10,000 folders | Three common | 1,000 | 3.6 s | 723 | 842 | not run | 7.6 s |

- **The ranges shape reads only what stands in the caller's places**: 3,618 pages for the 1% at 100,000,000 chunks, where VectorChord touched 44,788,236. An engine that ranks first and filters second does the opposite. The fewer chunks a caller may read, the more it must rank before it has `k` that may be shown.
- **ParadeDB with partitions reads one part and leaves the others.** That is the ranges shape's own idea in compiled code. It costs a caller with scattered folders more than an index without partitions does: 317 ms against 105 ms for 10,000 folders at 10,000,000 chunks.
- **Scattered grants are the ranges shape's weak side.** It pays for each separate place, which is the memo's second shortfall. ParadeDB pays little for them and more for the size of the corpus. So ParadeDB leads by far with 1,000 folders at 10,000,000 chunks, the two are about level at 100,000,000, and ParadeDB leads again with 10,000 folders.
- **A caller with little to read pays ParadeDB as much as a caller with everything.** One folder at 100,000,000 chunks took it 577 ms, and everything took 406 ms. Partitions bring one folder down to 72 ms.
- **For one folder most engines leave their word index alone.** pg_textsearch and both versions of VectorChord let Postgres read the 100 chunks through the ordinary index on `folder` and sort them. That is quick. It also returns chunks that hold none of the words, with a score of zero.

### Is the answer right

92,278 chunks of real files with their full vocabulary, and words drawn from a chunk the caller may read. The right answer here is the ranges function's own, so the first row is 100% by construction. Another probe checked that function against the scorer vfs ships: they gave the same chunks in the same order in all 740 searches of these files, as the memo says. The second row is computed exactly, with nothing wrong except that the statistics count hidden chunks too.

| Share of the right first 10, and of the right first 100 | Everything, 92,278 chunks | One folder, 57 chunks | 40 folders, 6,291 chunks | 300 files, 2,027 chunks |
|---|---|---|---|---|
| Ranges | 100.0%, 100.0% | 100.0%, 100.0% | 100.0%, 100.0% | 100.0%, 100.0% |
| Exact, but with everybody's statistics | 100.0%, 100.0% | 86.0%, 100.0% | 92.2%, 94.1% | 91.5%, 96.3% |
| ParadeDB | 94.7%, 97.5% | 85.4%, 100.0% | 91.5%, 93.4% | 91.0%, 96.0% |
| pg_textsearch | 94.5%, 97.5% | 85.4%, 100.0% | 91.7%, 93.5% | 91.5%, 96.1% |
| VectorChord 0.3.0 | 94.7%, 97.4% | 85.4%, 100.0% | 90.7%, 93.4% | 91.2%, 96.1% |
| Stand-in for Lakebase | 94.5%, 97.6% | 85.4%, 100.0% | 89.5%, 93.4% | 91.0%, 96.1% |

So most of the difference comes from the statistics and a little from the one-byte lengths. A caller never sees a chunk they may not read. What differs is the order, and which chunks make the first ten. "Right" means what vfs defines as right. Whether a reader would find the other order worse was not judged.

The same searches, `k` = 10, middle time in milliseconds. On a corpus this small the others are usually faster, for callers with grants too.

| Engine | Everything, 92,278 chunks | One folder, 57 chunks | 40 folders, 6,291 chunks | 300 files, 2,027 chunks |
|---|---|---|---|---|
| Ranges | 6.9 | 5.0 | 8.2 | 18 |
| ParadeDB | 3.0 | 3.6 | 18 | 6.3 |
| pg_textsearch | 0.9 | 8.0 | 2.8 | 2.4 |
| VectorChord 0.3.0 | 1.8 | 0.6 | 3.5 | 5.7 |
| Stand-in for Lakebase | 3.3 | 8.0 | 4.0 | 8.0 |

A trap: ParadeDB adds the score of the filter itself, as its documentation says. A condition written as `folder = 7 or folder = 9` gave rare folder numbers a higher score, and only 73% of the first ten were right for 40 folders, in 15 searches. Written as `folder = any(...)` it gave 92%, in 40.

### Size, build and writes

| | Ranges | ParadeDB | pg_textsearch | VectorChord 0.3.0 | Stand-in for Lakebase |
|---|---|---|---|---|---|
| Bytes a posting, real corpus | 16.2, from the memo | 5.36 | 6.16 | 382.69 | 6.49 |
| Seconds to build it, up to 4 processes | 3.7 on one, from vfs's own index | 1.8 | 14.6 | 5.5 | 18.1 |
| Index of 10,000,000 made chunks, MB | not compared | 989 | 172 | 119 | 154 |
| Seconds to build that | not compared | 56 | 299 | 3 | 177 |
| Index of 100,000,000 made chunks, MB | not compared | 9,982 | not run | 1,189 | 1,544 |
| Seconds to build that | not compared | 990 | not run | 40 | 1,748 |

ParadeDB's index of 100,000,000 chunks was built with two processes and 512 MB for the build. With four and 1 GB it ran out of memory three times, on this machine of 16 GB with the other servers up.

VectorChord 0.3.0 gives every word a page of its own, so 405,218 different words took 3,465 MB. Code is full of rare names, and that is the reference deployment's case.

| 1,000,000 chunks | ParadeDB | pg_textsearch | VectorChord 0.3.0 |
|---|---|---|---|
| One row written, without and with the index, ms | 0.13 and 0.29 | 0.14 and 0.61 | 0.13 and 0.16 |
| Three common words, `k` = 10, before and after 3,000 writes, ms | 5.93 and 5.71 | 7.33 and 6.91 | 15.98 and 10.77 |
| Best score of a word after half its chunks are deleted: at once, after `VACUUM`, after a rebuild | 19.19, 19.19, 20.65 | 19.19, 19.19, 20.65 | 19.19, 20.65, 20.65 |

The tables were unlogged and a commit did not wait for the disk, so a real write costs more in all three. All three keep up, and a search is as fast after 3,000 writes. That is a real advantage: a new file can be found at once, where vfs waits for its next partial pass. After half of a word's chunks were deleted, VectorChord's scores were right at the next `VACUUM`. ParadeDB's and pg_textsearch's still counted the deleted chunks until the index was rebuilt. ParadeDB's documentation says that `VACUUM` is enough. In this one test, of 51 deleted chunks, it was not.

## Against the nine requirements

The requirements are the memo's. The Lakebase column is READ or INFERRED. The others are EXECUTED, READ where the claim is about documentation.

| Requirement | Ranges on Postgres | Lakebase, READ | ParadeDB | pg_textsearch | VectorChord, both versions |
|---|---|---|---|---|---|
| 1. Rows to the host | Met | Met | Met | Met | Met |
| 2. Server cost at 100,000,000 chunks | Partly met: bounded memory. 2.6 s for three common words and 3.9 s for seven words here. The memo's runs gave 2.9 to 4.6 s for the three, and 4.5 to 5.8 s after a night | Unknown: nothing published at this size | 406 ms for a caller of everything. For 1% in one place 304 ms, or 38 ms with partitions | Not run at this size. 68 ms at 10,000,000 | Up to 3.7 s for a caller of everything, and 10.5 s for 1% in one place. 0.3.0 holds 332 MB a connection |
| 3. Same answer on both engines | Met, with the SQLite kernel | Not met: no SQLite counterpart. INFERRED | Not met: one-byte lengths, 98% of the shipped scorer's first 100 | Not met, the same | Not met, the same |
| 4. Stable plans | Met | Unknown | Not measured | Not measured | Not measured |
| 5. Statistics of the visible set | Met for the answer, not for the cost | Not met: over the whole index | Not met | Not met | Not met |
| 6. The same work for few and many grants | One statement for any number | One statement. The filter comes after the ranking unless asked | One statement, and the steadiest time of all. One folder costs it as much as everything | One statement. It ranks deeper until `k` are found | One statement. The filter asks about one row at a time |
| 7. Bytes a posting, real corpus | 16.2 | Unknown | 5.36 | 6.16 | 0.3.0: 382.69, a page or more a word. The newest: 6.49 |
| 8. Locks | Met | Unknown | Not measured | Not measured | Not measured |
| 9. Deployability | Met: any Postgres 15 to 19 with pgvector | Not met: Databricks and Neon only, from Postgres 16 | Not met: AGPL-3.0, loaded at start | Not met: from Postgres 17, loaded at start, few managed services | Not met: AGPLv3 or ELv2, up to Postgres 18 |

## What the comparison teaches about the ranges shape

- **The gap for wide searches probably has two causes.** At 10,000,000 chunks and `k` = 1,000 the ranges shape reads 34,675 pages and pg_textsearch reads 27,954, yet pg_textsearch is 5.6 times faster. That part is probably compiled code against PL/pgSQL. ParadeDB reads 3,834 pages. That part is probably tighter packing and finer skipping. The pages are EXECUTED and the causes are INFERRED.
- **ParadeDB's partitions are the same idea as the ranges, in compiled code.** So the idea is sound, and part of the gap is probably the language it has to be written in. INFERRED. The memo leaves a compiled extension of vfs's own as a choice for servers that allow one.
- **Finer bounds would help small `k` most.** For three common words and `k` = 10 at 100,000,000 chunks the ranges shape still takes 1.7 s. The others keep a bound for each 128 postings, and it keeps one for each 16,000 chunks. A second, finer bound is worth a probe. INFERRED
- **The choice about `k` matters more here than anywhere.** `k` = 10 for a rare word with two common ones takes 54 ms, and `k` = 1,000 takes 1.9 s.
- **Visible-set statistics are not free, and nobody else pays for them.** They are the one requirement no engine meets. If a ruling ever relaxed it, ParadeDB would be the engine to look at first, on a server that allows it.

## What this did not settle

- **Lakebase itself was not run.** It needs a Databricks or Neon project. The probe takes one more connection and one more line of query syntax, so it can be pointed at one.
- **Its speed at this scale is not published.** Its index is laid out for object storage, and a cold search there may behave unlike anything measured here.
- **Made words are spread evenly.** Real words gather in folders. That helps an engine that skips and hurts one that filters late, by amounts not measured at scale.
- **One search at a time.** Other engines were not run under many callers, nor cold.
- **ParadeDB's partitions were tried once, on a fresh index in 16 parts.** What writes do to them was not measured.
- **Vendors' figures are their own.** They are quoted where nothing else exists.

## Sources

- Reference clones, read on 2026-12-30, with commits and licences in the memo: pg_textsearch, paradedb, VectorChord-bm25, tantivy, lucene. VectorChord-bm25 `14fc2a3` was also built unchanged and run.
- Lakebase, pages read on 2026-12-30: [`lakebase_text`](https://docs.databricks.com/aws/en/oltp/projects/lakebase-text), [`lakebase_vector`](https://docs.databricks.com/aws/en/oltp/projects/lakebase-vector), [Lakebase Search](https://docs.databricks.com/aws/en/oltp/projects/lakebase-search), [tuning it](https://docs.databricks.com/aws/en/oltp/projects/lakebase-search-optimization), [release notes](https://docs.databricks.com/aws/en/release-notes/lakebase/), [extensions and versions](https://docs.databricks.com/aws/en/oltp/projects/extensions), [the benchmark post](https://www.databricks.com/blog/lakebase-search-state-art-full-text-and-vector-search-postgres), [the sizing post](https://www.databricks.com/blog/sizing-lakebase-search-lessons-real-app-and-4-million-passages).
- Neon, pages read on 2026-12-30: [`lakebase_text`](https://neon.com/docs/extensions/lakebase-text), [supported extensions](https://neon.com/docs/extensions/pg-extensions), [how the index is laid out](https://neon.com/blog/lakebase-search-on-neon), [Neon's own documentation search](https://neon.com/blog/neon-docs-search-lakebase-search), [filtering by tenant](https://neon.com/guides/hybrid-search-postgres-bm25-vector-rrf).
- From search results only: [the LobeHub report](https://github.com/lobehub/lobehub/issues/18303), [TensorChord's profile](https://x.com/tensorchord), [the engineer's page](https://xieydd.github.io/about/), [VectorChord's settings](https://docs.vectorchord.ai/vectorchord/usage/search.html), [pg_textsearch at 138,000,000 passages](https://www.tigerdata.com/blog/pg-textsearch-bm25-full-text-search-postgres), [ParadeDB's best-`k` work](https://www.paradedb.com/blog/optimizing-top-k), [PlanetScale TIN](https://planetscale.com/blog/introducing-tin), [Elasticsearch on document security](https://www.elastic.co/docs/deploy-manage/security/limitations), [Elasticsearch on shards](https://www.elastic.co/blog/understanding-query-then-fetch-vs-dfs-query-then-fetch), [Elasticsearch on refresh](https://www.elastic.co/docs/manage-data/data-store/near-real-time-search), [turbopuffer's postings](https://turbopuffer.com/blog/fts-v2-postings), [Hierarchical BM25](https://arxiv.org/pdf/2608.00229).

## In one line

ParadeDB is the fastest and the engine that stands in for Lakebase is slow once a filter applies, but none of them, Lakebase included, ranks by only what the caller may read, and that is why the recommendation stands.
