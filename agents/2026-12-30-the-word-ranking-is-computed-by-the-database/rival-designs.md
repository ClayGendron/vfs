# Two ways to count, and five rivals to the recommended shape

Claims are marked by how they are known. EXECUTED means a probe in `probes/` ran it and its output is saved there. READ means it was read in source, documentation or a commit. INFERRED means it was worked out from an executed figure. A mark covers the paragraph or table it stands in. Everything here is in `probes/14-whose-statistics-and-rival-designs` unless another probe is named.

## The answer

**Count only what the caller may read.** In the best designs it costs nothing, or about a sixth more than counting the whole corpus. Counting the whole corpus gives away exact facts about hidden files. A caller of 302 chunks worked out, for all 300 words tried, exactly how many hidden chunks hold the word. EXECUTED

**Which design to run is settled in `which-design-to-run-at-enterprise-scale.md`, and it is `kernel`.** This document first recommended `joined`, because it keeps the rule that only about `k` rows reach the host. Later measurements spoke against it: it takes about four times the database's processor time of `kernel`, and searches of more than twelve common words take it 10 seconds or more at 100,000,000 chunks. EXECUTED

**The best design in SQL alone is `joined`.** It is the rival `tiers` for searches of up to twelve words, and the recommended shape above that. It sends one statement, returns about `k` rows and needs nothing beyond pgvector. At 100,000,000 chunks and up to seven words it is typically nine times faster than the recommended shape. The slowest of those searches took 0.47 seconds, where the recommended shape's took 3.9. EXECUTED for `tiers`, which answers these searches

**Two compiled designs are faster, and each asks for something.** `kernel` does the arithmetic in vfs's own Rust. It sent up to 26 MB to the host for one search here, and up to 143 MB for one of 20 common words. `compiled` is the fastest for searches of up to seven words, with none over 0.1 seconds, but needs a library installed on the database server. EXECUTED

## Whose statistics

BM25 weighs a word by how rare it is. Rare among what is the question. `visible` counts among the chunks the caller may read. `corpus` counts among every live chunk, hidden ones too, so every caller shares one set of counts, worked out ahead.

### What each costs

The table shows how much longer `visible` takes than `corpus` at 100,000,000 chunks, over the 48 pairs of searches in `cost_at_100m.jsonl`. The first column is the median over the pairs where `visible` takes 5 milliseconds or more. The second compares the pages read by all 48. EXECUTED

| Design | Time, typical | Pages, in all |
|---|---|---|
| `ranges`, the recommended shape | 28% more | 28% more |
| `finer` | 23% more | 30% more |
| `tiers` | 16% more | 20% more |
| `scattered` | the same | 7% more |
| `kernel` | the same | the same |
| `compiled` | the same | the same |

A caller of everything pays the same either way in the five rivals, because both counts are then one. After a day's changes `ranges` is the exception: one common word at `k` = 10 takes it 404 milliseconds under `visible` and 16 under `corpus`, because it counts the dead numbers of every range. No rival has that gap. EXECUTED

The two ways cost alike for a reason. A search must find which chunks the caller may read before it ranks them, whichever way it counts. Once those are found, counting them is nearly free. INFERRED

### What each gives away

Whole-corpus counting was ruled on 2026-12-18 for the first release, on the ground that a caller learns only a rough estimate of what is hidden. The ruling says it is looked at again if a reason to disagree is found. READ, on the branch of pull request 140

`what_a_score_tells.py` tests that ground on real files. The caller reads two folders, 302 of 92,278 chunks. They know their own files, so they know every part of a score's formula but the counts. EXECUTED

1. One word in two of their chunks gives the average length.
2. A word that nobody else uses gives the number of chunks. Anyone who can write a file can plant one.
3. After that, one search a word gives the exact count of chunks that hold it.

| | Whole corpus counted | Only what they may read |
|---|---|---|
| Number of chunks worked out | 92,278, exact | 302, their own |
| Words asked about | 300 | 300 |
| Hidden count exactly right | 300 | none learned |
| Words found to be in hidden files | 232 | 0 |
| Searches | 302 | 302 |

