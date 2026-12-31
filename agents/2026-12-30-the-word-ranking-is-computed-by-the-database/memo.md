# The word ranking is computed by the database

Claims are marked by how they are known. EXECUTED means a probe in `probes/` ran it and its output is saved there. READ means it was read in source, documentation or a search result. INFERRED means it was worked out from an executed figure. A mark covers the paragraph or table it stands in.

## The answer

No shape that was tried meets the whole bar. The best one computes the ranking inside Postgres 15 to 19 with nothing beyond pgvector, the vector extension vfs already requires. One statement returns the statistics and `k` ranked rows, and the host never holds a posting. A posting is one entry of a word's list: a chunk that holds the word, and how often. EXECUTED

It falls short in three places. The first two are on Postgres and the third is on SQLite. EXECUTED unless marked

1. **Time, in requirement 2.** A search with two or more common words reads every range of the index they stand in at `k` = 1,000. Three words that each stand in one chunk in ten take 2.9 to 4.6 seconds of one core at 100,000,000 chunks. After a night's changes they take 4.5 to 5.8 seconds. Memory stays within 30 MB for callers of up to 10,000 grants, and the search stops at its deadline. But the time grows with the corpus and with the number of common words. Ten such words would take between 6 and 16 seconds, and vfs stops a search after 10. INFERRED for ten
2. **What a scattered caller pays, in requirement 5.** The statistics are right for every caller. Their cost follows the number of separate places a caller can read, not only the amount. One grant over 1,000,000 chunks reads 3,642 pages in 93 milliseconds. Ten thousand grants over the same amount read 460,408 pages in 4.8 seconds, which is more than a caller who reads everything pays.
3. **What passes through the process on SQLite, in requirements 1 and 6.** SQLite has no server, so its counterpart is a compiled kernel meant to run in the calling process. It was measured as a small program of its own. Blocks of postings pass through it, 16 ranges at a time, and it peaks at 18 MB. It sends 48, 567 and 715 small statements for a caller of everything, 1,000 grants and 10,000 grants at 10,000,000 chunks.

**A later round found a faster shape and settled what to count.** `rival-designs.md` holds it. Five rivals to this shape were built and timed. The one to build in its place is `kernel`, which ranks in vfs's own Rust over compact lists that Postgres holds. `which-design-to-run-at-enterprise-scale.md` gives the rubric and the reasons, and says which requirement of this memo it changes. `rival-designs.md` also shows that counting the whole corpus in place of what the caller may read saves little or nothing, and gives away exact counts of hidden files. The rest of this memo stands as it was written before that round. EXECUTED

The recommendation of this memo alone is to build this shape. Today the same three-word search brings 233,078 blocks and 119.5 MB to the host, and the host's process peaks at 1,274 MB. The new shape brings 1,001 rows. EXECUTED

Asking for fewer chunks is a large saving that needs no new shape. For a rare word with two common ones, `k` = 1,000 reads 173,516 pages in 2.1 seconds. A `k` of 100 reads 19,444 pages in 0.3 to 0.5 seconds. EXECUTED

`how-others-rank.md` compares this shape with Databricks Lakebase and with three extensions, run on the same corpora.

## The question

`search` ranks chunks by BM25. That score adds up, for each word asked for, how rare the word is and how often the chunk holds it. Today the host's Python process fetches the words' postings and adds them in a hash map. The question is whether the database can do that adding, so the host receives about `k` rows, and whether that holds at the reference deployment of 100,000,000 chunks.

Today's cost at that size, for three common words and `k` = 1,000: 233,078 blocks and 119.5 MB fetched, a host process that peaks at 1,274 MB, and 9.8 seconds. EXECUTED, `probes/06-today-in-the-host`

## What was read

- In this repository: the standing rules in `AGENTS.md`, the studies of 2026-04-20, 2026-07-14 and 2026-08-26 under `context/research/`, part 4 of the plan of 2026-12-25, the evaluation of pull request 140, and the lexical, search, rights, fresh-row and ranking-test code.
- Reference clones, refreshed on 2026-12-30 and studied only: postgres `c2d4d39` (2026-12-30, PostgreSQL licence), sqlite `ad7e236` (2026-12-30, public domain), pg_textsearch `6563d89` (2026-12-29, PostgreSQL licence), paradedb `d43975a` (2026-12-30, AGPL-3.0), VectorChord-bm25 `14fc2a3` (2026-04-28, AGPLv3 or ELv2), pg_bestmatch.rs `0a3b574` (2024-11-05, Apache-2.0), tantivy `472077a` (2026-12-23, MIT), lucene `3c918ae` (2026-12-30, Apache-2.0).
- The rulings of 2026-12-30 were available only as the brief restates them. No pushed branch holds their text. If they say more than the brief does, the table of requirements must be read again against them.

