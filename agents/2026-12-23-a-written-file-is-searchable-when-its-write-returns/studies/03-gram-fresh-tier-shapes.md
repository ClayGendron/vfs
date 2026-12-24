# Study 03: what a write should store so that grep finds the file

Measured on 2026-12-23, on SQLite 3.55 and Postgres 19, with standalone tables, vfs's real gram keys and grep's real plans. Scripts and raw results are under `spikes/03-gram-shapes/`.

## The answer

**Store one small row per file, not one row per trigram.** The row is a *signature*: a bit array in which each distinct trigram of the file sets one bit. It takes about 660 to 790 bytes a file. grep's existing scan of pending files keeps its place and gains one term: read a pending file's body only if its signature admits the pattern, or if it has no signature.

**The strawman's loose rows are rejected.** One row per (trigram, file) reads fastest. But one 4 KB save becomes about 1,100 rows scattered over the whole index. On SQLite one save wrote 14.6 MB of write-ahead log. On Postgres the rows take 119 KB a file and cut eight writers' throughput by a factor of 14.

**Today's body scan is already correct, and is cheaper than its reputation.** It costs about 11 µs a pending file on SQLite and about 40 µs on Postgres. The signature beats it on latency at every size measured, from 100 files up. In total work it pays for itself above roughly 20 to 50 pending files. The gain is small at 100 files (6 ms) and large at 25,000 (1.3 s).

## Terms

- *Trigram* or *gram*: three consecutive bytes of a file's folded text, packed as an integer key.
- *Fresh tier*: what is stored for files written since the last refresh or rebuild.
- *Pending file*: a file whose `encoded` flag is false, so no index segment serves it.
- *Scan side*: grep's present path for pending files; it fetches each body and matches it.
- *Nominate*: name the files that may match. *Verify*: match each nominated file's live body. A nominated file that does not match is a *false candidate*.
- *WAL*: the write-ahead log. A *page image* is a whole page Postgres logs the first time a page changes after a checkpoint.

## What grep needs from a fresh tier

- grep turns a pattern into AND-groups of grams joined by OR (READ `src/vfs/storage/backends/database/grep.py`, `_plan_groups`). It verifies every candidate against the live body. So a fresh tier may name too many files and must never name too few.
- The plan is always folded, so a case-insensitive pattern has the same plan as a sensitive one (READ `src/vfs/models/code_grams.py`, module docstring). The OR groups come from alternations and small character classes. The alternation measured here has 12 groups (EXECUTED `run_shapes.py`, `plans`).
- A pattern with no gram reads bodies whatever is stored. No shape helps it.
- The scan side stops at 25,000 pending files and reports a truncation (READ `src/vfs/ops.py:418`). Past that size today's answer is incomplete, not only slow.

## How many trigrams a file has

EXECUTED `run_distribution.py`: 51,586 distinct text files from ten source checkouts, vfs among them.

| Population | p25 | p50 | p75 | p90 | p99 | mean |
|---|---|---|---|---|---|---|
| Body bytes | 856 | 3,382 | 10,425 | 27,956 | 158,993 | 12,685 |
| Distinct grams, all files | 386 | 973 | 1,818 | 3,103 | 6,428 | 1,366 |
| Distinct grams, files of 3 to 5 KB | 968 | 1,120 | 1,279 | 1,427 | 1,741 | 1,115 |

- **A median 4 KB file has about 1,100 distinct grams, not 2,000 to 3,000.** Code has 1,108 and prose 1,247 at the median. The October study's 3,000 came from synthetic documents averaging 5 KB.
- 16 files in 51,586 pass the cap of 20,000 grams.
- The median body matches the reference deployment's 4 KB. The mean body is 12.7 KB, and the scan side pays the mean.

## The shapes

