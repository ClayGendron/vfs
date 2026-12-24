# Compaction and the batch threshold: fold from bodies, seal batches of 1,000 files, bound the live segments

Study 07 of seven. Checked against `dev` at `87160619`. READ means read in source, cited by path and line. EXECUTED means run, naming a script in `../spikes/07-compaction/`. INFERRED means reasoned from those. Paths without a directory are under `src/vfs/storage/backends/database/`.

The machine had four cores and a load average of 10 to 22. Counts and bytes are firm. Seconds are indicative.

## 1. The answer

| Question | Answer |
|---|---|
| Refresh: fold stored rows, or read bodies again? | **Read bodies again.** It is cheaper than streaming loose rows from 1,250 files up, on both engines, and about equal at 100. |
| What is the fresh tier for, then? | Only for serving queries until the next refresh. Its shape is free of any duty to the fold. |
| Rebuild: extract again, or merge posting rows? | Extract again now. A merge gives the same rows, reads 4.5 times fewer bytes, and saves a sixth to a third of the client CPU. It becomes worth building for large tier folds. |
| When does a write build its own segment? | At **1,000 files or 8 MiB of body text**, whichever comes first. |
| Why there? | The segment is the cheaper write from one file up when compared with loose rows. What limits it is the number of live segments readers must visit. |
| How many live segments? | At most about **16**. Nothing today holds that bound at the stated cadences; a fold of eight equal-sized segments into one does. |
| Who starts a refresh? | The operator's schedule, plus a signal from a writer that finds the fresh tier over its limit. The writer never does the fold inside its call. |

## 2. Terms

- **Posting**: one fact, "this file holds this trigram" or "this chunk holds this word so many times".
- **Segment**: one built index, a *base* or a *delta* over it. Its postings are packed, one row a trigram and one row per 128 postings of a word. The code calls it an epoch.
- **Live set**: the segments a query must read, which are the base and its published deltas. **K** is their number.
- **Fresh tier**: rows a write stores for files no segment holds yet. **Loose rows** are the plainest form, one row a posting.
- **Fold**: any step that turns several things into one segment. A refresh and a rebuild are folds.
- **Sealed segment**: one that no ordinary refresh rewrites.
- **WAL**: the write-ahead log, the bytes an engine writes to make a commit durable. Postgres also logs a whole page the first time it changes after a checkpoint.
- **Tombstone**: a posting whose file was rewritten or deleted, so it must not count.
- **Kernel**: a compiled function in the Rust extension.

## 3. The corpus

EXECUTED (`corpus07.py`): file sizes follow a log-normal law with a median near 4 KB. 10,000 files hold 95.8 MB, with quartiles of 1.7, 4.1 and 9.7 KB and a mean of 9.6 KB. The reference deployment's mean text file is not known, so every figure per file below leans on this mean.

EXECUTED (`exp1_refresh.py`): those 10,000 files give 13.8 million trigram postings and 5.6 million word postings over 58,700 chunks. Packed, they are 170,000 trigram rows, 477,000 word summary rows and 506,000 word block rows.

The gain from packing grows with the batch. One file is 1,831 loose rows and 2,028 packed ones. 100 files are 199,000 against 56,000. 10,000 files are 19.8 million against 1.2 million (EXECUTED `exp3_threshold.py`).

## 4. Refresh as compaction: rows or bodies

Four ways to build the same delta were run. *Python* streams loose rows and encodes in Python. *Kernel* streams the same rows and encodes in a prototype Rust kernel. *Grouped* lets the engine gather each posting list into one string first. *Bodies* reads the stored bodies and chunk texts and runs the present builders.

EXECUTED (`exp1_refresh.py`), client CPU seconds, with the rows read:

| Files | Engine | Python | Kernel | of which encode | Grouped | Bodies | Rows read, kernel / bodies |
|---|---|---|---|---|---|---|---|
| 100 | SQLite | 0.72 | 0.41 | | 0.25 | 0.29 | |
| 100 | Postgres | 0.67 | 0.35 | | 0.20 | 0.23 | |
| 1,250 | SQLite | 5.62 | 4.59 | 0.03 | 2.74 | **1.30** | 2.5 million / 8,800 |
| 1,250 | Postgres | 9.07 | 8.02 | 0.04 | 2.31 | **1.88** | 2.5 million / 8,800 |
| 2,500 | SQLite | 10.17 | 9.41 | 0.11 | 3.40 | **2.41** | 4.9 million / 17,600 |
| 2,500 | Postgres | 11.50 | 8.62 | 0.06 | 2.99 | **1.95** | 4.9 million / 17,600 |
| 10,000 | SQLite | not run | 30.59 | 0.46 | 9.35 | **7.70** | 19.4 million / 68,700 |
| 10,000 | Postgres | not run | not run | | not run | 5.55 | - / 68,700 |
| 25,000 | SQLite | not run | not run | | not run | 13.52 | - / 174,000 |
| 25,000 | Postgres | not run | not run | | not run | 12.62 | - / 174,000 |

The outputs agree. The Python and kernel trigram rows are equal byte for byte, and the trigram rows built from bodies equal them too (EXECUTED, `python_equals_kernel_grams` and `bodies_equal_loose_grams` in the raw files).

- **Encoding is free.** The kernel packed 19.4 million rows in 0.46 s. Handing those rows to the client took 27.7 s.
- **Grouping in the engine narrows the gap and does not close it.** Its Postgres figure leaves out the server's own CPU, so it flatters the grouped path.
- **Bodies cost bytes, not rows.** At 10,000 files the body path read 189 MB, because it reads each text twice: as a body for trigrams and as chunks for words.
- **Loose rows cost most when they arrive.** On Postgres, 2,500 files of loose rows wrote 1.66 GB of WAL and held 457 MB. Deleting them after the fold wrote another 599 MB. The finished delta wrote 282 MB.
- **Memory.** Reading bodies peaked at 53 MB for 1,250 files, 298 MB for 10,000 and 1,010 MB for 25,000 on SQLite. A builder starts with a fixed 64 MB table (READ `crates/vfs-core/src/postings.rs`, `PostingsAccumulator`).

**Chunking is the large cost, and it is the write's.** Cutting 10,000 files into chunks took 22 to 24 CPU seconds, three to four times the index build that followed. If the write stores its chunk rows, a refresh no longer pays it.

**What follows.** Preparing postings at write time does not make the refresh cheaper. The premise that it does is false on both engines at 1,250 files and above. Study 03 found the same for trigrams alone. The fresh tier earns its place only by answering queries, so its shape should be chosen for query and write cost. Study 03 chooses one signature row a file. Study 04 chooses one packed row per word per write call. Both suit a fold that reads bodies.

## 5. Rebuild as compaction: merge or extract again

**No merge exists today.** READ: the builders take bodies only, and the one function that decodes trigram postings returns candidate ids for a query (`crates/vfs-core/src/python.rs`, `crates/vfs-core/src/postings.rs`). The October memo measured a merge in Python at 5 to 12 s against 0.15 to 0.6 s for indexing the same documents again (READ `context/research/2026-10-31-incremental-index-refresh-measured-and-the-delta-segment-recommendation.md:45`).

A merge kernel was therefore prototyped in Rust (`mergekit/lib.rs`). It walks the segments in key order and joins the lists of each key.

EXECUTED (`exp4_rebuild.py`): a base, eight deltas that rewrite 5% of it and add 5%, then 1% deleted.

| | SQLite, 30,000-file base | Postgres, 12,000-file base |
|---|---|---|
| Rows equal to extraction, all four tables | 2,443,986 of 2,443,986 | 1,401,644 of 1,401,644 |
| Bytes read, extract / merge | 604 / 134 MB | 238 / 53 MB |
| Client CPU, extract / merge | 18.2 / 12.1 s | 5.8 / 4.8 s |
| Seconds, extract / merge | 19.4 / 12.8 | 7.9 / 7.4 |
| WAL, extract / merge | 258 / 258 MB | 279 / 290 MB |
| The eight deltas alone: CPU, extract / merge | 2.5 / 2.8 s | 0.7 / 1.1 s |