## How it was measured

- **Servers.** Postgres 15 and 19 in containers with pgvector 1.0.0, 2 GB of shared buffers and `work_mem` at 4 MB, on a shared machine of four cores. Correctness also ran on Postgres 16, 17 and 18, and on pgvector 0.8.0 and 0.8.2.
- **Made corpora** of 1,000,000, 10,000,000 and 100,000,000 chunks. Chunk lengths follow the lengths measured in a real store. They hold only the words the queries ask for: three words in one chunk in ten, one in a hundred, one in a thousand, and one word of about a hundred chunks. The largest corpus was built whole, so its figures are measured there and not projected.
- **A real corpus** of 92,278 chunks and 9,053,495 postings with its full vocabulary, cut from the reference clones and indexed by vfs. It also exists with four partial passes over 1,034 changed files, and with 40 passes over 3,908 changed files.
- **The golden corpus** of `tests/ranking/`: 1,540 chunks and 40 queries. It fits in one range, so it tests the scores and not the skipping. The other corpora test the skipping.
- **Clocks** are given only beside counts. The cost at 100,000,000 chunks was measured three times, on both servers at once. For a caller who reads everything the pages agreed within 5%, and most within 0.1%. The same search took up to 1.8 times as long in one run as in another for such a caller, and up to 3.3 times for a caller with grants. A range of times covers all three runs on both versions. A single time is the last run's on Postgres 19. The two earlier runs, made before small changes to the function, are kept in `probes/11-what-the-whole-design-costs/earlier-runs`.

## The recommended shape

**What is stored.** Chunk numbers are cut into ranges of 16,000, which is the longest vector pgvector stores. For each range there is one row of chunk lengths. A word of many postings has one row a range: a sparse vector that holds, at each chunk's position, the word's count there and an upper bound of its weight. A word of few postings has one row a segment, with two arrays. A segment is the base or one partial pass. A table of files gives each file's first and last chunk number and the words that stand before it.

**What a search does.** One function, `rank_words`, does four things. It is written in PL/pgSQL, the procedural language that comes with Postgres.

1. It joins the caller's path ranges where they touch or nest, and turns each into an interval of chunk numbers with two index seeks.
2. It counts the statistics over those intervals. Chunks and words come by subtraction. A word's chunk count comes from stored counts where a range is read whole, and from counting bits where it is not.
3. It visits the ranges from the best bound to the worst. In each it adds the words' vectors, compares the sum with the `k`-th best score so far, and gets a bit for each chunk that could still rank. It drops the bits of unreadable and dead chunks.
4. It scores the chunks left exactly, in whole numbers, and keeps the best `k`. It stops when no range left can reach the `k`-th score.

Three common words at 100,000,000 chunks hold 29,833,798 postings. The server adds them as about 19,000 vectors and works out 16,182 chunks one by one. The rows shape makes a row of each posting. EXECUTED

**Why the answer is the same everywhere.** The vectors hold bounds, and bounds are only used to throw chunks away. The scores that decide the order are whole numbers of 2^-32, one a word, so the order of adding cannot change them. The logarithm is rounded to 2^-20. That hides the last place in which two systems' mathematics libraries differ, except about once in a billion words. INFERRED. One logarithm shared by both engines would close that gap.

**Against the Rust scorer.** Given the same rounded logarithm, the scorer vfs ships returned the same chunks in the same order. That held for all 160 golden searches on every version, for 740 searches of the real corpus across the versions and SQLite, and for 60 searches of the made corpora up to 100,000,000 chunks. Scores agreed within 10^-8. With the logarithm as vfs takes it today, scores move by up to 1.7 millionths, and 3 of the 60 lists came back in another order. The recorded top ten files matched for all 40 golden queries. EXECUTED. Only chunks whose scores lie that close can change places. INFERRED

