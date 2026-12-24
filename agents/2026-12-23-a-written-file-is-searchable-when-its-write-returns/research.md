# A write stores its chunks and one row of search material and returns in tens of milliseconds, and its vectors follow in about a third of a second

The synthesis of eleven studies in two rounds, run on 2026-12-23 and 2026-12-24 against `dev` at `87160619` and later `ca00b3a6`, on SQLite 3.55 and Postgres 19 with pgvector. It answers [the brief](brief.md). Each study is under `studies/`, and its scripts and raw results are under `spikes/`. Nothing under `src/`, `tests/` or `crates/` was changed in this checkout: study 10 built its slice in a worktree that is removed, and left a patch. No spec for the feature is written, and nothing is built.

The second round changed three things in this memo: the signature's format (study 09), what is known of the signature on the real path (study 10), and where embedding and rendering run (study 11). Sections 5.1, 5.3, 6 and 11 carry the changes. A figure from the first round that the second replaced is gone from the text.

READ means read in the tree or in a reference clone. EXECUTED means a script ran and the claim reports its output; the study is named in brackets. INFERRED means reasoned from those. Seconds were taken on a shared four-core machine with the Postgres data directory in memory, so counts, rows and bytes are firm and seconds are indicative.

## 1. The answer

1. **The request can be met, and with less machinery than it proposed.** A file is found by `grep` and by ranked words when its write returns, and by meaning about a third of a second later. On the real path a 4 KB write goes from 14 to 19 ms to 17 to 23 ms, and a 100 KB write to 53 to 65 ms (EXECUTED, study 11). No write waits for an embedding provider or a renderer.
2. **The widest gap today is the vector leg, not the text indexes.** `grep` and the word ranking already find a new file at once, by reading its body at query time. The vector leg never finds a new or edited file until a pass runs, and that missing leg drags the fused rank from 1st to between 110th and 404th, with no warning (EXECUTED, study 02).
3. **Store little, and store it once per file.** One row a pending file holds a trigram signature for `grep` and the file's words with per-chunk counts for ranking. Chunk rows are written with the file. One row per trigram or per word, the shape the request sketched, is rejected on measured cost.
4. **Each stage is at least as accurate as the one before.** Shared share of a rebuild's top ten, at a quarter of the corpus fresh: 0.86 to 0.88 today, 0.98 to 0.99 with material stored on the write, the same after a refresh, 1.00 after a rebuild. Nearly all of the gain arrives at the write. A refresh mostly buys speed.
5. **`grep` stays exact.** A signature only chooses which pending bodies to read. Every candidate is still matched against its live body. A missing or stale signature means the body is read. Built through the tree's own write path and `grep`, 1,200 random greps on the two engines gave the answers of `dev` with no difference, and a rare word over 10,000 pending files read 3 bodies in place of 10,000 (EXECUTED, study 10).
6. **The signature is sized to its file.** 6 bits a distinct trigram, three hashes. A fixed 8,192 bits beats a fixed 4,096, and both lose to a scaled size (EXECUTED, study 09).
7. **Vectors and renderings are brought by a verb, `settle`, that fills named files.** Whether vfs may call it by itself after each write is a choice against a standing ruling, and it is left open in section 12.
8. **An edit re-does only what it changed.** A chunk whose text hash the file already holds keeps its row and its vector. A 100 KB file sends 1 to 6 chunks to the embedder on an edit, not 60.
9. **A batch of 1,000 files or 8 MiB publishes its own index segment in its own transaction.** It never enters the per-file tier. A fold of eight like-sized segments into one keeps about 16 segments live.
10. **Refresh stays on the operator's schedule.** A late refresh makes searches slower in a straight line and loses nothing. The limit to document is about 2,250 pending files for 100 ms added to a search.
11. **Two parts of the request do not hold.** A refresh gains almost nothing from reading stored trigrams and words back, so it keeps reading bodies. A full rebuild every one to four hours does not fit ten million files; it fits smaller mounts.

