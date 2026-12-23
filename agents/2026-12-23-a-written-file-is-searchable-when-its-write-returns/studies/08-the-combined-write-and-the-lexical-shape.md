# The combined write and the shape of the lexical fresh tier

Study 08, a follow-up to the seven. Checked against `dev` at `87160619`. Scripts and raw JSON are in `spikes/08-combined/`. The machine ran nothing else, so its timings are more trustworthy than those of the earlier studies. Counted work still comes first.

## 1. The answer

1. **Store one row a pending file.** It holds the file's gram signature, a small term signature, and the file's words with their counts per chunk. This study calls it the *merged* row. One table, one key, one row to replace, one row to reclaim.
2. **It adds almost nothing to a write.** Beside the chunk rows and the gram signature a write needs anyway, the words add no row, no statement, 2 to 5 KB of log on Postgres and about 5 to 9 KB on SQLite. The added time is within noise.
3. **Shape B is rejected.** It was study 04's choice: one row per term and write. It reads far less at search time. It costs a median file about 240 rows, cuts 16 Postgres writers from about 2,300 to 830 writes a second, and cuts a SQLite mount from about 930 to 78.
4. **All shapes rank alike.** They hold the same facts, so the top ten was identical in every cell. The choice is only about cost.
5. **The limit is about 2,250 pending files** for a search that adds at most 100 ms on Postgres. That is measured, for eight terms and with the scan in Python. Three terms reach about 3,700. A slow network lowers the limit; see section 9.
6. **Chunk reuse does not change the winner.** It saves embedding, chunk rows and vector-index work, whatever the lexical shape. The per-chunk shapes save at most about 20 KB of log an edit over the merged row, and lose that on the first edit after a fold.
7. **Reused chunk ids are safe only with two changes** to how segments are scored and folded. Without them a chunk is scored twice. See section 7.

## 2. Terms

- **Chunk**: the piece of a file that `search` ranks. One row of `vfs_chunks`.
- **Gram signature**: a row of bits, one or more set for each three-character run in a file. `grep` uses it to choose candidates, then checks each one against the body. Study 03 chose it.
- **Term signature**: the same idea for words.
- **Fresh tier**, or **tier**: what writes store for files that no index segment holds yet. A **pending file** is one of those files.
- **Segment**: a built index. **Refresh** folds the tier into a segment. **Rebuild** folds all segments into one.
- **Home** and **stamp**: study 05's rule. An entry row names the one place its index rows are valid (its home). A fresh row counts only while its stamp equals the entry's.
- **Base statistics**: how rare each word is, taken from the last rebuild. Study 04 scores pending chunks with them.
- **WAL**, or **log**: the bytes an engine writes to make a commit durable. A **full page image** is the whole page Postgres logs the first time a page changes after a checkpoint.
- **HNSW**: pgvector's graph index over embeddings.
- **p50, p99**: the middle value, and the value that one in a hundred exceeds.

## 3. The shapes

Every shape is written with the same body, chunk rows and gram signature.

| Name | What a write stores for words | Rows for a median file |
|---|---|---|
| none | nothing; no lexical answer (the baseline) | 0 |
| text | nothing; a search counts words in the pending chunks' own text | 0 |
| B | one block a (term, write) | about 240 |
| B+ix | B with an index on the write, so old rows can be found | about 240 |
| Bk16 | terms hashed into 16 buckets a write | 16 |
| C-col | a column of words on each chunk row | 0 |
| C-tab | a row of words beside each chunk row | 2.7 |
| C+ | C-tab with a term signature | 2.7 |
| C-file | one row of words a file | 1 |
| C-file+ | C-file with a term signature | 1 |
| **merged** | C-file+ and the gram signature in one row | 0 more: the signature's row grows |

`text` is the floor worth naming. It needs no new table and no reclaim, and it scores chunks with base statistics. So it already clears the ranking bar.

**The ranking bar.** Study 04 measured it. At 25% of the base fresh, scoring chunks under base statistics kept 0.99 of a rebuild's top ten. Today's overlay, which scores whole files, kept 0.86 to 0.88. Every shape here scores chunks under fixed statistics, so every shape clears the bar. EXECUTED (`run_tier.py`): top tens equal to B's for every shape, at every tier size, for all five kinds of query, on both engines. No exactness beyond that is paid for.