**SQLite.** Today's block table stays. A word gains a list of its blocks' first numbers and bounds, and a range gains a row of lengths. A Rust kernel reads the blocks of 16 ranges at a time and scores with the same whole numbers.

**The traps found on the way.** A hostile pass over the first prototype broke it. Each fault below is fixed on both engines where it applied. The first five fixes were then undone one at a time in a copy of the Postgres function, and the probe failed each time. EXECUTED, `probes/12-is-the-whole-design-right`. The last fault has a saved output too, in `probes/11-what-the-whole-design-costs/earlier-runs`. The other three were seen while the prototype was being repaired, and no output of the fault itself was kept.

- A grant inside another grant was counted twice. A range could then pass for one read whole, and hidden chunks were returned. Path ranges are now joined before anything is counted.
- A missing list of grants read as "everything". Reading everything is now asked for by name, and a missing list is refused.
- A score is rounded, so it can stand above its bound by a fraction of a unit. A right chunk could then be lost when a word stood in nearly every chunk. The search now also keeps chunks that miss the `k`-th score by less than one unit for each word.
- A word in every chunk of a store of more than a million had a weight of 0 and stopped the search with an error. The least weight is now 2^-20.
- The lengths of many long dead chunks were added in four-byte floats and lost a unit. They are now added half a range at a time, which is exact.
- The counters returned beside the statistics showed whether a hidden file held a word. They are now returned only when a measurement asks.
- The SQLite kernel kept 32,000 bytes for every range with a dead chunk. It now keeps one range's worth.
- The SQLite kernel read several snapshots in one search. It now reads in one transaction. A writer flipped the store between two states 2,915 times on SQLite and 85,610 times on Postgres, and no answer came from neither state.
- Postgres had two plans for five of the function's 36 statements, one before `ANALYZE` and one after. The function now leaves the planner one, on every version.

## The nine requirements

"Ranges" is the recommended shape. "Rows" is one row a posting, grouped by the engine. "Arrays" is a block of postings a row, unnested by one statement. "Arrays in steps" is the same over 160,000 chunk numbers at a time. GIN is the text index built into Postgres, and FTS5 is SQLite's. The words are the three common ones and `k` is 1,000 unless a cell says otherwise. EXECUTED unless a cell says otherwise. "By design" means INFERRED from how the shape is written, and not run

| Requirement | Ranges, Postgres | Ranges, SQLite kernel | Rows | Arrays | Arrays in steps | GIN, FTS5 | Third-party |
|---|---|---|---|---|---|---|---|
| 1. Rows to the host | Met: `k` + 1 | Not met as written: the blocks of 16 ranges at a time pass through the process, inside compiled code. Its memory peaks at 18 MB | Met: `k` | Met: `k` | Met: `k` | Met: `k` | Met, EXECUTED |
| 2. Server cost at 100,000,000 chunks | Partly met. Memory: 30 MB at most for up to 10,000 grants, 52 MB for 100,000 single files. Stops 1 to 2 ms after a 500 ms limit. Not met for time: 2.9 to 4.6 s, 4.5 to 5.8 s after a night | Partly met. 18 MB, stops 3 ms after a 500 ms limit. 1.2 to 1.7 s, 2.4 s with a tenth of the numbers dead | Not met: 31.2 s, 2,927 MB temporary | Not met: 3.7 s and 309 MB temporary at a tenth of the size | Memory met. 1.8 s at a tenth of the size | Not met: visits 89% of chunks | See `how-others-rank.md` |
| 3. Same answer on both engines | Met: 160 of 160 golden searches on each of 15 to 19, and every search of the real corpus. On the made corpora 60 of 60 with the rounded logarithm, and 57 of 60 with today's | Met: 160 of 160 golden, 160 of 160 real, and the same as Postgres in 40 of 40 at 10,000,000 and 100,000,000 chunks | Met with whole-number weights | Met with whole-number weights | Met with whole-number weights | Not met: 4 and 0 of the right ten | Not met: no SQLite form, READ |
| 4. Stable plans | Met: 36 statements, one plan each before and after `ANALYZE`, on 15 to 19 | By design: the kernel names its seeks | Same plan and answer, but temporary bytes fall from 309 to 233 MB | Not met: the plan changes | Not measured | Not measured | Not measured |
| 5. Statistics of the visible set | Met for the answer: 80 of 80 searches identical with two hidden trees removed. Not met for the cost: 3,642 pages for one grant, 460,408 for 10,000 over the same amount | Met for the answer: 80 of 80. Cost not measured by scatter alone | Not measured | Not measured | Not measured | Not met, READ | Not met, EXECUTED |
| 6. Statements for 1, 1,000 and 10,000 grants | Met: 1, 1 and 1 from the host. The function runs its own statements inside the server, several a range | Not met as written: 567 and 715 for 1,000 and 10,000 at 10,000,000 chunks. A caller of everything sends 48 there, 399 at 100,000,000, and 790 with dead numbers | Not measured | Not measured | Not measured | Not met by design | Not met by design |
| 7. Bytes a posting | 16.2 against today's 17.9 on the real corpus. For common words at 100,000,000 chunks, 8.8 against 5.3 | Today's blocks, one bound a block more | 76.0 with the index | 9.7 | 9.7 | 27.0 with the counts, and 7.2 | 5.4 to 6.5 on the real corpus, and 383 for VectorChord-bm25 0.3.0 |
| 7. Base, passes and dead numbers together | Met: right with 40 passes and 3,908 changed files on the real corpus. The cost was measured with 100 passes at 100,000,000 chunks | Met: right with the same 40 passes | Not measured | Not measured | Not measured | Not met by design | Their own, READ |
| 8. Statement size and locks | Met: one statement, arrays as parameters, only the lock every read takes | Met: 16 ranges a statement, and 7,500 searches answered beside a writer | Met by design | Met by design | Met by design | Met by design | Not measured |
| 9. Deployability | Met: pgvector 0.8.0, 0.8.2 and 1.0.0. PostgreSQL licence | By design: the crate vfs already ships | Met by design | Met by design | Met by design | Met by design | Not met, READ |