So a caller can ask whether a code name, a customer or a person stands in any file they may not open, and in how many chunks. Asked again tomorrow, the change tells them what was added. EXECUTED for the counts, INFERRED for the change

The evaluation of pull request 140, on 2026-12-25, reached the same end by another path. Seven planted files and two searches gave exact counts from the scores. READ, not run again here

Hiding the scores would make this harder and might not close it. The order of a caller's own files still depends on the hidden counts, so planted files could be used to close in on them. INFERRED, not tried. The shipped search also returns `n_docs` and each word's `df` in its answer (`src/vfs/storage/backends/database/search.py:614`), so whole-corpus counts would be handed over outright unless those fields went. READ

## The designs

Five designs were built apart from each other, against one brief, one harness and one referee (`the-brief-every-design-got.md`, `contest.py`). Each had to answer under both ways to count. `ranges` is the shape `memo.md` recommends. `joined` was put together last, to repair a fault found in `tiers`.

| Design | Idea | Where the arithmetic runs | Beyond pgvector | Code |
|---|---|---|---|---|
| `ranges` | Vectors of scores a range of 16,000 chunks, added in SQL | Postgres | nothing | the SQL of probe 07 |
| `finer` | Three bits of strength a chunk. Bit operations find the few chunks that can still rank | Postgres | nothing | 485 lines of SQL |
| `tiers` | The same bits, with a kept list of each word's strongest chunks, a guess of the last score that will count, and folders found by one key | Postgres | nothing | 472 lines of SQL |
| `scattered` | What the caller reads is cut out and laid end to end before anything is ranked | Postgres | nothing | 484 lines of SQL |
| `kernel` | Postgres sends slices of compact lists, and compiled code picks and adds | the host, in Rust | nothing on the server | 1,246 lines of Rust, 55 of SQL |
| `compiled` | A C extension of vfs's own walks compact lists in the server | Postgres | a library on the server | 3,459 lines of C |
| `joined` | `tiers` for up to twelve words, `ranges` above | Postgres | nothing | both, and 6 lines |

## Speed at 100,000,000 chunks

Milliseconds, `visible`, each design timed alone on a machine of four cores, median of three runs after one that is not counted, everything in memory. The 480 timed answers of the rivals were compared with those of `ranges`, and all agree. `kernel` stands here without the network, which has a section below. EXECUTED, `cost_at_100m.jsonl`

