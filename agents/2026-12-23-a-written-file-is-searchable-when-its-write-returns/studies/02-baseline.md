# The measured baseline: what a just-written file misses today, what writes and passes cost, and what deriving index material on the write would cost

Measured on 2026-12-23 at `87160619`, on SQLite (a file database, 16 KB pages, `synchronous = FULL`) and on Postgres 19 with pgvector, its data directory in memory. The scripts and raw results are in [the spike directory](../spikes/02-baseline/README.md). The machine has 4 cores and ran up to six other studies at once, with a load average between 3 and 22. Seconds are therefore indicative, and the two engines ran at different loads: no figure here ranks one engine against the other. Statement, row and byte counts do not depend on the load.

## Summary

- `grep` finds a just-written file at once, up to a cut. The cut is 25,000 files, less the files the index side of the same grep admitted. Past it the files whose paths sort last are missing, with a warning.
- The lexical leg of `search` (BM25, ranking by words) scores a just-written file at once, up to 25,000 files awaiting the index. The October limit of 500 is gone. The file is scored whole, not by chunk, so a long file ranks far below its place: 311th for a phrase it holds, 2nd after a refresh.
- The vector leg never finds a just-written file, at any count. An edited file also leaves the vector leg, though it was there before the edit.
- With an embedder configured, that missing leg spoils the fused ranking too. A new file asked for with its own text, word for word, came 110th to 404th while the lexical leg alone ranked it 1st and 6th. No warning is returned. This is the widest gap found.
- Finding a just-written file costs every reader about 10 KB of body per waiting file per call. At 2,500 waiting files a grep reads 26 MB to answer nothing.
- Deriving chunks, links, grams and terms costs about 2.4 ms of CPU for a 4 KB file, 5.3 ms for the mean file. Nearly all of it is two tree-sitter parses. Trigrams and terms together are under 0.1 ms for a 4 KB file.
- The compact form has a fixed price: a posting builder takes 14 to 25 ms to make, whatever it is fed. It must not be made per small write.
- The rows, not the CPU, are the cost of the strawman. A mean file is 1,718 gram rows and 707 term rows, about 220 KB on Postgres for a 9.5 KB file.

## Terms

- A *waiting* file is a live file whose row is `NOT encoded`: no published index segment holds it. The brief calls it dirty.
- The *overlay* is the part of a search that fetches the bodies of waiting files and scores them at query time. The *scan tier* is the same thing for grep.
- A *gram* is a three-byte sequence of the case-folded body. A *term* is a word the BM25 tokenizer emits.
- A *pass* is a `refresh` or a `rebuild`.
- *WAL* is the write-ahead log: the bytes an engine writes to make a change durable.

## The corpus

EXECUTED (`corpus.py`): files are contiguous runs of lines from this repository's tracked code and prose, cut to sizes drawn from a log-normal law with a 4 KB median. Of the files, 55% are Markdown, 30% Python and 15% other code. Over 10,000 files the sizes are p10 848 bytes, median 4,097, p90 21,695, p99 79,815, mean 9,504. Each file's first line holds three words no other file holds.

INFERRED: 10,000 files are drawn from about 72 MB of source, so files share text. The vocabulary grows more slowly than in a real estate of the same size. Per-file figures are not affected. Counts of distinct terms or grams per batch are lower bounds.

## Part 1: the gap

### The gap in one table

EXECUTED (`gap.py`, 10,000 files at the first rebuild and 16,470 when the levels were asked; both engines gave the same answers unless a cell says otherwise):

| leg | found at once? | found up to how many waiting files? | what is returned past it | cost growth per waiting file, per call |
|---|---|---|---|---|
| `grep` | yes, by word and by phrase | 25,000 less the index side's admitted candidates; then only the paths that sort first | a `truncated` warning, "at the candidate budget", with `scanned`, `index`, `budget` | 2 rows, 9.9 KB of body, 0.04 to 0.05 ms |
| `search`, lexical leg | yes; 1st for a unique word; by phrase or passage a long file ranks low | 25,000 exactly; at 25,001 the last path is gone | a `truncated` warning, "at the overlay budget", with `scanned: 25000, budget: 25000` | 3 rows, 9.9 KB of body, 0.12 to 0.15 ms |
| `search`, vector leg | no | none | nothing says so | none: it reads no waiting file |