| Shape | Stored rows for one saved file |
|---|---|
| A. Loose rows | one per (gram, file), about 1,400; a variant adds an index by file |
| B. Tiny segments | one per (gram, write) with a posting blob; the same count as A for a one-file write |
| C. Hash buckets | 16, 64 or 256 blobs, each the (gram, file) pairs whose gram hashes to that bucket |
| D1. Forward grams | one, the file's sorted grams as a delta blob |
| D2. Signature | one, a bit array of 1 KB, 4 KB, or *scaled* to 2.5 bits or more a gram |
| E. Nothing | none; the scan side as today |
| F. Engine-native | one, given to the engine's own inverted index with vfs's keys: GIN over an integer array on Postgres, contentless FTS5 on SQLite |

All shapes returned the scan side's hit counts in all 570 comparisons of shape, size and pattern over the two engines (EXECUTED `run_shapes.py`, results compared).

## Write cost and stored size

EXECUTED `run_shapes.py`. The tier holds 2,500 files. Each figure is the mean of 20 one-file writes in their own transactions. On Postgres the first of the 20 follows a checkpoint, so page images are at their heaviest; the figure without them is in brackets. The last line is the entry row and body row that every write already pays.

| Shape | Rows a write | SQLite bytes a file | SQLite WAL a write | Postgres bytes a file | Postgres WAL a write |
|---|---|---|---|---|---|
| A loose rows | 1,490 | 16.0 KB | 14.6 MB | 119 KB | 2,695 KB (165) |
| A with index by file | 1,490 | 32.8 KB | 14.7 MB | 130 KB | 2,795 KB (264) |
| B tiny segments | 1,490 | 21.8 KB | 16.5 MB | 130 KB | 2,701 KB (171) |
| C 16 buckets | 17 | 3.6 KB | 386 KB | 4.5 KB | 15.8 KB (5.0) |
| C 64 buckets | 61 | 4.8 KB | 1,199 KB | 9.1 KB | 28.9 KB (9.9) |
| C 256 buckets | 208 | 7.8 KB | 3,766 KB | 24.5 KB | 104.7 KB (26.5) |
| D1 forward grams | 1 | 2.1 KB | 21.3 KB | 2.1 KB | 5.1 KB (2.0) |
| D2 signature, 1 KB | 1 | 1.1 KB | 18.9 KB | 1.2 KB | 2.0 KB (1.1) |
| D2 signature, 4 KB | 1 | 5.5 KB | 31.2 KB | 2.5 KB | 5.3 KB (2.3) |
| **D2 signature, scaled** | 1 | **0.66 KB** | **18.9 KB** | **0.79 KB** | **2.5 KB (0.8)** |
| F engine-native | 1 | 1.9 KB | 156 KB | 14.2 KB | 36.3 KB (30.6) |
| *Body and entry, for scale* | 2 | | 79.6 KB | | 14.1 KB (2.4) |

- **The scatter costs more than the rows.** A gram key is spread over the whole key space, so one file's 1,490 rows dirty most pages of the tier. SQLite logs each dirtied 16 KB page whole, on every write. Postgres logs it whole once a checkpoint: the first one-file write after a checkpoint logged 19.0 MB in shape A.
- Every shape that clusters on the gram has this fault in proportion to the rows it writes. Buckets reduce it and do not remove it.

Bigger writes, WAL and statements, tier at 2,500 files:

| Shape | Engine | 10 files | 100 files | 1,000 files |
|---|---|---|---|---|
| A loose rows | SQLite | 39.0 MB | 44.0 MB | 61.1 MB, 1,294,034 rows |
| A loose rows | Postgres | 12.8 MB, 1 COPY | 47.0 MB, 7 COPYs | 209.6 MB, 65 COPYs |
| B tiny segments | Postgres | 12.2 MB | 34.2 MB | 73.5 MB, 78,164 rows |
| D2 signature, scaled | SQLite | 29.5 KB | 131 KB | 673 KB, 1,000 rows |
| D2 signature, scaled | Postgres | 14.4 KB, 1 COPY | 98 KB, 1 COPY | 744 KB, 1 COPY |
| F engine-native | Postgres | 275 KB | 18.9 MB | 129.4 MB |