| Caller | Words | `k` | `ranges` | `finer` | `tiers` | `scattered` | `kernel` | `compiled` |
|---|---|---|---|---|---|---|---|---|
| Everything | one common | 10 | 19 | 16 | 2 | 13 | under 1 | 1 |
| Everything | one common | 1,000 | 295 | 65 | 4 | 176 | under 1 | 7 |
| Everything | three common | 10 | 1,340 | 105 | 165 | 566 | 41 | 36 |
| Everything | three common | 1,000 | 2,746 | 497 | 241 | 1,906 | 79 | 46 |
| Everything | seven | 10 | 2,368 | 509 | 311 | 1,273 | 98 | 42 |
| Everything | seven | 1,000 | 3,112 | 632 | 459 | 2,317 | 182 | 60 |
| 1%, one run | one common | 10 | 6 | 2 | 3 | 13 | 6 | 2 |
| 1%, one run | one common | 1,000 | 34 | 11 | 31 | 31 | 6 | 3 |
| 1%, one run | three common | 10 | 24 | 8 | 13 | 16 | 7 | 3 |
| 1%, one run | three common | 1,000 | 60 | 22 | 27 | 32 | 14 | 6 |
| 1%, one run | seven | 10 | 34 | 17 | 16 | 60 | 8 | 5 |
| 1%, one run | seven | 1,000 | 94 | 32 | 37 | 293 | 11 | 7 |
| 1,000 folders | one common | 10 | 123 | 45 | 15 | 17 | 11 | 5 |
| 1,000 folders | one common | 1,000 | 253 | 37 | 26 | 52 | 14 | 4 |
| 1,000 folders | three common | 10 | 344 | 45 | 33 | 30 | 19 | 11 |
| 1,000 folders | three common | 1,000 | 541 | 58 | 44 | 57 | 21 | 12 |
| 1,000 folders | seven | 10 | 565 | 85 | 78 | 60 | 23 | 13 |
| 1,000 folders | seven | 1,000 | 839 | 99 | 82 | 172 | 24 | 10 |
| 10,000 folders | one common | 10 | 490 | 148 | 75 | 134 | 54 | 24 |
| 10,000 folders | one common | 1,000 | 1,131 | 182 | 114 | 245 | 62 | 24 |
| 10,000 folders | three common | 10 | 1,827 | 250 | 158 | 201 | 79 | 42 |
| 10,000 folders | three common | 1,000 | 2,527 | 268 | 184 | 266 | 85 | 45 |
| 10,000 folders | seven | 10 | 2,918 | 446 | 259 | 342 | 86 | 46 |
| 10,000 folders | seven | 1,000 | 3,873 | 475 | 329 | 588 | 92 | 59 |
| 10,000 files | one common | 10 | 719 | 149 | 135 | 115 | 55 | 28 |
| 10,000 files | one common | 1,000 | 1,110 | 161 | 117 | 137 | 60 | 22 |
| 10,000 files | three common | 10 | 1,883 | 225 | 173 | 198 | 94 | 37 |
| 10,000 files | three common | 1,000 | 2,453 | 243 | 177 | 238 | 94 | 40 |
| 10,000 files | seven | 10 | 3,001 | 417 | 286 | 283 | 93 | 37 |
| 10,000 files | seven | 1,000 | 3,817 | 439 | 309 | 441 | 89 | 38 |

Set against `ranges`, over the searches that take it 20 milliseconds or more, the typical gain is 6 times for `finer`, 9 for `tiers`, 5 for `scattered`, 18 for `kernel` and 38 for `compiled`. The slowest single search took 3.9, 0.63, 0.47, 2.3, 0.20 and 0.09 seconds, in the order of the columns. `scattered` is slower than `ranges` in several searches over one run of files, three times slower in the worst. No other rival is slower by more than 5 milliseconds in any search here. EXECUTED

These times come from one run on a shared cloud machine, and single figures move by a fifth or more between runs. Added up over all the searches, the order of the designs is the same at 10,000,000 and at 100,000,000 chunks. EXECUTED, `cost_at_10m.jsonl`

### After a day's changes

The same corpus after 40 passes over 50,000 changed files, `k` = 1,000, `visible`, in milliseconds. EXECUTED, `cost_at_100m_after_a_day.jsonl`

| Caller | Words | `k` | `ranges` | `finer` | `tiers` | `scattered` | `kernel` | `compiled` |
|---|---|---|---|---|---|---|---|---|
| Everything | one common | 1,000 | 726 | 25 | 15 | 183 | 4 | 15 |
| Everything | three common | 1,000 | 3,046 | 312 | 263 | 1,580 | 98 | 72 |
| 1%, one run | one common | 1,000 | 42 | 13 | 25 | 35 | 6 | 3 |
| 1%, one run | three common | 1,000 | 109 | 24 | 51 | 61 | 14 | 6 |
| 1,000 folders | one common | 1,000 | 330 | 46 | 44 | 36 | 19 | 11 |
| 1,000 folders | three common | 1,000 | 625 | 68 | 57 | 64 | 26 | 17 |
| 10,000 folders | one common | 1,000 | 1,540 | 253 | 190 | 219 | 61 | 34 |
| 10,000 folders | three common | 1,000 | 2,986 | 351 | 212 | 316 | 94 | 52 |

### Words that stand together in folders

The large corpora scatter each word evenly, which real files do not. Here each word is clumped by folder. No design gets the answer wrong. The three in SQL are no slower for it. `kernel` and `compiled` take up to twice as long for a caller of everything with three words, and are as fast as before elsewhere. `k` = 1,000, `visible`, in milliseconds. EXECUTED, `cost_at_100m_clumped_words.jsonl`

