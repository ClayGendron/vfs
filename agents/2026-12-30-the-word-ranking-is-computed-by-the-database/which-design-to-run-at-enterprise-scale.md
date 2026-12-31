# Which design to run at enterprise scale

Claims are marked by how they are known. EXECUTED means a probe ran it and its output is saved. READ means it was read in documentation. INFERRED means it was worked out from an executed figure. A mark covers the paragraph or table it stands in. The measurements made for this document are in `probes/15-what-it-costs-to-run`. The others come from `rival-designs.md` and `how-others-rank.md`.

## The answer

**Run `kernel`: Postgres holds compact lists, and vfs's own Rust ranks them in vfs's process.** It is the best design that every deployment can run. It passes both gates below, uses about a quarter of the database's processor time that the best SQL design does, and held up best when a search for a caller of everything grew long.

This replaces the recommendation of `joined` in the first version of `rival-designs.md`. That one weighed the rule that only about `k` rows may reach the host. This one weighs what a deployment pays to run a search, and three measurements made for it speak against `joined`: processor time on the shared server, waits behind a network, and searches of many common words.

**`compiled` ties with it only where the deployment runs its own Postgres and allows an extension.** Elsewhere it cannot be installed.

## The rubric

### Two gates

A design that fails a gate is not scored, however fast it is.

1. **It gives the right answer and gives nothing hidden away.** Rows, order and scores follow only what the caller may read.
2. **It runs on the Postgres a deployment already has**, from 15 to 19, managed services included, with nothing beyond pgvector.

### Five measures

Marks go from 0 to 5. The weights add up to 100.

| Measure | Weight | Why it matters | A mark of 5 | A mark of 1 |
|---|---|---|---|---|
| Load on the shared database | 25 | Every caller shares one database. Hosts of vfs can be added, and a database cannot be as easily | Under 25 ms of its processor a search | Over 200 ms |
| Speed for every caller | 20 | An agent waits on the answer | No search over 0.1 s | Some over 3 s |
| The worst search | 20 | One pasted paragraph must not stall the rest | Under 1 s and 50 MB with 20 common words | Past the 10 s at which vfs stops a search |
| Daily upkeep | 15 | A pass every 15 minutes, a rebuild every night, and the room it all takes | Passes and rebuild proven, small index | No pass written, rebuild too slow |
| Code to own, and what a fault takes down | 20 | It has to be kept equal on every engine for years | One body of code, a fault stops one search | A second engine, a fault stops the database |

A mark of 0 means it cannot do the job at the reference size.

## The ranking

| Place | Design | Gates | Load | Speed | Worst | Upkeep | Code | Of 100 |
|---|---|---|---|---|---|---|---|---|
| 1 | `kernel`, Rust in vfs | both passed | 4 | 4 | 3 | 4 | 4 | **76** |
| 2 | `compiled`, vfs's own extension | **fails the second on managed services** | 5 | 5 | 4 | 4 | 1 | 77, where it can be installed |
| 3 | `joined`, SQL alone | both passed | 2 | 3 | 1 | 2 | 2 | 40 |
| 4 | `ranges`, the shape of `memo.md` | both passed | 1 | 1 | 1 | 3 | 3 | 34 |
| 5 | What vfs ships today | both passed | 1 | 0 | 0 | 4 | 4 | 33 |
| Not scored | ParadeDB | fails both | | | | | | |
| Not scored | Lakebase Search | fails both | | | | | | |

`finer` and `scattered` are left out, because `tiers`, the half of `joined` that answers short searches, was faster than both over the same searches.

**The order does not hang on the weights.** `rubric.py` tried 3,125 other sets of weights. With `compiled` out, `kernel` came first in all of them. With `compiled` in, each came first in about half. So the choice between those two is one of policy, not of measurement. The marks themselves are judgements. EXECUTED

## The figures behind the marks

### Load on the shared database

The mean of 32 searches at 100,000,000 chunks: four callers, one word to seven, `k` of 10 and 1,000. EXECUTED, `processor_time.jsonl`

| | `kernel` | `compiled` | `joined` | `ranges` |
|---|---|---|---|---|
| Processor time in the database | 30 ms | 20 ms | 112 ms | 1170 ms |
| Processor time in vfs | 19 ms | 1 ms | 4 ms | 5 ms |

With 16 callers at once on four cores, `kernel` answered 117 searches a second, `compiled` 323, the SQL design 52 and `ranges` 8. The reference deployment asks for about 2 a second at its peak, so what matters is the share left for its other calls. EXECUTED for the rates, INFERRED for the need