In one line: write the chunks and one small row with the file, bring the vectors just after it, let refresh fold and rebuild compact, and store nothing per posting.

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
- A single interactive write returns within half a second, as its caller sees it. Embedding does not hold up the write path, and neither does rendering.
- The signature's exact format is chosen by measurement, and the signature is run through the tree's own write path and `grep`.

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

The signature wins. Study 10 then built it through the real path, and it is the one piece that can land alone.

**The signature's format.** EXECUTED (study 09): real files from ten source trees, a fifth of them prose, and grep patterns in classes (identifiers, words, three- and four-character patterns, phrases, alternations, patterns that match nothing). One `grep` over 2,500 pending files on Postgres. The first figure is firm; the milliseconds are indicative.

| Format | Signatures and wrongly read bodies | The pattern mix | An identifier |
|---|---|---|---|
| no signature | 39.5 MB, every body | 103 ms | 95 ms |
| fixed 4,096 bits, one hash | 9.3 MB | 47 ms | 32 ms |
| fixed 8,192 bits, one hash | 6.8 MB | 38 ms | 19 ms |
| the first round: one hash, 2.5 bits a trigram, a power of two | 3.5 MB | 31 ms | 10 ms |
| **three hashes, 6 bits a trigram, sized to the file** | **3.2 MB** | **28 ms** | **9 ms** |

- **A fixed size loses whichever size it is.** A small file wastes it and a large file fills it, and the large file is the costly one to read by mistake.
- **One hash at 2.5 bits lets through about six times the wrong bodies** of three hashes at 6 bits, which stores about 65% more: about 850 bytes for a median file and 1,150 for the mean.
- **Once the size is scaled the rest is close.** 4, 6 and 8 bits a trigram are within about 3 ms at 2,500 files. Blocked and static filters did not win.
- **Storage decides more than format on Postgres.** Under the default column storage 17% of signatures leave the row, and one `grep` over 10,000 files touches 29,295 pages in place of 2,720. The column is `STORAGE MAIN`. `PLAIN` makes a write with a very large signature fail.
- Over 2.2 billion checks of a format, a pattern and a file, no file the matcher found was refused.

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

A vector is searchable when its chunk row commits, on both engines. The question is who waits for the provider. The first round placed embedding after the commit and before the return, under 2 s. The ruling of half a second withdrew that. EXECUTED (study 11): seven mechanisms replayed over the same 14 writes a second, with assumed provider times of 0.2 s at the middle and 2 s at the 99th percentile. No published provider figures could be read, so the times are an assumption.

| Mechanism | Write, p50 / p99 | Writes whose vectors are stored within 1 s / 5 s | Tokens wasted | Requests at once in an outage | The standing ruling |
|---|---|---|---|---|---|
| refresh only, as today | 40 / 40 ms | 1% / 3% | 0 | 0 | allowed |
| wait up to the half second, then cancel | 255 / 450 ms | 76% / 77% | 24% | 16 | allowed |
| wait, then leave the request running | 255 / 450 ms | 94% / 99.9% | 0.3% | 169 | needs a change |
| one task a write | 40 / 40 ms | 94% / 99.9% | 0.3% | 169 | needs a change |
| **one bounded owner calling a verb** | 40 / 40 ms | 94% / 99.9% | 0.3% | 4 | the verb is allowed; the owner needs a change |
| the host calls the verb | 40 / 40 ms | as the owner when called after each write; as refresh when never called | 0.3% | the host's | allowed |
| the next write carries it | 255 / 450 ms | 100% / 100%, and far less on a quiet mount | 68% | 16 | allowed |
| a search carries it | 40 / 40 ms; the search waits 216 ms to 2 s | 97% / 99.9% | 53% | 22 | allowed, as work at read time |