EXECUTED: the levels were 1, 10, 100, 500, 501, 2,500 and 10,000 written files, then 24,999 and 25,000 on Postgres, and 25,000 and 25,001 on SQLite. One base file holds 20,306 distinct grams and is never indexed, so every waiting count is one higher than the number written. No level from 1 to 10,000 returned a warning. The step from 500 to 501 changed nothing.

READ: the shared cap is `SCAN_TIER_BUDGET = 25_000` (`src/vfs/ops.py:418`), taken by grep and by search's overlay (`search.py:440`; this and the other bare file names below are under `src/vfs/storage/backends/database/`). It replaced October's `OVERLAY_BUDGET = 500`. Waiting files are nominated in path order and cut (`scope.py:374`, `scope.py:382`). Which files are lost is therefore decided by name, not by age.

### Grep's budget is shared with its index side

READ: grep subtracts what the index side admitted before it asks for waiting files (`grep.py:363`). At zero left it reads none of them (`grep.py:364-369`).

EXECUTED (`gap.py`, Postgres, exactly 25,000 waiting): a grep for the last file's unique word missed it, because 16 indexed files had been nominated and the scan got 24,984 places. The search for the same word at the same level ranked the file 1st.

EXECUTED (`budget_check.py`, the budget lowered to 100 on 300 files): a grep for `the` returned 100 indexed files and not the fresh file that holds the word. The record read "at the candidate budget, with the unindexed overlay not consulted". One waiting file was enough.

INFERRED: at 10,000,000 files any pattern that 25,000 indexed files can match hides every just-written file, however few are waiting. The record is honest and the file is still not found.

### The vector leg and what its absence does to the ranking

READ: the vector leg reads only chunks with an embedding whose entry is `chunked` (`search.py:647-648`). A content write clears `chunked` (`writes.py:1359`). A new file has no chunk rows. An edited file still has its old rows, and the flag hides them.

READ: the default fusion halves the weight between the two legs (`src/vfs/storage/ranking.py:134`). Cosine is mapped from `[-1, 1]` to `[0, 1]` (`ranking.py:89-91`), so any indexed neighbour of slight similarity earns more than 0.25 before its words count. A waiting file earns 0 from that leg and at most 0.5 in all.

EXECUTED (`gap.py`): the rank of each probe file when a search asked for a phrase it holds, or for eleven of its own lines word for word (cut at 1,200 characters). Postgres, 2,500 written files waiting. "No" means outside the first thousand.

| probe | size | phrase, both legs | phrase, lexical only | own lines, both legs | own lines, lexical only | after a refresh, both legs: phrase / own lines |
|---|---|---|---|---|---|---|
| new file, last path | 27 KB | no | 347 | 395 | 6 | 2 / 1 |
| new file, first path | 1.7 KB | 2 | 1 | 191 | 1 | 1 / 1 |
| edited file | 3 KB | 260 | 2 | 10 | 2 | 4 / 1 |