## 4. One write

EXECUTED (`run_tier.py`). A tier of 2,500 files. A write is one transaction of a guarded entry, body, version, chunk rows, signature and words. "Median" is a 4 KB file. "Mean" is a sample whose mean is about 10 KB. Derivation CPU and embedding are outside these times.

**Postgres.** Log is given without full page images, then as logged on average over 140 writes that start at a checkpoint. The last column is one write straight after a checkpoint.

| | Statements | Rows, median / mean | Binds, median | Log KB, median / mean | Log KB with images | ms p50, median / mean | First after checkpoint, KB |
|---|---|---|---|---|---|---|---|
| body only | 4 | 4 / 4 | 47 | 5.5 / 8.9 | 12 | 0.74 / 0.92 | 134 |
| body and chunks | 5 | 6.7 / 10.3 | 69 | 9.9 / 20.0 | 34 | 1.16 / 1.14 | 180 |
| none (adds the signature) | 6 | 7.7 / 11.3 | 73 | 10.6 / 21.2 | 36 | 1.39 / 1.76 | 189 |
| B | 7 | 247 / 437 | 1,746 | 48.6 / 88.9 | 250 | 3.31 / 4.32 | 1,844 |
| B+ix | 7 | 247 / 437 | 1,746 | 64.0 / 117.4 | 272 | 4.50 / 5.29 | 1,867 |
| Bk16 | 7 | 23.7 / 27.3 | 153 | 15.5 / 29.3 | 49 | 1.54 / 1.83 | 308 |
| C-col | 6 | 7.7 / 11.3 | 78 | 12.0 / 25.0 | 43 | 1.44 / 1.83 | 210 |
| C-tab | 7 | 10.4 / 17.6 | 89 | 13.7 / 27.8 | 48 | 1.39 / 1.71 | 202 |
| C+ | 7 | 10.4 / 17.6 | 111 | 13.4 / 27.9 | 50 | 1.85 / 2.11 | 209 |
| C-file | 7 | 8.7 / 12.3 | 78 | 12.9 / 25.5 | 40 | 1.46 / 1.90 | 208 |
| C-file+ | 7 | 8.7 / 12.3 | 80 | 13.1 / 25.9 | 41 | 1.54 / 1.55 | 209 |
| **merged** | 6 | 7.7 / 11.3 | 78 | 12.9 / 25.3 | 41 | 1.58 / 2.18 | 198 |

Differences of a few tenths of a millisecond between the C shapes are noise. The rows and bytes are not.

**SQLite.** The log takes whole 16 KB pages, so few rows matter more. "Hold" is how long the one write lock is held. "Sustained" is one writer in a loop with automatic checkpoints.

| | Log KB, median / mean | Hold ms p50 / p95, median | Sustained writes/s | Hold p99, sustained |
|---|---|---|---|---|
| body only | 452 / 476 | 0.80 / 1.05 | 828 | 5.8 |
| body and chunks | 569 / 672 | 1.04 / 1.31 | 850 | 6.0 |
| none | 587 / 689 | 1.06 / 1.35 | 927 | 5.4 |
| B | 4,141 / 6,540 | 7.59 / 10.77 | 78 | 54.9 |
| B+ix | 4,193 / 6,607 | 8.00 / 11.95 | 68 | 62.8 |
| Bk16 | 941 / 1,148 | 1.58 / 2.22 | 530 | 8.4 |
| C-col | 591 / 701 | 0.91 / 1.70 | 995 | 5.2 |
| C-tab | 629 / 759 | 0.99 / 1.30 | 874 | 6.0 |
| C+ | 630 / 759 | 1.15 / 1.45 | 726 | 6.3 |
| C-file | 607 / 713 | 1.10 / 1.41 | 916 | 5.3 |
| C-file+ | 608 / 713 | 1.26 / 1.61 | 812 | 6.2 |
| **merged** | 591 / 697 | 1.11 / 1.32 | 778 | 6.7 |

The sustained figures of the shapes other than B, B+ix and Bk16 lie between 726 and 995 a second and do not follow the rows written. That spread is noise: the same shape without words ran at 853 in one run and 986 in another.

