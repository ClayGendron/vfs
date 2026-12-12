# One shared database and a queue of sibling creates

**EXECUTED** · One PostgreSQL database carried the measured two-window ingest and foreground volume. At 16 concurrent sibling creators, 311 of 320 calls waited during the parent update. Two foreground writers also waited on refresh. No foreground reader logged a heavyweight lock wait in the mixed run. SQLite foreground writes queued for seconds.

**INFERRED** · The strict answer is no. The current implementation serializes some writers, and a short successful run cannot establish an unqualified latency or capacity guarantee.

**READ** · [The reference deployment](../../../AGENTS.md#the-reference-deployment-the-scale-every-idea-is-filtered-through) combines 20 foreground calls/s and a 10,000-file ingest cadence of 50 files/s. The stricter question is whether any single row serializes writers. The [lock inventory](../locks/README.md) covers the paths each operation takes. This study measures what happened when the paths were active together on `e1a5c77f`. The [method](method.md) includes commands and counter definitions. [Verification](verify.py) checks the counts and counterexamples independently of elapsed time.

**EXECUTED** · [A further full rebuild on each loaded store](rebuild.md) measured 350.13 s on PostgreSQL under traffic and 171.03 s on SQLite without other clients. The second PostgreSQL batch waited 14.63 s for publication. [A rollback probe](rebuild.md#why-postgresql-publication-cost-so-much) isolates candidate lookup and physical stamp costs.

## Reading the measurements

**EXECUTED** · [PostgreSQL](evidence/pg-ready.json) and [SQLite](evidence/sqlite-ready.json) each started with 1,010,273 files, 1,021,273 chunks and 1,010,273 history subjects. Each ingest replaced 10,000 distinct 4 KiB bodies in one directory in one named call. The foreground issued both ordinary writes and reads against the same store. Three point reads each second targeted the batch directory. A one-million-file cold region used small repeated bodies and real posting deltas. The measurements cover VFS database methods with named authorization, no embedding provider and no custom policies.

**EXECUTED** · A positive control observed a blocked writer before the corresponding point read. PostgreSQL logged one transaction lock acquisition after waiting. SQLite returned five writer-slot busy results for one competing begin. All five named read verbs returned their expected counts while a conflicting lock was held. Each engine returned ten lexical results and an informational record for the unavailable vector leg.

**READ** · A named search computes statistics over every admitted document before the scorer narrows its candidates. See [visible_lexicon](../../../src/vfs/storage/backends/database/lexical.py) and [search_rows](../../../src/vfs/storage/backends/database/search.py).

**EXECUTED** · A direct replay of the visibility aggregate for a word in a sixteen-file directory gave these results. The clocks measure the aggregate within the real calls. The document counts come from executing the captured statement separately. A PostgreSQL plan counted parallel sequential scans of the entries and lexical documents. SQLite materialized the visibility relation and joined it to the documents. Both scopes returned ten hits. These were sequential probes on shared hardware.

| Engine | Documents, narrow / unrestricted | Narrow, s | Unrestricted, s |
|---|---:|---:|---:|
| [PostgreSQL](evidence/probes/pg-aggregate.json) | 1,021,273 / 1,021,273 | 2.188 | 1.697 |
| [SQLite](evidence/probes/sqlite-aggregate.json) | 1,021,848 / 1,021,848 | 2.460 | 3.300 |

**EXECUTED** · The SQLite search probe followed a stress run and another refresh, leaving 1,010,486 files. The first stress run synchronized the foreground at the end of each phase. The initial 30 seconds took another 30.25 seconds to drain. The [stress record](evidence/sqlite-stress.json) shows no foreground call that both started and finished within either batch. Both 10,000-file batches succeeded, 135 of 2,300 foreground writes failed, two searches returned truncated results and refresh reported a conflict. CPU quota throttling affected every accounting period in the initial phase. That pilot does not compare overlapping traffic. Both primary runs scheduled each arrival independently of the prior phase’s drain.

## PostgreSQL carried the offered volume — EXECUTED

[The continuous run](evidence/pg-traffic.json) returned all 6,900 expected read answers and committed all 2,300 single-file writes. Both 10,000-file overwrites succeeded and one concurrent refresh returned success. The version count rose by exactly 22,300. No foreground attempt retried. Of 4,000 scheduled calls in the first 200-second window, 3,998 finished before the next window. The last call finished 253 ms into that next window. All 4,000 second-window calls finished on time within their window. The final 30 seconds drained completely. The last snapshot still had 10,238 dirty files. These were two batches with one refresh, without a full rebuild or embeddings.

All clocks below are milliseconds from intended arrival, including scheduler delay. The broad windows include idle time between atomic batches. The rows marked “active” show the calls dispatched while the batch method was actually running. The active rows are subsets and are never added to the phase totals.

| Interval | Reads | Read p50 | Read p95 | Read p99 | Writes | Write p95 |
|---|---:|---:|---:|---:|---:|---:|
| Before | 450 | 7.17 | 123.88 | 348.03 | 150 | 159.55 |
| First window | 3,000 | 5.93 | 104.09 | 247.20 | 1,000 | 88.82 |
| First batch active for 10.13 s | 152 | 10.19 | 154.08 | 228.36 | 51 | 108.22 |
| Second window | 3,000 | 5.80 | 114.71 | 353.57 | 1,000 | 114.46 |
| Second batch and refresh active for 13.58 s | 208 | 11.65 | 354.45 | 552.65 | 68 | 312.44 |
| After | 450 | 5.49 | 96.24 | 202.17 | 150 | 68.31 |

During the first batch 152 reads both started and returned, including 90 point reads and one ranked query. During the second, 207 did so, including 123 point reads and one ranked query. The refresh took 14.27 s. No read connection logged a heavyweight lock wait. The [server log extract](evidence/pg-waits.tsv) shows two distinct foreground updates waiting 39.050 ms and 77.099 ms behind backend 28423. That same backend updated the encoded flags during refresh and waited 679.668 ms on another transaction. The lock durations match the driver messages. This is a counterexample to a claim that the current index pass never makes writers wait.

A separate vector index build was active on the shared server, and a SQLite compaction study ran on the host during the first portion. CPU quota throttling affected 23/300, 142/2,001, 163/1,998 and 10/299 accounting periods across the four phases.

**INFERRED** · Whole-window percentiles mask the high end of the active batch. Here the p95 during the second batch was almost three times the pre-batch figure despite zero logged reader lock waits. Temporal overlap alone cannot distinguish shared CPU and IO, query work on dirty rows or scheduling effects. Two completed windows do not establish six-hour capacity.

## SQLite kept reads moving while foreground writes queued — EXECUTED

[The continuous run](evidence/sqlite-traffic.json) after the stress pilot completed all 6,900 reads with expected counts, 2,300 foreground writes and both 10,000-file overwrites. The concurrent refresh took 11.69 s and retried once. The store gained 22,300 versions and ended with 6,638 dirty files. Each phase finished all its scheduled calls within its own interval. The same clock and overlap definitions apply here as for PostgreSQL.

| Interval | Reads | Read p50 | Read p95 | Read p99 | Writes | Write p95 |
|---|---:|---:|---:|---:|---:|---:|
| Before | 450 | 9.00 | 44.90 | 142.66 | 150 | 169.87 |
| First window | 3,000 | 6.41 | 28.17 | 143.95 | 1,000 | 113.88 |
| First batch active for 4.47 s | 67 | 7.51 | 18.77 | 1,883.89 | 23 | 4,822.05 |
| Second window | 3,000 | 10.28 | 133.49 | 321.68 | 1,000 | 438.36 |
| Second batch and refresh active for 8.72 s | 131 | 12.61 | 154.28 | 353.47 | 43 | 7,291.54 |
| After | 450 | 9.61 | 78.10 | 238.41 | 150 | 145.03 |

The foreground read mount saw zero busy results on 13,805 shared lock attempts, zero writer-slot attempts, and 158 busy results on 2,240 attempts to take an exclusive read mark. [The WAL callback](method.md#5-interpreting-wal-activity--read) distinguishes a read-mark conflict from waiting for the writer slot. During the first batch 66 reads and one write both started and finished. During the second, 131 reads and 20 writes did. A call can start before the batch acquires the writer slot, or return after it releases that slot and before the batch method returns.

The code issued 150, 1,000, 1,013 and 150 foreground writer begins across the four intervals. Of those 3, 25, 105 and 6 respectively received at least one busy result from the writer slot. In the second window an additional 10 internal statistics begins had one such conflict. The driver reported 13 terminal `SQLITE_BUSY` attempts in that window, followed by 13 VFS retries and no failed foreground calls. Median end-to-end write latency during the first batch was 2.48 s, and during the second 3.80 s. The second batch's own begin also queued.

The host ran the separate vector build throughout. The first window included a separate 23.37 s PostgreSQL overwrite probe after the first SQLite batch. Other PostgreSQL read and build experiments overlapped part of the second window. The host throttled CPU in 0/300, 176/2,000, 1,658/2,000 and 272/299 periods respectively.

**INFERRED** · A single large call can delay unrelated foreground writes for seconds even when the next batch is hundreds of seconds away. The engine directly measured contention, but the change between the two windows cannot be assigned entirely to refresh. At this load a successful write count by itself conceals the queue.

## The shared directory is a serialization point

**READ** · [WritePlan.derive_bumps](../../../src/vfs/storage/backends/database/staging.py) derives one required increment per existing parent from the creates that survived arbitration in an atomic write. [The guarded update](../../../src/vfs/storage/backends/database/writes.py) checks parent identity, path and liveness. Every one-file sibling create updates the same parent. A 10,000-file sibling create issues one increment for the entire batch. The large overwrites above exercise different locks. [A held overwrite](../locks/README.md#when-an-overwrite-blocks-the-first-and-last-files) tests how soon the first and last rows become unavailable to a second writer.

**EXECUTED** · Each row below covers two trials of 320 named one-file creates, one shared directory and the same number split between one directory per caller. Trial order alternated. Every call succeeded on [PostgreSQL](evidence/pg-hot.json) and [SQLite](evidence/sqlite-hot.json). All 6,400 calls completed without a VFS retry. The rates are successes per second. The paired counts are distinct calls with a logged lock acquisition after waiting on PostgreSQL or a foreground begin that encountered a busy writer slot on SQLite. One such call can have many waits.

| Engine | Callers | Shared/s | Separate/s | Shared p95, ms | Queued, shared / separate | Retries, shared / separate |
|---|---:|---:|---:|---:|---:|---:|
| PostgreSQL | 1 | 74.82 | 69.63 | 16.06 | 0 / 0 | 0 / 0 |
| PostgreSQL | 2 | 97.96 | 84.31 | 24.16 | 4 / 0 | 0 / 0 |
| PostgreSQL | 4 | 97.09 | 99.59 | 61.06 | 54 / 0 | 0 / 0 |
| PostgreSQL | 8 | 98.67 | 101.46 | 100.57 | 62 / 0 | 0 / 0 |
| PostgreSQL | 16 | 85.91 | 103.91 | 270.98 | 311 / 0 | 0 / 0 |
| SQLite | 1 | 48.99 | 54.79 | 35.14 | 0 / 0 | 0 / 0 |
| SQLite | 2 | 46.87 | 47.98 | 68.22 | 14 / 5 | 0 / 0 |
| SQLite | 4 | 39.08 | 39.26 | 209.21 | 26 / 16 | 0 / 0 |
| SQLite | 8 | 51.04 | 56.32 | 758.15 | 44 / 43 | 0 / 0 |
| SQLite | 16 | 48.19 | 57.61 | 1,766.58 | 67 / 83 | 0 / 0 |

**EXECUTED** · At 16 callers in one directory, PostgreSQL logged 1,321 waited acquisitions, every one in the parent increment. With separate directories that fell to zero. SQLite returned 1,230 busy results at the writer slot in the shared case and 1,213 in the separated case. Both included repeated attempts within a single driver operation.

**INFERRED** · Foreground ingest success and independent writer progress are different tests. The PostgreSQL server met the offered ingest rate during the two measured windows, and one row still serialized sibling creates. Directory separation removed the observed PostgreSQL queue. It cannot remove SQLite's file-wide writer arbitration.

## Testing a shared parent guard

**EXECUTED** · A [scratch writer](stripes.py) retained the identity, path and liveness proof, took a shared lock on the PostgreSQL parent and incremented one counter per active lane. The trial supplied distinct lanes. The candidate directory version is its stored version plus their sum. In two interleaved pairs per configuration, each branch attempted 320 creates. The throughput figures divide total successes by total trial time, excluding the later offline fold. Every committed increment was accounted for in both the [PostgreSQL](evidence/pg-stripes.json) and [SQLite](evidence/sqlite-stripes.json) trials.

| Engine | Callers | Direct/s | Counter/s | Queued calls, direct / counter |
|---|---:|---:|---:|---:|
| PostgreSQL | 8 | 67.6 | 86.5 | 78 / 0 |
| PostgreSQL | 16 | 89.8 | 87.5 | 312 / 0 |
| SQLite | 8 | 44.8 | 44.9 | 71 / 36 |
| SQLite | 16 | 29.1 | 38.1 | 95 / 82 |

**EXECUTED** · The wrong path was refused, an update of the guarded parent queued, a concurrent read saw the prior version, and rollback left no counter. PostgreSQL's 16-caller trials went from 1,428 waited acquisitions to zero. Throughput varied widely even within a pair. The two 16-caller counter trials were 118.64/s and 69.26/s.

**EXECUTED** · Both engines exposed three distinct problems.

1. A call naming the directory and adding a child to it returned version 2,882 when the effective version was 2,883.
2. Another trial held a real sibling create in flight. A racing write that named the directory used the direct guarded bump, waited for the first writer, then read the counter sum in a further statement. It correctly returned 2,885. The next ordinary stat returned 2,884 until the fold.
3. On fresh stores, a stat supplied the version identifier for a conditional copy. After a child was added, the direct implementation rejected the old identifier with `vfs.conflict`. The counter-only writer accepted the copy, including the new child. Folding before testing the old identifier restored rejection. See the [PostgreSQL](evidence/probes/pg-vid.json) and [SQLite](evidence/probes/sqlite-vid.json) records.

**INFERRED** · Reject a writer-only substitution. Any counter design must change directory version reads, version guards and topology claims together, account for counter collisions, and prove the effective version in the same transaction as the guarded operation. These small trials do not establish a throughput gain. [Moving the increment later](../locks/README.md#shortening-the-parent-hold) tests how far the existing lock interval can shrink while the parent remains shared.