- A bounded wait makes every write six times slower at the middle and throws away a quarter of the tokens, to store three writes in four in time.
- A step that runs just after the write stores 94% within a second and leaves the write as it was.
- A 10,000-file batch is 93 provider requests and 23 million tokens (EXECUTED, study 06). It does not embed inside its call under any mechanism.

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
| `vfs_entries` | new column `index_stamp`; `indexed_epoch = 0` gains the meaning "the fresh tier" | the home and the stamp, for chunks and words; the signature needs neither |
| `vfs_fresh`, new | one row a pending file | everything `grep` and the word ranking need before a fold |
| `vfs_chunks` | rows written in the write's transaction; a partial index over rows whose embedding is NULL | chunks and vectors searchable at commit; pending vectors found in 3 pages, not 3,673 |
| `vfs_gram_epochs` | a state (`building`, `open`, `sealed`, `folded`), `is_base`, `folded_into`; numbers from an identity column | the registry of segments; a writer can publish one |
| the posting and BM25 block tables | none | segments keep their packed form |

`vfs_fresh` in full:

| Column | Holds |
|---|---|
| `entry_id` | the entry's row id; the primary key |
| `body_hash`, `render_generation` | the identity of the text the row was made from; both stand on the entry row already (READ, study 10), and the row counts only while they equal the entry's |
| `sig_tag` | a 60-bit digest of the format, its parameters and the letter-fold table; a row with any other tag is treated as absent |
| `bits` | the signature, first in the row and `STORAGE MAIN` on Postgres; its size is its length |
| `stamp` | the entry's `index_stamp`, for the words |
| chunk lengths | the token count of each chunk, by position |
| words | each distinct word once, with (chunk position, count) pairs, as length-prefixed bytes |

The row carries no rights and no path. A reader joins it to the entry, so every rule that governs the entry governs the row.

**The signature, exactly** (study 09 holds the specification and three worked examples a test can assert):

- A Bloom filter over the file's distinct trigrams. Bits: 6 times the distinct trigrams, rounded up to a multiple of 64, at least 512 and at most 131,072. The cap never binds a file the index gate accepts.
- For a trigram's 24-bit key: `x = key × 0x9E3779B97F4A7C15 mod 2^64`; the three hashes are `h_i = ((x >> 32) + i × ((x mod 2^32) | 1)) mod 2^32` for i = 0, 1, 2; the position is `(h_i × byte length) >> 29`; the lowest bit of a byte is first, as Postgres's `get_bit` counts.
- A reader tests at most 16 trigrams of each AND-group of the pattern's plan, with no document-frequency lookup, and admits a file when any group passes.
- The bit tests go into the statement as one text fragment of integers. Built as expressions, 64 words cost 272 ms on the first call (EXECUTED, study 10).

**Two identities, and why (INFERRED).** A signature is a function of the text alone, so the hash of the text with the rendering's generation is a full identity for it, and a body that returns to an earlier text may reuse an equal signature. Words name chunks by position and segments name chunks by id, and a text that returns to an earlier state has new chunk rows. So the words and the homes keep the stamp of study 05. The signature can therefore be built before the stamp exists.

An entry's home, read from two columns it already has:

| `encoded` | `indexed_epoch` | Served by |
|---|---|---|
| true | 1 or more | that segment, or the one it was folded into |
| true | 0 | its `vfs_fresh` row |
| false | NULL | its body, read at query time |
| true | NULL | nothing; the file has no text to index |

### 6.2 A write of one file, or of a few

1. Before the transaction: hash the body, pass the index gate, split it, count its words, make the signature. The splitter that follows a file's grammar costs 0.23 to 0.33 ms a kilobyte, so past 256 KB the plain splitter takes over.
2. Inside the write's own transaction: the entry and body as today, the chunk rows by the keep rule of 5.4, and the `vfs_fresh` row replaced whole. Two more statements than today.
3. Commit, and return. The answer carries one `info` record when something is left: `pending_vectors` with the count of files and chunks, `pending_rendering` for a binary, or `not_indexable`. A caller is never told a file is searchable when a leg is missing.

On the real path, with the index rows added by wrappers (EXECUTED, study 11; milliseconds at the middle and at the 95th percentile, one caller, both engines local):