- **The merge is correct.** Document count, mean length, document frequency, `idf`, block bounds and postings all came out equal, with tombstones applied.
- **The gain is modest.** Writing the output costs the same on both paths and is the largest part. For a fold of 1,200 to 3,000 files the merge is the dearer path.
- **The bytes gain is real.** Per file a merge reads about 4.5 KB and an extraction about 20 KB. At 10,000,000 files that is about 45 GB against 200 GB (INFERRED).

**How a merge handles tombstones.** A trigram posting names the entry row, and that id survives a rewrite. So an old segment's posting must be dropped wherever the entry's home is now another segment. The prototype holds one bit an entry for each segment, 1.25 MB at 10,000,000 entries. A word posting names a chunk, and a rewrite makes new chunks. So a chunk is dead when it has no live document row.

**How it recomputes the statistics.** Live document rows give the count and the mean length before any posting is read. Each word's document frequency is known once its lists are joined and filtered. One pass over each word is enough, and no body is read.

**Recommendation: extract again now, merge later.** Extraction is one code path, it is proven, and small folds favour it. A full extraction also stays necessary whenever the tokenizer, the chunker or the index format changes.

**A full rebuild every 1 to 4 hours does not fit the reference deployment (INFERRED).** At 0.5 ms of client CPU a file, 10,000,000 files take about 1.4 hours of one core before any engine time. Each one rewrites an index of roughly 45 GB of packed postings. Six a day is 270 GB of new index and 24 a day is 1.1 TB, before deletes. The present build also keeps the whole posting set in memory, and its docstring says so (READ `indexing.py:441`). At this scale the frequent "rebuild" must become a fold of a few segments, with a full one once a day as `AGENTS.md` states. A small mount can still rebuild hourly.

**What the design must not preclude.**

- Which segment an entry belongs to must be readable from the entry row. Study 05's home rule gives this.
- Chunk ids stay new on every rewrite. The merge's test for dead chunks rests on it.
- A segment is replaced by naming it in the registry, never by assuming that all segments below a number are dead. Today's reclaim deletes every epoch below the current base (READ `indexing.py:664`, `reclaim_epochs`). That would delete a batch segment committed while a rebuild ran.
- Refresh and rebuild need separate leases. Today a refresh is refused while a rebuild holds the one lease (READ `maintenance.py:217`, `claim_index_lease`). The fresh tier would then grow for the whole of a long rebuild.

## 6. One write of n files: loose rows or a segment

EXECUTED (`exp3_threshold.py`), each write in one transaction; `exp6_forward.py` for the third column, which stores one packed row a file and one a chunk.

SQLite:

| Files | Rows, loose / segment / packed | WAL MB, loose / segment / packed | Client CPU s, loose / segment |
|---|---|---|---|
| 1 | 1,831 / 2,028 / 3 | 16.7 / 0.43 / 0.07 | 0.06 / 0.04 |
| 10 | 22,610 / 14,151 / 67 | 33.1 / 0.92 / 0.20 | 0.13 / 0.08 |
| 100 | 198,524 / 55,500 / 782 | 44.9 / 3.1 / 0.94 | 0.60 / 0.28 |
| 1,000 | 1,984,477 / 249,550 / 6,922 | 84.1 / 15.3 / 7.6 | 3.84 / 1.56 |
| 10,000 | 19,839,288 / 1,181,940 / 68,420 | 438 / 97.8 / 72.7 | 38.3 / 9.7 |

Postgres. The WAL is the run without a forced checkpoint, and in brackets the first write after one:

| Files | WAL MB, loose | WAL MB, segment | WAL MB, packed | Seconds, loose / segment |
|---|---|---|---|---|
| 1 | 0.47 (11.3) | 0.34 (2.5) | 0.30 | 0.12 / 0.15 |
| 10 | 13.7 (52.5) | 1.6 (4.6) | 0.27 | 0.32 / 0.28 |
| 100 | 26.0 (101) | 8.7 (10.7) | 1.5 | 1.64 / 0.99 |
| 1,000 | 369 (460) | 45.9 (106) | 10.8 | 14.0 / 4.7 |
| 10,000 | not run | 763 (383) | 279 | not run / 21.2 |