### Speed behind a network

`rival-designs.md` guessed the price of the network. Here a relay holds the bytes back as a real link would. The mean and the slowest of 12 searches at `k` = 1,000, at 100,000,000 chunks. EXECUTED, `network.jsonl`

| Link | `kernel` | `joined` | `compiled` |
|---|---|---|---|
| Same zone: 0.5 ms, 5 Gbit/s | 55 ms, 172 at most | 152 ms, 537 at most | 26 ms, 67 at most |
| Same region: 1 ms, 1 Gbit/s | 85 ms, 306 at most | 156 ms, 539 at most | 27 ms, 67 at most |
| Far: 10 ms, 1 Gbit/s | 121 ms, 368 at most | 158 ms, 543 at most | 36 ms, 74 at most |

`kernel` is ahead of `joined` in all 12 searches on the first two links, and in half of them on the far one. So vfs should run in the database's region.

### The worst search

A new corpus of 100,000,000 chunks holds 20 common words, each in 2 to 12 chunks of a hundred. `k` = 1,000, in milliseconds on one machine. The three designs gave the same answer to all 48 searches. EXECUTED, `many_common_words.jsonl`

| Words | Everything: `kernel` | `compiled` | `joined` | 10,000 folders: `kernel` | `compiled` | `joined` |
|---|---|---|---|---|---|---|
| 3 | 167 | 86 | 276 | 90 | 45 | 236 |
| 6 | 384 | 202 | 821 | 142 | 68 | 482 |
| 12 | 348 | 1,080 | 2,955 | 243 | 121 | 1,047 |
| 13 | 317 | 1,216 | **9,843** | 266 | 120 | **10,767** |
| 20 | 1,187 | 2,222 | **14,981** | 389 | 165 | **16,122** |

- **`joined` breaks here.** Above twelve words it hands over to `ranges`, and the search goes from 3 seconds to 10. vfs stops a search at 10.
- **`kernel` holds its time but not its bytes.** For a caller of everything it sent 34 MB for 3 of these words, 91 for 6 and 143 for 20. Behind a link of 1 Gbit/s that adds about 1.2 seconds to the last. The host took at most 57 MB for one search, because it works on the bytes as they come. EXECUTED for the bytes, `bytes_of_many_words.jsonl`, and for the memory; INFERRED for the 1.2 seconds. Past 20 such words it breaks too: [the pressure test](../2026-12-31-a-word-search-reads-short-lists-in-path-order-and-ranks-them-in-rust/reviews/2026-12-31-pressure-test-of-the-design.md) saw 7.5 seconds and 399 MB at 25 words, and 2.9 GB at 30. A limit on the words is needed and not only useful
- **`compiled` slows down for a caller of everything**, and passes `kernel` on the way.

### Daily upkeep

- `kernel` built its tables for 100,000,000 chunks in 16 to 21 seconds, and a partial pass of its own took 7 to 112 milliseconds. Its index on real files is 110 MB, against 161 for `ranges`. It lost a mark because the rebuild takes about 350 MB of memory, for its second half alone. EXECUTED
- `compiled` built in 8 to 14 seconds, with an index as small. It lost a mark because it has no checksum, so a damaged page can give a wrong answer without an error. EXECUTED
- `joined` took 332 seconds for the 20 words, needs 30% more room than `ranges`, and has no partial pass. EXECUTED

### Memory in vfs's own process

100,000,000 chunks. A figure is the rise over a process of about 40 MB that holds Python, the driver and the connections. The system's own record of the peak was used, with a new process for each search. Earlier figures in `rival-designs.md` counted from a process that had already searched, and so were too low. EXECUTED, `host_memory.jsonl`

| What runs | Memory |
|---|---|
| One search of one to seven words | 1 to 19 MB |
| One search of 12 common words | 5 to 40 MB |
| One search of 20 common words | 8 to 57 MB |
| 4 callers at once, up to seven words | 73 MB |
| 16 callers at once, up to seven words | 253 MB |
| 16 callers, four searches running at most, up to seven words | 105 MB |
| 16 callers at once, 3 to 20 common words | 584 MB |
| 16 callers, four searches running at most, 3 to 20 common words | 237 MB |
| The nightly rebuild, from sorted lists | 345 to 363 MB |

