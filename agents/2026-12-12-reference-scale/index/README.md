# Refresh can change the top answer even in a store of eight files

**EXECUTED** · The 2026-12-12 [first brief](../README.md) asks how far the present passes hold. On both engines, replacing five words changed which file won a query after refresh compared with a clean index. After 96 overwrites of just one file, grep fetched 388 binary posting rows for a query that originally fetched four. A fold, the full build that replaces the base and accumulated deltas, restored the original cost.

**INFERRED** · Bound the lifetime of retired postings and maintain current statistics before serving ranked search. Folding segments less often without those changes lengthens both the read and the period of wrong answers. Preserve the publication guard and give cleanup its own durable progress.

## Sources

**EXECUTED** · [The harness](baseline.py) exercises `DatabaseStorage` at `e1a5c77f` through its actual async drivers and native engine. Two scratch variants change a production operation, the “forced” build and “paged” update. The [Postgres](evidence/postgres/) and [SQLite](evidence/sqlite/) records include the clocks. [Checks](counts.py) use answers and counts. [Replay](replay.md) includes SQLite scan instrumentation and counter definitions.

**READ** · Source links below refer to [the database backend](../../../src/vfs/storage/backends/database/) in the same checkout. EXECUTED marks measured data, READ marks facts from source and INFERRED marks conclusions. A label applies to the table below it.

## 1. One matching file can cost 97 segments

**EXECUTED** · In `fanout`, one text file contains “lantern amber” and a revision number. Its first version gets a full build. The next 96 versions each get a refresh, representing 24 hours at a 15-minute cadence. Each measurement requests “lantern” through grep and lexical search as the system caller. The same one file comes back each time. Both engines give the same row and byte counts.

| Live deltas | Grep metadata rows | Grep blob rows | Grep payload bytes | Search summary rows | Search block rows | Search summary + block bytes |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 5 | 4 | 8 | 1 | 1 | 13 |
| 12 | 65 | 52 | 104 | 13 | 13 | 169 |
| 48 | 245 | 196 | 392 | 49 | 49 | 637 |
| 96 | 485 | 388 | 776 | 97 | 97 | 1,261 |
| After fold | 5 | 4 | 8 | 1 | 1 | 13 |

**EXECUTED** · One fold deleted 2,105 rows on each engine. A single lexical document mapping remained at every sample. At 96 deltas the segment statistics counted 97 documents. The named caller’s overwrite at 0, 48 and 95 live deltas used the same 15 adapter executions and 3 COPYs on Postgres, and the same 18 adapter executions plus 3 planner executions on SQLite. This test measures repeated overwrites of an existing file.