| Caller | Words | `k` | `ranges` | `finer` | `tiers` | `kernel` | `compiled` |
|---|---|---|---|---|---|---|---|
| Everything | three common | 1,000 | 1,966 | 288 | 240 | 128 | 86 |
| Everything | seven | 1,000 | 3,091 | 604 | 407 | 135 | 66 |
| 1%, one run | three common | 1,000 | 59 | 19 | 24 | 8 | 5 |
| 1%, one run | seven | 1,000 | 151 | 30 | 34 | 8 | 6 |
| 1,000 folders | three common | 1,000 | 475 | 52 | 58 | 15 | 6 |
| 1,000 folders | seven | 1,000 | 951 | 93 | 71 | 21 | 7 |
| 10,000 folders | three common | 1,000 | 2,257 | 260 | 244 | 77 | 42 |
| 10,000 folders | seven | 1,000 | 3,616 | 455 | 301 | 81 | 46 |

### Real files

A store of 92,278 real chunks with 405,218 words and four partial passes. Each cell is the median and the 95th percentile in milliseconds, `visible`, over mixed searches of one to seven words. On a store this small `tiers` gains nothing over `ranges`, and its slowest searches for a caller of single files take twice as long. EXECUTED, `real_files.jsonl`

| Caller | `ranges` | `finer` | `tiers` | `scattered` | `kernel` | `compiled` |
|---|---|---|---|---|---|---|
| Everything | 8.3 / 55 | 9.3 / 25 | 12.5 / 36 | 8.4 / 89 | 1.7 / 4 | 1.2 / 3 |
| One folder | 1.7 / 6 | 1.7 / 5 | 1.9 / 16 | 1.3 / 3 | 0.9 / 1 | 0.4 / 1 |
| 40 folders | 9.5 / 23 | 6.7 / 20 | 8.1 / 52 | 3.2 / 10 | 1.5 / 2 | 0.7 / 1 |
| 300 files | 20.4 / 37 | 12.5 / 31 | 11.3 / 73 | 8.9 / 19 | 2.7 / 4 | 1.1 / 2 |
| All 80 searches | 8.6 / 36 | 7.1 / 25 | 8.7 / 38 | 4.5 / 30 | 1.5 / 4 | 0.8 / 2 |

## With the network counted

`which-design-to-run-at-enterprise-scale.md` has times behind a link that really delays the bytes. They put `kernel` further ahead than the estimate in this section does. EXECUTED

`kernel` is timed above on one machine, where the bytes it moves are almost free. This table adds 1 millisecond a round trip and 10 a megabyte, which stands for a database in the same region. `k` = 1,000, `visible`, in milliseconds. EXECUTED for the bytes and trips, INFERRED for the price

| Caller | Words | Sent by `kernel` | Trips | `kernel` | `tiers` | `compiled` |
|---|---|---|---|---|---|---|
| Everything | one common | 0.1 MB | 2 | 3 | 6 | 8 |
| Everything | three common | 18.2 MB | 6 | 266 | 242 | 47 |
| Everything | seven | 26.0 MB | 7 | 450 | 460 | 61 |
| 1%, one run | three common | 0.5 MB | 3 | 22 | 29 | 7 |
| 1,000 folders | three common | 0.9 MB | 4 | 33 | 46 | 14 |
| 10,000 folders | three common | 4.8 MB | 4 | 137 | 186 | 46 |
| 10,000 folders | seven | 6.0 MB | 4 | 156 | 330 | 60 |

Over all 96 timed searches `tiers` comes out ahead of `kernel` in 21, and `kernel` in the rest. A slower network, or a server that charges for what leaves it, moves the line towards `tiers`. INFERRED

## Many callers at once

Each caller asks again as soon as it is answered. Searches are drawn at random from the table above, one word to seven, callers of everything to callers of one folder. The machine has four cores for the server and the callers together. Each cell is the searches answered a second and the 95th percentile of the wait. EXECUTED, `many_at_once.jsonl`