- **A search does not hold what it reads.** Whole-corpus searches of 20 words read 143 MB and take 41 MB.
- **What a search takes grows with the words and with the grants, and hardly with `k`.** So a limit on the words that are ranked also limits the memory.
- **A limit on searches running at once costs little.** With up to seven words, 16 callers got 543 searches done in eight seconds with four running at most, and 567 without a limit. The machine has four cores, and the server ran on them too. With long searches it cost a fifth: 114 against 144. The trial's limit was not first come, first served, so its waiting times mean nothing.
- **The rebuild took 585 to 598 MB as first built.** It kept every length until the last one was read, and copied them all twice on the way out. It now writes them as they come. The index is the same to the byte, after a whole build at 100,000,000 chunks and after 40 partial passes on real files.
- **These figures are the second half of a rebuild.** The builder began from lists that a table already held in order. Turning text into such lists was not built or measured here. On `dev` that half holds the whole index in memory. [The specification](../2026-12-31-a-word-search-reads-short-lists-in-path-order-and-ranks-them-in-rust/spec.md) builds the base in pieces for this reason, its decision 4.
- **The rest of the rebuild is mostly two bytes a chunk**, 200 MB here, because each posting needs the length of its chunk. A temporary file or a rebuild in parts would bound it. Neither is built. INFERRED

### Code to own, and what a fault takes down

- **`kernel`** is about 1,250 lines of Rust. vfs already requires a Rust extension of its own, and its rules send hot paths there. SQLite needs a kernel in the host whatever Postgres does, so one body of code could rank for both. It has not been run there. A fault stops one vfs process. INFERRED
- **`compiled`** is about 3,500 lines of C inside the server. A crash there restarts the database for every caller. It must be built for each version of Postgres and each platform, and it has been built for one. SQLite would still need a kernel of its own. INFERRED
- **`joined`** is two functions that must agree, and one of them writes SQL that grows with the search. SQLite again needs its own. A fault stops one statement. INFERRED

### Why the bought engines are not scored

- **Their statistics cover the whole index.** `rival-designs.md` shows that this gives away exact counts of hidden files. It also changes the order: ParadeDB returned 85 to 92% of the right first ten for callers with grants. EXECUTED
- **They are not everywhere.** Neon lists ParadeDB's extension as unavailable, and the list for Databricks Lakebase does not hold it. Lakebase Search runs on Databricks and Neon alone. READ
- **They are not faster where it counts.** Over 10,000 folders with three common words ParadeDB took 723 ms and the stand-in for Lakebase 7.6 seconds, where `kernel` took 85 ms. EXECUTED

The pages of Azure, Neon and Databricks list the extensions each provides. None of them offers a way to bring one's own, and none says outright that it cannot be done. READ on 2026-12-31. Amazon's and Google's pages were out of reach and were not read.

## What `kernel` still needs

**A fault found later.** The kernel as built ranks wrongly, with no error, when chunks are of nearly equal length: 20 of 24 searches in [the pressure test](../2026-12-31-a-word-search-reads-short-lists-in-path-order-and-ranks-them-in-rust/reviews/2026-12-31-pressure-test-of-the-design.md), finding 1. The checks here did not show it, since their chunks were of mixed length. One limit on one bound repairs it, costs nothing, and moves no figure above. EXECUTED for the repair, INFERRED for the figures

[The specification](../2026-12-31-a-word-search-reads-short-lists-in-path-order-and-ranks-them-in-rust/spec.md) answers each of these.

1. **A limit on the bytes of one search.** 143 MB is too much. Fewer than 1,000 rows, a cap on the common words that are ranked, or a budget that ends the search with a notice would each bound it. This is the one open risk of its worst case.
2. **One snapshot for each search.** Its statements must run in one read-only transaction, so that a nightly rebuild cannot land between them. Partial passes were tested and are safe without it.
3. **A limit on the searches running at once in a process**, first come, first served, and a rebuild whose memory does not grow with the corpus.
4. **The same kernel run over SQLite**, to prove that one body of code serves both.
5. **A trial on real text at full size.** The large corpora hold words made to order.

## A choice for a ruling

`kernel` breaks the first requirement in `memo.md`, that only about `k` rows reach the host. The reason for that requirement was the 119.5 MB that a search takes today, and the 1,274 MB at which vfs's process peaks. With `kernel` the same search sends 18 MB, and the process peaks at about 43 MB. Taking it means changing the requirement from "about `k` rows" to "a bounded number of bytes and a bounded amount of memory".

## In one line

Rank in vfs's own Rust over compact lists that Postgres holds: it runs everywhere, spares the shared database, and stays quick when a search is long.