**READ** · [Grep](../../../src/vfs/storage/backends/database/grep.py) reads a cost per gram per live epoch and fetches the selected grams across the same epochs. [Delta publication](../../../src/vfs/storage/backends/database/indexing.py#L604) deletes obsolete document mappings on replacement. It leaves frequencies, posting blocks and segment counts behind. [Lexical statistics](../../../src/vfs/storage/backends/database/lexical.py#L199) sum document and term frequencies over the live set and use the base mean length. [Lexical delta construction](../../../src/vfs/storage/backends/database/lexical.py#L143) weights known terms with the base inverse document frequency. That weight gives a rarer term more influence.

## 2. A clean fold can change the winner

**EXECUTED** · In `inversion`, all files have one word. The base has six “amber” and two “violet”. Replacing five “amber” with “green” and refreshing leaves one “amber” at `/a.txt` and two “violet” at `/b.txt` and `/c.txt`. Both engines report the following results for the system caller with no embedding provider and no rank signals. A warning reports lexical-only search in both cases.

| State of the same eight live chunks | Documents summed in statistics | Search for “amber violet” in descending order with returned scores | Grep for “amber” |
|---|---:|---|---|
| After refresh | 13 | b 1, c 1, a 0 | a |
| After rebuilding that store | 8 | a 1, b 0, c 0 | a |

**INFERRED** · The example separates rank drift from length normalization, approximate vectors, missing visibility and candidate truncation. It falsifies clean-build rank equivalence today. A verifier that drops dead IDs after ranking cannot correct the scores of surviving documents. An exact redesign needs a current count, total length and per-term frequency in the applicable visibility scope. Cached score bounds also need to be valid under the new weights.

### A deletion can survive the full pass in the statistics

**EXECUTED** · [The deletion probe](retired.py) starts from the same eight words. It deletes the five extra “amber” files, rebuilds, destroys those files from trash, rebuilds again and then refreshes. No other writes intervene. The three live files return just one “amber” grep result, `/a.txt`, throughout. Both engines give the same table. The document count N and each term’s document frequency df come directly from the live epochs.

| State | Live epoch | Chunks | Lexical mappings | N | df amber, violet | Search order and scores |
|---|---:|---:|---:|---:|---|---|
| Deleted, then rebuilt | 1 | 8 | 8 | 8 | 6, 2 | b 1, c 1, a 0 |
| Destroyed, then rebuilt | 1 | 3 | 8 | 8 | 6, 2 | b 1, c 1, a 0 |
| Refreshed | 1 | 3 | 8 | 8 | 6, 2 | b 1, c 1, a 0 |
| Forced full build | 2 | 3 | 3 | 3 | 1, 2 | a 1, b 0, c 0 |
| Independent fresh store | 1 | 3 | 3 | 3 | 1, 2 | a 1, b 0, c 0 |

**EXECUTED** · Overriding only `_work_pending` to return true forced the production full build on the surviving store. It reposted all three files and matched a clean build in a second store.

**READ** · [The work check](../../../src/vfs/storage/backends/database/indexing.py#L821) sees a missing or incompatible base, a published delta or a [live entry awaiting encoding](../../../src/vfs/storage/backends/database/indexing.py#L974). These removals leave none of those conditions true.

**INFERRED** · A daily call to the existing full pass cannot guarantee clean-build ranking. A durable way to find retired IDs and their old contributions is necessary even if no surviving file is dirty.

## 3. The same statements can visit a different number of rows

**EXECUTED** · The `refresh` scale probe makes a real base for the 2,500 files that will be overwritten. It adds rows for unchanged files directly to entries, content, chunks and lexical documents, then analyzes those four tables. Every added row represents a live one-chunk file marked encoded and chunked. The fixture omits those files’ postings, histories, parents, edges and term statistics. This isolates discovery, chunk replacement and publication against growing tables. It cannot test full-vocabulary or ranking costs. The 2,500 overwrites themselves use the ordinary write path. No embedder runs here.

**EXECUTED** · A “visit” on Postgres is a sequential tuple read plus index entries returned, including entries later rejected. The separate heap count sums sequential tuples and heap fetches. The meter flushes the worker’s statistics and differences the isolated schema in `pg_stat_user_tables` and `pg_stat_user_indexes` before and after each run. SQLite visits sum `SQLITE_SCANSTAT_NVISIT` across loops. These counters answer different questions and should only be compared within one engine. Neither measures physical page reads.

**EXECUTED** · The `paged` scratch variant subdivides only the guarded encoding updates into groups of 256 inside the existing transaction. That is the existing chunk slice size. The traces in `trace100000.jsonl` and the Postgres `paged100000.jsonl` add separate `EXPLAIN (FORMAT JSON)` calls before statements touching entries. These diagnostic queries bypass adapter counters and affect elapsed time. The unmodified 5,002-bind publish update planned a sequential scan and the actual pass reported 100,052 sequential entry tuples. Each 514-bind page and its shorter tail planned an entry-ID index probe.

**EXECUTED** · Each pass posted 2,500 files, fed 2,500 lexical documents and deleted 5,000 superseded chunks and mappings. The table distinguishes adapter executions from COPY calls or SQLite planner statements. The Postgres comparison at 100,000 uses the uninstrumented plan for the current row counts. Its separate plan-tracing run recorded 229,666 visits and 148,686 heap tuples.

| Engine and update | Files | Adapter | COPY | Planner | Visits | Heap | Seconds |
|---|---:|---:|---:|---:|---:|---:|---:|
| Postgres current | 100,000 | 115 | 14 | — | 229,595 | 148,615 | 4.08 |
| Postgres current | 1,000,000 | 115 | 14 | — | 147,040 | 51,066 | 10.71 |
| Postgres paged with plan tracing | 100,000 | 124 | 14 | — | 147,112 | 51,132 | 8.35 |
| Postgres paged | 1,000,000 | 124 | 14 | — | 147,038 | 51,064 | 7.51 |
| SQLite current | 100,000 | 131 | — | 46 | 66,231 | — | 2.58 |
| SQLite current | 1,000,000 | 131 | — | 46 | 66,268 | — | 5.44 |
| SQLite paged | 100,000 | 140 | — | 47 | 66,342 | — | 4.23 |
| SQLite paged | 1,000,000 | 140 | — | 67 | 67,082 | — | 8.00 |

**EXECUTED** · Immediately repeating the current refresh without a write issued 12 adapter executions on Postgres and 18 plus 12 planner statements on SQLite. SQLite reported 230 visits at both sizes. Postgres still read 35,013 and 35,011 tuples including index entries, though only 13 and 15 were heap accesses. The probe covers the immediate aftermath of replacement, with no forced vacuum.

**INFERRED** · A parameter budget alone does not constrain engine work. The larger Postgres table took fewer visits because the full entry scan disappeared. The page size that changed the smaller table’s plan trades nine more statements for this reduction. It cannot guarantee any plan, remove already-held transaction locks or prove literal equality of visit counts. The SQLite variant added statements without reducing visits. The evidence supports testing small update pages on Postgres only. The clocks include uneven CPU sharing and cannot decide throughput.

## 4. Interruptions and overwrites

**EXECUTED** · [Boundary probes](boundaries.py) on both engines use the existing seams. With either pass paused after building and before publishing, a rival overwrite committed. Before publication, after publication and after the next refresh, grep and lexical search each found the winning word once and the other two words zero times. The ordinary read returned the winning body. After publication the row still had both flags false. The next refresh set both true.

**EXECUTED** · A second test raises an exception at a committed boundary on a 128-file store with one rewrite. The lease unwinds normally. This measures rework. Section 5 reports a separate process stop on Postgres. All results in this table agreed across engines.

| Interrupted operation | Built epochs after retry | Visible epochs after retry | Files posted again |
|---|---|---|---:|
| Refresh before publish | 1, 2, 3 | 1, 3 | 1 |
| Rebuild before publish | 3 | 3 | 128 |
| Rebuild after publish, before reclaim | 1, 2 | 2 | 0 |

**EXECUTED** · In the final case a clean retry left the old epoch in place and deleted zero rows. A later rewrite and forced build reclaimed it. At each interruption the current winning word was readable.

**READ** · The [lease](../../../src/vfs/storage/backends/database/maintenance.py#L99) lasts five minutes and the heartbeat interval is one minute. [The full pass](../../../src/vfs/storage/backends/database/maintenance.py#L543) returns from its gram stage early if the build mints no epoch. Only a publish reaches [reclamation](../../../src/vfs/storage/backends/database/indexing.py#L638), which deletes below the pointer in six epoch-scoped tables. `_chunk_pass` already commits slices. A stop can preserve the chunks while losing the full postings build.

**INFERRED** · Keep a durable cleanup cursor independent of new work. Otherwise a quiet store can retain an unpublished or superseded epoch indefinitely. A retry should verify and reuse intact units of a build. Preserve the version-and-liveness check and leave a racing overwrite pending even if the pointer advances.

## 5. Fresh measurements on the historical text generator

**EXECUTED** · `wide10000` imports the earlier seeded Markdown generator and uses the same ten patterns. It rewrites the first 500 files at once. The generator made 42,476 chunks for 10,000 files on each engine. The cold pass posted 10,000 files, the clean repeat posted zero, the refresh posted 500, and the fold posted all 10,000 again. No external embedder ran. The machines shared a CPU quota with concurrent probes. The values below describe single runs. They cannot establish a relative engine speed or the capacity of a production host.

| Engine and pass | Wall seconds | Chunk pass | Gram build | Lexical build | Publish | Reclaim | Process peak KiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Postgres cold | 161.55 | 117.54 | 12.75 | 18.16 | 4.52 | 0.12 | 358,284 |
| Postgres clean | 4.28 | 0.21 | — | — | — | — | 358,284 |
| Postgres refresh | 12.94 | 7.33 | 2.15 | 2.66 | 0.50 | — | 474,996 |
| Postgres fold after restart | 26.95 | 0.06 | 9.22 | 7.78 | 4.35 | 1.04 | 323,340 |
| SQLite cold | 95.64 | 71.09 | 3.30 | 14.48 | 1.14 | 0.01 | 578,048 |
| SQLite clean | 4.15 | 0.04 | — | — | — | — | 578,048 |
| SQLite refresh | 5.30 | 3.43 | 0.43 | 1.21 | 0.05 | — | 769,244 |
| SQLite fold | 28.81 | 0.08 | 2.51 | 18.58 | 0.73 | 0.71 | 894,644 |

**EXECUTED** · The shared 600-second harness timeout expired while Postgres was scanning chunks on the final fold. The process stopped before publication. The surviving database still held the base and delta, 42,453 live lexical documents and 44,626 documents summed in statistics. A new process saw a retryable conflict with a heartbeat age of 50 seconds. After the five-minute lease expired naturally another process reposted all 10,000 files and 42,453 chunks. That restart’s 26.95 seconds exclude the failed attempt and lease wait. Both successful folds deleted 166,001 rows and ended with one epoch. [Replay notes](replay.md) distinguish this actual stop from the deterministic seam tests.

**EXECUTED** · In the table below a result is a matching file, summed across the ten patterns. Repeating a file across patterns counts it each time. No grep reported a warning. The first row compares a different corpus revision. Compare the last two for the cost of dirty visibility at identical content.

| Corpus state | Results on each | Gram payload bytes on each | Postgres adapter calls | SQLite adapter calls | Postgres seconds | SQLite seconds |
|---|---:|---:|---:|---:|---:|---:|
| Before rewrites | 20,261 | 216,916 | 73 | 83 | 20.28 | 7.03 |
| 500 pending | 20,288 | 216,916 | 83 | 93 | 23.74 | 7.75 |
| Same 500 refreshed | 20,288 | 227,952 | 73 | 83 | 19.05 | 6.66 |

**INFERRED** · With pending rows each query paid an extra adapter call. Refresh eliminated those calls but increased the fetched posting payload. Matching counts agree per pattern between the final two runs. Those counts alone cannot prove identical lines or identical ordering.

## 6. The current lexical pager visits each chunk once in this experiment

**EXECUTED** · [builder.py](builder.py) generates ten fixed-shape chunk rows per synthetic file identity directly in the real chunk table. Each body has a repeated vocabulary and decimal suffix. The full lexical phase receives all covered IDs and writes to the actual lexical tables. At the two sizes it consumes 39,089,000 and 195,445,000 characters, producing 1,599,000 and 7,995,000 document-term pairs. The sum of the stored block counts agrees with the sum of term frequencies measured in documents. This probe omits writing files, chunking, gram extraction, publication and all side passes.

| Engine | Chunks | Keyset calls | Returned chunks | Visits | Lexical wall seconds | Client CPU seconds | Process peak KiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Postgres | 100,000 | 392 | 100,000 | 100,013 | 10.00 | 2.68 | 158,056 |
| Postgres | 500,000 | 1,955 | 500,000 | 500,063 | 38.12 | 11.63 | 205,892 |
| SQLite | 100,000 | 392 | 100,000 | 100,183 | 12.73 | 2.58 | 229,528 |
| SQLite | 500,000 | 1,955 | 500,000 | 500,183 | 53.01 | 14.04 | 495,652 |

**EXECUTED** · The midpoint query on each engine planned a primary-key range scan. Calls include the final empty page. The visit counters include other work during the phase. Client CPU includes Python, the native engine and SQLite where present. It excludes the Postgres server.

**READ** · The [November investigation](../../../context/research/2026-11-09-is-the-lexical-tokenizer-optimal.md) identified a repeated SQLite Bloom filter in an earlier joined page query. The current [page query](../../../src/vfs/storage/backends/database/lexical.py#L187) selects only the chunk table. [The batching loop](../../../src/vfs/storage/backends/database/lexical.py#L438) tests coverage against an in-memory container.

**INFERRED** · Five times the rows produced close to five times the visits. The earlier superlinear clock is poor evidence for the present scan. A larger vocabulary, retained tombstones or wide postings can still raise costs. This run cannot establish constant peak memory. The separate full-pass test below measures a different workload.

## 7. A full build at 100,000 files

**EXECUTED** · The `short` case uses ordinary writes, 2,000 files at a time. Each body is one line with a distinct record number. The paths spread over 40 first-level and 2,000 second-level directories. One PageRank signal is configured. The corpus has no reference links, so the signal phase exercises graph collection with a sparse output. Both engines built 100,000 chunks, 1,254 gram lists and 104,682 lexical blocks. Neither emitted a maintenance warning.

**EXECUTED** · Rebuilding again posted zero files. Changing only the first record’s revision then rebuilding posted all 100,000 files and deleted 305,935 rows. The counts reconcile to the six old epoch tables’ 305,934 rows plus one replaced chunk. Durations below are seconds. Individual timings omit work outside the named functions. Peak RSS is the client process high-water mark through that pass.

| Engine and pass | Wall | Chunk | Gram | Lexical | Publish | Reclaim | Peak KiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Postgres cold | 72.49 | 40.20 | 1.95 | 3.25 | 12.25 | 0.03 | 271,544 |
| Postgres clean | 17.40 | 0.25 | — | — | — | — | 271,544 |
| Postgres one rewrite | 33.74 | 0.27 | 1.91 | 3.61 | 11.15 | 0.15 | 301,620 |
| SQLite cold | 201.83 | 108.74 | 8.05 | 17.14 | 8.51 | 0.05 | 494,120 |
| SQLite clean | 54.22 | 0.26 | — | — | — | — | 524,968 |
| SQLite one rewrite | 77.72 | 0.31 | 8.16 | 16.83 | 8.04 | 0.50 | 590,684 |

**EXECUTED** · All four side phases ran even on a clean repeat. The first three columns of timings cover collection alone. The signal phase includes graph collection. All times are in seconds.

| Engine and pass | Path segments | Edges | Flags | Signal phase | Of which graph |
|---|---:|---:|---:|---:|---:|
| Postgres cold | 4.190 | 4.200 | 0.007 | 1.579 | 1.551 |
| Postgres clean | 4.824 | 4.579 | 0.123 | 1.878 | 1.828 |
| Postgres one rewrite | 5.047 | 4.354 | 0.124 | 1.838 | 1.640 |
| SQLite cold | 20.380 | 15.294 | 0.006 | 7.236 | 6.895 |
| SQLite clean | 19.017 | 11.783 | 0.026 | 4.304 | 4.026 |
| SQLite one rewrite | 12.068 | 8.079 | 0.003 | 4.975 | 4.850 |

**EXECUTED** · Cold pass resident memory in KiB at phase entry and the highest sample through exit follows. Linux’s sampled resident page count and high-water statistic differ slightly. The samples include prior allocations that were retained or reused.

| Client | Path segments | Edges | Flags | Signal phase |
|---|---:|---:|---:|---:|
| Postgres | 211,720 → 216,352 | 213,316 → 227,408 | 227,404 → 227,404 | 227,404 → 227,432 |
| SQLite | 250,724 → 366,576 | 366,568 → 491,440 | 491,432 → 491,560 | 491,560 → 494,696 |

**READ** · [Path repair](../../../src/vfs/storage/backends/database/segments.py#L169) holds sets of stored path components per entry. [Edge repair](../../../src/vfs/storage/backends/database/edges.py#L295) stores every parent and the filesystem links. Both include trash and guard repairs against intervening changes. [Flag repair](../../../src/vfs/storage/backends/database/flags.py#L38) seeks directories still marked unencoded. The [signal phase](../../../src/vfs/storage/backends/database/maintenance.py#L722) collects a [live graph](../../../src/vfs/storage/backends/database/signals.py#L73) only if a signal is configured. It also sweeps undeclared signals. [Full maintenance](../../../src/vfs/storage/backends/database/maintenance.py#L147) supports embeddings and retention after indexing.

**INFERRED** · A flag probe and a graph rebuild need different budgets. Paging SQL results leaves the accumulated path sets and edge maps growing with the store. Reclaiming the previous epoch takes six set-based deletes but still changes every affected row.

### Space left after one replacement

**EXECUTED** · The [Postgres run](evidence/postgres/short100000.jsonl) and [second SQLite run](evidence/sqlite/short100000-space.jsonl) sampled allocated bytes. The first column includes table storage, indexes and TOAST in the scratch schema. The two SQLite columns are file lengths. These are endpoint samples and omit Postgres WAL.

| Point in the run | Postgres relations | SQLite main | SQLite WAL |
|---|---:|---:|---:|
| After writes | 182,935,552 | 135,315,456 | 27,696,736 |
| After cold build | 420,405,248 | 201,736,192 | 45,483,008 |
| After one rewrite and rebuild | 514,572,288 | 222,199,808 | 45,483,008 |

**EXECUTED** · Filling the stores took 75.80 seconds on Postgres and 65.52 seconds on SQLite. The SQLite repeat took 46.11, 12.48 and 22.92 seconds for cold, clean and one rewrite. It reproduced every stored index count, byte total for the gram lists and deletion count from the first run. Its final peak was 607,808 KiB. Cold SQLite visits varied from 3,154,071 to 7,243,513 across runs and planner executions from 1,291 to 1,281. The added space sample was outside the metered calls. The probe did not isolate the cause of this variation.

**INFERRED** · Both stores occupied more space immediately after the old rows were deleted. One cycle cannot distinguish reusable free space from sustained growth. The swing in timings and visit counts also rules out scaling a single clock directly to a deployment.

## What this memo does not settle

**INFERRED** · Repeat with dense reference links and count nonzero signal rows to price publication. Compare exact full query answers on a fixture with the real vocabulary and authorization mix. Measure repeated cleanup with long-lived readers and track relation sizes after vacuum or checkpoint. These baseline runs alone establish neither a constant memory budget nor a six-hour service rate with an embedding provider.

## One line

**INFERRED** · A correct replacement has to retire old contributions even on a day with only deletions, keep reads bounded across refreshes and resume expensive work after interruption.
