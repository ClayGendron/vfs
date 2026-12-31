# How the design compares with proven BM25 engines on real text

The spec first said how a long search is kept fast: the rarest words find the best 1,000 chunks, and at most twelve words score them. That rule was compared here with engines in wide use, on real text with labelled searches. **It was fast and it ranked worse.** Decision 20 now holds a rule that is as fast and ranks as well as they do. This page says what was run and what came out.

Every figure was EXECUTED on one machine of four cores and 15 GB unless it says READ or INFERRED. The scripts and outputs stand in [probes/against-other-engines/](probes/against-other-engines/).

## In short

| Question | Answer |
|---|---|
| Does an exact ranking by the design match other engines? | Yes. On three of the four small collections where both ran it has the score of bm25s, the one other engine that keeps exact lengths |
| Did the first rule rank as well? | No. On 1,159 real searches of 15 words or more, nDCG@10 was 0.469, where Lucene has 0.492 and an exact ranking 0.495 |
| Does the new rule? | Yes. On six collections it is at most 0.001 below an exact ranking, over all searches |
| Is it fast in a small store? | It is fast enough and not the fastest: 4 ms, where Lucene takes 0.8 inside its own process |
| Is it fast in a large one? | Yes. On 5,233,329 real passages it takes 13 ms, Lucene 15, ParadeDB 24 and pg_textsearch 101. At 100,000,000 made-up chunks 22 words take 130 ms, and Lucene takes 545 |
| Does the time grow with the words? | Hardly: 78 ms for two words, 130 for 22. Lucene goes from 26 to 545 |

## The two rules

Every word of a search has a **posting** for each chunk that holds it. A rare word has few, and a common word has millions. Reading them all is what makes a long search slow.

- **The first rule** read the rare words whole, let them choose 1,000 chunks, and looked the common words up only there.
- **The new rule** gives the search one budget of postings for all words together: a fifth as many as the store has chunks, and 20,000,000 at most. Each word's postings are stored with the strongest first: short chunks that say the word often. The budget is spent on the strongest postings of any word. They choose 1,000 chunks, and every word scores those from their text.

Common words are the reason the first rule failed. A common word is weak in most chunks and strong in a few. The first rule threw those few away.

## What it was compared with

| Engine | What it is | Runs |
|---|---|---|
| Lucene 10.6.1 | The core of Elasticsearch and OpenSearch | in the process of the test |
| Tantivy 0.27 | The core of ParadeDB and others, in Rust | in the process |
| bm25s 0.3.18 | A library for research, with exact lengths of chunks | in the process |
| SQLite FTS5 | The text index of SQLite | in the process |
| pg_textsearch 1.6.1, ParadeDB 0.28.5, VectorChord-bm25 0.3.0 | Extensions of Postgres | over a connection |
| The design, `kernel` | Lists in Postgres 18, ranked in Rust by the host | over a connection |

All use k1 1.2 and b 0.75 and were given the same words, cut the same way. An engine in the process of the test has no trip to a database, so its times are not those of a service.

| Collection | What it holds | Passages | Labelled searches |
|---|---|---|---|
| Handbook | Pages of the public GitLab handbook | 28,231 | 3,717, of which 1,159 have 15 words or more |
| SciFact | Abstracts of papers | 5,183 | 300 claims |
| ArguAna | Arguments | 8,674 | 1,406, each a whole argument of about 190 words |
| FiQA | Answers on money | 57,638 | 648 questions |
| NQ | Wikipedia | 2,681,468 | 3,452 real questions, 1,000 drawn |
| HotpotQA | First paragraphs of Wikipedia | 5,233,329 | 7,405 questions that need two pages, 1,000 drawn |

The searches of the handbook were written by its editors but not as searches. They are the titles and messages of its changes, with the changed page as the answer, and sentences that link to another page, with that page as the answer. The other five are public test sets with labels of their own.

**The test itself was tested.** Lucene with the settings of the published results gave them back: nDCG@10 of 0.6789 on SciFact, 0.2361 on FiQA, 0.3977 on ArguAna, 0.3054 on NQ and 0.6329 on HotpotQA. The published figures are 0.6789, 0.2361, 0.3970, 0.3055 and 0.6330 (READ, Pyserini 2.6.0).