**Tier size.** EXECUTED at 100, 1,000, 2,500 and 10,000 files. The tier's size moves B and little else. On SQLite, B's log grows from 1,882 KB at 100 files to 4,466 KB at 10,000, because its rows land on ever more separate pages. The merged row goes from 561 to 602 KB.

**The full added cost of indexing one median write**, merged against body only: on Postgres 2 more statements, 3.7 more rows, 7.4 KB more log without images, about 0.8 ms. On SQLite 139 KB more log and about 0.3 ms. Splitting costs 0.7 ms of CPU and words and signature under 1 ms (section 6). The mean file adds 7.3 rows, 16 KB on Postgres and 221 KB on SQLite. Embedding is separate and larger (study 06).

**Per day**, from the mean file, with full page images on Postgres. INFERRED by multiplication.

| Writes a day | | Postgres rows | Postgres log | SQLite log |
|---|---|---|---|---|
| 50,000 | body only | 0.2 M | 0.6 GB | 24 GB |
| | none | 0.57 M | 1.8 GB | 34 GB |
| | B | 21.9 M | 12.5 GB | 327 GB |
| | C-tab | 0.88 M | 2.4 GB | 38 GB |
| | **merged** | 0.57 M | 2.1 GB | 35 GB |
| 100,000 | none | 1.1 M | 3.6 GB | 69 GB |
| | B | 43.7 M | 25 GB | 654 GB |
| | C-tab | 1.8 M | 4.8 GB | 76 GB |
| | **merged** | 1.1 M | 4.1 GB | 70 GB |

## 5. Writers side by side

EXECUTED (`run_concurrency.py`). Postgres, median files, each writer in its own connection, five seconds a cell, three rounds. The figures are medians of the rounds.

| | 1 writer: writes/s, p50 / p99 ms | 8 writers | 16 writers |
|---|---|---|---|
| body only | 1,031, 0.9 / 2.2 | 3,086, 2.4 / 6.6 | 3,567, 4.2 / 10.0 |
| none | 671, 1.3 / 3.8 | 2,202, 3.4 / 8.6 | 2,315, 6.4 / 16.9 |
| B | 242, 3.4 / 14.6 | 728, 9.1 / 38.8 | 827, 15.9 / 69.7 |
| B+ix | 259, 3.1 / 14.6 | 691, 9.5 / 40.5 | 678, 19.4 / 83.5 |
| Bk16 | 605, 1.5 / 4.1 | 1,795, 4.1 / 10.3 | 1,902, 7.8 / 20.2 |
| C-col | 632, 1.4 / 4.3 | 1,904, 3.9 / 10.1 | 2,164, 6.7 / 19.1 |
| C-tab | 595, 1.5 / 4.6 | 1,843, 4.0 / 10.1 | 2,045, 7.2 / 19.2 |
| C+ | 551, 1.6 / 5.1 | 1,636, 4.5 / 12.0 | 1,906, 7.7 / 20.5 |
| C-file | 569, 1.6 / 4.4 | 1,937, 3.8 / 9.5 | 1,923, 7.7 / 20.6 |
| C-file+ | 596, 1.5 / 4.3 | 1,834, 4.1 / 10.5 | 2,064, 7.2 / 18.7 |
| **merged** | 608, 1.5 / 4.3 | 1,925, 3.9 / 9.5 | 2,293, 6.3 / 18.5 |

**This settles B against C.** At 16 writers B runs at about a third of the C shapes' rate, with a p99 near 70 ms against 19 ms. The rounds of one shape vary by up to about 20%, so the C shapes cannot be told apart. The gap to B is far outside that.

**What B waits on.** Sampling at 16 writers, B's backends were most often seen waiting to insert into the log (922 samples, against 184 for merged), then on shared pages (446 against 156), then on locks to extend a table (386). It is log volume and hot pages, not row locks.

**In proportion.** The reference deployment peaks at 14 single writes a second and its nightly batch at 50 files a second. B's 827 a second is enough for both. B is not rejected because Postgres would fall over. It is rejected because it costs six times the log and several times the latency for a gain that is not needed at the tier sizes a schedule gives. On SQLite the case is stronger: 78 writes a second is the ceiling of the whole mount.

## 6. Search

