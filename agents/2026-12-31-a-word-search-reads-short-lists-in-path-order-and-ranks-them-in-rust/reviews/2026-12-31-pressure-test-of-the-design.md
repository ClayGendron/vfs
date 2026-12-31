# Pressure test of the word ranking's prototype

Written on 2026-12-31. It attacks the prototype called `kernel` of [the research](../../2026-12-30-the-word-ranking-is-computed-by-the-database/rival-designs.md), whose design [the specification](../spec.md) takes. The attack was made apart from the work on the specification. Findings 1, 3, 7 and 8 were then run or read a second time. Scripts and outputs stand under [probes/pressure/](../probes/pressure/). Lines are of the prototype's `src/`. Every finding is EXECUTED unless it says otherwise.

**Verdict: the shape holds and the code as it stands does not.** It ranks wrongly, with no error, when chunks are of nearly equal length. It has no bound on time or memory past some twenty common words. One damaged byte can end the process. No hidden text was given away in 3,600 pairs of stores. Each fault has a small cure or a rule, and the specification holds each.

## What broke, worst first

### 1. A wrong ranking with no error

80,000 chunks of 390 to 400 words, a caller of everything, one word of a few hundred postings and three common ones, `k` of 1, 10 and 100. **20 of 24 searches were wrong.** The best row was missing in some, and up to 31 rows of 100.

The cause is at `search.rs:683`. The bound of a word without tiers comes from its class of length, and may pass the greatest weight of the word. The scale of the sums assumes that it does not. A sum of 16 bits then wraps to a negative number, and the chunk is dropped. With the bound held to the word's greatest weight, 0 of 24 were wrong. The run was repeated, on both forms, with the same result.

It did not show in 925 searches on real files, nor in the contest between the designs, whose chunks were of mixed length. A splitter by size makes chunks of nearly equal length. [script](../probes/pressure/fixed_size_chunks.py), [output](../probes/pressure/out/fixed_size_chunks.txt). **Answered by decision 18.**

### 2. Time and memory have no bound

The whole store of 100,000,000 chunks, words that stand in 2 to 12 chunks of a hundred, `k` = 10:

| Words | Seconds | Sent | Memory in the host |
|---|---|---|---|
| 16 | 0.8 | 120 MB | 22 MB |
| 20 | 1.1 | 129 MB | 29 MB |
| 24 | 3.9 | 171 MB | 85 MB |
| 25 | 7.5 | 217 MB | 399 MB |
| 30 | stopped at 87 | 203 MB | 2.9 GB |

The corpus has twenty such words, so the words past the twentieth are repeats of the first. With distinct words on a smaller corpus, 200 took 1.15 seconds and 2,000 took 6.7.

The cause is INFERRED: the step that guesses how deep to read looks at 16 words (`search.rs:41`, `:547`), and what the others may add is not known to it, so nearly every chunk stays a candidate. The database was idle meanwhile, so no timeout of the server can end such a search.

The most bytes of any search were 373 MB, with 272 MB held, for 20 words over 300,000 folders. One call into the library ran for up to 1.4 seconds, over 1,000,000 granted files. `k` hardly moves the bytes. [script](../probes/pressure/many_words.py), [output](../probes/pressure/out/many_words.txt) for 25 and 30 words; the other rows were read off a terminal and not kept. **Answered by decisions 15, 20 and 21.**

### 3. An index replaced during a search

Of 699 searches with a rebuild between two of their statements, 143 were wrong with no error, 339 stopped with an error and 217 were right. On Postgres at `READ COMMITTED` a rebuild before the third or fourth statement gave a wrong answer. In one `REPEATABLE READ` transaction every answer was right. A `TRUNCATE` waited on the search's lock. [output](../probes/pressure/out/cancel_and_rebuild.txt), [output](../probes/pressure/out/swap.txt). **Answered by decision 24:** vfs already reads in one snapshot, and a pass adds rows of a new epoch.

### 4. Damaged bytes

- One changed byte in a word's row asked for 34 to 51 GB (`search.rs:106`, `:112`). The process ended, 17 times in 120 runs. A panic can be caught and this cannot.
- One changed byte made a loop that never ends (`search.rs:739`).
- A list made for the purpose read past its end, and the process ended with a segmentation fault (`codec.rs:55`).
- A wrong answer with no error: 85 of 3,000 searches with a damaged store, 322 with a damaged `info`, 744 with damaged folders.

[output](../probes/pressure/out/damage.txt), [output](../probes/pressure/out/oob.txt). **Answered by decision 23.**

### 5. A stopped search leaves its connection unusable

After an interrupt in the host, or an error of the library, the next search on that connection failed: "another command is already in progress". A timeout of the server left it sound. The cause is the prototype's own driver code, which leaves results unread. [script](../probes/pressure/cancel_only.py). **Answered by decision 22 and its test.**

### 6. Long chunks

Past 32,767 words a chunk is scored wrongly: 271 of 1,440 searches with chunks up to 32,800 words. The length's top bit is a mark (`search.rs:7`). A word held 4,096 times counts as held by none (`build.rs:114`, `:120`, READ). Neither can happen at the chunk size vfs ships. [output](../probes/pressure/out/length_boundary.txt). **Answered by decision 5.**

### 7. Many dead chunks make every search dearer

With a tenth of 100,000,000 chunks dead, which is the state after a night's batch, `k` = 10:

| Search | None dead | A tenth dead |
|---|---|---|
| one common word, whole store | 1 ms, 0.04 MB | 55 ms, 6.5 MB |
| three common words, whole store | 53 ms, 5.6 MB | 132 ms, 12.8 MB |
| seven words, whole store | 106 ms, 9.4 MB | 204 ms, 16.4 MB |
| one common word, 1,000 folders | 13 ms, 0.3 MB | 145 ms, 24.0 MB |
| three common words, 1,000 folders | 23 ms, 0.9 MB | 163 ms, 24.5 MB |

The dead lists are read whole for every 262,144 numbers a caller touches, with the length of every dead chunk in them (`search.rs:267`). [output](../probes/pressure/out/a_tenth_dead.txt). **Answered by decision 6.**

### 8. Edges

- `k` = 0 panics (`search.rs:95`), and so does a caller for whom no stripe can be read, seen only with tiers forced (`search.rs:499`).
- Path ranges go over as one string joined by a zero byte. A range from the empty path then reads nothing, and a path that holds a zero byte shifts the pairs and showed a row that was not granted. vfs refuses such a path (READ).

**Answered by decisions 15 and 23.**

## What held

- **Generated corpora** against a scoring of every posting, with finding 1 repaired: 25,200 searches, no wrong row and no wrong score, and the two panics of finding 8.
- **Pairs of stores that differ in hidden files alone:** 3,600 pairs, no answer differed. The bytes sent differed in 3,599 and the round trips in 445. [output](../probes/pressure/out/twin.txt)
- **Chunk numbers** past 2^31 and near 2^32: 2,880 searches, none wrong.
- **Two passes at once:** one landed, and the other failed whole. A pass that stopped half way left the store as it was.
- **Passes standing:** with 0, 10, 40 and 96 of them, three common words took 55, 75, 82 and 110 ms. [output](../probes/pressure/out/passes_0_to_40.txt) for the first three.
- **Repeats:** 2,000 repeats of two words, and 100,000 repeated grants, gave right answers.

## What was not reached

A pass that lands beside running searches; real text at full size; versions of Postgres other than 18; SQLite.

## One line

The design survives and the prototype must not be copied: one missing limit on a bound ranks wrongly on the commonest kind of chunk, and nothing bounds what a search or a damaged row may ask for.