**Crossover against loose rows**, the n at which the segment becomes the cheaper write:

| Metric | SQLite | Postgres |
|---|---|---|
| WAL bytes | 1 | 1 |
| Client CPU | 1 | about 30 to 100; the two are close below that |
| Rows | between 2 and 10 | between 2 and 10 |
| Seconds | 1 | between 1 and 10 |

- **There is no write size at which loose rows are the better write.** A lone 4 KB save cost 16.7 MB of WAL on SQLite when 1,250 files of loose rows already stood in the table. Every trigram lands on its own page.
- **Against a packed fresh row there is no crossover the other way.** The packed form wrote less WAL at every size on both engines. Write cost does not set the threshold in either comparison.
- **No cap is near.** Postgres loads by COPY, which binds nothing. The widest statement of either path bound 5 values, or 483 while chunking (READ `bulk.py`; EXECUTED). A 10,000-file segment took 90 statements on Postgres and 282 on SQLite.
- **Memory.** Loose rows for 10,000 files peaked at 2,756 MB in this Python encoding, and the segment at 209 MB.
- **The 64 MB builder table is paid by every small write**, with about 20 ms of CPU. A path that builds postings for one file wants a smaller table.

## 7. What a live segment costs a query

EXECUTED (`exp2_live_segments.py`), warm medians averaged over 12 patterns and 8 queries. The first segment holds 20,000 files, the next three 10,000 each, the rest 125 each. The last row holds the same 62,000 files in one segment.

| K | Grep rows | Grep ms, SQLite / Postgres | Search rows | Search ms, SQLite / Postgres |
|---|---|---|---|---|
| 1 | 15 | 1.4 / 2.5 | 168 | 8.7 / 33 |
| 4 | 59 | 2.2 / 3.1 | 786 | 35 / 78 |
| 16 | 234 | 3.1 / 3.5 | 879 | 47 / 89 |
| 48 | 701 | 5.2 / 12.0 | 1,162 | 96 / 145 |
| 100 | 1,460 | 10.0 / 16.0 | 1,614 | 178 / 233 |
| 1, same files | 15 | 1.4 / 1.9 | 378 | 20 / 234 |

- **Statements do not grow with K.** Grep takes 2 and search about 4. The rows do: grep reads one row per trigram per segment (READ `grep.py:648` and `669`).
- **Grep pays about 0.1 ms a segment.** From 1 to 100 segments that is 0.09 ms each on SQLite and 0.14 ms on Postgres.
- **Search pays about 1.6 ms a segment** between 16 and 100, on both engines. The worst single query reached 581 ms on SQLite and 868 ms on Postgres.
- **The Postgres search figure for one whole segment is not explained.** It is as slow as 100 segments, on fewer rows. It may be load from the other studies. The search slope should be taken from SQLite.

**The search cost is mostly the scorer, not the database.** EXECUTED (`exp7_block_choice.py`): at 100 segments on SQLite the statements took 8 ms of 115. A profile at 61 segments put 0.154 of 0.281 s in the native `lexical_score`. READ (`crates/vfs-core/src/lexical.rs`, `score`): for each term it walks every block, and each word in each segment counts as a term. The work is terms times blocks, so it grows with the square of K for small segments. INFERRED: sorting blocks by term once would remove most of the slope. That fix is small and is worth more than any choice of threshold.

**The shipped search is not exact, at any K.** EXECUTED (`exp8_exhaustive.py`): against a ranking that reads every block, with one segment and a depth of ten, the shipped choice returned 2 of the true top ten for "return the value of the field" and 1 of ten for "merge policy segments". Ties do not explain it: 9 and 10 of those ten ranks held a lower score than the truth. The shipped leg asks for a depth near 1,000, where the loss is smaller; at a depth of 300 four of the eight queries still lost more than a tenth of the true list. Study 04 found this separately and names the cause and a fix (`04-lexical-fresh-tier.md`, "A defect found in round two"). Choosing blocks one segment at a time was tried here as a speed-up. It read fewer rows and lost more results, so it is not proposed. The search times above are those of the shipped, inexact choice. Study 04's fix fetches about 18% more later blocks.

