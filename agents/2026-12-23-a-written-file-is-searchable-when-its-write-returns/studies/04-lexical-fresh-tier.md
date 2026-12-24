# The lexical fresh tier: what a write stores so `search` ranks a file at once

Study 04 of seven. Checked against `dev` at `87160619`. Scripts and raw JSON are in `spikes/04-lexical/`.

## Terms

- **Chunk**: the piece of a file that `search` ranks. One row of `vfs_chunks`.
- **Posting**: one fact, "this chunk holds this term `tf` times and is `dl` tokens long".
- **Block**: up to 128 postings of one term, packed in three byte strings. The scorer reads blocks.
- **Segment**: one built index epoch, a base or a delta. The **live set** is the base and its published deltas.
- **Fresh tier**: rows a write stores itself, for files no segment holds in their present version.
- **`df`, `N`, mean length**: how many chunks hold a term, how many chunks exist, how long they are. **`idf`** is the weight BM25 gives a term, from `df` and `N`.
- **Ghost**: a posting of a chunk whose file has since been rewritten.
- **WAL**: the write-ahead log, the bytes an engine writes to make a commit durable. A **full page image** is the whole page Postgres logs the first time a page changes after a checkpoint.

## Answer in short

1. Store one row per (term, write call), in the block encoding the segments already use. The scorer reads it unchanged.
2. Score fresh chunks under the base's stored `idf` and mean length. A term the live set lacks takes its `idf` from the fresh tier. This is the rule a delta is built under today.
3. That rule keeps 99.4% to 100% of a full rebuild's top ten in the ordinary query groups, with up to 25% of the base fresh. Today's overlay keeps 85% to 99% of it. The overlay's loss is not statistics. It scores a whole file as one document where the index scores chunks.
4. `encoded = false` already hides a rewritten file's segment postings at once. The write needs no delete there. In the fresh tier, the absence of the chunk row is the same answer.
5. Two defects in the live tree were found on the way. Round two of the lexical leg drops blocks it needs. A partial caller's statistics count superseded bodies. Both are below.

## 1. The corpus and its terms

EXECUTED (`distribution.py`). 26,604 distinct text files from ten checkouts, cut by the production splitter and tokenizer: 172,935 chunks, 17,003,319 postings, 599,086 distinct terms, 6.2 bytes a term.

| | mean | median | p90 | p99 |
|---|---|---|---|---|
| file bytes | 10,132 | 2,265 | 27,072 | 122,006 |
| chunks a file | 6.5 | 2 | 16 | 71 |
| tokens a chunk | 221 | 240 | 323 | 391 |
| **distinct terms a chunk** | **98** | **99** | **161** | **204** |
| (term, chunk) pairs a file | 639 | 139 | 1,738 | 7,291 |
| distinct terms a file | 267 | 119 | 712 | 1,873 |

The reference deployment's median file is 4 KB. The 1,444 files of 3.5 to 4.7 KB average 2.7 chunks, 250 (term, chunk) pairs and 190 distinct terms. The commonest term, `the`, is in 63% of chunks. The corpus is code and technical prose. Business documents are not in it.

## 2. The stored shapes

- **A, loose**: `(term, chunk_id) -> tf, dl`, one row a pair.
- **B, block**: `(term, write call, block number) -> three byte strings`, built by the shipped `LexicalBuilder`.
- **C, forward**: `chunk_id -> every term and its tf` in one byte string. A query reads all of them.
- **D, body**: no index row. Bodies are fetched and counted at query time by the shipped kernel, as today.

### What a write costs

EXECUTED (`storage.py`), into a tier already holding 2,500 files. Rows and bytes are per file. "Binds" is rows times columns for a multi-row `INSERT` of the call. The product's bulk path is `COPY` on Postgres and `executemany` on SQLite, and neither spends that budget. These calls were random files, whose mean is larger than the median file.