## The recommended shape in numbers

**Each kind of search on Postgres.** Postgres 19, one caller who reads everything, 100,000,000 chunks just rebuilt, one statement each. EXECUTED. `probes/11-what-the-whole-design-costs/what_it_costs_output.txt` holds every line, Postgres 15 included.

| Words | `k` | Rows to the host | Ranges visited | Chunks scored | Pages | Temporary MB | Server process peak MB | Time |
|---|---|---|---|---|---|---|---|---|
| One rare | 10 | 11 | 19 | 20 | 271 | 0.0 | 7.3 | 8 ms |
| One rare | 1,000 | 108 | 106 | 107 | 1,141 | 0.0 | 7.5 | 29 ms |
| One common | 10 | 11 | 12 | 47 | 486 | 0.3 | 10.1 | 29 ms |
| One common | 1,000 | 1,001 | 1,269 | 13,800 | 32,344 | 0.3 | 10.3 | 490 ms |
| One rare, two common | 10 | 11 | 49 | 64 | 1,462 | 0.8 | 11.9 | 62 ms |
| One rare, two common | 1,000 | 1,001 | 6,250 | 15,787 | 173,516 | 0.8 | 12.0 | 2.1 s |
| One in 1,000, two common | 10 | 11 | 5,893 | 117 | 111,185 | 1.0 | 13.6 | 1.9 s |
| One in 1,000, two common | 1,000 | 1,001 | 6,250 | 14,573 | 186,867 | 1.0 | 13.6 | 2.5 s |
| Three common | 10 | 11 | 6,250 | 197 | 148,509 | 1.0 | 13.6 | 2.9 s |
| Three common | 1,000 | 1,001 | 6,250 | 16,182 | 246,790 | 1.0 | 13.6 | 3.1 s |

**The laws.** Pages and time follow the ranges visited times the words. Ranges are the corpus divided by 16,000. A rare word visits only the ranges it stands in. One common word stops early, because its best ranges come first. Several common words visit every range, because their bounds are close together. The chunks scored exactly follow `k` and barely the corpus. INFERRED from the tables

**The law of memory.** It is a constant of about 8 MB, about 1 KB a range for three words on Postgres 19 and 2.4 KB on Postgres 15, and the caller's list of grants. It grows with the corpus, slowly. `work_mem` was 4 MB and does not cap it, because arrays held by a function are outside that setting. No single setting caps it. INFERRED