| Write | Today | With chunk rows, words and signature | With the plain splitter past 256 KB |
|---|---|---|---|
| 4 KB | 14 to 19 / 17 to 23 | 17 to 23 / 23 to 30 | the same |
| 100 KB | 18 to 20 / 21 to 28 | 53 to 65 / 70 to 78 | the same |
| 1 MB | 24 / 26 to 35 | 325 to 431 / 349 to 465 | 134 to 137 / 171 to 177 |
| 2 MB | 32 to 37 / 44 to 46 | 622 to 634 / 757 to 921 | 240 to 274 / 322 to 333 |
| 100 files of 9 KB | 54 to 60 / 64 to 73 | 210 to 214 / 305 to 321 | not run |

- **Every body the index gate accepts fits half a second**, with the plain splitter past 256 KB. Without it the limit is about 1 MB with no margin.
- **About 100 files fit in one call.** 200 do not. A batch is not the interactive write the limit is about.
- **A network costs more than the index rows.** A write is 13 to 17 statements, so each millisecond of round trip to the database adds about 20 ms (INFERRED from the counts).
- **On SQLite the half second is not kept beside long searches, today or under this design.** With eight writers and four readers the 95th percentile was 0.96 to 2.2 s with no vectors at all. 62 to 76% of a write's time was the wait to open its transaction. With no search beside them the same writers were at 57 ms. The cause was not separated further.

A chunk is kept only when its text hash is unchanged and the splitter, tokenizer and embedder options are the ones it was made under. The text under a chunk id never changes; only its position may.

### 6.2a Vectors and renderings, just after the write

- **A verb, `settle(entries)`,** beside `refresh` and `rebuild`. It reads the named entries' chunks that hold no vector, gives the connection back, asks the provider, and lands each vector in one short transaction under the guard `WHERE id = :chunk AND content_hash = :hash AND embedding IS NULL`. It takes no index lease. For a binary it renders outside any transaction, lands the text under the tree's own guard on the bytes' hash, then the chunks and the fresh row, then hands the entry on for its vectors.
- **Who calls it** is the open choice of section 12. Study 11 prototyped one bounded owner for each file system: it holds entry ids and never text, has at most 4 requests in flight and one a file, at most 10,000 waiting ids, and after a failure pauses from 1 s up to 15 s with one probe at a time. It has no timer and no loop: a task exists only while ids wait. `close()` cancels it and does not wait for the provider. A process that dies loses only the list of ids.
- **Measured** (EXECUTED, study 11; eight writers, four readers, the assumed middle provider). On Postgres the write's 95th percentile was 52 to 79 ms without the owner and 64 to 106 ms with it, and vectors were stored 0.31 s after the write at the middle and 1.1 to 1.4 s at the 95th percentile. On SQLite vectors were stored at 0.56 to 0.70 s and 2.7 to 4.3 s.
- **Nothing was lost or crossed.** After every run each stored chunk was compared with a fresh split of its file and each vector with a fresh embedding of its chunk: 22,791 chunks on the two engines, no difference. Ten edits of a 100 KB file in thirty seconds replaced 16 of 61 chunks and sent exactly 16 texts.
- **A rendering lands the same way.** A 20-page PDF of 1 MB returns from its write in about 25 ms, is found by `grep` at about 365 ms and has its vectors at about 0.6 s. A dense PDF page takes about 11 ms, so 50 pages pass half a second by themselves. A render in a thread stalled the event loop for up to 154 ms; in a process, 7 ms.

What a caller sees, in milliseconds from the start of the write, SQLite / Postgres (EXECUTED, study 11, one caller, the provider fixed at 200 ms):

| Upload | Write returns | `ls`, `glob` | `grep`, ranked words | Vectors |
|---|---|---|---|---|
| a 4 KB text | 25 / 26 | at the return | at the return | 250 / 251 |
| a 100 KB Markdown file | 54 / 69 | at the return | at the return | 301 / 359 |
| a 1 MB PDF of 20 pages | 24 / 28 | at the return | 364 / 367 | 584 / 665 |
| twenty mixed documents | 50 / 52 | at the return | texts at the return; the last binary at 673 / 534 | the last at 881 / 795 |

With the provider at 2 s the vectors land about 2 s later, and in an outage after it ends. `grep` and ranked words found every sampled upload in every run, outage included.