**The fresh tier is not free to read either.** Study 03 puts a rare grep over 10,000 signature rows near 26 ms on Postgres. Study 04 puts a common three-word search over a 10,000-file tier at 161 ms. EXECUTED (`exp6_forward.py`): fetching every packed row of 10,000 files took 51 ms for grep and 184 ms for search on Postgres.

## 8. The threshold

The two costs meet here. A small write in its own segment adds one to K until a fold. A large write in the fresh tier adds rows that every query may read.

- One more segment costs a grep about as much as 50 more signature rows on Postgres (INFERRED: 0.14 ms against 2.6 µs a row). So on grep alone the break-even is low.
- One more segment costs a search about 1.6 ms, which is about what 100 fresh files cost by study 04's 161 ms for 10,000 (INFERRED).
- The count of small writes is what matters. 50,000 single-file writes a day as segments would add 104 a minute. 1,000-file writes cannot be numerous: ten of them already make a sealed-size segment.

**Recommended: a call seals its own segment at 1,000 files or 8 MiB of body text, whichever comes first.** The byte arm exists because files differ. One 2 MB file can hold 20,000 distinct trigrams, as many as 18 median files. 8 MiB is about 900 files of this corpus. Both figures are known before the first statement runs, and derived rows are not.

At that size the segment costs 250,000 rows, 15 MB of WAL on SQLite and 46 to 106 MB on Postgres, and 1.6 CPU seconds. A call just below it leaves 999 files in the fresh tier, which one refresh folds.

The threshold is not sensitive. Any value from 300 to 3,000 files keeps K under the same bound once folds run, because a fold takes small segments in. It should be a declared constant and not an option.

**On SQLite the segment is built under the write lock.** A 10,000-file segment took 20 s there, and every other writer waits. The trigram and word work should be done before the transaction opens where the ids allow it. Study 05 numbers the segment from an identity column, so concurrent batches do not meet.

## 9. How many live segments, and what bounds them

EXECUTED (`sim_policy.py`), a count over one reference day: 50,000 single-file writes in eight hours, then 100 batches of 10,000 files in six. A fold is instant in this model, so real peaks are somewhat higher. Three policies:

- **None**: every refresh and every batch adds a segment until the rebuild.
- **Tail**: a refresh builds one unsealed segment from the fresh files and the last unsealed one, and seals it at 10,000 files.
- **Tail and tiers**: as tail, and eight sealed segments of like size become one.

| Refresh | Rebuild | Worst K: none | tail | tail and tiers | Files folded a day: tail | tail and tiers | Most fresh files |
|---|---|---|---|---|---|---|---|
| 1 min | 24 h | 581 | 106 | 16 | 2.4 million | 4.1 million | 104 |
| 10 min | 24 h | 150 | 106 | 16 | 0.27 million | 1.95 million | 1,042 |
| 15 min | 24 h | 134 | 106 | 16 | 0.19 million | 1.88 million | 1,563 |
| 1 min | 4 h | 241 | 67 | 15 | 2.2 million | 3.8 million | 104 |
| 10 min | 4 h | 67 | 67 | 15 | 0.25 million | 1.85 million | 1,042 |
| 1 min | 1 h | 61 | 18 | 9 | 1.5 million | 2.5 million | 104 |
| 10 min | 1 h | 18 | 18 | 9 | 0.17 million | 1.13 million | 1,042 |

**The nightly run is the worst moment.** At its end, with a daily rebuild and no folding, 134 to 581 segments are live. Interpolating section 7, 100 segments cost a grep 10 to 16 ms and a search about 180 to 230 ms. At 581 a grep would cost about 50 to 80 ms (INFERRED, linear). Search would pass one second. With tiers the worst is 16 segments: a grep of about 3 ms and a search of about 50 ms on SQLite.

**Tiering is needed.** The tail policy alone holds the day but not the night, since each batch arrives sealed. Tiers cost about 1.9 million file visits a day at a 10-minute refresh. The daily rebuild costs 10 million, so tiers add a fifth.