| Files in the call | | A | B | C | D |
|---|---|---|---|---|---|
| 1 (4 KB file) | rows | 256 | 196 | 2.6 | 0 |
| | payload bytes | 7,631 | 7,438 | 2,381 | 0 |
| | Postgres WAL bytes | 32,146 | 31,899 | 2,858 | 0 |
| | SQLite WAL bytes | 2,723,181 | 2,647,704 | 57,975 | 0 |
| 1 (random file) | rows | 456 | 212 | 4.5 | 0 |
| | binds a call | 1,825 | 1,483 | 18 | 0 |
| | Postgres WAL bytes | 59,852 | 35,823 | 6,980 | 0 |
| 10 | rows | 481 | 190 | 4.8 | 0 |
| | binds a call | 19,248 | 13,265 | 192 | 0 |
| | Postgres WAL bytes | 60,855 | 30,785 | 6,201 | 0 |
| 100 | rows | 586 | 118 | 5.9 | 0 |
| | binds a call | 234,200 | 82,390 | 2,360 | 0 |
| | Postgres WAL bytes | 134,991 | 20,918 | 6,668 | 0 |
| 1,000 | rows | 584 | 64 | 5.9 | 0 |
| | binds a call | 2,336,400 | 446,600 | 23,600 | 0 |
| | Postgres WAL bytes | 72,113 | 12,777 | 6,539 | 0 |

Two facts matter more than the table.

**B compacts itself as calls grow.** Its unit is the call, so a call of 1,000 files stores 64 rows a file where a call of one stores 212. A large write needs no second path for BM25. The same code writes both ends.

**Postgres WAL is higher after a checkpoint.** EXECUTED (`churn.py`): 500 one-file calls just after the server's own checkpoint cost 165,293 bytes a file for B, 336,951 for A and 10,337 for C. Full page images make the difference: 21, 46 and 0.6 a file. Term keys land all over the index, so each write touches many pages. The surcharge is bounded by the tier's own pages, once per checkpoint. Some rows of the table above caught a checkpoint (A at 100 files).

**SQLite pays by the page.** Its pages are 16 KB, and 196 scattered keys touch about 160 of them. One 4 KB file costs 2.6 MB of WAL under A or B, and 58 KB under C. The store step took 6.4 ms for B and 2.8 ms for C.

Tier size on disk, B: Postgres 95 MB at 2,500 files and 403 MB at 10,000. SQLite 24 MB and 101 MB. A on Postgres is 167 MB and 674 MB.

### What a query costs

EXECUTED (`storage.py`). One statement for each, except D, which issues one per 32 MB of bodies. "Rare" terms are in 2 to 20 chunks of the first 2,500 files. "Common" are the commonest. Seconds cover fetch, shaping and scoring. The machine was shared at a load of 15 to 22 on four cores, so read them as indicative.

Rows and bytes read, the same on both engines:

| Tier (files) | Query | A | B | C | D |
|---|---|---|---|---|---|
| 100 | 1 rare | 1, 0.03 KB | 1, 0.01 KB | 614, 0.5 MB | 100, 0.9 MB |
| | 3 common | 956, 26 KB | 158, 4 KB | same | same |
| | 8 common | 2,347, 62 KB | 424, 11 KB | same | same |
| 1,000 | 3 rare | 13, 0.4 KB | 8, 0.1 KB | 6,510, 6.1 MB | 1,000, 10 MB |
| | 3 common | 11,034, 294 KB | 1,662, 51 KB | same | same |
| 2,500 | 1 rare | 6, 0.2 KB | 6, 0.1 KB | 16,124, 15 MB | 2,500, 25 MB |
| | 3 rare | 26, 0.8 KB | 19, 0.3 KB | same | same |
| | 8 rare | 68, 2 KB | 47, 0.7 KB | same | same |
| | 1 common | 9,983, 270 KB | 1,429, 46 KB | same | same |
| | 3 common | 27,688, 739 KB | 4,104, 128 KB | same | same |
| | 8 common | 67,576, 1.8 MB | 10,904, 315 KB | same | same |
| 10,000 | 3 common | 112,888, 3.0 MB | 16,433, 533 KB | 65,264, 60 MB | 10,000, 101 MB |
| 25,000 | 3 common | 284,284, 7.6 MB | 40,920, 1.3 MB | 162,868, 150 MB | not run |
| | 8 common | 698,638, 18.5 MB | 108,509, 3.3 MB | same | not run |