EXECUTED (`run_tier.py`). Milliseconds one search adds, with everything on one machine: fetch, find the words, score, name the entries. The columns are one rare word, three common words, and eight mixed words. The words are found by a Python scan, a stand-in for a compiled one. `text` already uses the compiled kernel.

| Postgres | 1,000 files | | | 2,500 files | | | Read at 2,500, three common |
|---|---|---|---|---|---|---|---|
| | rare 1 | common 3 | mixed 8 | rare 1 | common 3 | mixed 8 | |
| text | 71 | 82 | 88 | 180 | 201 | 219 | 22.6 MB |
| B | 0.6 | 9.6 | 12 | 0.7 | 18 | 23 | 0.1 MB |
| Bk16 | 2.5 | 18 | 39 | 5.8 | 44 | 100 | 2.6 MB |
| C-col | 21 | 39 | 59 | 53 | 93 | 156 | 14.5 MB |
| C-tab | 17 | 35 | 56 | 44 | 87 | 133 | 14.5 MB |
| C+ | 5.7 | 34 | 58 | 15 | 77 | 133 | 13.3 MB |
| C-file | 13 | 27 | 43 | 33 | 64 | 104 | 13.2 MB |
| C-file+ | 4.9 | 27 | 43 | 13 | 63 | 103 | 13.4 MB |
| **merged** | 5.7 | 32 | 50 | 13 | 68 | 110 | 13.0 MB |

| SQLite | 1,000 files | | | 2,500 files | | |
|---|---|---|---|---|---|---|
| | rare 1 | common 3 | mixed 8 | rare 1 | common 3 | mixed 8 |
| text | 64 | 74 | 81 | 162 | 189 | 252 |
| B | 0.0 | 6.3 | 7.8 | 0.0 | 20 | 26 |
| Bk16 | 1.2 | 16 | 35 | 3.4 | 44 | 104 |
| C-tab | 12 | 28 | 49 | 32 | 83 | 136 |
| C-file | 5.0 | 22 | 38 | 14 | 45 | 85 |
| **merged** | 3.0 | 22 | 48 | 8.0 | 52 | 92 |

At 100 files the merged row adds 2 to 5 ms and `text` 8 to 9 ms. At 10,000 files the merged row adds about 300 ms for three common words on Postgres and 461 ms for eight. B adds 145 and 164.

**Does merging hurt `grep`?** No, on Postgres: choosing candidates by signature takes 1 to 2 ms at 2,500 files, merged or not, because long words are stored out of line. On SQLite it goes from about 3 to 4 ms. Exactness is untouched, since `grep` still checks every candidate against its body.

**What the term signature earns.** It helps a rare word: 13 ms against 33 at 2,500 files. It does nothing for common words. It costs no row and about 0.2 KB of log. It can be left out of a first version.

**Reading beats asking.** EXECUTED (`micro.py`): on Postgres, fetching 14.5 MB and scanning in the client took 24 ms for the fetch. Asking the server to search each value took 52 to 59 ms. JSON took 190 ms to fetch. So the words are plain bytes, read whole.

**A compiled scan.** EXECUTED (`run_kernel.py`): over 2,500 files, a small Rust scan took 15 ms for three common words and 27 ms for eight, against 34 and 85 in Python. With it, INFERRED, eight words at 2,500 files fall from 110 ms to about 60.

### The tier size each shape can serve

The budget is **100 ms added to a search on Postgres**. INFERRED by straight-line reading of the measured stops, words found in Python, network time left out.

| | Three common words | Eight words |
|---|---|---|
| text | about 1,250 files | about 1,100 |
| C-col, C-tab, C+ | 2,700 to 3,300 | 1,600 to 1,900 |
| Bk16 | 5,600 | 2,500 |
| C-file, C-file+, **merged** | 3,700 to 3,900 | 2,250 to 2,400 |
| B | 7,000 | 6,000 |

**What the schedule gives.** Refresh runs on the operator's schedule and nothing starts it early. So the tier's size is arrival rate times interval, and the limit is a rule for setting the interval, not a guard in the code.

| Interval | 50,000 writes a day | 100,000 a day | 100,000 at a fourfold peak |
|---|---|---|---|
| 1 minute | 104 files | 208 | 833 |
| 5 minutes | 521 | 1,042 | 4,167 |
| 15 minutes | 1,563 | 3,125 | 12,500 |

