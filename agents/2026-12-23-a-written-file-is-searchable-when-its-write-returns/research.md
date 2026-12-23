# A write stores its chunks, its vectors and one row of search material, and the file is searchable when the write returns

The synthesis of eight studies run on 2026-12-23 against `dev` at `87160619`, on SQLite 3.55 and Postgres 19 with pgvector. It answers [the brief](brief.md). Each study is under `studies/`, and its scripts and raw results are under `spikes/`. Nothing under `src/`, `tests/` or `crates/` was changed. No spec for the feature is written, and nothing is built.

READ means read in the tree or in a reference clone. EXECUTED means a script ran and the claim reports its output; the study is named in brackets. INFERRED means reasoned from those. Seconds were taken on a shared four-core machine with the Postgres data directory in memory, so counts, rows and bytes are firm and seconds are indicative.

## 1. The answer

1. **The request can be met, and with less machinery than it proposed.** A file can be found by `grep`, by ranked words and by meaning when its write returns. The database cost of that is about one millisecond and four rows for a median file. The wait a caller feels is the embedding provider's round trip, about 0.2 s, and it is capped by a deadline.
2. **The widest gap today is the vector leg, not the text indexes.** `grep` and the word ranking already find a new file at once, by reading its body at query time. The vector leg never finds a new or edited file until a pass runs, and that missing leg drags the fused rank from 1st to between 110th and 404th, with no warning (EXECUTED, study 02).
3. **Store little, and store it once per file.** One row a pending file holds a trigram signature for `grep` and the file's words with per-chunk counts for ranking. Chunk rows and vectors are written with the file. One row per trigram or per word, the shape the request sketched, is rejected on measured cost.
4. **Each stage is at least as accurate as the one before.** Shared share of a rebuild's top ten, at a quarter of the corpus fresh: 0.86 to 0.88 today, 0.98 to 0.99 with material stored on the write, the same after a refresh, 1.00 after a rebuild. Nearly all of the gain arrives at the write. A refresh mostly buys speed.
5. **`grep` stays exact.** A signature only chooses which pending bodies to read. Every candidate is still matched against its live body. A missing or stale signature means the body is read.
6. **An edit re-does only what it changed.** A chunk whose text hash the file already holds keeps its row and its vector. A 100 KB file sends 1 to 6 chunks to the embedder on an edit, not 60.
7. **A batch of 1,000 files or 8 MiB publishes its own index segment in its own transaction.** It never enters the per-file tier. A fold of eight like-sized segments into one keeps about 16 segments live.
8. **Refresh stays on the operator's schedule.** A late refresh makes searches slower in a straight line and loses nothing. The limit to document is about 2,250 pending files for 100 ms added to a search.
9. **Two parts of the request do not hold.** A refresh gains almost nothing from reading stored trigrams and words back, so it keeps reading bodies. A full rebuild every one to four hours does not fit ten million files; it fits smaller mounts.

In one line: write the chunks, the vectors and one small row with the file; let refresh fold and rebuild compact; store nothing per posting.

## 2. Terms

- **Pending file**: a live file that no index segment holds yet. **Fresh tier**: what writes store for pending files.
- **Segment**: one built, read-only index, called an epoch in the code. The **base** is the one a rebuild writes. A **delta** is any other. A **fold** turns several into one.
- **Trigram**, or **gram**: three consecutive bytes of a file's folded text. `grep` finds candidates by them.
- **Signature**: a small array of bits, one or more set for each distinct trigram of a file. It can say "this file cannot match" and never says so wrongly.
- **BM25**: the word-ranking formula of `search`. It needs, per chunk, how often each word occurs, and per corpus, how rare each word is.
- **Base statistics**: how rare each word is, as the last rebuild stored it.
- **Chunk**: the passage of a file that `search` ranks; one row of `vfs_chunks`, with its text and its vector.
- **Overlay** and **scan tier**: today's reading of pending bodies at query time, by `search` and by `grep`.
- **Home**: the one place an entry's row says its current index material lives. **Stamp**: a number minted each time an entry's searchable text changes.
- **WAL**: the bytes an engine logs to make a commit durable.