### 6.3 A write of 1,000 files or 8 MiB

The batch builds one compact segment from its own bodies and publishes it sealed, in the batch's own transaction, under a number the identity column mints. Its files' home is that segment from the start. They never enter `vfs_fresh`. `grep` and the word ranking see them at commit. Their vectors are pending: the batch's answer says so, and the next refresh fills them unless `settle` is called for them first.

Below the threshold a batch writes one `vfs_fresh` row a file in one chunked insert.

### 6.4 The readers

- **`grep`** reads the signatures of entries whose home is the fresh tier and whose stamp matches, fetches the bodies the signatures admit, and matches each one. The fresh tier is consulted before the index side under the shared candidate budget, so a file written a second ago is never the one a broad pattern cuts. The cut and its named warning stay as they are.
- **Word ranking** reads the live `vfs_fresh` rows, finds the query's words, and scores chunks under the base's statistics. A word the base lacks takes its rarity from the same read. No counter is stored or kept current. Each source, a segment or the fresh tier, is scored alone and filtered by home before the lists are joined.
- **Vector ranking** reads chunk rows as today. A chunk is in this leg from the commit that stores its vector.
- **Fusion gives a file missing from the vector list that list's lowest score, not zero.** Today the zero sinks a just-written file, and it also sinks a settled file that falls just past the list's end. On the tree's judged set nDCG@10 rose from 0.667 to 0.742 with files pending and from 0.696 to 0.745 with every vector stored (EXECUTED, study 11). The embedder in that test knows words and not meanings, so the test is to be repeated with a real one before the rule is adopted: it changes every fused answer.
- **A search says what is pending**: one `info` record counting the files in scope that are ranked by their words alone. `grep` carries the `pending_rendering` warning that `search` carries today.
- **A search bounds the embedding of its own query** near 1 or 2 s and then ranks by words alone, with a record. Today it waits up to the whole search wall: in an outage searches took 17 s on average (EXECUTED, study 11).
- A reader never waits. No lock is added that outlives a commit, and both engines already serve a read from one snapshot.

### 6.5 Refresh and rebuild