- **Every cell up to 1,563 files is inside the budget** with the merged row: about 70 ms for eight words at the largest.
- **At 100,000 a day, 15 minutes is too long** for eight words (about 137 ms) and just inside for three (about 85). Five minutes holds outside the peak hour.
- **Past the limit nothing breaks.** Answers stay the same and time grows in a straight line, about 27 ms a thousand files for three words and 44 for eight. A stopped refresh therefore shows as slow search. The number of pending files should be reported where an operator sees it.
- **The nightly batch must not enter the tier.** A million files a night would add minutes to a search. This is why a large batch builds its own segment.

## 7. A file edited many times

### The rule

An edit splits the new body and hashes each chunk. A chunk whose hash the file already holds **keeps its row**: same id, same vector. A new hash gets a new row. A vanished hash loses its row. Equal hashes are matched by count, so a file holding one chunk twice keeps two rows.

### What it saves

EXECUTED (`run_edits.py`), Postgres, ten edits in one file, merged shape, a 2,500-file tier behind it. No vector index was present here. Log is without full page images. "Changed" is also the number of chunk rows inserted, and of vectors to embed.

| File, edit | Chunks held | Changed | Deleted | Moved | Log KB: replace all / keep | ms: replace all / keep |
|---|---|---|---|---|---|---|
| 4 KB, middle line | 3 | 1.5 | 1.5 | 0 | 11 / 10 | 1.8 / 1.7 |
| 4 KB, line at top | 3 | 1.4 | 1.4 | 1.6 | 11 / 11 | 1.5 / 2.2 |
| 4 KB, appended | 3.7 | 1.4 | 1.2 | 0 | 10 / 9 | 1.7 / 1.5 |
| 27 KB, middle line | 17.4 | 2.7 | 2.8 | 0.6 | 70 / 43 | 2.4 / 1.9 |
| 27 KB, line at top | 18 | 1.0 | 1.0 | 17 | 74 / 61 | 2.2 / 2.4 |
| 27 KB, appended | 18.7 | 1.2 | 1.1 | 0 | 75 / 39 | 2.9 / 2.5 |
| 100 KB, middle line | 59.5 | 6.3 | 6.4 | 3.3 | 176 / 84 | 4.6 / 2.9 |
| 100 KB, line at top | 60 | 1.8 | 1.8 | 58 | 176 / 161 | 4.5 / 4.9 |
| 100 KB, appended | 60.8 | 1.2 | 1.0 | 0 | 178 / 70 | 5.5 / 2.8 |

With the merged row an edit took 8 statements under replace and 8 or 9 under keep. C-tab took one more in each case. In every cell the fresh rows left behind were checked against the text and agreed.

- **Embedding is the saving that matters.** A 100 KB file sends 1 to 6 chunks to the embedder, not 60. A 4 KB file sends 1 to 2, not 3.
- **At the median file the database saving is nil.** Three chunks are too few to save.

### What it does to the shapes

EXECUTED (`run_edits.py`), Postgres, 100 KB file, appended paragraph. "First" is the first edit after a fold, when the tier holds nothing of the file and the kept chunks' words must be written too.

| | Fresh rows, replace / keep / first | Log KB, replace / keep / first | ms, replace / keep / first |
|---|---|---|---|
| none | 0 / 0 / 0 | 156 / 48 / 48 | 3.2 / 1.8 / 2.4 |
| B | 912 / 37 / 955 | 302 / 53 / 207 | 10.4 / 3.6 / 10.3 |
| C-col | 0 / 0 / 0 | 179 / 48 / 48 | 3.9 / 2.0 / 2.8 |
| C-tab | 61 / 1 / 61 | 209 / 48 / 99 | 4.5 / 3.1 / 3.7 |
| C-file | 1 / 1 / 1 | 177 / 69 / 69 | 3.8 / 2.4 / 3.2 |
| **merged** | 1 / 1 / 1 | 178 / 70 / 70 | 5.5 / 2.8 / 3.6 |