## 3. The request and the rulings taken during the work

The request: index every file on its way in, so that no gap stands between a write and a search. Store trigrams, words and vectors with the write, uncompacted. Let `refresh` compact what writes stored, and `rebuild` compact everything. Let a large batch write itself as a compacted refresh. Added write latency is accepted. The driving case is file upload. The expected cadences are a refresh every 1 to 10 minutes and a rebuild every 1 to 4 hours.

Rulings given while the studies ran:

- Indexing happens in tandem with the write, never as a separate refresh step. It may run inside the write or right after its commit.
- A file edited ten times in thirty seconds must not be re-chunked and re-embedded whole each time. Only changed chunks are redone.
- Batch segments are in the first version.
- Refresh is started by the operator's schedule only. Nothing starts it early.
- BM25 ranking from the write need not equal a rebuild's. Each stage must improve on the one before. `grep` must stay fully exact and scale. Vectors are flat and need no statistics. The simpler design is preferred where it performs.

## 4. What is true today

EXECUTED on both engines over a base of 10,000 files (study 02), unless marked.

| Leg | A file written a second ago | Limit |
|---|---|---|
| `grep` | found, by reading its body | 25,000 candidates shared with the index side; past it the answer is cut, with a warning that names the cause |
| word ranking | found, scored as one whole-file document | 25,000 pending files; a 27 KB file ranked 347th for its own phrase and 2nd after a refresh |
| vector ranking | never found until a pass | none; an edited file also leaves this leg |
| fused ranking, with an embedder | spoiled by the missing vector | a new file asked for word for word came 110th to 404th |

- Every reader pays for the gap. At 2,500 pending files one `grep` reads 26 MB of bodies to answer nothing.
- One write of one file is 11 statements. A refresh of 2,500 files took 28 to 62 s, and trigrams and words were 5 to 9% of it. The rest was splitting, links and embedding.
- A median file is 4,097 bytes, 1,342 distinct trigrams, 229 distinct words and 3 chunks. Deriving all of it costs 2.4 ms of CPU, nearly all in the splitter. Trigrams and words together are under 0.1 ms.
- So the processing the request wants moved to the write is cheap. The rows are what cost, and the next section is about rows.

## 5. The designs considered

### 5.1 Trigrams, for `grep`

EXECUTED (study 03). "Loose rows" is the request's sketch.

| Design | For | Against |
|---|---|---|
| Keep today's body scan | already exact; no new table | reads about 10 KB a pending file a call: 110 ms at 2,500 files on Postgres, 1.4 s at 25,000 |
| Loose rows, one a (trigram, file) | fastest read | about 1,100 rows a median file scattered over the index; eight Postgres writers fell from 3,122 to 229 writes a second; one save logged 14.6 MB on SQLite; rewrites leave rows to find |
| A small compact segment per write | reuses the segment reader | a posting builder costs 14 to 25 ms and 64 MB to create, per write; the live segment count grows by one a write |
| **A signature, one row a file** | 660 to 790 bytes; 10 ms at 2,500 files and 94 ms at 25,000 on Postgres; the same hits as the scan in all 570 comparisons; deleting 10,000 rows took 20 ms and blocked nobody | reads every pending row's bits on each call; a common literal still reads most bodies, as it does on the index side |

The signature wins. It is also the least urgent piece, because `grep` is already right today.

### 5.2 Words, for ranking

EXECUTED (studies 04 and 08). All stored shapes score chunks under the base's statistics and returned the same top ten in every cell, so the choice is cost alone. Figures are Postgres: one whole write of a median file behind a tier of 2,500 files, with its body, chunk rows and signature counted in; and what one search of eight mixed words adds.