| Three common words, `k` = 1,000 | 1,000,000 | 10,000,000 | 100,000,000 |
|---|---|---|---|
| Ranges visited | 63 | 625 | 6,250 |
| Chunks scored | 8,703 | 12,351 | 16,182 |
| Pages | 3,510 | 34,877 | 246,790 |
| Time | 97 ms | 519 ms | 3.1 s |
| Server process peak, MB | 8.3 | 8.8 | 13.6 |

EXECUTED

**Callers and changes.** A day stands for 50,000 changed files. It is 40 passes that post 64,000 files, with the numbers of about 49,900 dead. A night stands for 1,050,000 changed files. It is 100 passes that post 1,120,000, with the numbers of 996,560 dead. Both leave dead numbers in every range of the base. Three common words, `k` = 1,000, Postgres 19. EXECUTED

| Caller | Just rebuilt | After a day | After a night |
|---|---|---|---|
| Reads everything, 100,000,000 chunks | 3.1 s, 246,790 pages | 5.5 s, 420,800 pages | 5.1 s, 483,923 pages |
| One grant, 1,000,000 chunks | 93 ms, 3,642 pages | 151 ms, 5,552 pages | 121 ms, 7,084 pages |
| 1,000 grants, 100,000 chunks | 779 ms, 93,365 pages | 965 ms, 99,871 pages | 911 ms, 116,046 pages |
| 10,000 grants, 1,000,000 chunks | 4.8 s, 460,408 pages | 3.8 s, 493,263 pages | 5.2 s, 568,284 pages |

One common word at `k` = 10 is hurt most by changes. It takes 29 milliseconds just rebuilt, 585 after a day and 904 after a night, because every range with a dead number must be counted. EXECUTED

**A caller who reads single files spread over everything.** Ten thousand such files hold 100,000 chunks and take 4.9 seconds for three common words. A hundred thousand hold 1,000,000 chunks and take 8.0 seconds, 1,680,829 pages, 52 MB of memory and 33 MB of temporary files. EXECUTED

**More words.** At 10,000,000 chunks, 3, 5, 10 and 20 common words take 0.4, 0.6, 1.2 and 2.5 seconds at `k` = 1,000. Three runs put ten words between 1.1 and 1.6 seconds. EXECUTED. Three common words took 5 to 10 times as long on a corpus ten times larger. EXECUTED. So ten common words at 100,000,000 chunks would take between 6 and 16 seconds. INFERRED

**A depth between 10 and 1,000.** At 100,000,000 chunks just rebuilt, on Postgres 19. The pages say more than the times here, which came from a busy machine. EXECUTED

| Words | `k` = 10 | 30 | 100 | 300 | 1,000 |
|---|---|---|---|---|---|
| One common | 486 pages, 29 ms | 1,574 pages, 64 ms | 3,546 pages, 78 ms | 11,542 pages, 160 ms | 32,344 pages, 490 ms |
| One rare, two common | 1,462 pages, 62 ms | 2,924 pages, 115 ms | 19,444 pages, 469 ms | 127,382 pages, 2.0 s | 173,516 pages, 2.1 s |
| Three common | 148,509 pages, 2.9 s | 154,597 pages, 1.9 s | 167,251 pages, 3.1 s | 194,280 pages, 2.6 s | 246,790 pages, 3.1 s |

**Several at once.** After a night's changes, one search of three common words took 4.3 seconds, two at once 4.4 each, and four at once 4.2 to 5.2, on four cores. An earlier run gave 4.8 for one, 4.4 and 6.7 for two, and 4.7 to 6.5 for four. EXECUTED. Each search uses one core. INFERRED

**Empty caches.** The same search took 7.1 seconds with nothing cached and 4.3 with everything cached. It read 490 MB from disk. A rare word took 86 milliseconds against 19. EXECUTED, on this machine's disk

**Each kind of search on SQLite.** One caller who reads everything, 100,000,000 chunks, just rebuilt. The rows, scores and statistics were the same as on Postgres each time. The last column's store has no twin on Postgres and was not compared. EXECUTED, `probes/08-sqlite-a-range-at-a-time`