- **The per-chunk shapes gain about 20 KB an edit** at 100 KB, 13 KB at 27 KB, and at most 2 KB at 4 KB.
- **They lose it on the first edit after a fold**, where C-tab writes 99 KB and the merged row 70. A file edited once between folds is the common case.
- **B gains most and stays worst.** It can leave a vanished chunk's postings behind, since the missing chunk row hides them, but they accumulate until the fold.
- **C-col is the one shape that reuse truly favours.** Its words stay on the chunk row for good. Section 9 says why it is not chosen.
- **The verdict does not change.** The merged row has no kept-chunk case at all. It is written whole each time, from the text.

SQLite agrees. A 100 KB file with an appended paragraph logs 1,204 KB under replace and 440 KB under keep with the merged row, and 1,291 and 423 KB with C-tab.

### Moved chunks and the vector index

A line added near the top moves every later chunk. Its text and vector stand, but `line_start`, `line_end` and perhaps `chunk_index` change. EXECUTED (`run_moves.py`): 58 kept rows updated in a table of 10,000 with 256-number vectors.

| | With an HNSW index | Without |
|---|---|---|
| update lines alone | 46 ms, 128 KB | 2.0 ms, 125 KB |
| update lines and `chunk_index` | 49 ms, 132 KB | 2.3 ms, 129 KB |
| set a words column to NULL | 40 ms, 71 KB | 1.4 ms, 69 KB |
| update one map row a file | 0.25 ms, 0.9 KB | 0.18 ms, 0.9 KB |

Postgres writes a new version of a row on every update. If that version does not fit on the same page, or an indexed column changed, every index gets a new entry, the vector graph too. So a moved chunk costs about 0.8 ms, as much as a new one. A real graph is far larger, so the cost there is expected to be higher.

- **The simple form** updates moved rows in place. The median file moves one or two chunks, about 1 ms. A 100 KB file edited at the top pays about 46 ms. That still saves the embedding call.
- **The full form** keeps order and lines in one small row a file, a *map*, and never touches a kept chunk row. EXECUTED: it takes the 100 KB, line-at-top edit from 161 to 72 KB of log. It is one more table, and every reader of lines must use it.
- The simple form is recommended first. The map is the next step if large files edited near the top prove common.
- **A trap in the simple form.** `vfs_chunks` has a unique key on `(entry_id, chunk_index)` (READ `src/vfs/models/rows.py:688`). Shifting indexes in one statement can collide with a neighbour that has not moved yet. The spike dropped the key on Postgres and ordered the updates on SQLite. A real build must order its updates, or make the key deferrable.

### Are kept ids safe?

Study 06 (section 3.5) made new ids on every split its first law, because an old segment's postings then match no chunk. With kept ids that protection is gone. An old segment and the fresh tier can both hold chunk 7.

**Study 05's home rule is enough to replace it, under these conditions.**

1. **The home is checked per source, before scores are added.** Today every live segment's blocks go into one scoring call, whose docstring rests on "A chunk's postings live in one live segment" (READ `src/vfs/storage/backends/database/lexical.py:281-325`). The scorer adds by chunk id. EXECUTED (`run_twice.py`): a chunk scoring 1.375 in an old segment and 1.375 in the fresh tier scored 2.75 in one call, and passed a better chunk at 1.571. So each source is scored alone, its chunks are kept only if their entry's home is that source, and only then are the lists joined.
2. **A fold picks postings by home, not by whether the chunk row exists.** Otherwise it copies a kept chunk from both the old segment and the tier.
3. **The text under an id never changes.** Only position may. The vector then stays right without a check.
4. **A chunk is kept only under the same splitter, tokenizer and embedder options.** `chunk_generation` records them on the entry. If it differs, everything is replaced.

**The case that serves stale data.** File F is in segment 3 with chunk 7. An edit keeps chunk 7 and moves F's home to the tier. A reader that tests "does chunk 7 still exist?" accepts segment 3's posting. Under today's code that is a double score. The text shown is still right, since the text under the id is unchanged. So the fault is wrong ranking, never wrong content. INFERRED from the code above and shown for the scorer alone.

A second, milder effect: a segment's own top list can fill with chunks that home rejects. The reader must then read deeper, as it does today for rewritten files.

### What is still computed whole on every edit

EXECUTED (`run_edits.py derive`), milliseconds, best of seven.