| Design | Rows a write | Log a write, KB | 16 writers, writes/s | Search adds, ms | Rewrites and reclaim |
|---|---|---|---|---|---|
| Today: body only, whole-file scoring at query time | 4 | 5.5 | 3,567 | not timed beside the others; reads 23 MB of bodies | nothing to reclaim; ranks worst |
| `text`: chunk rows and signature; words counted in pending chunk text at query time | 7.7 | 10.6 | 2,315 | 219 | no word rows to reclaim |
| B: one row a (word, write) | 247 | 48.6 | 827 | 23 | cannot find its old rows by entry; 1,000 edits left 41% more rows; reclaim 356 ms and 113 MB of log |
| Bk16: words hashed into 16 rows | 23.7 | 15.5 | 1,902 | 100 | reclaim 50 ms |
| C-col: a words column on each chunk row | 7.7 | 12.0 | 2,164 | 156 | clearing it rewrites chunk rows, vector index entries too; leaving it costs about 70 GB at 100,000,000 chunks (INFERRED) |
| C-tab: a words row beside each chunk | 10.4 | 13.7 | 2,045 | 133 | a second table; reclaim 62 ms |
| **Merged: the words in the signature's row** | 7.7 | 12.9 | 2,293 | 110 | replaced whole by primary key; reclaim 26 ms and 12 MB |

- B is the only shape that serves 6,000 pending files inside 100 ms. It pays six times the log and a third of the writer rate, and on SQLite it cut one mount from about 930 to 78 writes a second.
- The merged row adds no row and no statement to a write that already stores a signature. It is the simplest stored shape: one table, one key, one row to replace, one row to reclaim.
- `text` needs no table at all and already clears the ranking bar. It holds to about 1,100 pending files against the merged row's 2,250.

### 5.3 Vectors

EXECUTED (study 06). A vector is searchable when its chunk row commits, on both engines. The only question is who waits for the provider.

| Design | For | Against |
|---|---|---|
| Embed inside the write's transaction | one commit | a transaction and its locks held across a network call; a refused write has already sent its text out |
| **Embed after the commit, before the return, under a deadline** | no lock held; the common case returns fully searchable; a slow provider costs at most the deadline | the write call is longer by the provider's round trip; a file is briefly findable by words and not by meaning |
| Embed in a background worker | shortest write | storage owns no background work, an earlier ruling that stands |
| Embed at refresh only, as today | no change | the gap the request is about |

A 4 KB write goes from about 30 ms to about 260 ms with a 200 ms provider. A 1 MB PDF takes about 1.2 s. A 10,000-file batch is 93 provider requests and 23 million tokens, and cannot embed inside its call.

### 5.4 Chunk rows on an edit

EXECUTED (studies 06 and 08), Postgres, a 100 KB file of 60 chunks, one paragraph appended.

| Design | Chunks embedded | Log, KB | Notes |
|---|---|---|---|
| Replace every chunk row, embed all | 60 | 176 | today's rule at a pass |
| Replace every row, carry vectors by text hash | 1 to 2 | 176; 450 with the vectors on the rows (study 06) | all 60 vectors enter the vector index again |
| **Keep rows whose hash is unchanged; update a moved row's lines in place** | 1 to 6 | 70 | a line added at the top moves 58 rows: 46 ms with a vector index, 2 ms without |
| Keep rows, and hold order and lines in one map row a file | 1 to 6 | 72 for the line-at-top case | never touches a kept row; one more table, and every reader of lines must use it |

At the median file of three chunks the database saving is nil. The saving that matters is the embedding call.

### 5.5 What an entry's row says about its index

EXECUTED (study 05): a model that enumerates interleavings, 300,000 random schedules, and eight threads on each engine.

| Design | For | Against |
|---|---|---|
| Today's flags, with fresh rows added | no schema change | 17 single mistakes were tried against the request's sketch and all 17 break it; two of today's safety arguments end once a write replaces its own chunk rows |
| **Home and stamp** | nothing must be deleted for an answer to be right; a fold moves an entry by one guarded update and loses a race safely; held over 5.57 million states in 12 configurations | one new column; every reader checks the home |

### 5.6 Folding

EXECUTED (study 07).

| Question | Options | Finding |
|---|---|---|
| What refresh reads | stored rows, or bodies again | bodies: 1.3 s against 4.6 s at 1,250 files on SQLite; trigram extraction of 2,500 bodies takes 194 ms |
| What rebuild does | extract again, or merge segment rows | extract again now; a merge reads 4.5 times fewer bytes and is the later step |
| When a write builds a segment | 100, 1,000 or 10,000 files | 1,000 files or 8 MiB of body text |
| How many segments stay live | unbounded, a tail policy, or tiers of eight | a search costs 9 to 33 ms at one segment and 178 to 233 ms at 100; a nightly load leaves 134 to 581 without folding, 106 with a tail policy, 16 with tiers of eight |