| Callers at once | `ranges` | `tiers` | `kernel` | `compiled` |
|---|---|---|---|---|
| 1 | 1 a second; 2.32 s | 9 a second; 0.43 s | 38 a second; 0.09 s | 77 a second; 0.04 s |
| 4 | 6 a second; 2.33 s | 49 a second; 0.29 s | 114 a second; 0.12 s | 330 a second; 0.04 s |
| 16 | 8 a second; 10.49 s | 52 a second; 1.18 s | 117 a second; 0.50 s | 323 a second; 0.18 s |

The reference deployment asks for about 20 verb calls a second at its peak, and fewer than one in ten is a search. So about 2 searches a second arrive. All four designs keep up. `tiers` does it with about a twenty-fifth of this small machine, `ranges` with a quarter. INFERRED

## Very large searches

Real files, `k` = 1,000, `visible`. Memory is the most the server's process held, and the host's where it is over 5 MB. The host's is counted from a process that had already searched, so it is on the low side; `which-design-to-run-at-enterprise-scale.md` counts it from a new one. EXECUTED, `big_asks.jsonl`

| Words | Files granted | `ranges` | `finer` | `tiers` | `joined` | `kernel` | `compiled` |
|---|---|---|---|---|---|---|---|
| 12 | all | 49 ms; 9 MB | 19 ms; 17 MB | 25 ms; 20 MB | 25 ms; 20 MB | 3 ms; 4 MB | 2 ms; 4 MB |
| 60 | all | 200 ms; 18 MB | 93 ms; 43 MB | 272 ms; 307 MB | 199 ms; 23 MB | 75 ms; 4 MB, host 8 | 11 ms; 7 MB |
| 200 | all | 588 ms; 44 MB | 352 ms; 121 MB | **refused** | 595 ms; 49 MB | 601 ms; 6 MB, host 52 | 34 ms; 16 MB |
| 60 | 6,581 | 323 ms; 22 MB | 166 ms; 113 MB | 1,273 ms; 308 MB | 325 ms; 34 MB | 15 ms; 8 MB | 15 ms; 8 MB |
| 3 | 13,162 | 173 ms; 25 MB | 127 ms; 113 MB | 94 ms; 308 MB | 94 ms; 34 MB | 12 ms; 11 MB | 8 ms; 9 MB |

This is where `tiers` breaks. It writes a statement that grows with the number of words. At 60 words the statement holds 307 MB, and the connection keeps that memory afterwards. At 200 words Postgres refuses it, because a list may hold at most 1,664 columns. vfs puts no limit on the words of a search, so a pasted paragraph would reach this. The figure of 308 MB in the last two rows is left over from the 60-word search before them on the same connection. EXECUTED

`joined` repairs it. Up to twelve words it calls `tiers`, and above it calls `ranges`, which writes no statement of its own. It peaked at 49 MB, and it costs nothing in the searches `tiers` already did well. EXECUTED

## Is each design right

Every answer was compared whole, rows and scores, with a referee written in plain Python that counts from the postings. Each number is searches right under both ways to count. None was wrong in the final code of any design, apart from the refusal above. EXECUTED, `checks_and_attacks.jsonl`

| Design | Checks on Postgres 18 | Attacks | Checks on 15, 16, 17 and 19 |
|---|---|---|---|
| `finer` | 120 of 120 | 100 of 100 | 240 of 240 |
| `tiers` | 120 of 120 | 390 of 390 | 240 of 240 |
| `joined` | 120 of 120 | 140 of 140 | not run apart from its two halves |
| `scattered` | 120 of 120 | 200 of 200 | not run |
| `kernel` | 120 of 120 | 460 of 460 | 240 of 240 |
| `compiled` | 120 of 120 | 290 of 290 | built for 18 only |

The checks use seeds that the builders of the designs did not see. The attacks (`attack.py`) use ranges that nest, overlap, repeat, run backwards, cut a file's name or miss every file, with up to 20 words, words that do not exist, and more rows asked for than there are. `finer`, `tiers`, `kernel` and `ranges` all pass on Postgres 15 to 19.

