# How the design compares with proven BM25 engines on real text

The spec first said how a long search is kept fast: the rarest words find the best 1,000 chunks, and at most twelve words score them. That rule was compared here with engines in wide use, on real text with labelled searches. **It was fast and it ranked worse.** Decision 20 now holds a rule that takes about 40% longer than the first and ranks close to an exact ranking. This page says what was run and what came out.

Every figure was EXECUTED on one machine of four cores and 15 GB unless it says READ or INFERRED. The scripts and outputs stand in [probes/against-other-engines/](probes/against-other-engines/).

## In short

| Question | Answer |
|---|---|
| Does an exact ranking by the design match other engines? | Nearly. It has the score of bm25s, which also keeps exact lengths, on three of the four collections where both ran. On the two large ones it is 0.002 and 0.005 below Lucene |
| Did the first rule rank as well? | No. On 1,159 real searches of 15 words or more, nDCG@10 was 0.469, where Lucene has 0.492 and an exact ranking 0.495 |
| Does the new rule? | Yes, up to 100,000,000 chunks: at most 0.001 below an exact ranking on six collections, and 0.002 for the long searches of the hardest one. Past that it reads a smaller share, and at 200,000,000 it is at most 0.006 below, and 0.013 for those long searches. Both were measured by cutting the budget in proportion on at most 5,233,329 passages. Lucene is level with it on the four small collections and a little above it on the two large ones |
| Is it fast in a small store? | It is fast enough and not the fastest: 4 ms, where Lucene takes 0.8 inside its own process |
| Is it fast in a large one? | Yes, for long lists and long searches. For 1,000 rows from 5,233,329 real passages it takes 13 ms, Lucene 15 in its own process, ParadeDB 24 and pg_textsearch 101. For ten rows, Lucene takes 7 and ParadeDB 12. At 100,000,000 made-up chunks 22 words take 130 ms, and Lucene, which gives an exact ranking on one thread, takes 545 |
| Does the time grow with the words? | Slowly: from 78 ms for two words to 130 for 22. Lucene goes from 26 to 545 |
| Does it hold up with many searches at once? | Yes. Every search sending about 30 MB, a machine of four cores ran 21 a second, database and host together, where the expected peak is 2. Over 5 Gbit/s ten a second took 215 ms each. 1 Gbit/s is too slow for it: 651 ms at two a second |

## The two rules

Every word of a search has a **posting** for each chunk that holds it. A rare word has few, and a common word has millions. Reading them all is what makes a long search slow.

- **The first rule** read the rare words whole, let them choose 1,000 chunks, and looked the common words up only there. At most twelve words gave a score, the rarest.
- **The new rule** gives the search one budget of postings for all words together: a fifth as many as the store has chunks, at least 1,000,000 and at most 20,000,000. A search that needs less than 1,000,000 is ranked exactly. Each word's postings are stored with the strongest first: short chunks that say the word often. The budget is spent on the strongest postings of any word. They choose 1,000 chunks, and every word scores those from their text.

The first rule failed for two reasons. About two thirds of its loss came from scoring by twelve words at most. The rest came from leaving the common words out of the finding ([output](probes/against-other-engines/results/handbook_ways_to_spend.jsonl)). A common word is weak in most chunks and strong in a few, and those few were never looked at.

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

nDCG@10 is 1 when the labelled answers stand first and 0 when none is among the first ten. The first rule read a twentieth as many postings as the store has chunks. The new one is shown twice: with a fifth, as in a store of up to 100,000,000 chunks, and with a tenth, as at 200,000,000 or with the smaller budget for a slow link. The five smaller collections are ranked as a large store would be: by the rule itself the four small ones would be ranked exactly, and NQ would have a budget of 1,000,000.

| Collection | Lucene | Tantivy | bm25s | Design, every posting | New rule, a fifth | New rule, a tenth |
|---|---|---|---|---|---|---|
| Handbook | 0.4749 | 0.4749 | 0.4767 | 0.4767 | 0.4768 | 0.4768 |
| SciFact | 0.6624 | 0.6624 | 0.6627 | 0.6627 | 0.6627 | 0.6627 |
| ArguAna | 0.4114 | 0.4114 | 0.4154 | 0.4176 | 0.4190 | 0.4198 |
| FiQA | 0.2350 | 0.2353 | 0.2357 | 0.2357 | 0.2349 | 0.2340 |
| NQ | 0.2718 | 0.2718 | not run | 0.2693 | 0.2696 | 0.2694 |
| HotpotQA | 0.5977 | 0.5977 | not run | 0.5927 | 0.5920 | 0.5871 |