## 6. The recommended design

### 6.1 Tables

| Table | Change | Purpose |
|---|---|---|
| `vfs_entries` | new column `index_stamp`; `indexed_epoch = 0` gains the meaning "the fresh tier" | the home and the stamp |
| `vfs_fresh`, new | one row a pending file | everything `grep` and the word ranking need before a fold |
| `vfs_chunks` | rows written in the write's transaction; a partial index over rows whose embedding is NULL | chunks and vectors searchable at commit; pending vectors found in 3 pages, not 3,673 |
| `vfs_gram_epochs` | a state (`building`, `open`, `sealed`, `folded`), `is_base`, `folded_into`; numbers from an identity column | the registry of segments; a writer can publish one |
| the posting and BM25 block tables | none | segments keep their packed form |

`vfs_fresh` in full:

| Column | Holds |
|---|---|
| `entry_id` | the entry's row id; the primary key |
| `stamp` | the entry's `index_stamp` when the row was written; the row counts only while the two are equal |
| gram bits | the signature: the smallest power of two of bits at least 2.5 times the distinct trigrams, 512 bits at least |
| chunk lengths | the token count of each chunk, by position |
| words | each distinct word once, with (chunk position, count) pairs, as length-prefixed bytes |

The row carries no rights and no path. A reader joins it to the entry, so every rule that governs the entry governs the row.

An entry's home, read from two columns it already has:

| `encoded` | `indexed_epoch` | Served by |
|---|---|---|
| true | 1 or more | that segment, or the one it was folded into |
| true | 0 | its `vfs_fresh` row |
| false | NULL | its body, read at query time |
| true | NULL | nothing; the file has no text to index |

### 6.2 A write of one file, or of a few

1. Before the transaction: split the body, hash each chunk, extract trigrams and words. About 2.4 ms of CPU for a median file.
2. Inside the write's own transaction: the entry and body as today, a new `index_stamp`, home set to the fresh tier, the chunk rows by the keep rule of 5.4, and the `vfs_fresh` row replaced whole. Against a write that stores the body alone this is 2 more statements, 3.7 more rows and 7.4 KB more log on Postgres, about 0.8 ms (EXECUTED, study 08).
3. After the commit and before the return: embed the chunks that hold no vector, under a deadline of 2 s, and only when they fit one provider request. A binary is rendered to text in the same place, under 10 s, on its own pool.
4. The write's answer carries one `info` record when something is left: `pending_vectors`, `pending_rendering` or `not_indexable`. A caller is never told a file is searchable when a leg is missing.

A chunk is kept only when its text hash is unchanged and the splitter, tokenizer and embedder options are the ones it was made under. The text under a chunk id never changes; only its position may.

### 6.3 A write of 1,000 files or 8 MiB

The batch builds one compact segment from its own bodies and publishes it sealed, in the batch's own transaction, under a number the identity column mints. Its files' home is that segment from the start. They never enter `vfs_fresh`. `grep` and the word ranking see them at commit. Their vectors are pending: the batch's answer says so, and the next refresh fills them. This is the one case where the vector leg waits for a refresh.

Below the threshold a batch writes one `vfs_fresh` row a file in one chunked insert.

### 6.4 The readers

- **`grep`** reads the signatures of entries whose home is the fresh tier and whose stamp matches, fetches the bodies the signatures admit, and matches each one. The fresh tier is consulted before the index side under the shared candidate budget, so a file written a second ago is never the one a broad pattern cuts. The cut and its named warning stay as they are.
- **Word ranking** reads the live `vfs_fresh` rows, finds the query's words, and scores chunks under the base's statistics. A word the base lacks takes its rarity from the same read. No counter is stored or kept current. Each source, a segment or the fresh tier, is scored alone and filtered by home before the lists are joined.
- **Vector ranking** reads chunk rows as today. They are current at every commit.
- A reader never waits. No lock is added that outlives a commit, and both engines already serve a read from one snapshot.