Milliseconds, SQLite / Postgres:

| Tier (files) | Query | A | B | C | D |
|---|---|---|---|---|---|
| 1,000 | 3 rare | 1 / 1 | 1 / 1 | 44 / 63 | 233 / 196 |
| | 3 common | 30 / 38 | 15 / 11 | 86 / 98 | 164 / 188 |
| 2,500 | 3 rare | 1 / 1 | 0.4 / 1 | 119 / 154 | 553 / 391 |
| | 3 common | 86 / 140 | 9 / 21 | 97 / 251 | 574 / 318 |
| | 8 common | 148 / 422 | 21 / 50 | 169 / 394 | 438 / 311 |
| 10,000 | 3 common | 163 / 1,176 | 65 / 161 | 567 / 857 | 2,340 / 892 |
| | 8 common | 705 / 2,548 | 170 / 498 | 1,137 / 1,700 | 2,331 / 958 |
| 25,000 | 8 common | 3,175 / not run | 1,457 / not run | 3,807 / not run | not run |

C's shaping ran in Python. A Rust kernel would cut that part. It would not cut the bytes read.

Reading of the four:

- **D** reads every fresh body on every query, whatever the query.
- **C** reads every fresh chunk's terms on every query. It moves 60% of D's bytes. That breaks the rule that a read costs in proportion to what it returns.
- **A** reads the right rows, but one per chunk. It is about seven times B's rows on a common term.
- **B** reads one small row per (term, write call). It is the cheapest read at every size.

## 3. The scorer seam

READ. The overlay already turns counted postings into blocks at query time: `_overlay_blocks` sorts them, pages them by 128 and calls `encode_block` (`src/vfs/storage/backends/database/search.py:847-876`). `score_blocks` then ranks them. Shape B removes the fetch of bodies, the count and the encoding. Its stored bytes go straight into `ScoreBlock`. No kernel changes.

EXECUTED (`storage.py`): B's stored blocks were scored by the shipped `score_blocks` with no re-encoding.

**A fresh block has no stored bound.** A `ScoreBlock` carries the highest weight its block can give, and the scorer skips blocks that cannot matter. A fresh block can take the formula's own ceiling, `idf * (k1 + 1)`. It is always at or above the true maximum. A loose bound costs skipped work, never a wrong rank.

**Score the two tiers apart, then merge.** A chunk lives in one tier, so the merge is exact. READ: this is what the leg does with the overlay's hits (`search.py`, `hits.update(overlay)`). A loose fresh bound mixed into the segments' call would raise the "still to come" sum and weaken its skipping. The fresh call must rank all its chunks, not the top 1,000, because ghosts take places in the list. The overlay already ranks to `SCAN_TIER_BUDGET`.

**Rounds one and two stay as they are.** Round one fetches at most eight blocks a term a segment. Round two fetches chosen later blocks by key. Neither reads the fresh tier. The fresh fetch is one statement, `term IN (...)`, cut by the membership budget. Its row count is bounded by query terms times write calls in the tier, plus full blocks. It is not bounded by query terms alone, so the tier needs a size limit.

**If `idf` moves, stored bounds must move with it.** EXECUTED (`pruning.py`, 269 queries, base of 12,000 files, 2,500 fresh): changing `idf` to the summed value over unscaled bounds gave 3 wrong top tens. Scaling each bound by the `idf` ratio and by the mean-length ratio gave none. Both counts use the corrected block choice described next. Under the recommended statistics rule nothing moves, so nothing is rescaled.

### Statements a search issues

EXECUTED (`ghosts.py`, SQLite, a small mount with no vector leg): 9 statements for a whole-view caller on a clean index, and 13 with one unindexed file. The four extra are the nominees, the surrogate ids, the bodies and the preview bodies, less the second overlay probe, plus a generation read. A partial caller issued 12 clean, with rights already cached.

INFERRED, for the lexical part of a whole-view search over the fresh tier:

| | today, dirty files present | A | B | C |
|---|---|---|---|---|
| fresh postings | body fetches, one per 32 MB | 1 | 1 | 1, whole tier |
| chunk to entry, with gates | nominees 1, surrogates 1 | 1 | 1 | 1 |
| fresh `N`, only when the live set lacks a term | 0 | 1 | 1 | 0 |
| preview | bodies 1 | the shared chunk text read | same | same |

The probe for files neither tier holds, such as unrendered binaries, stays in every shape.

### A defect found in round two

EXECUTED (`round_two.py`): the shipped `chunk_ranking` was compared with scoring every block, on a real mount of 8,000 files after a real `rebuild`.

| Queries | Top ten differs | Top one differs | Any of 1,000 differs |
|---|---|---|---|
| 200 phrases of 2 to 4 words | 15 | 5 | 42 |
| 100 sets of 3 common words | 34 | 18 | 43 |

For the query `type next mut option`, the best chunk in truth scored 15.075. The two rounds gave it 11.979.

READ, the cause: `select_blocks` takes terms from the highest maximum down, and counts as "still to come" only the terms after the current one (`crates/vfs-core/src/lexical.rs`, `select_blocks`). A chunk not seen in round one can hold a later block of a strong term and a later block of a weak term. The strong block is chosen. The weak one is judged alone and dropped. The chunk then loses that part of its score. The module says the choice is exact (`src/vfs/models/lexical.py`, `select_blocks`). It is not when two or more query terms have over 1,024 postings, which most words will at 100,000,000 chunks.

EXECUTED (`pruning.py`): counting every other overflowing term's maximum as still to come gave no wrong ranking in 269 queries, at depth 10 and at depth 1,000. At the shipped depth of 1,000 it fetched 24,897 later blocks in place of 21,149, which is 18% more. The shipped choice was wrong on 92 of the 269.

This is separate from the fresh tier and should have its own spec. It bears on this study in one way: today's index leg is itself not exact, so "parity with a rebuild" below was measured with every block scored.

## 4. Statistics

READ, today. The overlay weighs a term by the base's stored `idf`, and by the overlay's own count only when no segment holds the term. Mean length is the base's (`_overlay_blocks`). A delta is built the same way (`lexical.py:198`). The summed `df` and `N` in `TermStatistics` reach a whole-view caller's export, not the scores: `chunk_ranking` uses each slot's stored `idf`.

EXECUTED (`ranking.py`). A base of 20,000 files, 130,631 chunks. Then 1, 5, 12 and 25% of that number arrives fresh: all new files, all rewrites, or half of each. A rewrite swaps a fifth of the lines, or one time in four replaces the body. The truth is a full build of the final corpus with chunk ids kept. Files are ranked by their best chunk, and every rule scores live chunks only. Queries of one to four terms were sampled from chunks.

The rules:

- **overlay**: today. A fresh file is one document of its whole body.
- **base**: fresh chunks under the base's `idf` and mean length. A new term takes its `idf` from the fresh tier.
- **df zero**: as base, but a new term is weighed as if in no document.
- **summed**: `df` and `N` added over both tiers, ghosts still counted.
- **live N**: as summed, with `N` and mean length exact and `df` still counting ghosts.
- **exact**: all three exact, as SQLite's FTS5 keeps its totals. It equalled the truth on every query, which checks the harness.

Shared share of the top ten, the three kinds of change pooled. In brackets, queries whose first result changed.