pg_textsearch and ParadeDB also had 0.4749 on the handbook. On ArguAna the design counts the first 64 words of a search and bm25s all of them.

The design is a little below Lucene on NQ, by 0.002, and on HotpotQA, by 0.006 with a fifth and 0.011 with a tenth. With a fifth the rule is not the main cause, since reading every posting leaves most of the gap: 0.002 and 0.005. Lucene rounds the length of a chunk to one byte and the design does not (INFERRED as the cause). On the handbook the same difference favours the design.

Long searches are where the rules differ:

| Searches of 15 words or more | Lucene | Every posting | First rule | New rule, a fifth | New rule, a tenth |
|---|---|---|---|---|---|
| Handbook, 1,159 | 0.4922 | 0.4948 | **0.4692** | 0.4947 | 0.4947 |
| HotpotQA, 429 | 0.6385 | 0.6320 | not run | 0.6301 | 0.6186 |

On the handbook the first rule lost 0.026 against every posting, and the chance range is 0.015 to 0.036. With the same twentieth of the store the new rule had 0.4945. An earlier check on 278 claims of SciFact had not shown the loss.

**How much is read decides how well it ranks.** HotpotQA is the hardest case, and its long searches lose this much against every posting:

| Share of the store read | 300 texts scored | 1,000 | 2,000 | 3,000 |
|---|---|---|---|---|
| 5% | −0.035 | −0.018 | −0.015 | −0.012 |
| 10% | −0.020 | **−0.013** | −0.010 | −0.007 |
| 20% | −0.007 | **−0.002** | not run | not run |
| 40% | −0.001 | 0.000 | not run | not run |

So the texts went from 300 to 1,000 and the budget to a fifth. At 100,000,000 chunks that is 20,000,000 postings and up to 32 MB a search. On NQ and the handbook 10% and 300 texts already lost nothing.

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

The true first ten were known from scoring every chunk. Over the 220 searches, all but one of the 2,200 were among the 1,000 chunks the design scored. Of the true first hundred, 86 to 100% were. A search sent up to 32 MB. With 10,000,000 postings it sent up to 20, 22 words took 94 ms, and 2,180 of the 2,200 were there ([output](probes/against-other-engines/results/made_pieces.jsonl)). The corpus holds no text, so pages of the handbook stood in for it where the design reads texts. The time is therefore right, and the last order of the ten was not checked here. Lucene has no notion of who may read what, so it has one row. The index of the design takes 1,095 MB with the paths of its folders, and that of Lucene 526 MB ([output](probes/against-other-engines/results/sizes_and_published.jsonl)).

Lucene is much faster for two and three words, 26 and 18 ms against 78 and 86, and still for four.

### 5,233,329 passages of real text

HotpotQA, each engine alone, 1,000 searches, middle and 95th of 100 in milliseconds:

| Engine | k = 10 | k = 1,000 | k = 1,000, 4 to 7 words | k = 1,000, 25 words or more |
|---|---|---|---|---|
| Lucene, in the process | 6.7 and 15.0 | 14.9 and 30.1 | 6.9 | 29.3 |
| Tantivy, in the process | 44.6 and 62.2 | 45.8 and 63.6 | 29.2 | 64.3 |
| ParadeDB | 11.6 and 23.2 | 24.2 and 45.6 | 12.6 | 47.4 |
| pg_textsearch | 68.9 and 196.7 | 100.6 and 267.4 | 29.8 | 282.6 |
| **Design, a fifth, as the rule has it here** | **13.0 and 15.0** | **13.4 and 15.3** | **11.6** | **14.8** |
| Design, a tenth | 11.6 and 13.7 | 11.5 and 13.6 | 9.5 | 12.8 |
| Design, 20,000,000 postings | 37.3 and 56.6 | 36.7 and 55.4 | 20.3 | 56.9 |
| Design, every posting | not run | 205.3 and 322.2 | 99.3 | 331.9 |

With 20,000,000 the time grows with the words again, since that is most of what such words have in a store of this size (INFERRED). The budget is therefore a share of the store's chunks, with a greatest number. The first ten rank nearly the same: 0.5920 with a fifth and 0.5927 with every posting.

For ten rows Lucene takes half the time of the design and ParadeDB a little less than it. The design does nearly the same work for ten rows as for 1,000.