- **Refresh**, on the operator's schedule: read the bodies of pending entries, write a delta segment, move each entry's home by a stamp-guarded update in slices of at most 256, and delete the `vfs_fresh` rows of the entries it just encoded. It never walks the files no index takes; only a rebuild walks the rest (study 10's slice did walk them on every refresh, and that grew with the corpus). It also fills pending vectors by seeking `embedding IS NULL`, renders what a write left pending, and folds eight like-sized segments into one. **Today's refresh does not find such vectors**: 83 chunks left by a close in an outage stayed empty through a refresh and were filled only by a rebuild (EXECUTED, study 11). Until that changes nothing after a write is safe to leave pending. An entry edited while the refresh ran has a new stamp, so the guarded update misses it and it stays pending. Nothing is lost and nothing is served twice.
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

- **Upload, then ask.** A person hands an agent a few documents and asks about them in the same breath. The upload returns in tens of milliseconds. A text is found by word at once and by meaning about a quarter of a second later; a PDF by word at about a third of a second. A search in between ranks the file by its words and says that its vectors are being made. Today that search misses the file on the vector leg and ranks it far down the fused list.
- **A new workspace.** A mount of up to one or two thousand files never needs a scheduler. Its files are served from `vfs_fresh` inside the 100 ms budget, and with no base every statistic comes from the tier itself, which is exact (INFERRED from study 04's young mount and study 08's limit).
- **The edit loop.** An agent reads, edits, writes and greps, many times a minute. Each write replaces one row and is found by the next `grep` through its signature. Only the chunks it changed are sent to the embedder, and never while the agent waits.
- **A host that freezes after each answer.** A serverless host gets no work done after its reply. It calls `settle` before replying, or leaves the vectors to refresh. The answers say which.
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

Each step lands green and is useful alone. The second round moved the signature to the front, because study 10 showed it needs neither the home nor the stamp.

1. The three defects of section 13, which stand alone. The third is required before any fresh tier.
2. Refresh fills pending vectors, by the partial index over `embedding IS NULL`. It is the safety net for everything left pending after a write.
3. The signature alone: the table, the format and its kernel, the tag and `STORAGE MAIN`; the sites that store text (write, edit, append, batch, a landed rendering, both copy paths) and the purge; the reader in `grep`'s scan tier; the reclaim by encoded entry; the migration. Study 10's patch is the map: 22 existing tests break on SQLite and the in-memory store and 2 on Postgres, 18 of them on pinned statement counts, the schema number and the table list.
4. The search changes that stand alone: the fusion rule after a test with a real embedder, the record of pending vectors, the bound on the query's own embedding.
5. The home and the stamp: `index_stamp`, the registry states, stamp-guarded moves, separate leases for refresh and rebuild, the registry publish. Readers check the home.
6. Chunk rows in the write's transaction, by the keep rule, with the plain splitter past 256 KB; the `info` records; the words in the signature's row, with a compiled scan.
7. The `settle` verb, for vectors and then for renderings. Then its owner, if the ruling of section 12 allows one.
8. Batch segments at 1,000 files or 8 MiB, and the fold of eight.

Later, each only on a measurement: a cache of read fresh rows in the server process, the 16-bucket shape, the chunk map, a merge kernel for rebuild and large folds, rendering in a process of its own.

## 12. Choices left to rule

1. **May vfs start work by itself after a write?** The accepted record reads: "Storage owns no background work. Binding beyond this decision: reapers, derivations, and propagation run inside explicit verbs (reindex/admin family) or at read time — never a daemon, thread, or timer owned by a backend" (READ, study 11, which cites the record and the memo it came from; the memo also rejects a flusher "in the MCP server" and "everywhere else"). Its reasons were that a flusher needs a home and a crash story, and that work in a verb can be tested. Three ways: (a) one bounded owner in the file system that calls `settle`, with the ruling restated, for example "a file system may own a bounded, untimed task that runs an explicit verb, where losing the task loses nothing that refresh does not find"; (b) the owner only in the served process, with library callers calling the verb; (c) no owner: the verb exists and each host calls it. Under (c) a host that does nothing keeps today's gap for vectors and for every PDF. The tree already holds three tasks of this kind (READ, study 11: the SQLite planner statistics task, the kernel store's write-behind, the MCP server's tracked writes).
2. **Whether the owner is on by default** where an embedder is configured. It moves token spending from the operator's schedule to the time of the write.
3. **The fusion rule** for a file missing from the vector list. It changes every fused answer, not only fresh ones.
4. **A body altered behind the store.** A pending body changed in the table without vfs keeps its old hash, so its old signature speaks for it and a `grep` can miss the new text until a pass. An indexed file already behaves so; a pending file today does not. Three existing tests pin today's behaviour (study 10).
5. **Where the bit test runs on SQLite.** Study 09 fetches the bits and tests them in the engine; study 10 ran a function registered on the connection, inside the statement, which keeps `LIMIT` after the test. Both gave right answers. They differ by under 2 ms at 2,500 files.
6. **The size at which the plain splitter takes over**: 256 KB is proposed.
7. **Rendering in a process of its own**, or in a thread with its stalls.
8. **Whether half a second is a promise on SQLite** beside concurrent searches. It is not kept today.
9. **Whether a batch over the threshold may leave its vectors to the next refresh**, as section 6.3 has it, and that a batch over about 100 files may take longer than half a second.
10. **Whether the fresh tier keeps a cap with a named warning**, as the overlay has at 25,000, or has none.
11. **The rebuild cadence to document for large mounts**: daily at ten million files.
12. **Moved chunk rows**: updated in place first, with the map as the later step.

## 13. Found beside the request

Each is written as a spec in a work directory of its own.

- **A ranked search can miss a block its top results need.** `select_blocks` weighs a later term's block against earlier terms only. EXECUTED here: with maxima 3.0 and 1.0 and a threshold of 3.5, the weak term's block was not chosen although a chunk in both scores 4.0. [Spec](../2026-12-23-the-second-round-of-a-ranked-search-fetches-every-block-its-top-can-need/spec.md).
- **The scorer walks every block once a term.** READ at `crates/vfs-core/src/lexical.rs:1029`; half of a search's time at 61 segments (EXECUTED, study 07). [Spec](../2026-12-23-the-scorer-visits-each-block-once/spec.md).
- **A partial caller's search counts text an entry no longer holds.** EXECUTED here on SQLite: a caller granted read after a rewrite saw a document count for a word the file had lost. [Spec](../2026-12-23-a-partial-callers-search-counts-only-the-text-an-entry-holds-now/spec.md).
- **A file the index refuses is read by every unscoped call.** READ at `indexing.py:122` and EXECUTED in study 02 on both engines. [Spec](../2026-12-23-a-grep-skips-a-file-the-index-refuses-when-it-cannot-match/spec.md). Study 10's slice removed this cost for `grep` as a side effect, since such a file keeps its signature.

Noted and not made a spec:

- A broad `grep` whose index side fills the 25,000-candidate budget never reads a pending file, and says so by name (READ, `grep.py:363` to `369`). Section 6.4 answers it by consulting the fresh tier first.
- On Postgres each vector is stored by its own update. A set-based update took 23 s against 42 s at 256 dimensions and barely differed at 384 (EXECUTED, study 06). It matters less once a write embeds only changed chunks.
- Files under `/tmp` are marked encoded with no index and are read by a second scan in `grep`; they carry a signature nothing asks (READ, study 10). The generic dialect floor writes signature rows it never reads.
- The `search` overlay shares the scan tier's code and still reads every pending body until the words are stored (EXECUTED, study 10).

## 14. The strongest arguments against

- **The merged row reads nearly the whole tier on every search.** A common word reads 13 MB at 2,500 pending files. On one machine that is inside the budget. On a 1-gigabit link between vfs and Postgres the limit falls to about 1,100 files (INFERRED, study 08). It is a read in proportion to the tier and not to the answer, and the tier is bounded only by a schedule vfs does not control. The reply: ranked search is under a tenth of agent calls, today's overlay reads 23 MB for the same files and ranks worse, and the 16-bucket shape is a change inside the same table if a network proves to be the limit.
- **Freshness of the vector leg depends on a process staying alive.** On a host that freezes or restarts after each answer no vector is stored until the next refresh, and every answer looks healthy but for an `info` record a caller may ignore. A bounded wait inside the write has no such failure and needs no change to the ruling. The reply: the wait spends 250 to 450 ms on every write, most of whose files nobody searches in the next second, and does nothing for a long PDF. A host that cannot keep a process alive can call `settle` and wait, which is the same thing by choice.
- **A fourth exception makes the ruling a formality** unless it is restated with a test that can fail. The wording proposed has one: losing the task must lose nothing that refresh does not find.
- **Kept chunk ids remove a protection.** Today a new id on every split makes an old segment's postings match nothing. With kept ids a chunk can stand in an old segment and in the fresh tier at once, and today's single scoring call then counts it twice (EXECUTED, study 08). The design depends on scoring each source alone and filtering by home.
- **It is a large change for a gap that is partly closed.** `grep` and word ranking already find a new file. The reply: the vector leg and the fused rank do not, every reader pays 10 KB a pending file a call, and step 4 alone closes the worst of it.

## 15. Not checked

- The whole design on the real write path. The signature alone was built through it (study 10). The chunk rows and the words ran through wrappers around it (study 11), and the home and the stamp on prototype tables only.
- A real embedding provider. Every latency is an assumption, and the fusion test used an embedder that knows words and not meanings.
- What agents grep for. The pattern mix that chose the signature's format is assumed, and its corpus is a fifth prose with no rendered documents.
- Staged races on the signature's write sites, the migration of an existing mount, and the tests written before the code: study 10 wrote its tests after.
- A database on another host, several processes on one Postgres, and more than 5,000 files behind the prototype of `settle`.
- Why a SQLite write waits so long to open its transaction beside long searches.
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