| Query group | Fresh | overlay | base | df zero | summed | live N |
|---|---|---|---|---|---|---|
| from an old file, 450 queries | 1% | 0.991 (1) | 1.000 (0) | 1.000 (0) | 1.000 (1) | 1.000 (1) |
| | 5% | 0.962 (22) | 0.998 (0) | 0.998 (0) | 0.999 (0) | 0.999 (0) |
| | 12% | 0.918 (32) | 0.996 (2) | 0.996 (2) | 0.999 (0) | 0.997 (0) |
| | 25% | 0.878 (50) | 0.996 (2) | 0.996 (2) | 0.998 (1) | 0.994 (4) |
| from a fresh file, 450 | 1% | 0.967 (70) | 0.998 (0) | 0.981 (3) | 0.999 (0) | 0.999 (0) |
| | 5% | 0.937 (78) | 0.998 (0) | 0.987 (2) | 0.999 (0) | 0.999 (0) |
| | 12% | 0.914 (100) | 0.996 (1) | 0.981 (8) | 0.997 (0) | 0.995 (0) |
| | 25% | 0.855 (108) | 0.994 (1) | 0.981 (8) | 0.997 (1) | 0.995 (4) |
| holds a term the base lacks, 300 | 1% | 0.980 (48) | 0.997 (0) | 0.990 (0) | 1.000 (0) | 1.000 (0) |
| | 25% | 0.912 (65) | 0.997 (0) | 0.988 (3) | 0.997 (0) | 0.995 (0) |
| a new word in most fresh files, 150 | 1% | 0.715 (36) | 0.995 (0) | 0.609 (19) | 0.998 (0) | 0.999 (0) |
| | 5% | 0.646 (53) | 0.997 (0) | 0.587 (39) | 0.998 (0) | 0.998 (0) |
| | 12% | 0.663 (67) | 0.995 (1) | 0.557 (56) | 0.993 (3) | 0.995 (1) |
| | 25% | 0.657 (74) | 0.983 (0) | 0.554 (52) | 0.983 (0) | 0.991 (0) |

The share of the top fifty agrees to within 0.01 for base, summed and live N. Rank-biased overlap, a measure that weighs the top of the list most, tells the same story: at 25% fresh, from a fresh file, it is 0.836 for the overlay, 0.994 for base and 0.997 for summed. All are in `raw/ranking.json`.

What the table says:

- **The overlay is the outlier.** It puts a queried fresh file in its own top ten 228 times of 450 at 25% fresh, where a rebuild does 271. A long file is scored as one long document and its best passage is diluted.
- **Base, summed and live N cannot be told apart in use.** They differ in the third decimal.
- **`df` zero is wrong**, and the October memo's worst case is why. A new word common to an upload (a project name) gets the highest weight there is and swamps the rest of the query.

**A young mount.** EXECUTED (`ranking.py small`): a base of 1,000 files and new files at once and five times its size. Base kept 0.978 to 0.992 of the top ten, summed 0.995 to 1.000, the overlay 0.58 to 0.84. Even here the base rule holds. The run at twenty times was killed for memory. A mount with no base at all must take every figure from the fresh tier, as the overlay does now.

### What each figure costs to read

- **Fresh `df`**: free. Every fresh posting of a query term is read to score it, so the count is the sum of the blocks' counts.
- **Fresh `N` and total length**: EXECUTED, an aggregate over one small row a chunk took 1.3 ms on SQLite and 6.2 ms on Postgres at 2,500 files (16,124 rows), and 9 and 48 ms at 25,000. Two integers on the entry row, chunk count and token count, cut this to one row a file and add no row (INFERRED).
- **A maintained counter**: one hot row, updated by every write. That is 30 updates a second at the daytime peak and 50 at night, against AGENTS.md "Per file write". It is refused. It would buy a third decimal.
- **Exact `df`**: needs every block of every query term decoded to subtract ghosts. For a whole-view caller at 100,000,000 chunks that is unbounded. It is refused.

## 5. Ghosts

**In the live segments the rule exists and costs nothing.** READ: a content write sets `encoded` to false (`writes.py`, `_material_values`). The step from ranked chunks to files demands `entry.encoded` (`search.py:560`). So in the write's own commit every old segment posting of that file stops answering. No delete in the live set is needed. The fold must still delete the file's old `vfs_lex_docs` rows when it sets `encoded` back to true, as `publish_delta` does now.

Deleting `vfs_lex_docs` rows inside the write was considered. It adds one statement a write, and touches rows a rebuild or refresh may be deleting. It buys nothing the flag does not give.

**In the fresh tier, the chunk row is the liveness answer.** READ: `vfs_chunks.id` is an identity (`src/vfs/models/rows.py:675-692`), and a re-split deletes the entry's chunk rows and inserts new ones. An old id is never reused. A fresh posting whose chunk id has no row is a ghost.