- No statement outgrows a cap: COPY binds nothing, and SQLite's `executemany` binds one row at a time. A signature row has four columns, so an upsert of 10,000 files is two statements of a 32,700-parameter budget (INFERRED).
- **The signature needs no batch threshold.** 1,000 files are 1,000 rows and 13 ms on Postgres. For grams alone there is no write size at which posting rows become the cheaper write. The strawman's step 4 needs another reason, such as BM25 or the bound on pending files.

## Read cost

EXECUTED `run_shapes.py`. Milliseconds for the whole read: nominate, fetch entry rows, fetch bodies, verify. Middle of three runs on a busy machine; compare within one engine only. `identifier` is `ExecInitNode`, 10 grams. `common` is `return`, which half the files hold.

| Shape | SQLite identifier, 2,500 / 25,000 | SQLite common | Postgres identifier, 2,500 / 25,000 | Postgres common |
|---|---|---|---|---|
| A loose rows | 0.4 / 11 | 60 / 555 | 8 / not run | 239 / not run |
| B tiny segments | 6 / not run | 84 / not run | 8 / not run | 213 / not run |
| C 16 buckets | 150 / 418 | 178 / 1,275 | 50 / 630 | 196 / 2,962 |
| C 64 buckets | 28 / 469 | 96 / 809 | 66 / 656 | 186 / 1,782 |
| D1 forward grams | 92 / 641 | 127 / 1,325 | 141 / 1,540 | 420 / 2,966 |
| D2 signature, 1 KB | 23 / 292 | 92 / 798 | 36 / 324 | 126 / 2,435 |
| D2 signature, 4 KB | 29 / 323 | 92 / 817 | 76 / 430 | 283 / 2,314 |
| **D2 signature, scaled** | **16 / 136** | **70 / 526** | **30 / 174** | **218 / 950** |
| E scan side | 144 / 563 | 72 / 958 | 196 / 2,384 | 227 / 3,000 |
| F engine-native | 0.5 / 8 | 46 / 184 | 40 / not run | 155 / not run |

- A and B stop at 2,500 files on Postgres. At 119 KB a file, 25,000 files would be about 3 GB (INFERRED), past this study's allowance.
- **Forward grams lose to reading the bodies on some patterns.** Decoding a sorted set to test ten members costs about what matching the body does.
- **Buckets lose to signatures.** A read fetches four rows a file where the signature needs one.
- For a common word every shape verifies half the tier, so all shapes converge on the scan side.

False candidates, at 25,000 files:

| Pattern | True matches | Exact grams (A) | Signature, scaled | Signature, 1 KB | Scan side reads |
|---|---|---|---|---|---|
| planted literal, 13 grams | 3 | 9 | 16 | 152 | 25,000 |
| `ExecInitNode` | 17 | 51 | 274 | 513 | 25,000 |
| `memorycontext`, ignoring case | 269 | 564 | 850 | 909 | 25,000 |
| alternation, 12 groups | 117 | 1,956 | 3,727 | 3,614 | 25,000 |
| `xid`, 1 gram | 302 | 550 | 7,581 | 3,908 | 25,000 |
| `return` | 11,654 | 12,213 | 12,567 | 12,451 | 25,000 |

A one-gram pattern passes about the share of bits that are set, near 30%. Each further gram multiplies that share down.

## The recommended shape, end to end

EXECUTED `run_joined.py`. Pending entries are left-joined to their signature by (entry, version), in the scan side's own statement. A file passes when its signature passes, when it has no row, or when the row is of another version. One file in fifty was given no row and one in fifty a stale row. The script asserts that hits equal the scan side's for every pattern and size; every assertion held. Middle of five runs, on a quieter machine than above.