The largest tier fold covers 640,000 files. By section 5 that is about five to six CPU minutes by extraction (INFERRED). It must run in slices and beside a refresh. This is where a merge kernel pays first, because it reads postings in place of about 13 GB of text.

**Prior art agrees on eight.** READ:

- Tantivy merges at 8 segments, in size levels, with a floor of 10,000 documents (`472077a`, MIT, `src/indexer/log_merge_policy.rs:8-15`).
- Lucene allows 8 segments a tier (`022ac71`, Apache-2.0, `TieredMergePolicy.java:77-82`).
- pg_textsearch compacts at 8 segments a level (`794a198`, PostgreSQL licence, `README.md:271`).
- SQLite's FTS5 merges at 4 and forces a merge at 16 (`27b37bc`, public domain, `ext/fts5/fts5_config.c:19-25`).

## 10. Who starts a fold

**Today nothing inside vfs does.** READ: a refresh runs when a caller asks for it, by `vfs rebuild --refresh` (`src/vfs/cli.py:86`, `214` to `246`) or the storage method (`backend.py:1806`). The documentation says to schedule it. No lifespan job exists in the MCP server.

**A precedent for the trigger does exist.** READ: a write that finds planner statistics due calls `self._host.request_analysis()` after its commit (`backend.py:2339`). The host runs one background task at a time and merges repeated requests (`engine.py:390`). A refresh request can take the same shape.

**Two ways to charge the writer.** Postgres GIN makes the inserter that crosses the pending-list limit do the clean-up itself (READ `0035d01`, PostgreSQL licence, `src/backend/access/gin/ginfast.c`, near 448 to 471). The unlucky writer then pays for everyone. pg_textsearch offers inline, background and manual (READ `README.md:524`). A 1,250-file fold took 2 to 11 s here, which is too long to add to one agent's edit.

**Recommended:**

1. The operator's schedule stays and is the guarantee. A process that dies loses its background task.
2. A writer that finds the fresh tier over its limit asks its host for a refresh after commit. The host runs one at a time, and the refresh lease keeps several hosts from doing the same work.
3. The limit is **2,000 pending files**, or 16 MiB of pending text. Pending files are the unit that drives a grep's cost. A 15-minute refresh holds at most 1,563 by day, so the limit fires only on bursts and late schedules.
4. The check is a bounded count, `LIMIT 2,001` over the pending index, made on about one write in a hundred. Counting on every write would visit up to 100 million index rows a day.
5. After a refresh, the same task folds one full tier if eight segments of like size are live.
6. When everything is late, writes continue and queries slow down. No write is refused.

At the limit a grep reads 2,000 signature rows, about 5 ms on Postgres by study 03. A common three-word search over them costs about 32 ms, scaling study 04's figure (both INFERRED).

## 11. Space and churn

INFERRED at 10,000,000 files from the measured bytes a file. Packed postings were 3.8 to 4.7 KB a file.

| Part | Postgres | Basis |
|---|---|---|
| Base, packed postings | about 40 to 47 GB | the same whether or not this design is built |
| Row and key overhead of the base | about 10 GB | about 45 million blocks and 59 million document rows |
| One night of batch segments, 1,000,000 files | about 17 GB | 173 MB a 10,000-file segment, less once folded |
| Fresh tier at a 10-minute refresh, 1,042 files | about 41 MB | studies 03 and 04: signatures 0.8 KB a file, word rows 40 MB |
| The same as loose rows | about 190 MB | 183 KB a file, `exp1_refresh.py` |

The new storage is therefore small. Today a delta segment exists already, and the night's million files enter the index at the next refresh. The recommended fresh tier adds well under 0.1%. A rebuild needs room for a second base while it runs, as today.

**Daily WAL (INFERRED).** A 10,000-file segment wrote 200 to 763 MB on Postgres, so the night writes 20 to 76 GB. Dropping it writes 195 MB, or 20 GB for the night. One full rebuild writes at least 50 GB. Loose rows for 50,000 single files would write between 23 and 570 GB a day, from the 0.47 MB and 11.3 MB measured for one file. That alone rules them out.