EXECUTED (`churn.py`, 1,000 ids at 2,500 files): naming chunks to entries through the chunk table took 12.1 ms and 905 buffers on Postgres. A compact table of its own took 14.8 ms and 172 buffers. On SQLite it was 10.9 and 12.6 ms. The chunk table serves warm. Its colder worst case is about 900 pages.

**One file rewritten ten times.** EXECUTED (`churn.py`): 100 files of a 2,500-file tier, each rewritten ten times.

| | Old blocks left | Old blocks deleted too |
|---|---|---|
| block rows, from 680,216 | 1,030,823 | 695,353 |
| rows a 3-term query reads, from 3,056 | 5,163 | 3,106 |
| Postgres WAL a rewrite | 57,983 bytes | 72,504 bytes |
| Postgres / SQLite ms a rewrite | 5.5 / 14.1 | 6.5 / 19.9 |

Leave them. What accumulates is one set of blocks per write, not per file, and the next fold drops it. The delete needs the old terms, so it must tokenize the old chunks. It also cannot remove a block that a many-file call shared between files. The cost of leaving them is that the tier is bounded by writes, not files. A limit on the tier must count writes.

One search reads one snapshot. READ: reads run at `REPEATABLE READ` on Postgres (`dialects.py:543`) and in one snapshot on SQLite. A rewrite that commits between the posting read and the chunk read cannot make a file vanish.

## 6. Chunks

READ. Chunk rows must exist when the write returns, since both ranked legs work by chunk. The fresh tier's document ids can be `vfs_chunks.id`. The write must learn those ids before it builds blocks. The bulk insert path returns nothing, so the ids need `RETURNING`, or a range reserved from the sequence first (INFERRED).

EXECUTED (`storage.py`): a chunk row stores its text again. For the 4 KB file that is 2.6 rows, 4,391 payload bytes, 4,622 bytes of Postgres WAL and 124,701 of SQLite WAL. For the mean of a 1,000-file call it is 5.9 rows and 10,200 bytes of Postgres WAL. Just after a checkpoint a one-file call cost 17,896. This is not new cost: `refresh` writes the same rows today, minutes later.

## 7. Permissions

READ. No lexical row carries rights. Rights are `owner_id`, `everyone_level` and the path, all on the entry (`rights.py:192`). `vfs_lex_docs` gives chunk to entry, and `Visibility.holds` judges the entry row. For a partial caller, `visible_lexicon` counts `N`, length and `df` over visible chunks only.

**A fresh row must carry no rights.** It must join to its entry. A copy of rights on a posting would go stale at the next grant and would have to be rewritten by it. The join is chunk id to `vfs_chunks` to `vfs_entries`, then the same `holds`.

**Statistics.** A whole-view caller uses the base rule. A partial caller must count over what they may see: fresh visible chunks in `N`, in length and in `df`. That is cheap, because every fresh posting of the query's terms is read already. The export of `df` to a partial caller must come from that count.

**A leak in the live tree.** EXECUTED (`ghosts.py`): `/pub/plan.txt` held the word `falcon`, was indexed, was rewritten without it, and only then was a caller granted read on `/pub`. Before the next refresh, that caller's search exported `df` of 1 for `falcon`. After a refresh the term was gone. By guessing the word, the caller confirmed it was in a body they never had the right to read. READ, the cause: `_visible_corpus` and `_visible_chunks` join documents to entries without asking for `encoded` (`lexical.py:564-650`). The fix is that one predicate in both. With a fresh tier it is required for correctness too, or a rewritten file counts twice in `N`.

## 8. At the reference deployment

INFERRED from the measured rows and bytes. Multipliers: 50,000 single-file writes a working day, 100,000 at the ceiling, over eight hours. Ranked searches are under a tenth of 150,000 calls, taken as 15,000.