| | 4 KB | 27 KB | 100 KB |
|---|---|---|---|
| split the whole body | 0.72 | 8.4 | 19.5 |
| find distinct grams, Rust | 0.01 | 0.11 | 0.29 |
| build the gram signature, Python stand-in | 0.82 | 4.9 | 15.8 |
| words of the whole file, Rust | 0.08 | 0.77 | 1.95 |
| words of one changed chunk, Rust | 0.03 | 0.04 | 0.01 |
| signature size | 512 bytes | 2 KB | 2 KB |

**The signature is not the only thing recomputed whole, and it is not the one that costs.** The body, its hash and the split are whole too, and so are the words in the merged shape. The split is the cost: 19.5 ms at 100 KB. The signature in Rust would be near the 0.29 ms its grams take, INFERRED. Words for the whole file cost 2 ms at 100 KB. That is the entire CPU price of not reusing them chunk by chunk.

## 8. Rewrites and reclaim

**A tier of 2,500 files where 100 are rewritten ten times, everything replaced.** EXECUTED (`run_churn.py`).

| | Fresh rows before → after | Postgres ms p50 | Postgres log KB an edit | SQLite ms p50 | SQLite log KB |
|---|---|---|---|---|---|
| B, old rows left | 848,806 → 1,195,031 | 4.0 | 100 | 7.0 | 5,474 |
| B, old rows found by the old text's terms | 848,806 → 859,376 | 5.7 | 121 | 9.3 | 5,343 |
| B+ix, found by index | 848,806 → 859,376 | 4.4 | 144 | 7.7 | 5,432 |
| Bk16 | 39,520 → 39,488 | 2.1 | 32 | 1.7 | 1,014 |
| C-col | on the chunk rows | 1.8 | 26 | 0.9 | 412 |
| C-tab | 14,941 → 14,955 | 2.1 | 28 | 0.9 | 443 |
| C-file | 2,500 → 2,500 | 2.0 | 26 | 0.9 | 438 |
| **merged** | 2,500 → 2,500 | 1.9 | 25 | 0.8 | 424 |
| none | 0 | 1.3 | 21 | 0.9 | 407 |

- **B has no cheap way to find its old rows.** Its key starts with the term. It either reads and tokenizes the old text and sends one delete with hundreds of terms, or carries a second index, or leaves them. Left alone, 1,000 edits added 41% more rows, and a search went from 19 to 38 ms on Postgres.
- Every other shape deletes by the entry and ends where it began.

**Reclaim after a fold of 2,500 files**, exact rows, 256 files a transaction, one writer and one reader beside it. EXECUTED (`run_churn.py`).

| | Postgres ms | Log MB | Dead rows | Vacuum ms | SQLite ms | Longest SQLite lock hold, ms |
|---|---|---|---|---|---|---|
| text (signature only) | 12 | 2.4 | not yet counted | 11 | 38 | 1.3 |
| B | 356 | 113 | 845,118 | 124 | 500 | 225 |
| B+ix | 324 | 110 | 845,118 | 122 | 1,684 | 250 |
| Bk16 | 50 | 20 | 39,624 | 7 | 92 | 8.3 |
| C-col, set to NULL | 253 | 41 | 14,631 chunk rows | 14 | 107 | 9.6 |
| C-tab | 62 | 19 | not yet counted | 0.7 | 70 | 4.0 |
| C-file | 38 | 12 | 2,500 | 4 | 59 | 2.7 |
| **merged** | 26 | 12 | 2,500 | 5 | 45 | 2.4 |

- **Postgres: nobody waited.** No ungranted lock was seen for any shape. The slowest writer call beside each reclaim was no slower than the slowest without one. The slowest read beside the merged reclaim took 47 ms against 39 without, one call in five, which is within the spread of the other shapes.
- **SQLite: writers wait for the lock.** B's one-pass delete held it 225 ms, and a writer beside it waited 233. With an index, a writer waited 1.7 seconds. The merged row's longest hold was 2.4 ms.
- "Not yet counted" is a zero from the dead-row counter, which reports late. The rows are one a chunk for C-tab, about 14,700, and one a file for the signature.

## 9. The recommendation

**One table, `fresh`, one row a pending file.**