| Pending files | SQLite scan, rare | SQLite signature, rare | Postgres scan, rare | Postgres signature, rare | Body bytes a scan reads | Bytes the signature path reads |
|---|---|---|---|---|---|---|
| 100 | 0.8 ms | 0.1 ms | 7.0 ms | 1.1 ms | 1.3 MB | 0.2 MB |
| 500 | 5.6 | 0.5 | 14 | 1.4 | 6.8 MB | 0.3 MB |
| 1,000 | 10 | 1.2 | 35 | 7.3 | 13 MB | 1.1 MB |
| 2,500 | 27 | 2.8 | 110 | 10 | 34 MB | 2.3 MB |
| 10,000 | 130 | 20 | 381 | 26 | 130 MB | 7.0 MB |
| 25,000 | 460 | 37 | 1,429 | 94 | 317 MB | 15 MB |

- For the common word at 2,500 files the signature took 26 ms against 30 on SQLite, and 71 against 98 on Postgres. At 10,000 on Postgres it was slower: 444 against 365. That is the one cell of 72 where it lost.
- Nearly all the bytes the signature path still reads are the planted 4% with no usable row.
- On Postgres the test is `get_bit` in SQL, so only passing rows cross the wire. SQLite has no such function; the spike registers one, about 1 µs a row in Python. Reading the bits out and testing them in the client costs about the same. A kernel test would cost less (INFERRED).
- At 100,000 rows nomination alone took 52 to 185 ms on Postgres and 337 to 625 ms on SQLite, over 66 to 78 MB of signatures (EXECUTED `run_extras.py`). The cost stays linear, so compaction must still bound the tier.

## Where the scan side wins

- **Latency: never, at 100 files or more.** The difference at 100 files is 0.7 ms on SQLite and 6 ms on Postgres, which no caller notices.
- **Total work: below about 20 to 50 pending files (INFERRED).** A signature adds about 0.7 ms to a write on Postgres and 0.3 ms on SQLite. At 50,000 writes that is 35 s and 15 s a day. grep is taken as one read verb in four, so 28,000 calls a day. The signature must then save 1.25 ms a grep on Postgres and 0.5 ms on SQLite. The scan side costs that much at about 30 files and about 50 files.
- **As a service level.** The scan side stays under 100 ms up to about 2,000 pending files on Postgres and about 8,000 on SQLite (INFERRED from the table above). A deployment that refreshes every minute and never falls behind could keep it alone.
- **On bytes moved, Postgres loses it earlier.** At the daytime peak grep is about 3.7 calls a second (INFERRED, the same share). At 2,500 pending files the scan side then moves about 127 MB a second out of the database, for patterns that mostly match nothing.

Letting the engine match the literal itself was also tried (EXECUTED `run_extras.py`, 25,000 files). `strpos` took 305 ms on Postgres against 1,198 for the client, and `instr` 380 ms against 363 on SQLite. It serves only case-sensitive fixed strings and still reads every body, so it is no replacement.

## One file edited ten times

EXECUTED `run_rewrite.py`: a tier of 2,500 files, 100 of them edited 10 times each, about one line in fifty changed at a time.

| Shape and policy | Statements | SQLite WAL an edit | Postgres WAL an edit | Postgres size, before and after 1,000 edits |
|---|---|---|---|---|
| A, delete by the file index | 2 | 14.9 MB | 561 KB | 324 to 413 MB |
| A, delete by the old grams | 2, with 1,420 binds | 14.8 MB | 294 KB | 298 to 373 MB |
| A, add only the new grams | 1 | 455 KB | 52 KB | 297 to 300 MB |
| C 64, delete the old segment | 4 | 1,449 KB | 15 KB | 22.7 to 31.6 MB |
| D1 forward, upsert | 1 | 16.5 KB | 2.9 KB | 5.2 to 7.4 MB |
| **D2 signature scaled, upsert** | **1** | **16.0 KB** | **1.1 KB** | **2.0 to 2.5 MB** |

