# A full pass over one million files

**EXECUTED** · In one [PostgreSQL run](evidence/pg-full.json), the current rebuild published a new base, reclaimed the prior epochs and returned success in 350.13 s while 7,020 foreground calls and two 10,000-file batches completed. One foreground writer waited 155 ms on publication, and the second batch waited 14.63 s. No foreground reader logged a heavyweight lock wait. The [SQLite run](evidence/sqlite-full.json) without competing clients took 171.03 s. The [method](method.md#7-one-full-pass--read) covers the timing boundaries, overlap counters and reproduction.

**INFERRED** · A successful pass and a clean store are separate outcomes under traffic. The first post-pass PostgreSQL snapshot still had 10,292 dirty files. A quiet refresh cleared them. Neither wall time estimates a deployment with ten times as many files, far more chunks per file, wide vocabularies, signals and embeddings.

## Work by phase — EXECUTED

The [loaded fixtures](method.md#2-fixture--executed) share a cold region of one million single-chunk files containing the same three-byte word. The rest include the batch's 10,000 distinct 4 KiB texts. These are existing stores with history, indexes and deltas. The starts differ because of earlier trials and SQLite's stress pilot. PostgreSQL faced concurrent clients in the same database. Both ran on a shared machine with other index work. The times are not an engine speed comparison.

| Measure | PostgreSQL, with traffic | SQLite, no extra clients |
|---|---:|---:|
| Files at start | 1,014,987 | 1,015,200 |
| Dirty files at start | 14,722 | 11,122 |
| Files posted and stamped | 1,010,894 | 1,015,200 |
| Lexical documents built | 1,023,157 | 1,026,817 |
| Epochs before → after | 23 → 1 | 24 → 1 |
| Dirty files after drain | 10,292 | 0 |
| Completed SQLAlchemy cursor operations | 4,918 | 5,427 |
| Native COPY calls | 223 | 0 |
| Worker peak RSS, KiB | 907,604 | 2,980,696 |

| Phase, seconds | PostgreSQL | SQLite |
|---|---:|---:|
| Render | 0.43 | 0.31 |
| Chunk | 21.90 | 3.41 |
| Gram postings | 20.84 | 16.81 |
| Lexical | 28.93 | 22.35 |
| Publish | 147.76 | 22.16 |
| Reclaim retired epochs | 0.83 | 0.90 |
| Collect path segment differences | 45.54 | 38.70 |
| Collect edge differences | 39.40 | 33.81 |
| Check directory flags | 0.20 | <0.01 |
| Signal phase, no configured measures | 0.05 | 0.03 |
| From end of empty embedding step to return | 43.84 | 30.56 |
| Entire rebuild | 350.13 | 171.03 |
| Subsequent quiet refresh | 12.39 | 0.06 |

The phase clocks leave gaps for callers and transaction boundaries. PostgreSQL peak RSS occurred during lexical construction. SQLite peaked during the edge check. The largest independent [SQLite process sample](evidence/probes/sqlite-rss.tsv) saw 2,980,964 KiB resident. Of that, 972,140 KiB was anonymous, 2,008,824 KiB file-backed and zero shared-memory RSS. These are process measurements, including database mappings and libraries. The file-backed component cannot be attributed entirely to a particular table.

A PostgreSQL HNSW build in another database and a separate SQLite postings experiment overlapped both runs. The start of the PostgreSQL pass also overlapped unrelated embedding work. The shared CPU quota throttled 3,443/3,554 accounting periods during the PostgreSQL run and 929/1,729 during SQLite. The SQLite pass had no other VFS client on its file but still saw 158 writer-slot busy responses. Of 121 ordinary and four statistics begins, two of each encountered the busy writer slot. There were two terminal driver busy results and one VFS retry.

**READ** · The [full verb](../../../src/vfs/storage/backends/database/maintenance.py) performs retention and releases the lease after embedding. [Retention](../../../src/vfs/storage/backends/database/retention.py) checks for orphaned material in serialized windows, even if there is nothing to delete. The final interval in the table includes that work and other return overhead. The flag check selects only the affected directories, and the signal phase can run with no configured graph computations.

## Readers, writers and the next pass — EXECUTED

All 5,265 reads returned expected counts, all 1,755 foreground writes returned the expected status, and the version count grew by 21,755. No foreground call retried. The two batches ran for 13.93 s and 26.60 s. Inside the rebuild method itself 5,251 reads and 1,751 writes both started and finished. Of those, 2,217 reads and 737 writes started and finished during publication. The foreground finished the last scheduled second. End-to-end latency from scheduled arrival over the entire run was 7.68 / 198.60 / 440.20 ms for reads and 31.02 / 213.72 / 471.88 ms for writes at p50 / p95 / p99. The twelve searches included the usual information record for the missing vector leg.

The [server log data](evidence/pg-full.json) and client counters reconciled after separating one 7.066 ms advisory wait during mount startup. The remaining five acquisitions followed transaction lock waits. The first batch waited 3.124 ms behind the rebuild. The rebuild waited behind the batch for 8,085.267 ms, and behind a foreground write for 6.121 ms. The foreground writer and second batch both waited on transaction 27508, for 155.233 ms and 14,634.633 ms respectively.

Reclamation deleted 1,073,902 PostgreSQL and 1,083,638 SQLite rows. The PostgreSQL database grew by 652,083,200 bytes over the run including all concurrent writes. SQLite's main file grew by 73,990,144 bytes with no remaining WAL bytes at snapshot. These are allocated size changes across one pass. They do not isolate reclaim cost, establish reuse the next day or measure a stable high-water mark.

After the PostgreSQL traffic drained, all 10,000 files in the batch directory were dirty. Of those, 4,096 had no index stamp and 5,904 still had a stamp. For a sample from each group, an exact-path grep for the current edition and a lexical query for “edition” both returned that path before and after a quiet refresh. On SQLite the corresponding sample came from one clean group and returned the same path both times. Three direct body checks per snapshot passed on both engines. Single-path probes say nothing about multi-result ranking.

The quiet PostgreSQL refresh added one delta containing 30,786 lexical documents and removed 18,009 obsolete document rows. The resulting chunk and live document counts both reached 1,035,934. Summed epoch statistics still reported 1,053,943 documents, a difference of exactly 18,009. The SQLite refresh posted zero files and kept one epoch. Its two document counts agreed.

**INFERRED** · A maintenance specification needs an explicit cut through the write stream and a way to process the later writes. Waiting for all dirty flags to clear while writes continue has no measured completion bound here. Counts summed over retained epochs cannot by themselves certify live document frequency or rank equivalence.

## Why PostgreSQL publication cost so much

**EXECUTED** · The full pass spent 42.2% of its elapsed PostgreSQL time in publication, including the million-row stamp. [A rollback probe](stamp.py) executed the production flag update on four disjoint groups of 16,345 already encoded, clean cold files per engine. It changed the index stamp, then rolled the transaction back. The two middle groups were submitted in slices of 256 pairs. Each engine ended with zero residual stamps. See [PostgreSQL plans and WAL](evidence/probes/pg-stamp.json), [SQLite plans and VM counts](evidence/probes/sqlite-stamp.json) and [measurement details](method.md#8-stamping-the-covered-rows--executed).

Every PostgreSQL plan used an index nested loop with exactly 16,345 matching rows from the entry id index. Every candidate subtree reported 65,380 shared buffer hits plus reads, zero shared buffers dirtied and zero WAL bytes. The complete statements, including physical updates, tell a different story.

| Trial | Statements | Whole-plan hits + reads | New heap page | HOT updates | B-tree WAL records | Total WAL bytes |
|---|---:|---:|---:|---:|---:|---:|
| Stock 1 | 1 | 1,005,453 | 16,312 | 33 | 265,831 | 39,370,713 |
| Sliced 1 | 64 | 972,745 | 16,345 | 0 | 266,616 | 39,373,291 |
| Sliced 2 | 64 | 971,575 | 16,325 | 20 | 266,281 | 39,337,945 |
| Stock 2 | 1 | 971,871 | 16,329 | 16 | 266,423 | 39,344,329 |

“New heap page” counts updated tuples placed on a different page. HOT is a heap-only update. On the first page, WAL inspection found records for 16 distinct B-tree indexes out of 19 indexes present. The heap and B-tree records summed to all 298,488 WAL records reported by EXPLAIN. All four trials reconciled. None requires a sequential scan to explain the high volume of update work.

SQLite sought the same entry id index for every statement. The stock driver submitted two statements per trial, using 1,618,201 and 1,618,199 VM progress callbacks. The 64-statement variant used 1,619,565 and 1,619,563. The callback interval was one instruction. SQLite and PostgreSQL counters describe different primitives.

**INFERRED** · Reducing the SQL page width alone did little for these clean-row stamps. Physical row versions and index maintenance dominated PostgreSQL buffer traffic even with efficient candidate lookup. Any design that can prove coverage without rewriting every unchanged entry deserves a separate test of publication races and invalidation. A different fill level, row width, cache state or planner choice can change these counts. Extrapolating this sample to a precise daily WAL bill would require those distributions.