| Column | Holds |
|---|---|
| `entry` | the entry's row id; the primary key |
| `stamp` | study 05's stamp; the row counts only while it equals the entry's |
| gram size and bits | study 03's scaled signature |
| term size and bits | optional; it helps rare words |
| lengths | the token count of each chunk |
| words | each distinct word once, with (chunk, count) pairs, as length-prefixed bytes |

- **Name chunks by position in the file, not by id.** The row then needs no id back from the insert of the chunk rows. A search resolves the few chunks it ranks through `(entry_id, chunk_index)`. INFERRED: the spike minted its ids beforehand.
- **A write replaces the row whole**, by primary key, in its own transaction.
- **A search reads the live rows, finds its words, and scores with base statistics.** It sees every pending file, so a word the base lacks gets its rarity from the same read. No statistic is stored or kept up to date.
- **A refresh reads the rows, writes a segment, and deletes the exact `(entry, stamp)` pairs.**
- **A row that is missing or made under other options** falls back to `text`: count the words in the chunk rows. It gives the same ranking, about three times slower. It is also the reference a parity test can use.

**Why not the others.**

- **B** is the fastest to search and the only shape that serves 6,000 pending files. It costs six times the log, a third of the concurrent rate, and a second index or a growing tier under edits. It is the shape for a mount that cannot refresh often.
- **C-tab** is as cheap to write and reuses chunks. It is a second table and is 10% to 30% slower to search. Its reuse saves 2 KB for a median file.
- **C-col** has no table and no reclaim if its words are never cleared. Then every chunk keeps them: about 0.7 KB a chunk, near 70 GB at 100,000,000 chunks, INFERRED. Clearing them rewrites the chunk rows, which costs 253 ms a fold and, with a vector index, another 0.7 ms a chunk.
- **Bk16** reads five times fewer bytes than the merged row for three words. It writes 16 rows. It is the fallback if the network proves to be the limit.
- **text** is the least work of all. It holds up to about 1,100 files, so a mount of 50,000 writes a day refreshed every 5 minutes could live on it. It is not chosen because the merged row triples the limit for no added row. It is the right first commit if the work is staged.

**Fresh-tier limit to document:** keep refresh frequent enough that at most about 2,250 files are pending. In words: 15 minutes up to 50,000 writes a day, 5 minutes up to 100,000.

## 10. The strongest argument against

**The merged row reads the whole tier on nearly every search.** At 2,500 files a common word reads 13 MB. B reads 0.1 MB. These figures were taken on one machine, with no network between vfs and Postgres. INFERRED: 13 MB takes about 10 ms on a 10-gigabit link and over 100 ms on a 1-gigabit link. On the slower link the network alone spends the budget at about 2,300 files, and network and scan together spend it at about 1,100. It also breaks the spirit of "a read must cost in proportion to what it returns, never to the corpus". The tier is bounded only by a schedule vfs does not control, and a refresh that stops makes every search slower by the hour.

**The reply.** Ranked search is under a tenth of agent calls, about 15,000 a day against 50,000 to 100,000 writes, so paying on the search is the right side. Today's overlay reads the bodies of the same files, about 23 MB at 2,500. The merged row is 40% less and ranks better. Rows never change under one `(entry, stamp)`, so a server process could hold those it has read and fetch only new ones. That would take the wire cost away. It is a later step, INFERRED and not built. If neither suffices, Bk16 is the change to make, inside the same fresh table's life cycle.

## 11. Not checked

- The real write path. The prototype sends its own statements. vfs's path sends more, so the added share there is smaller and the absolute added cost should hold.
- A base of ten million files behind the tier. Entry, content and chunk indexes are deeper there, for every shape alike.
- A network between client and server, and Postgres on a disk. Its data directory was in memory, so a commit's flush cost almost nothing. On a disk, shapes with more log should fare worse.
- The combined write with an HNSW index on the chunk rows. `run_moves.py` measured updates alone, on 10,000 rows.
- A compiled scan inside vfs. `scan.rs` ran beside it.
- The fallback, the cache of read rows, and naming chunks by position. All three are proposed, not built.
- The per-source home check on a live mount. Only the scorer's double count was run.
- Callers with partial rights, whose searches must filter the tier by entry.
- Days of autovacuum over a table whose every row is replaced within minutes.
- Text in languages other than English and code, where words and chunks differ.