### 6.5 Refresh and rebuild

- **Refresh**, on the operator's schedule: read the bodies of pending entries, write a delta segment, move each entry's home by a stamp-guarded update in slices of at most 256, and delete the exact `(entry, stamp)` rows of `vfs_fresh`. It also fills pending vectors, renders what a write left pending, and folds eight like-sized segments into one. An entry edited while the refresh ran has a new stamp, so the guarded update misses it and it stays pending. Nothing is lost and nothing is served twice.
- **Rebuild**: one base from every body, as today, under its own lease. Its publish becomes a few registry rows. Today's publish updates every indexed entry in one transaction: 31.6 s and 520 MB of log on 100,000 prototype rows, against 21 ms (EXECUTED, study 05).
- With chunks and vectors already written, a refresh no longer splits or embeds in the common case. Splitting, links and embedding were 91 to 95% of a refresh's time (EXECUTED, study 02). Links stay with the refresh and need a dirty mark of their own.

### 6.6 Accuracy by stage

Shared share of a rebuild's top ten, 20,000-file base (EXECUTED, study 04; the stored shapes confirmed equal in study 08).

| Fresh share of the corpus | Today: whole-file overlay | Stored on the write | After a rebuild |
|---|---|---|---|
| 1% | 0.967 to 0.991 | 0.998 to 1.000 | 1.00 |
| 5% | 0.937 to 0.962 | 0.998 | 1.00 |
| 25% | 0.855 to 0.878 | 0.994 to 0.996 | 1.00 |
| 25%, a new word in most fresh files | 0.657 | 0.983 | 1.00 |
| a base of 1,000 files, with as many to five times as many fresh | 0.58 to 0.84 | 0.978 to 0.992 | 1.00 |

- A refresh scores the same chunks under the same stored statistics as the fresh tier does (READ, `lexical.py:198`), so it ranks about the same and answers faster. It is not a step down, and it is not a visible step up.
- `grep` returns the same lines at every stage. Only its cost changes.
- A vector's score does not depend on the stage at all.

### 6.7 What a late refresh costs

The fresh tier's size is the arrival rate times the refresh interval. Per thousand pending files a search adds about 27 ms for three common words and 44 ms for eight, with the scan in Python; a compiled scan measured about half (EXECUTED, study 08). A `grep` adds about 4 ms.

| Interval | 50,000 writes a day | 100,000 a day | 100,000 a day at a fourfold peak |
|---|---|---|---|
| 1 minute | 104 files | 208 | 833 |
| 5 minutes | 521 | 1,042 | 4,167 |
| 15 minutes | 1,563 | 3,125 | 12,500 |

The documented limit is about 2,250 pending files: 15 minutes up to 50,000 writes a day, 5 minutes up to 100,000. Past it answers stay the same and time grows in a straight line. The count of pending files should be reported where an operator reads it.

## 7. Why this fits agents on the web, and enterprise agents

- **Upload, then ask.** A person hands an agent a few documents and asks about them in the same breath. The files are rendered, split, embedded and stored before the upload call returns, so the first search finds them by word and by meaning. Today that search misses them on the vector leg and ranks them far down the fused list.
- **A new workspace.** A mount of up to one or two thousand files never needs a scheduler. Its files are served from `vfs_fresh` inside the 100 ms budget, and with no base every statistic comes from the tier itself, which is exact (INFERRED from study 04's young mount and study 08's limit).
- **The edit loop.** An agent reads, edits, writes and greps, many times a minute. Each write replaces one row, re-embeds the one or two chunks it changed, and is found by the next `grep` through its signature.
- **The nightly load.** A connector lands 10,000 files a call. Each call writes one segment. The per-file tier that agents' searches read stays small through the night.
- **Shared, governed, concurrent.** Search material carries no rights of its own and is reached only through the entry. No reader waits on a writer, a fold or a reclaim.
- **Honest answers.** A write says what is still pending. A cut `grep` says it was cut and why. An operator's late schedule shows as slower search, not as missing files.