| A day of single-file writes | A at 50,000 | B at 50,000 | B at 100,000 | C at 50,000 |
|---|---|---|---|---|
| fresh index rows (corpus mean per file) | 32 million | 13 million | 27 million | 0.3 million |
| WAL with no page images | 3.0 GB | 1.8 GB | 3.6 GB | 0.35 GB |
| WAL at the after-checkpoint rate | 17 GB | 8.3 GB | 17 GB | 0.5 GB |
| WAL of the fold's deletes | 2.7 GB | 0.6 GB | 1.3 GB | 0.3 GB |

The row counts use the corpus mean (639 pairs, 267 terms a file). The WAL figures use the measured one-file calls, whose files were somewhat smaller, so they are low by up to a third. The chunk rows add 0.4 to 0.9 GB at 50,000, already paid today. The true figure for B lies between the two WAL rows and falls with a longer checkpoint interval.

| Refresh every | Tier when it runs, 50,000 / 100,000 a day | B on Postgres |
|---|---|---|
| 1 minute | 104 / 208 files | 4 / 8 MB |
| 5 minutes | 521 / 1,042 | 20 / 40 MB |
| 15 minutes | 1,563 / 3,125 | 59 / 119 MB |

A 3-common-term search against the 1,563-file tier reads about 2,600 rows and 80 KB from B. Today's overlay reads about 1,560 bodies and 16 MB. Over 15,000 searches, against a full tier, that is about 1.2 GB a day against 240 GB.

The nightly batch is 100 calls of 10,000 files. At B's 1,000-file rate a call would add 640,000 rows. A 10,000-file tier costs a common 3-term search 161 ms on Postgres. Those files should land as a delta segment, or be folded at once. Study 07 owns that threshold. From the read side, a call of 1,000 files is already a few rows a term, so BM25 sets no lower threshold.

## Recommendation

**Shape: B.** One table, `vfs_fresh_postings (term, seq, block_no, doc_count, doc_ids, tfs, dls)`, keyed `(term, seq, block_no)`. `seq` is the write call's first chunk id, which is unique. The bytes are the segment's own encoding. A write adds one insert to it and updates nothing.

**No fresh document table.** `vfs_chunks` names the entry and says whether the chunk is live. The entry row gains two integers, its chunk count and token count, for fresh `N`.

**Statistics: base.** The live set's stored `idf` where it has the term. Otherwise `idf(fresh df, N + fresh N)`. The base's mean length. No bound is rescaled, no counter is kept, and a file's score hardly moves when a refresh folds it.

**Fold and limits.** The fold rebuilds from chunk rows, not by merging these blocks. The tier has a limit counted in writes, and reaching it asks for a refresh early.

**Two fixes go first**, each its own spec: the block choice in round two, and the `encoded` predicate in the partial caller's counts.

## The strongest argument against

Shape C is far simpler, and at a five-minute refresh it is good enough. It could be one more column on `vfs_chunks`: no table, no term-keyed index, nothing to delete at a fold, and a rewrite removes its own ghosts. It writes a fifth of B's Postgres WAL, and a sixteenth after a checkpoint. On SQLite it writes a forty-fifth. At 521 files it would read about 3 MB and take some 20 to 50 ms. That is far better than today and unnoticed by a caller.

The case for B is that C's cost does not depend on the question. Every search reads the whole tier, so a late refresh, a burst or a nightly batch slows every search at once. At 10,000 files C reads 60 MB a search, and B reads 1 KB for three rare words. If the refresh were guaranteed to run every five minutes and batches always skipped the tier, C would win. SQLite is the place where C is most tempting: 2.6 MB of WAL for a 4 KB file is a poor trade for a local store.

## Not checked

- Seconds on a quiet machine. Every timing here was taken under heavy load from other work.
- Common-term queries at 25,000 files on Postgres, and today's overlay at 25,000 on either engine.
- Dead rows on Postgres after days of fill and fold, and whether vacuum keeps up.
- Many writers inserting common terms at once into B's index on Postgres.
- An engine-native index: a Postgres `tsvector` with GIN, or an FTS5 table on SQLite.
- A small page size for the fresh table on SQLite, or a Rust kernel for shape C.
- The vector leg, fusion, and the ranking of a corpus of business documents. Human relevance judgements were not used, only agreement with a rebuild.
- Whether the round-two defect changes final `search` answers after fusion with a vector leg.