| Words | `k` | Ranges visited | Blocks read | Statements | Process peak MB | Time | Time, a tenth of the numbers dead |
|---|---|---|---|---|---|---|---|
| One rare | 10 | 6,238 | 6,238 | 396 | 8.6 | 93 ms | 1.6 s |
| One rare | 1,000 | 6,238 | 6,238 | 396 | 8.6 | 125 ms | 245 ms |
| One common | 10 | 15 | 201 | 7 | 12.0 | 25 ms | 1.0 s |
| One common | 1,000 | 1,245 | 16,758 | 84 | 11.9 | 314 ms | 608 ms |
| One rare, two common | 10 | 6,238 | 173,765 | 398 | 15.5 | 1.9 s | 2.1 s |
| One rare, two common | 1,000 | 6,250 | 174,085 | 399 | 15.5 | 872 ms | 1.9 s |
| One in 1,000, two common | 10 | 6,250 | 174,876 | 399 | 15.5 | 950 ms | 2.0 s |
| One in 1,000, two common | 1,000 | 6,250 | 174,876 | 399 | 15.6 | 1.6 s | 3.0 s |
| Three common | 10 | 6,250 | 251,810 | 399 | 18.0 | 1.5 s | 3.6 s |
| Three common | 1,000 | 6,250 | 251,810 | 399 | 17.9 | 1.7 s | 2.4 s |

**The laws on SQLite.** Blocks read follow the ranges visited times the words, as on Postgres. Time follows the blocks loosely, because it also depends on what the machine holds in its cache: the same 12,476 blocks took 1.6 seconds and then 0.2. A rare word is dearer than there: its one block spans the corpus, so the kernel reads that block again for every range. Keeping it would remove that cost, and was not tried. Memory is about 4 MB, the bounds of the words' blocks, and one range of sums. INFERRED

**An empty cache on SQLite.** Three common words took 2.7 seconds with nothing cached. In an earlier run one search, a rare word with two common ones at `k` = 10, took 17.0 seconds. EXECUTED. The servers were writing heavily to the same disk then, and the file was probably not cached. INFERRED

**What a day of this costs.** 15,000 searches a day come at two a second at peak. If every one were three common words at `k` = 1,000, six to twelve cores would be busy at peak. If every one held one common word at `k` = 10, it would be 0.1 cores just rebuilt and 1.8 after a night. INFERRED. The true mix of words is not known.

## The other shapes

**One row a posting.** The engine groups and sums 29,833,798 rows. It writes 2,927 MB of temporary files and takes 31.2 seconds at 100,000,000 chunks on Postgres 19. A row costs 44.4 bytes, and 76.0 with its index. EXECUTED. Of the 44.4, 28 are the row's own header and pointer and 12 are data. READ. The study of 2026-07-14 counted 40 bytes a posting, and this confirms that most of it was header. On SQLite the same shape takes 1.5 seconds at 10,000,000 chunks in a process of 40 MB. EXECUTED. That is about 15 seconds at 100,000,000. INFERRED

**Arrays, one statement.** Row headers go away, at 9.7 bytes a posting. But every posting still becomes a row inside the statement. The time and the temporary bytes are the rows shape's: 309 MB and 3.4 to 3.7 seconds at 10,000,000 chunks. The plan also changes after `ANALYZE`, from an index scan to a sequential scan. EXECUTED

**Arrays in steps.** Taking 160,000 numbers at a time holds memory at 11.6 MB with no temporary files on Postgres 19, and with 3.8 MB on Postgres 15 at 1,000,000 chunks. This is what makes a shape inside the server bounded. It still makes a row of each posting: 1.8 seconds at 10,000,000 chunks, about four times the ranges shape. EXECUTED

**Today's blocks decoded in PL/pgSQL.** One posting costs 1.3 microseconds. EXECUTED. Three common words would take about 40 seconds. INFERRED

**The engines' own text indexes.** GIN and FTS5 find chunks but do not skip any. For three common words they visit 89% of a real corpus of 31,991 chunks. FTS5's own ranking gives none of the right ten, because it sets the weight of a word found in more than half of the chunks to almost nothing. EXECUTED. Neither can count over what one caller reads. READ

**Third-party extensions.** ParadeDB, pg_textsearch and two versions of VectorChord-bm25 were run on the same corpora, and Databricks Lakebase was compared from its documentation. `how-others-rank.md` has the figures. ParadeDB, with its index partitioned by folder, is faster than the ranges shape for a caller of everything, of one large part of the tree or of 10,000 scattered folders. It is about level for 1,000 scattered folders at 100,000,000 chunks, and much slower for a caller of one folder. pg_textsearch and VectorChord-bm25 are faster for many callers of everything and for some with scattered grants, and slower for a caller with one large part of the tree. EXECUTED. All of them count over the whole index, and requirement 5 forbids that. READ, and EXECUTED for the four that ran