## How well it ranks

nDCG@10 is 1 when the labelled answers stand first and 0 when none is among the first ten. The first rule read a twentieth as many postings as the store has chunks, and the new one a fifth.

| Collection | Lucene | Tantivy | bm25s | Design, every posting | Design, new rule |
|---|---|---|---|---|---|
| Handbook | 0.4749 | 0.4749 | 0.4767 | 0.4767 | 0.4768 |
| SciFact | 0.6624 | 0.6624 | 0.6627 | 0.6627 | 0.6627 |
| ArguAna | 0.4114 | 0.4114 | 0.4154 | 0.4176 | 0.4190 |
| FiQA | 0.2350 | 0.2353 | 0.2357 | 0.2357 | 0.2349 |
| NQ | 0.2718 | 0.2718 | not run | 0.2693 | 0.2696 |
| HotpotQA | 0.5977 | 0.5977 | not run | 0.5927 | 0.5920 |

pg_textsearch and ParadeDB also had 0.4749 on the handbook. On ArguAna the design counts the first 64 words of a search and bm25s all of them.

The design is a little below Lucene on NQ, by 0.002, and on HotpotQA, by 0.006. The rule is not the cause, since a full reading of every posting has the same gap. Lucene rounds the length of a chunk to one byte and the design does not (INFERRED as the cause). On the handbook the same difference favours the design.

Long searches are where the rules differ:

| Searches of 15 words or more | Lucene | Every posting | First rule | New rule |
|---|---|---|---|---|
| Handbook, 1,159 | 0.4922 | 0.4948 | **0.4692** | 0.4947 |
| HotpotQA, 429 | 0.6385 | 0.6320 | not run | 0.6301 |

On the handbook the first rule lost 0.026 against every posting, and the chance range is 0.016 to 0.036. With the same twentieth of the store the new rule had 0.4945. An earlier check on 278 claims of SciFact had not shown the loss.

**How much is read decides how well it ranks.** HotpotQA is the hardest case, and its long searches lose this much against every posting:

| Share of the store read | 300 texts scored | 1,000 texts scored |
|---|---|---|
| 5% | −0.035 | not run |
| 10% | −0.020 | −0.013 |
| 20% | −0.007 | **−0.002** |
| 40% | −0.001 | 0.000 |

So the budget went from a tenth to a fifth, and the texts from 300 to 1,000. On NQ and the handbook 10% and 300 texts already lost nothing.

## How fast it is

### 100,000,000 chunks

This corpus is made up, since no labelled one of this size could be had here. Its 22 words are as common as those of a real sentence. k is 1,000, and each figure is the middle one of five searches, in milliseconds. The base stands in 128 pieces, as in the reference deployment.

| Words | 1 | 2 | 4 | 8 | 12 | 15 | 22 |
|---|---|---|---|---|---|---|---|
| Lucene, one thread | 7 | 26 | 60 | 97 | 242 | 319 | 545 |
| Design, a caller of everything | 5 | 78 | 89 | 99 | 109 | 115 | 130 |
| Design, a caller of one tree, 1% | 2 | 37 | 23 | 46 | 54 | 56 | 71 |
| Design, a caller of 10,000 scattered folders | 31 | 94 | 137 | 148 | 181 | 183 | 186 |
| Design, a caller of all but 1,000 folders | 36 | 120 | 131 | 147 | 169 | 173 | 182 |

The true first ten were known from scoring every chunk. The design found all ten in 219 of the 220 searches and nine in the other. Lucene has no notion of who may read what, so it has one row. The index of the design takes 1,095 MB with the paths of its folders and files' runs, and that of Lucene 526 MB.

Two and three common words are the one place where Lucene is much faster, 26 and 18 ms against 78 and 86.

### 5,233,329 passages of real text

HotpotQA, each engine alone, 1,000 searches, middle and 95th of 100 in milliseconds:

| Engine | k = 10 | k = 1,000 | k = 1,000, 4 to 7 words | k = 1,000, 25 words or more |
|---|---|---|---|---|
| Lucene, in the process | 6.7 and 15.0 | 14.9 and 30.1 | 6.9 | 29.3 |
| Tantivy, in the process | 44.6 and 62.2 | 45.8 and 63.6 | 29.2 | 64.3 |
| ParadeDB | 11.6 and 23.2 | 24.2 and 45.6 | 12.6 | 47.4 |
| pg_textsearch | 68.9 and 196.7 | 100.6 and 267.4 | 29.8 | 282.6 |
| **Design, budget of a fifth of the store** | **13.0 and 15.0** | **13.4 and 15.3** | **11.6** | **14.8** |
| Design, 20,000,000 postings | 37.3 and 56.6 | 36.7 and 55.4 | 20.3 | 56.9 |
| Design, every posting | not run | 205.3 and 322.2 | 99.3 | 331.9 |

Twenty million is nearly every posting this store has for such words, so there the time grows with the words again. The budget is therefore a fifth of the store's chunks, and 20,000,000 is the most it may be. The first ten rank the same: 0.5920 with a fifth and 0.5927 with every posting.

On NQ, with 2,681,468 passages, the design took 11.9 and 13.6 ms at k = 1,000, Lucene 6.2 and 10.8, and Tantivy 22.6 and 30.6. VectorChord and FTS5 were not run on the two large collections, since both were slower than the rest on the handbook. bm25s was not run there for want of memory.

### A small store

On the handbook, k = 1,000, middle and 95th of 100: Lucene 0.8 and 1.6, bm25s 0.8 and 1.2, Tantivy 1.1 and 1.8, pg_textsearch 3.7 and 8.8, **the design 4.2 and 7.8**, ParadeDB 7.4 and 13.9, VectorChord 14.7 and 26.9, FTS5 20.5 and 43.9. A store this small is ranked exactly, and no budget is used. The design makes several trips to the database for each search, which is most of its 4 ms (INFERRED).

## What else the runs found

- **A rare word needs its strongest postings marked in every piece of the base.** The prototype marked a word only from 4,096 postings in a piece. In 128 pieces nearly every rare word fell under that, and up to a tenth of the true first ten were missed. From 256 none were, and the index grew by 0.3%.
- **The classes of length must be equal steps of worth.** The prototype valued all short chunks alike, and missed two of the first ten of a search for a rare word.
- **The exact copy of the common words can go.** The prototype held them twice. The new rule needs one copy.
- **The settings of BM25 matter more than the engine.** With k1 0.9 and b 0.4 Lucene gains 0.036 on HotpotQA and 0.020 on NQ, and loses 0.012 on the handbook and 0.081 on ArguAna. Neither pair is best everywhere. 1.2 and 0.75 stay, since they are better on the pages that are most like a store of files.
- **Cutting words to their stems** (Lucene's English analysis) gains 0.024 on SciFact and 0.018 on FiQA, and loses 0.015 on the handbook. On the other three the difference is within chance. It is no part of this spec.

## Is it right

The engine was compared with a plain scorer of every posting on 4,000 real searches: callers of everything, of one folder, of 40 folders and of 300 files, with and without a budget. No row and no score was wrong ([output](probes/against-other-engines/results/is_it_right.jsonl)).

## What was not tested

- Real text at 100,000,000 chunks. Quality was measured on real text up to 5,233,329 passages and time on made-up chunks. As a store grows, the same share finds slightly less: with a fifth, long searches of HotpotQA found 98% of the exact first ten at 82,000 passages, and 95% at 654,000 and at 5,233,000.
- Searches on a store too large for memory. All times above are with the lists and texts in memory. Read alone, 1,000 texts took 4 ms from memory and 87 from this machine's disk, and 300 took 1 and 33 ([output](probes/texts-from-disk/cold.jsonl)). So a search over texts nobody has read lately waits about 85 ms more here, and a caller of part twice that, for the sample. The disks of a database service were not tried.
- SQLite with the budget, and the way through asyncpg and SQLAlchemy. The times here are of a plain connection on the same machine.
- Many searches at once.
- The quality of the budget for a caller of part on real text. Their rows and scores were checked, and their true first ten on the made-up chunks.
- Searches typed into a store of files. Those of the handbook are titles, messages and sentences.

## One line

The first rule was fast and ranked worse; one budget spent on the strongest postings of every word ranks like Lucene, and at 100,000,000 chunks a search of 22 words takes 130 ms where Lucene takes 545.