- **A signature row is replaced in place, so it leaves no superseded rows.** The entry is its key.
- Deleting loose rows by the old grams also needs the old body read and its grams extracted.
- Leaving old rows behind gives *ghosts*, files nominated by text an edit removed. Over 300 identifiers taken from removed lines and the 100 edited files, live versions gave 1,279 candidates. Adding only new grams gave 1,452, which is 13.5% more. Keeping every version gave 1,443. Verification drops them all, so ghosts are a cost and not an error.

## Taking a folded tier away

EXECUTED `run_reclaim.py`. The delete names the folded files, as a compaction must while writes continue.

| Tier | Delete | WAL of the delete | Vacuum after it | Truncate or drop |
|---|---|---|---|---|
| A with index, 2,500 files, Postgres 324 MB | 2,500 ms | 329 MB | 1,962 ms, 124 MB of WAL, 176 MB still held | 24 to 31 ms, 0.04 MB |
| A with index, 2,500 files, SQLite 82 MB | 7,889 ms | 77 MB | none | 31 to 32 ms, 0.08 MB |
| C 64, 2,500 files, Postgres | 71 ms | 25 MB | 19 ms, 5.4 MB | 4 to 5 ms |
| **Signature, 10,000 files, Postgres 7.8 MB** | **20 ms** | **7.4 MB** | **9 ms, 0.5 MB** | 2 ms |
| **Signature, 10,000 files, SQLite 6.6 MB** | **17 ms** | **5.0 MB** | none | 1 to 3 ms |

Who waits on Postgres, with an older reader's transaction held open for 2 seconds across the reclaim:

| Reclaim | The reclaim itself | A new reader | A new writer |
|---|---|---|---|
| Delete of the signature rows | 10 ms | 3 ms | 2 ms |
| Truncate of the live table | 2,004 ms | **1,503 ms** | **1,505 ms** |
| Drop of a table already rotated out | 2,005 ms | 3 ms | 3 ms |

- **Truncating the live fresh table breaks "a read never waits".** It asks for the strongest lock, waits for the oldest reader, and every later reader and writer queues behind it.
- Rotating tables avoids that, as the 2026-11-21 spec concluded for epochs. It adds DDL to every refresh, up to 1,440 a day, and a rule for a writer that read the old table's name.
- **With one row a file, a plain delete is enough.** Loose rows would force rotation. The signature does not need it.
- On SQLite a reader answered while each reclaim's transaction was open, and a second writer was refused. The write lock was held 4,539 ms for the loose delete, 20 ms for the signature delete and 3 ms for its drop.

## Writers beside each other

EXECUTED `run_concurrency.py`: eight Postgres writers in a loop for 6 seconds, entry and body rows included, one client process.

| Shape | Writes a second | Middle latency | 95th percentile | Ungranted locks over all samples |
|---|---|---|---|---|
| Body only | 3,122 | 1.9 ms | 6.6 ms | 15 in 458 samples |
| A loose rows | 229 | 28.5 ms | 88.6 ms | 514 in 392 |
| B tiny segments | 227 | 27.9 ms | 90.7 ms | 501 in 392 |
| C 64 buckets | 818 | 8.7 ms | 16.4 ms | 6 in 396 |
| D1 forward | 1,541 | 4.3 ms | 10.0 ms | 2 in 425 |
| **D2 signature, scaled** | **1,671** | **4.0 ms** | **9.3 ms** | **4 in 433** |