- pg_textsearch: PostgreSQL licence, Postgres 17 to 19 only, must be loaded when the server starts. Its own documentation says its statistics include rows that row security hides. Search results place it on [Tiger Cloud](https://www.tigerdata.com/docs/deploy/tiger-cloud/tiger-cloud-extensions/pg-textsearch) and on [AlloyDB and Cloud SQL](https://www.tigerdata.com/newsroom/google-cloud-brings-native-bm25-full-text-search-to-alloydb-and-cloud-sql-via-tiger-datas-pg_textsearch).
- ParadeDB `pg_search`: AGPL-3.0, must be loaded at start. [Neon retired it on 2026-09-21](https://neon.com/faqs/bm25-relevance-ranking-postgres-full-text-search), and ParadeDB's own route to a managed service is [a replica](https://docs.paradedb.com/deploy/replication).
- Lakebase `lakebase_text`: Databricks' own, on Databricks and Neon only.
- VectorChord-bm25: AGPLv3 or ELv2. It keeps its own document count and lengths, and returns 100 rows unless told otherwise.

**An extension of vfs's own.** Not built. The SQLite kernel hints at what compiled code would gain: 1.2 to 1.7 seconds against 2.9 to 4.6 for three common words at 100,000,000 chunks. EXECUTED for both. It is another engine and another stored form, so the hint is a rough one. Amazon RDS lets a customer add extensions [only in trusted languages](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL_trusted_language_extension.html) such as PL/pgSQL, and compiled code is not among them. READ. Other managed services are taken to be the same. INFERRED

**A split between server and host.** The recommended shape is already this split, with the merge inside the function. Moving the merge to the host would add a statement a range and save nothing. INFERRED

## What it costs to store and to build

Postgres 19 with the real corpus, 9,053,495 postings, in logged tables. EXECUTED, `probes/09-what-the-index-costs`

| | Today | Ranges |
|---|---|---|
| Postings | 96.8 MB | 143.0 MB |
| Word summaries | 54.0 MB | none |
| Chunks, lengths and files | 11.4 MB | 4.0 MB |
| Bytes a posting, all told | 17.9 | 16.2 |
| Log written | 232 MB | 178 MB |
| Time to write the tables | 3.4 s | 1.4 s |

At this size the new shape is slightly smaller. At 100,000,000 chunks it is larger. Today's blocks fill up there and their fixed cost disappears: 5.3 bytes a posting for common words, against 8.8 in the new shape. EXECUTED on the made corpus. A chunk holds about 98 postings, so the whole index would be about 65 GB in today's shape and about 90 GB in the new one. INFERRED

Four partial passes added 786,720 postings: 19.1 MB in the new shape against 21.8 MB in today's. EXECUTED

The probe's builder read today's index, numbered it again and wrote 9,053,495 postings in both shapes in 3.7 seconds on one core. EXECUTED. That is about an hour of one core for 100,000,000 chunks, beside the reading and splitting of the files. INFERRED. The daily rebuild visits ten million files either way, and this adds no visit. INFERRED

The record of dead numbers held 4.7 MB after a day and 86.6 MB after a night. EXECUTED. A pass over 500 changed files rewrites at most 500 of its rows, at most about 7 MB. INFERRED

**Is a number in path order needed?** It is needed for callers who read a part, and it changes nothing for a caller who reads everything. With path order, one grant over 1,000,000 chunks is one interval and takes 93 milliseconds for three common words. The same amount spread over 100,000 separate files takes 8.0 seconds. EXECUTED. That is what a folder would look like if numbers were given in order of arrival. INFERRED. A corpus whose words cluster by folder still visited every range for three common words. One common word still stopped early there. EXECUTED

## What it would cost to build

The prototype gives the size of the parts: 217 lines of SQL for the tables and the function, 238 lines of Rust for the SQLite kernel, and 214 lines of Rust for the builder. The builder and the partial passes are the largest part of a real build, because they change how the index is written, numbered and published. INFERRED

- The new tables on Postgres, and the bounds and range rows on SQLite. The builder in `crates/vfs-core` writes both, numbered in path order.
- Partial passes that write a segment of their own and mark the numbers they replace as dead, published in one transaction. One record of the dead serves every word. Tables are never emptied with `TRUNCATE`, because Postgres does not hide a truncation from a search already running.
- The SQL function, created with the schema and versioned with it.
- The SQLite kernel, in the crate. The probe runs it as a process of its own. How it reaches vfs's own connection was not tried.
- The Rust scorer stays as the referee in tests, changed to the whole-number weights.
- `search` changed to send path ranges and read `k` rows. Files written since the last pass are still scored in the host from their fresh rows, as today. The returned rows are still judged again against the caller's rights, as today.

## What this work did not cover

- **A folder that is moved.** Its files must be posted again, or a record of moves kept.
- **Changes between passes.** A file deleted or moved since the last pass still counts in the statistics of a caller who could read it at its old path, until the pass marks it dead.
- **What the time of a search gives away.** A range's bound covers hidden chunks too, so hidden files can change how many ranges are visited and how long a search takes. The rows, the scores and the statistics do not change.
- **The width of a chunk number.** The probe uses four-byte numbers, which end at 2,147,483,647. A segment for each pass uses up numbers until the daily rebuild. The build should use eight bytes.
- **The managed services.** The pages of Azure, Lakebase and Neon were read. The statements about the others come from search results. Amazon RDS lists pgvector 0.8.2 for Postgres 19 ([list](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-extensions.html)). Azure lists 0.8.7 for Postgres 13 to 19 ([list](https://learn.microsoft.com/en-us/azure/postgresql/extensions/concepts-extensions-versions)), and Lakebase lists 0.8.7 for Postgres 16 to 19 ([list](https://docs.databricks.com/aws/en/oltp/projects/extensions)). Cloud SQL's version and Supabase were not confirmed. READ
- **The mix of words that real searches hold.** It decides the average cost, and no log was available.
- **A real vocabulary at 100,000,000 chunks.** The size of the whole index there is INFERRED.
- **SQLite inside vfs's own process.** Its 18 MB is the peak of a small program that holds only the kernel.

## Choices left for a ruling

1. **How many chunks a search asks for.** Today's 1,000 gives the later step that merges the word list with the vector list much to work with, and costs 173,516 pages and 2.1 seconds for a rare word with two common ones. A hundred costs 19,444 pages and 0.3 to 0.5 seconds for the same words, but only a third fewer pages for three common ones. What the merged ranking loses by it was not measured.
2. **Whether a very common word is searched at all.** Leaving out words found in most chunks bounds the worst search. It also changes answers, and today every word counts.
3. **Exact counts of the dead, or counts corrected at the rebuild.** Requirement 5 asks for the statistics of exactly what a caller can read, and exact counts give them. For a caller who reads everything they add about half a second to a search of one common word after a day's changes. Correcting them once a day is cheaper, and the statistics are then up to a day out of date.
4. **pgvector as an engine for arithmetic.** It is already required and present, so nothing new is installed. But the ranking would then depend on operators meant for embeddings, across every version vfs supports.
5. **A compiled extension for servers that allow one.** It is faster for short searches: `rival-designs.md` times one, with no search of up to seven words over 0.1 seconds. It would also be a second engine to keep equal to the first, and managed servers could not use it.
6. **The size of the index.** About 40% more bytes at the reference scale buys the arithmetic. INFERRED. Keeping today's blocks as well, for a referee, would cost both.
7. **The average length the stored bounds assume.** They assume 256 words a chunk. Fixing it means a bound never has to be written again. An average far from it leaves the answer right and makes the skipping weaker. Setting it at each rebuild keeps the skipping strong, and then every bound is rewritten each time.
8. **What a caller with many scattered grants pays.** The rivals in `rival-designs.md` bring it down from 3.9 seconds to 0.33 and keep the statistics exact, so this choice may fall away. For this shape: Accepting it keeps the statistics exact. A limit on grants, or a rough count above some number of them, would bound the cost and break requirement 5 for those callers.

## In one line

Postgres can rank by words itself with what vfs already installs, in one statement, and in 30 MB for callers of up to 10,000 grants. What stays slow in this shape is a search of several common words or a caller with thousands of scattered grants, and `rival-designs.md` holds a faster one.