At 100,000,000 chunks the referee is too slow, so the designs were held against each other. All 832 timed answers of the rivals on the three large corpora equal the answers of `ranges`. EXECUTED

`kernel` asks several statements a search, so a pass could land between them. `a_pass_beside_a_search.py` puts in 40 passes while three callers search without pause. All 907 answers belong to one state of the index, 120 of them with a pass landing during the search. The nightly rebuild was not tested this way, and there the search must hold one snapshot. EXECUTED for the passes, INFERRED for the rebuild

## What each design costs to keep

Everything a search reads, in megabytes, with the files' own table where the design still needs it. EXECUTED for the sizes of the tables, INFERRED for which of them could be dropped

| | `ranges` | `finer` | `tiers` | `joined` | `scattered` | `kernel` | `compiled` |
|---|---|---|---|---|---|---|---|
| 100,000,000 chunks, seven words | 1,751 | 1,917 | 1,767 | 2,247 | 2,048 | 1,714 | 188 |
| Real files, four passes | 161 | 230 | 138 | 216 | 202 | 110 | 108 |
| Build on real files, seconds | made outside | 58, by its own log | 27 | 27 | 7 | 2 | 4 |

- **`joined` keeps two indexes**, so it takes about 30% more room than `ranges`. `finer`'s way of adding stored numbers above twelve words would need one of them only. That was not built.
- **The build in SQL is too slow for real text.** `tiers` took 27 seconds for 92,278 chunks. That is about eight hours for 100,000,000 chunks, where the deployment rebuilds once a day. `kernel` made its tables from the same rows in 2 seconds with compiled code. So vfs's indexer has to write these rows, as it writes the postings today. INFERRED for the eight hours
- **Partial passes.** `kernel` and `compiled` were run with passes that add their own rows and leave the base alone. `finer`, `tiers` and `scattered` were built whole over a corpus with passes in it. Their tables are shaped for a pass to add its own rows, but no pass was run by itself.
- **`kernel` could serve SQLite too.** SQLite has no server, so its counterpart is a compiled kernel in the host whatever Postgres does. `kernel` is already such a kernel, and one body of Rust could rank for both engines. With `joined`, the SQL and the SQLite kernel are two bodies of code that must give equal answers. INFERRED

## What this changes in `memo.md`

- The first shortfall, time, shrinks. Three common words at `k` = 1,000 take 0.24 seconds in place of 2.7. Work still grows with the corpus, about five times for ten times the chunks.
- The second shortfall, what a scattered caller pays, mostly goes. Ten thousand grants take 0.18 to 0.33 seconds in place of 2.5 to 3.9.
- The third, SQLite, stands as it was.
- Choice 5 there, a compiled extension, said it would probably be faster. It is, by about five times over the best SQL.

## What this did not cover

- **Real vocabulary at 100,000,000 chunks.** The large corpora hold seven words made to order. The real files hold 405,218 words in 92,278 chunks.
- **A cold disk.** Everything was in memory.
- **A partial pass of `joined`, and a nightly rebuild landing beside a search.**
- **`compiled` on another version of Postgres or another processor.**

## Choices left for a ruling

1. **Whose statistics the first release counts.** This work points to what the caller may read: it costs little or nothing, and the ground for the other ruling does not hold. Whichever is chosen, two rulings now disagree, and the one that stands should be written on `dev`.
2. **Whether megabytes may reach the host.** `kernel` is the design to run, and it breaks the rule that only about `k` rows do. It moves 18 MB where today moves 119.5 for the same three words. `joined` keeps the rule and pays for it.
3. **`compiled` as an extra.** It could be offered later to deployments that run their own server. It would be a further engine to hold equal to the others.

## In one line

Count only what the caller may read, because it costs almost nothing and hides everything it should; and rank with compact lists and compiled code, or, where that is refused, with bits of strength a chunk in SQL.