- No shape showed a row-lock wait among the wait events sampled. The loose shapes wait on `Lock:extend`, the lock that grows a table, and on exclusive page access. "No contention on distinct keys" is true of rows and false of pages.
- Part of the fall from 3,122 to 1,671 is one more statement a transaction on a saturated machine.
- On SQLite the cost of a write is time holding the one write lock. A one-file write took 38.8 ms for loose rows and about 2 ms for a signature, sync included (EXECUTED `run_shapes.py`, transactions of the shape's rows alone).

## At the reference deployment

INFERRED, from the measured write costs above times 50,000 writes a day; double each for 100,000. "Heavy" assumes a checkpoint every 20 writes. "Light" counts no page images. The truth on Postgres lies between.

| Shape | Rows a day | SQLite WAL a day | Postgres WAL a day, light to heavy |
|---|---|---|---|
| A loose rows | 68,000,000 | 729 GB | 8.2 to 135 GB |
| B tiny segments | 68,000,000 | 824 GB | 8.5 to 135 GB |
| C 64 buckets | 3,100,000 | 60 GB | 0.5 to 1.4 GB |
| D1 forward | 50,000 | 1.1 GB | 0.10 to 0.26 GB |
| **D2 signature, scaled** | **50,000** | **0.9 GB** | **0.04 to 0.12 GB** |
| Body and entry today | 100,000 | 4.0 GB | 0.12 to 0.70 GB |

The nightly 1,000,000 files would be 1.4 billion loose rows, or 1,000,000 signatures of about 0.8 GB before any fold.

Pending files just before a refresh, over an eight-hour day, and a rare grep at that size on Postgres (INFERRED, read off the end-to-end table):

| Load | Refresh every 1 minute | 5 minutes | 15 minutes |
|---|---|---|---|
| 50,000 a day, even | 104 files: scan 7 ms, signature 1 ms | 521: 14 ms, 1.4 ms | 1,563: about 65 ms, 8 ms |
| 100,000 a day, 4 times peak | 833 files: about 28 ms, 5 ms | 4,167: about 170 ms, 14 ms | 12,500: about 550 ms, 37 ms |

A scaled signature tier at 12,500 files is about 10 MB. Loose rows would be 1.5 GB.

## What a refresh gains from grams stored by the write

**Almost nothing, so the write should not store them for the refresh's sake.** Extracting one 4 KB file's grams takes 0.015 ms in the Rust engine. Building the postings of 2,500 files from their bodies takes 194 ms in all (EXECUTED `run_fold.py`). A signature cannot be turned back into postings, so a refresh reads the bodies as it does today. Forward grams could be turned back, at three times the bytes and a slower read. This departs from the request's picture of a refresh that only compacts: for grams, the write should store what the *reader* needs, and the refresh can recompute the rest.

One trap for the write path: an empty `PostingsBuilder` takes about 13 ms to create, since it fills a table over the whole gram space (EXECUTED `run_fold.py`; READ `crates/vfs-core/src/postings.rs`, `PostingsAccumulator::new`). A one-file write must not make one. It needs a small kernel that goes from a body to its signature; the Python stand-in took 0.15 ms.

## Prior art

- **Postgres GIN keeps a pending list**, and it is this design. The documentation says one row "can cause many inserts into the index (one for each key extracted from the indexed item)" (READ `/home/user/postgres/doc/src/sgml/gin.sgml:507-519`). So a new row's keys go to an unsorted list that every search reads linearly (READ `src/backend/access/gin/README:96-106`). The list is moved to the index once it passes `gin_pending_list_limit`, 4 MB by default (READ `src/backend/utils/misc/guc_parameters.dat:1213-1217`).
- **Postgres `contrib/bloom` stores one signature a row and scans them all** (READ `contrib/bloom/blscan.c:119-175`). It indexes columns under equality and not a set of grams, so it cannot be used here.
- **SQLite FTS5 merges segments by level**, 4 to a merge and 16 as the forced limit (READ `/home/user/sqlite/ext/fts5/fts5_config.c:20-22`).
- Commits read: Postgres `0035d011` (PostgreSQL License), SQLite `27b37bc5` (public domain). Nothing was copied.

## The engine-native options

- **`pg_trgm` and the FTS5 trigram tokenizer stay ruled out.** Their alphabets are not vfs's byte trigrams, so they could miss a match (READ `context/research/2026-07-16-fts5-trigram-tokenizer-divergence.md`).
- **Both engines can index vfs's own keys, and that was measured as F.** Its candidates equal the exact shapes'.
- *FTS5 on SQLite is the best reader found:* 8 ms at 25,000 files, 1.7 KB a file, since it writes one compact segment a transaction. It costs 8 times the signature's WAL and serves one engine.
- *GIN on Postgres is not good enough.* A write that fills the pending list pays for its merge: a 100-file write took 308 ms and 18.9 MB of WAL, and a 1,000-file write 129 MB. Its reads were no faster than the signature's, 40 ms against 30 at 2,500 files.
- Sampling only a file's rarest grams is unsound without a rule both sides can compute, because a query cannot know which grams were left out (INFERRED).

## Ranking

1. **Signature, scaled.** The least stored, the least logged, one row to replace and delete, the same verdicts on both engines, and a linear read about a tenth of the scan side's.
2. **Scan side alone.** Correct today with nothing added. Good enough while refresh keeps the tier near 1,000 files.
3. **Engine-native.** Excellent on SQLite and poor on Postgres.
4. **Signature at a fixed 1 KB.** Simpler, with more false candidates. A 4 KB one costs more and gains little.
5. **Forward grams.** Dominated by the scaled signature.
6. **Hash buckets.** More written than a signature and more read.
7. **Loose rows and tiny segments.** The fastest reads outside FTS5, at a write cost neither engine can carry.

## Recommendation

- **One table, one row a pending file:** the entry's key (primary), its version, the log of the bit count, and the bits. The bit count is the smallest power of two at or above 2.5 times the file's distinct grams, and at least 512. One hash a gram.
- **The write replaces the row in its own transaction,** beside the body. A 10,000-file batch does the same, with no threshold.
- **grep's scan-side statement gains a left join and one term:** a pending file is fetched when it has no signature of its present version, or when its signature passes. The scan budget then counts files that pass, not files that wait.
- **Correctness never rests on the row.** A missing, stale or refused signature means the body is read, as today. A signature made under another fold table must read as absent, so the row or the table needs the gram digest grep already checks.
- **Refresh deletes the rows of the (entry, version) pairs it covered,** after the publish, in chunks. Once `encoded` is true the row is not read, so the delete may be late.
- **Compaction still bounds the tier.** The read is linear. A bound near 10,000 pending files keeps a rare grep near 26 ms on Postgres.

## The strongest argument against it

The scan side already gives immediate grep, with no table, no write cost and no new state. The request is met for grep today. At 1,000 pending files the signature saves about 28 ms a call on Postgres and 9 ms on SQLite, and nothing for common words. If refresh runs every minute and holds that pace, that is all it ever saves, and the simpler system is right. The signature earns its place when refresh is late, when a batch lands, or when Postgres is across a network. Those are ordinary days at the reference deployment, not faults. But the table can be added later without changing any answer grep gives, so it can wait behind the BM25 and vector tiers, which close a gap grep does not have.

## Not checked

- Nothing went through vfs's own session, rights, globs or `VerifyOffload`; the entry table is a cut-down one.
- Postgres ran on one machine with its data in memory, so its flush times are too low and there was no network. Bytes and counts carry over; seconds do not.
- Other work shared the four cores. Loose rows, tiny segments and 256 buckets stop at 2,500 files on Postgres, GIN at 10,000. On SQLite tiny segments, 256 buckets and the indexed loose rows stop at 2,500.
- Seconds include Python where a kernel would stand: signature encoding, SQLite's bit test and the bucket decoding.
- The posting blobs of a batch were stored in a table shared by writes and keyed (gram, segment). vfs keys an epoch's postings (epoch, gram), which would log fewer pages; that is study 07's.
- Two or more hashes a gram, and block compression across signatures.
- Autovacuum over a full day of signature churn.
- Whether the share of greps among reads is one in four. No measurement was found.

## One line

Store one bit array of under 1 KB for each written file, let grep's existing pending scan skip the bodies it rules out, and leave postings to refresh.