## 8. Where the studies contradict the request

- **"Store the trigrams and words on the write."** Stored one row a posting, a median save is about 1,100 trigram rows and 240 word rows. The cost is in section 5. One row a file gives the same answers.
- **"Refresh is simpler because the information is there."** Refresh does get simpler and far cheaper, because chunks and vectors are already there. It does not get cheaper by reading trigrams and words back: extracting them from the body again is faster than decoding stored rows. The fresh tier is for readers only.
- **"Rebuild every one to four hours."** At ten million files a rebuild is about 1.4 hours of one core before engine time, and rewrites about 45 GB of index (INFERRED, study 07). There it stays daily, and the tier folds keep the live set small between rebuilds. A mount a hundredth of that size can rebuild hourly (INFERRED, from 0.5 ms of CPU a file).
- **"Over 100 files."** The threshold is 1,000 files or 8 MiB. Below it the per-file tier is cheaper for readers, because every segment is one more place each search must visit.
- **"The trigger."** One study proposed that a writer finding the tier over its limit ask the host to refresh. That is set aside by the ruling that refresh is scheduled only.

## 9. Prior art

READ in eighteen reference clones, refreshed to their default branches on 2026-12-23; commits and licences are in study 01. No code was copied.

- **No system stores one durable row a posting.** Durable fresh tiers hold one record a document (the Postgres GIN pending list, pg_textsearch's memtable, VectorChord-bm25's tape) or one small compact segment a transaction (SQLite FTS5, Manticore, Lucene on reopen).
- **Statistics are summed when the query runs.** Nobody updates a shared totals row per document on an engine with many writers. VectorChord-bm25 is the warning case: its statistics freeze.
- **The bulk switch has direct precedent.** ParadeDB writes a real segment from row 1,001 of one statement. pg_textsearch switches at 100,000 terms in one transaction.
- **Tier widths agree.** FTS5 merges at 4 and forces at 16; Lucene and tantivy fold about 8 a tier. Flush sizes run from FTS5's 1 MiB to Lucene's 16 MB and Manticore's 128 MB.
- **A signature a row, scanned whole, has precedent** in Postgres's `contrib/bloom`, which indexes column equality and not trigram sets.

## 10. Earlier rulings this reverses, and one that stands

Reversed, each with its reason gone or outweighed: splitting stays off the write path; no term material is stored at write time; no fresh tier and no compaction; postings are written by batch passes only; no flat table of pending rows; a refresh adds no statement to a write. The October memo's overlay limit of 500 is also gone from the tree; the limit is 25,000.

Standing: storage owns no background work. Everything here runs inside a write call, a scheduled refresh or a rebuild.

## 11. Build order

Each step lands green and is useful alone. The order differs from study 06's in one place: the home and the stamp come before a write replaces chunk rows, because study 05 shows today's unguarded publish is a defect from that moment (INFERRED).

1. The three defects of section 13, which stand alone. The third is required before any fresh tier.
2. Refresh fills pending vectors, by the partial index. It is the safety net for every deadline that follows.
3. The home and the stamp: `index_stamp`, the registry states, stamp-guarded moves, separate leases for refresh and rebuild, the registry publish. Readers check the home.
4. Chunk rows in the write's transaction, by the keep rule; embedding after the commit under its deadline; the `info` record; pending chunks scored by the `text` rule. This closes the vector gap and lifts the ranking from 0.86 to 0.99 with no new table.
5. `vfs_fresh`: the words first, then the signature in the same row, with a compiled scan. The limit rises from about 1,100 pending files to about 2,250, and `grep` over pending files gets about ten times cheaper.
6. Batch segments at 1,000 files or 8 MiB, and the fold of eight.
7. Rendering after the commit, under its deadline.

Later, each only on a measurement: a cache of read fresh rows in the server process, the 16-bucket shape, the chunk map, a merge kernel for rebuild and large folds.

## 12. Choices left to rule