**Postgres needs vacuum to keep up.** EXECUTED (`exp5_churn.py`): each round built a 10,000-file segment and dropped the last. The index tables grew by 173 MB a round, from 347 to 865 MB in four rounds. Autovacuum did not run in those few seconds. `VACUUM FULL` brought them back to 347 MB. Study 05's reclaim in slices leaves the same dead rows. The segment tables need an autovacuum setting of their own.

**SQLite reuses its pages.** EXECUTED (`exp5_churn.py`): over eight rounds the file stayed at 197 MB, with about 95 MB of free pages. Filling and folding 1,250 loose files three times a round changed neither figure.

**October's slowdown did not reproduce here.** That memo saw the word-index build go from 3.6 to 30.2 s over seven epochs, and a `VACUUM` recover about half (READ, its line 21). Here the build stayed between 4.8 and 6.5 s over eight rounds, with or without loose churn, and `VACUUM` changed nothing. This does not refute October's result. This store fits in the 256 MiB page cache, and each round replaced a whole segment.

## 12. Recommendation

1. A refresh reads bodies and chunk texts again. It never folds fresh rows. The fresh tier's shape is chosen for queries and writes alone.
2. The write stores its chunk rows, which removes the refresh's largest cost.
3. A call of 1,000 files or 8 MiB of body text writes a sealed segment in its own transaction. A smaller call writes to the fresh tier.
4. A refresh rewrites the one unsealed segment until it holds 10,000 files, then seals it. Eight sealed segments of like size become one. Live segments then stay at about 16.
5. The full rebuild extracts again, once a day at the reference scale. A merge kernel comes later, first for tier folds.
6. A writer over 2,000 pending files asks the host for a refresh after its commit. The schedule stays.
7. Two fixes go first, each its own spec: the scorer's walk over every block for every term, and the inexact block choice that study 04 describes.

**What to build in what order.** Items 1 to 3 are the feature. Item 4's tiers are needed before nightly batches at the reference scale, and not for a small mount. Item 6 can follow.

## 13. The strongest argument against it

The batch segment may not be needed at all. Study 03 finds that a signature row needs no batch threshold. Section 6 finds packed rows cheaper to write than a segment at every size. A batch could write fresh rows like any other call, and ask for a refresh when it commits. That is one write path in place of two. It needs no segment numbers taken by writers, no sealed state, and no rule for a segment that outlives its base.

The answer rests on the night. Without the segment, each batch puts 10,000 files into the fresh tier. A search of common words then costs about 161 ms more until the refresh ends. The fold reads the same text a second time, 100 times a night. The entry rows flip a second time, a million updates. On SQLite the refresh takes the write lock again. These are costs, not failures. A first version could ship without item 3 and lose no correctness. It should then hold the fresh tier to its limit, and expect slower searches during bulk loads.

## 14. Not checked

- **Loose rows at size on Postgres.** The 1.5 GB limit stopped them at 1,000 files in one write and 2,500 in a refresh.
- **The recommended pair as built.** Study 03's signatures and study 04's word rows were not run together here. The packed form of `exp6_forward.py` stands in for them on write cost. Their query costs are quoted from those studies.
- **Anything above 62,000 files.** Every figure at 10,000,000 is a multiplication. Data was in memory, so disk reads are missing.
- **The cost of query slopes with exact block choice**, and with the scorer's walk repaired.
- **The slow Postgres search over one whole segment**, which was seen once and not explained.
- **The merge's peak memory.** It reached 331 MB on SQLite, against 407 MB for extraction. Key ranges should bound it, and that was not shown.
- **Folds beside live writers.** Study 05 covers their correctness. Their effect on latency was not measured.
- **Rewrites and deletes inside the day's count.** The simulation counts files, not tombstones, and its folds are instant.
- **Server CPU on Postgres.** Client CPU only was recorded.
- **October's slowdown** on a store larger than the page cache.
- **The background trigger**, which was designed from the precedent and not built.
- **Many processes counting pending files at once.**

## 15. One line

Fold from bodies, let a large batch seal its own segment, keep about 16 segments live by folding eight into one, and keep the fresh tier for answering queries.