EXECUTED: SQLite gave the same picture (404, 191 and 31 for the files' own lines). The ranks hardly moved from 1 waiting file to 10,000. The cause is the state of the file, not the number waiting.

INFERRED: two causes are separate. The first is the missing vector, seen in the columns with both legs. The second is that the overlay scores a file as one document while the index scores chunks. BM25 divides by length, and the mean chunk is 227 tokens, so a 27 KB file is marked down for its length. That is the 347 that becomes 2 after a refresh. A unique word survives both, because nothing else scores.

INFERRED: a fresh tier that stores terms per file keeps the second cause. Terms must be stored per chunk, or fresh files must be scored per chunk, for a fresh file to rank where a refresh will put it.

### What a read costs as files wait

EXECUTED (`gap.py`; cells are statements / rows fetched / MB of text fetched / seconds, with a wall no call met):

| waiting | grep, absent word, SQLite | grep, absent word, Postgres | search, one absent word, SQLite | search, one absent word, Postgres |
|---|---|---|---|---|
| 1 | 9 / 21 / 1.1 / 0.05 | 10 / 22 / 1.1 / 0.03 | 13 / 132 / 1.1 / 0.52 | 14 / 133 / 1.1 / 0.08 |
| 101 | 9 / 221 / 2.0 / 0.05 | 10 / 222 / 2.0 / 0.05 | 13 / 432 / 2.0 / 0.68 | 14 / 433 / 2.0 / 0.16 |
| 501 | 9 / 1,021 / 6.1 / 0.07 | 10 / 1,022 / 6.1 / 0.03 | 13 / 1,632 / 6.2 / 0.71 | 14 / 1,633 / 6.1 / 0.11 |
| 2,501 | 9 / 5,021 / 26.1 / 0.40 | 10 / 5,022 / 25.8 / 0.18 | 13 / 7,632 / 26.2 / 1.47 | 14 / 7,633 / 25.9 / 0.41 |
| 10,001 | 11 / 20,021 / 100.2 / 0.58 | 12 / 20,022 / 99.2 / 0.41 | 17 / 30,132 / 100.4 / 1.98 | 18 / 30,133 / 99.3 / 1.24 |
| 25,001 | 16 / 50,020 / 246.9 / 1.97 | 13 / 50,021 / 116.0 / 0.74 | 27 / 75,130 / 247.4 / 6.90 | 20 / 75,131 / 116.1 / 2.34 |

EXECUTED: statements barely move. The cost is bodies. Past 10,000 files the Postgres run used 1 KB bodies to stay inside its memory, so its last row is not comparable by bytes.

EXECUTED: at 25,000 waiting on SQLite, five probe searches passed the default wall of 10 seconds (READ, `src/vfs/deadline.py:38`) on the loaded machine and returned "at the wall-time budget". Below that no call met the wall.

EXECUTED: the 1.1 MB at one waiting file is the base file the index refuses. READ: a body over 2 MB or over 20,000 distinct grams is never indexable (`indexing.py:123-124`, `indexing.py:843`). Such a file stays `NOT encoded` for good, so every grep and every search in its scope reads its whole body. It was one file in 10,000 here. INFERRED: at 10,000,000 files the same share would be 1,000 files read by every unscoped call, about 1 GB. The share in a real estate is not known.

### What a write costs today

EXECUTED (`gap.py`; medians over 20 calls of 1, 10 of 10, 5 of 100, 2 of 1,000, 3 edits of 100, and one call of 10,000 into an empty store):

| call | body KB a file | statements | rows a file | WAL KB a file, SQLite | WAL KB a file, Postgres | ms a call, SQLite | ms a call, Postgres |
|---|---|---|---|---|---|---|---|
| 1 new file | 2.8 | 11 | 10.0 | 577 | 17.8 | 71 | 17 |
| 1 edited file | 3.7 | 8 | 5.0 | 353 | 25.5 | 36 | 14 |
| 10 new files | 9.2 | 12 | 9.8 | 127 | 19.1 | 101 | 32 |
| 100 new files | 9.5 | 13 | 9.8 | 36.7 | 12.9 | 130 | 82 |
| 100 edited files | 8.1 | 8 | 5.0 | 34.1 | 22.3 | 141 | 151 |
| 1,000 new files | 9.4 | 13.5 | 9.8 | 16.0 | 9.9 | 470 | 787 |
| 10,000 new files | 9.3 | 34 | 9.8 | 12.5 | 9.6 | 5,336 | 3,895 |

EXECUTED: a new file is one row each in entries, edges, versions and content, and about five path-segment rows. No index table is touched.

INFERRED: a single write on SQLite dirties about 36 pages of 16 KB, whatever the file's size. Loose index rows keyed by gram or by term land on scattered pages, so each may add a page of 16 KB to that log. On SQLite the key order of a fresh table matters more than its row width.

INFERRED: Postgres WAL a file holds full-page images after a checkpoint, and other studies on the same server caused checkpoints. The counters are the storage's own backends' alone, so no other study's rows are in them.

### What a refresh and a rebuild cost today

EXECUTED (`gap.py`, a 64-wide hashing embedder in the process; seconds by phase; the chunk phase holds the split, the links and the database work of both):

| pass | statements, SQLite / Postgres | rows written, SQLite | WAL MB, SQLite / Postgres | s, SQLite / Postgres | chunk s | grams and lexical s | embed s |
|---|---|---|---|---|---|---|---|
| refresh, 1 new file | 42 / 42 | 4,549 | 1.1 / 0.9 | 0.3 / 0.1 | 0.0 / 0.0 | 0.1 / 0.0 | 0.1 / 0.0 |
| refresh, 100 | 53 / 45 | 53,241 | 10.9 / 18.1 | 3.1 / 1.5 | 1.9 / 0.4 | 0.8 / 0.3 | 0.3 / 0.7 |
| refresh, 1,250 | 198 / 170 | 198,786 | 117 / 126 | 30.4 / 14.1 | 23.1 / 4.8 | 2.7 / 1.1 | 3.8 / 7.9 |
| refresh, 2,500 | 333 / 298 | 273,532 | 232 / 256 | 61.6 / 27.6 | 48.8 / 8.2 | 4.8 / 1.5 | 6.6 / 17.5 |
| refresh, 25,001 / 25,000 | 2,842 / 1,759 | 1,121,183 | 2,811 / 1,100 | 217 / 158 | 179 / 37.8 | 14.2 / 7.2 | 15.9 / 110 |
| rebuild, cold, 10,000 | 1,201 / 1,138 | 594,138 | 583 / 1,092 | 228 / 271 | 185 / 111 | 14.6 / 8.0 | 22.6 / 150 |
| rebuild, 16,470 files, folding 5 deltas | 240 / 170 | 1,758,842 | 243 / 466 | 28.5 / 10.9 | 0 / 0 | 21.1 / 7.7 | 1.5 / 0.2 |

EXECUTED: the refresh is proportional to what is waiting. Its index build proper, grams and lexical, is 5 to 9% of it at 1,250 files and more. Chunking, links and embedding are the rest.

READ: each vector is stored by an `UPDATE` of its chunk row, one `executemany` for a page, and the driver sends one row at a time (`embed.py`, `write_vectors`). EXECUTED (`gap.py`, a short Postgres run): 14,945 such sends for 2,500 files. The table's statement counts take an `executemany` as one, so on Postgres the embed phase hides one send a chunk. Rows written on Postgres by those updates are missing for the same reason, so only SQLite's rows are in the table.

INFERRED: a write that inserts the chunk row with its vector already in it saves that second version of every chunk row. The embed phase was more than half the Postgres passes' time with a provider that only hashes words in the process.

INFERRED: if writes stored chunks, links and vectors, a refresh of 2,500 files would keep its grams, lexical and publish phases: about 1.7 s in place of 27.6 s on Postgres, before the cost of reading the fresh tier.

## Part 2: the CPU of deriving on the write

### One file

EXECUTED (`kernels.py`, 800 files, each timed alone, best CPU of five runs; the links row is Markdown files only, the gram builder 200 files):

| kernel | µs at 3 to 5 KB | p90 file, µs | mean file, µs | µs a KB, over all bytes |
|---|---|---|---|---|
| chunk split | 855 | 5,465 | 2,232 | 253 |
| link extraction, Markdown | 2,136 | 14,007 | 5,572 | 618 |
| the chunk pass's whole CPU stage | 2,283 | 11,488 | 5,054 | 572 |
| eligibility: fold and count distinct grams | 9 | 64 | 26 | 3.0 |
| tokenize and count terms, by chunk | 75 | 460 | 195 | 22 |
| gram posting builder, made, fed and drained | 13,948 | 22,798 | 16,944 | not proportional |
| lexical builder, fed and drained | 161 | 719 | 317 | 36 |

EXECUTED: fixed costs. A call into Rust is 0.1 µs. A split of a three-character file is 7 to 10 µs, mostly building Python objects. An offload hop is 32 µs at the median and 72 µs at p90, on a loaded machine. Making a gram posting builder was 14 to 25 ms.

READ: the builder fills a table of 16,777,216 four-byte slots, 64 MB, when it is made (`crates/vfs-core/src/postings.rs:25`, `postings.rs:122`). INFERRED: that is right for a pass and wrong for a small write. Twenty concurrent single-file writes that each made one would hold 1.28 GB.

READ: the eligibility check already finds a file's distinct grams, on a 2 MB bitmap that is kept between calls, then returns only their count (`crates/vfs-core/src/grams.rs:46-73`, `crates/vfs-core/src/python.rs:44-50`). INFERRED: returning the grams themselves needs one small kernel and would cost close to the eligibility row above, about 9 µs for a 4 KB file. No kernel does this today.

INFERRED: link extraction, not the index material, is the largest piece. It parses each Markdown body a second time, with two grammars. It is not needed for a file to be searchable. A write that leaves links to the refresh saves about half of the CPU.

### Batches

EXECUTED (`kernels.py`; CPU µs a file, then wall µs a file, one call for the whole batch):

| kernel | 10 files | 100 | 1,000 | 10,000 |
|---|---|---|---|---|
| chunk split | 2,849 / 1,777 | 1,676 / 1,194 | 1,835 / 1,719 | 2,100 / 1,094 |
| link extraction, over all files | 560 / 560 | 1,986 / 1,452 | 2,535 / 1,815 | 2,894 / 1,611 |
| the chunk pass's whole CPU stage | 3,534 / 3,581 | 3,776 / 3,045 | 4,375 / 3,303 | 5,356 / 3,108 |
| eligibility | 27 / 27 | 29 / 29 | 33 / 35 | 35 / 36 |
| tokenize and count terms, by chunk | 167 / 167 | 190 / 190 | 231 / 239 | 261 / 264 |
| gram posting builder, one for the call | 1,709 / 1,884 | 271 / 273 | 99 / 93 | 64 / 56 |
| lexical builder, one for the call | 227 / 227 | 180 / 180 | 182 / 178 | 205 / 211 |

EXECUTED: the builder's fixed cost is lost in the call's own at about 100 files: 0.27 ms a file against 3.8 ms for the chunk stage. At 10 files it is 1.7 ms a file.

INFERRED: on CPU alone the compact form is affordable from about 100 files in one call.

### The size of the derived material

EXECUTED (`kernels.py`, 10,000 files; also in `spikes/02-baseline/distributions.json`):

| measure | p10 | median | p90 | p99 | max | mean |
|---|---|---|---|---|---|---|
| file bytes | 848 | 4,097 | 21,695 | 79,815 | 1,048,579 | 9,504 |
| distinct grams a file | 426 | 1,342 | 3,465 | 6,701 | 20,306 | 1,718 |
| chunks a file | 1 | 3 | 14 | 49 | 594 | 6.1 |
| distinct terms a file | 62 | 229 | 744 | 1,792 | 5,199 | 344 |
| distinct terms a chunk | 53 | 114 | 177 | 206 | 293 | 115 |
| tokens a chunk | 109 | 243 | 319 | 356 | 421 | 227 |
| (term, chunk) pairs a file | 65 | 300 | 1,571 | 6,049 | 59,264 | 707 |
| gram rows, column bytes | 5,112 | 16,104 | 41,580 | 80,412 | 243,672 | 20,620 |
| grams as one delta-varint blob a file, bytes | 748 | 1,951 | 4,516 | 8,204 | 23,126 | 2,368 |
| term rows, column bytes | 1,156 | 5,319 | 27,781 | 105,487 | 1,044,183 | 12,495 |
| terms as one front-coded blob a chunk, bytes a file | 480 | 2,104 | 10,958 | 41,373 | 408,207 | 4,915 |

Column bytes count a 4-byte gram key, 8-byte ids, a 4-byte term count and the term's own text. A front-coded blob stores each sorted term as the length it shares with the one before, then the rest of it and its count.

EXECUTED (`rowsize.py`, 500 files): what a loose row takes on disk, with its key. A gram row is 11.7 bytes on SQLite and 87.1 on Postgres, 44.3 in the table and 42.8 in its primary key. A term row is 16.6 bytes on SQLite and 100.2 on Postgres.

INFERRED: the mean file as loose rows is 2,425 rows. That is 32 KB on SQLite and 220 KB on Postgres. As one gram blob a file and one term blob a chunk it is 7.3 KB and about 7 rows. The Postgres write today is 10 rows and 10 to 26 KB of WAL.

EXECUTED (`gap.py`, Postgres row counts by table): what a refresh stores for the same files. For 100 files, 29,016 gram rows, 11,109 term summaries and 11,176 posting blocks: 51,301 rows where loose rows would be about 242,500. For 1,250 files, 171,790 against about 3,031,000. INFERRED: the compact form writes about 5 times fewer rows at 100 files and 18 times fewer at 1,250. For one file it writes no fewer.

## The reference deployment

INFERRED, from the mean file of 9.5 KB, this machine's cores, and the tables above:

| work | multiplier | CPU a file | CPU |
|---|---|---|---|
| organic writes, chunks, links, grams, terms | 50,000 a day | 5.3 ms | 264 s a day |
| the same at the ceiling | 100,000 a day | 5.3 ms | 528 s a day |
| the same, links left to the refresh | 50,000 / 100,000 | 2.5 ms | 124 / 248 s a day |
| the same, making a gram builder per write | 50,000 | 19 to 22 ms | about 1,000 s a day |
| nightly batch, chunks, links, both compact builders | 1,000,000 a night | 5.6 ms | 5,600 s, 1.6 hours of one core |
| one batch of 10,000 | 100 a night | 5.6 ms | 56 s of CPU, about 34 s of wall on 4 cores |

INFERRED: for single writes the CPU is small beside the database. The median file adds about 2.4 ms to a write of 14 to 17 ms on Postgres and 36 to 71 ms on SQLite. The day's total is 0.3% of one core. The p90 file adds about 12 ms, which is close to the Postgres write itself.

INFERRED: for the nightly batch the CPU is material. The derivation takes about 34 s of wall where the write call takes 4 to 5 s. A batch has 216 s in a six-hour night of 100, so it fits. It must run before the transaction opens. Inside it, the batch would hold SQLite's one writer about eight times as long as today.

INFERRED: most of this work is moved, not added. The refresh does it today for the same files. The added part is for a file edited several times between two passes, which the refresh derives once and the write derives each time.

INFERRED: loose rows are the largest cost by far. At 50,000 writes a day they are 121 million rows and 11 GB on Postgres, all deleted again by the next refresh. For the nightly million they would be 2.4 billion rows and 220 GB, which rules them out for batches. Blobs per file and chunk are 0.37 GB a day and 7.3 GB a night.

INFERRED: the gap as it stands, at the reference figures. In working hours 1,250 to 2,500 files wait, so nothing is lost by the cut and each grep reads 12 to 26 MB of bodies. Overnight at 50 files a second, a 15-minute interval leaves 45,000 files waiting. That is past 25,000 after about eight minutes. From then on just-written files are missing from grep and search by path order, every night, with a warning.

## Recommendation

1. Treat the vector leg and the fused ranking as the first gap. Chunk rows and vectors with the write close it, and no other change does. Until a vector exists, the fusion should not count its absence as a score of zero.
2. Score fresh files by chunk. Terms stored per file would keep the length penalty measured above.
3. Store fresh grams and terms as blobs, one row a file or a chunk, and not as `(gram, entry)` and `(term, chunk)` rows. Studies 03 and 04 should test this against readers, with the distributions here.
4. Start the compact path at 100 files in one call. That is where the builder's fixed cost falls under a tenth of the CPU and the rows fall fivefold. It is a CPU and row-count figure; the epoch and lease cost of a delta per batch is study 07's and 05's.
5. Leave link extraction to the refresh. It is half of the CPU and no search verb needs it.
6. Add a kernel that returns a file's distinct grams from the bitmap the eligibility check already uses. Do not make a posting builder for a small write.
7. Run all derivation before the write's transaction opens.
8. Give waiting files a budget of their own in grep. Today one common word hides them all. If the cut stays, cut by age and not by path.

### The strongest argument against it

Grep has no freshness gap below the cut, and grams do not close the one above it by themselves. Blobs a file cannot be sought by gram, so a grep over 2,500 waiting files would still read every blob: about 6 MB in place of 24 MB of bodies. That is four times fewer bytes on a call that took 0.2 to 0.4 s, for a new table, a new state and a write that costs more every time. A shorter refresh interval with chunks and vectors written up front might leave grep's scan as it is. The case for storing grams on the write rests on the overnight batch, and there the compact form is the answer, not the fresh tier.

## Not checked

- A base larger than 16,470 indexed files. Read costs per waiting file do not depend on the base; the vector leg's exact scan and the rebuild do.
- Concurrent callers. Every call here ran alone against its store.
- A provider with real latency, or vectors wider than 64. The embed figures are database work and a local hash.
- Commit latency on a real disk for Postgres, whose data directory is in memory here.
- Partial rights. Every probe was the anonymous caller on a `read_write` store.
- The time of the chunk split divided between the parser and the building of `Chunk` objects.
- Whether Markdown with fewer code spans than this repository's costs less to extract links from.
- The share of files past 20,000 distinct grams in a real estate.
- A binary upload, whose text exists only after a render. Study 06 has it.