- The two default deadlines, 2 s to embed and 10 s to render, and whether a caller may set them per call.
- Whether step 4's `text` rule ships as a version of its own, or steps 4 and 5 land together.
- Whether a batch over the threshold may leave its vectors to the next refresh, as section 6.3 has it, or must offer a way to wait for them.
- Whether the fresh tier keeps a cap with a named warning, as the overlay has at 25,000, or has none.
- The rebuild cadence to document for large mounts: daily at ten million files.
- Moved chunk rows: updated in place first, with the map as the later step.

## 13. Found beside the request

Each is written as a spec in a work directory of its own.

- **A ranked search can miss a block its top results need.** `select_blocks` weighs a later term's block against earlier terms only. EXECUTED here: with maxima 3.0 and 1.0 and a threshold of 3.5, the weak term's block was not chosen although a chunk in both scores 4.0. [Spec](../2026-12-23-the-second-round-of-a-ranked-search-fetches-every-block-its-top-can-need/spec.md).
- **The scorer walks every block once a term.** READ at `crates/vfs-core/src/lexical.rs:1029`; half of a search's time at 61 segments (EXECUTED, study 07). [Spec](../2026-12-23-the-scorer-visits-each-block-once/spec.md).
- **A partial caller's search counts text an entry no longer holds.** EXECUTED here on SQLite: a caller granted read after a rewrite saw a document count for a word the file had lost. [Spec](../2026-12-23-a-partial-callers-search-counts-only-the-text-an-entry-holds-now/spec.md).
- **A file the index refuses is read by every unscoped call.** READ at `indexing.py:122` and EXECUTED in study 02 on both engines. [Spec](../2026-12-23-a-grep-skips-a-file-the-index-refuses-when-it-cannot-match/spec.md).

Noted and not made a spec:

- A broad `grep` whose index side fills the 25,000-candidate budget never reads a pending file, and says so by name (READ, `grep.py:363` to `369`). Section 6.4 answers it by consulting the fresh tier first.
- On Postgres each vector is stored by its own update. A set-based update took 23 s against 42 s at 256 dimensions and barely differed at 384 (EXECUTED, study 06). It matters less once a write embeds only changed chunks.

## 14. The strongest arguments against

- **The merged row reads nearly the whole tier on every search.** A common word reads 13 MB at 2,500 pending files. On one machine that is inside the budget. On a 1-gigabit link between vfs and Postgres the limit falls to about 1,100 files (INFERRED, study 08). It is a read in proportion to the tier and not to the answer, and the tier is bounded only by a schedule vfs does not control. The reply: ranked search is under a tenth of agent calls, today's overlay reads 23 MB for the same files and ranks worse, and the 16-bucket shape is a change inside the same table if a network proves to be the limit.
- **The write call waits on an outside service.** A provider outage adds the deadline to every write until it ends. The reply: the deadline is the whole cost, the file is still found by `grep` and by words, and refresh fills the vectors.
- **Kept chunk ids remove a protection.** Today a new id on every split makes an old segment's postings match nothing. With kept ids a chunk can stand in an old segment and in the fresh tier at once, and today's single scoring call then counts it twice (EXECUTED, study 08). The design depends on scoring each source alone and filtering by home.
- **It is a large change for a gap that is partly closed.** `grep` and word ranking already find a new file. The reply: the vector leg and the fused rank do not, every reader pays 10 KB a pending file a call, and step 4 alone closes the worst of it.

## 15. Not checked

- The design on the real write path. Every study ran its own tables and statements beside vfs, or the tree as it stands.
- A base of ten million files behind the fresh tier, and a vector index of more than about 20,000 vectors.
- A network between vfs and Postgres, and Postgres on a disk. Shapes that log more should fare worse there.
- Postgres 15 to 18. Every engine run was on 19.
- Callers with partial rights reading the fresh tier, and the concurrency model with several chunks an entry and with the vector leg.
- The ranking after several refreshes, where each delta freezes its own rarity for a word the base lacks.
- The fused rank once vectors are written with the file. The missing vector was measured as the cause; the repair was not run end to end.
- A mount that was never rebuilt, on today's `grep` and on the design.
- Days of autovacuum over a table whose every row is replaced within minutes.
- Text in languages other than English, and corpora that are mostly rendered documents.
- Images, which have no renderer and stay unsearchable under this design as they are today.