On NQ, with 2,681,468 passages, the design took 11.9 and 13.6 ms at k = 1,000 with a fifth, Lucene 6.2 and 10.8, and Tantivy 22.6 and 30.6. By the rule the budget there is 1,000,000 and not a fifth, which was not timed. VectorChord and FTS5 were not run on the two large collections, since both were slower than the rest on the handbook at k = 1,000. The two other extensions were run on HotpotQA and not on NQ. bm25s was not run there for want of memory.

### A small store

On the handbook, k = 1,000, middle and 95th of 100: Lucene 0.8 and 1.6, bm25s 0.8 and 1.2, Tantivy 1.1 and 1.8, pg_textsearch 3.7 and 8.8, **the design 4.2 and 7.8**, ParadeDB 7.4 and 13.9, VectorChord 14.7 and 26.9, FTS5 20.5 and 43.9. A store this small is ranked exactly, and no budget is used. The design makes several trips to the database for each search, which is most of its 4 ms (INFERRED).

## What else the runs found

- **The index of the design is two to four times as large as Lucene's.** On HotpotQA it is 1,135 MB where Lucene has 311, and on the made-up chunks 1,095 where Lucene has 526. A large part of it is one row for each word, file and folder, which a store of one passage a file has most of (INFERRED).
- **A rare word needs its strongest postings marked in every piece of the base.** The prototype marked a word only from 4,096 postings in a piece. In 128 pieces nearly every rare word fell under that, and up to a tenth of the true first ten were missed with 20,000,000 postings. From 256 one of 2,200 was, and the index grew by 0.3%.
- **The classes of length must be equal steps of worth.** The prototype valued all short chunks alike, and missed two of the first ten of a search for a rare word.
- **The exact copy of the common words can go.** The prototype held them twice. The new rule needs one copy.
- **The settings of BM25 matter more than the engine.** With k1 0.9 and b 0.4 Lucene gains 0.036 on HotpotQA and 0.020 on NQ, and loses 0.012 on the handbook and 0.081 on ArguAna. Neither pair is best everywhere. 1.2 and 0.75 stay, since they are better on the pages that are most like a store of files.
- **Cutting words to their stems** (Lucene's English analysis) gains 0.024 on SciFact and 0.018 on FiQA, and loses 0.015 on the handbook. On the other three the difference is within chance. It is no part of this spec.

## Is it right

The engine was compared with a plain scorer of every posting on 4,000 real searches: callers of everything, of one folder, of 40 folders and of 300 files, with and without a budget. No score was wrong, no row was hidden or stood twice, and the order was right. A search without a budget had exactly the right rows. With a budget the scores were checked and not whether the best chunks were found; that is what the tables above measure ([output](probes/against-other-engines/results/is_it_right.jsonl)).

## What was not tested

- Real text at 100,000,000 chunks. Quality was measured on real text up to 5,233,329 passages and time on made-up chunks.
- The share a store needs as it grows past what was measured. With a fifth, the first ten of the long searches of HotpotQA were the exact ones, row for row, in 98% of searches at 82,000 passages, and in 95% at 654,000 and at 5,233,000. With a tenth it was 93, 85 and 86% ([output](probes/against-other-engines/results/share_by_size.jsonl)).
- Searches on a store too large for memory. All times above are with the lists and texts in memory. Read alone, 1,000 texts took 4 ms from memory. From this machine's disk they took 87 with reading ahead and 124 one after the other ([output](probes/texts-from-disk/cold.jsonl)). So a search over texts nobody has read lately waits about 85 ms more here, and a caller of part about twice that, for the sample (INFERRED). The lists were not read from the disk. The disks of a database service were not tried.
- SQLite with the budget, and the way through asyncpg and SQLAlchemy. The times here are of a plain connection on the same machine.
- Many searches at once beside a batch of writes or a pass of the index, and several in one process. What was run is in decision 22 of [the spec](spec.md).
- The quality of the budget for a caller of part on real text. Their rows and scores were checked, and their true first ten on the made-up chunks.
- Searches typed into a store of files. Those of the handbook are titles, messages and sentences.

## One line

The first rule was fast and ranked worse; one budget spent on the strongest postings of every word ranks within 0.006 of Lucene over all searches of a collection, and at 100,000,000 made-up chunks a search of 22 words takes 130 ms and sends 31 MB where Lucene, whose ranking is exact, takes 545.
