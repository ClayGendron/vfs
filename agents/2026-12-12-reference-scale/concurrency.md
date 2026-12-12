# 3 · One database kept up in two batch windows, and sibling creates queued

**INFERRED** · **No** to the joint requirement. PostgreSQL carried the measured offered rate alongside two atomic 10,000-file overwrites. The stricter independence condition fails. Sibling creates serialize on the parent, unrelated topology changes can serialize, and a refresh can hold up an ordinary overwrite. Keep the current consistency checks while optimizing the duration of those holds. Treat local SQLite write latency during a batch as a product concern.

**READ** · The [reference mix](../../AGENTS.md) combines named calls, bulk ingestion and maintenance. [The inventory](locks/README.md) lists statement purpose, lock targets and modes, transaction ordinals, hold intervals and competing calls. [The workload report](load/README.md) gives the distribution, latency tails, controls, hot directory curve, stored counts and retry details. [The method](load/method.md) explains the database counters and replay.

## What cleared, and what waited

**EXECUTED** · Both fixtures were prepared with 1,010,273 files, 1,021,273 chunks and a history for each file. PostgreSQL started its primary run at those counts. SQLite entered its primary run after a stress pilot, at 1,010,486 files, 1,021,848 chunks and 1,032,438 versions. A cold region uses repeated tiny bodies. Two atomic 10,000-file replacements of 4 KiB bodies were dispatched 200 seconds apart. This is an average of 50 files/s across each 200-second interval, delivered in a burst. An independent clock scheduled 20 foreground calls/s. The second interval added a refresh. On each engine all 6,900 reads returned their expected counts, all 2,300 foreground writes committed and the store gained exactly 22,300 versions. These trials used no embedding provider.

**EXECUTED** · The following p95 values are milliseconds from scheduled arrival. “Active” means the foreground call was dispatched during the actual batch method. The ordinary windows include nearly three minutes outside the batch. Scheduled foreground calls continued across phase boundaries. Only 16 of the 6,900 reads were ranked searches. Listing, glob, grep and search used a 16-file scope. All 1,000 named identities shared the everyone read/write posture.

| Engine | Metric | Pre-batch | First active | Second active, with refresh |
|---|---|---:|---:|---:|
| PostgreSQL | Read p95 | 123.88 | 154.08 | 354.45 |
| PostgreSQL | Write p95 | 159.55 | 108.22 | 312.44 |
| SQLite | Read p95 | 44.90 | 18.77 | 154.28 |
| SQLite | Write p95 | 169.87 | 4,822.05 | 7,291.54 |

**EXECUTED** · In the second full window, the slowest lexical search took 1,622.015 ms on PostgreSQL and 3,696.803 ms on SQLite. The aggregate p95 is dominated by more frequent verbs. PostgreSQL reported zero foreground reader lock waits at a 1 ms logging threshold and zero foreground retries. Two foreground updates waited 39.050 and 77.099 ms on the refresh backend. Refresh itself waited 679.668 ms. There were 10,238 dirty files at the end. SQLite encountered 13 terminal busy attempts on foreground writes, recovered all of them and retried refresh once. Its reader had zero busy returns on 13,805 shared-lock attempts but 158 on exclusive read-mark probes. Those are different WAL mechanisms. It ended with 6,638 dirty files. The host had four CPU equivalents. Index construction and other experiments overlapped portions of both runs.

**EXECUTED** · [The earlier SQLite stress pilot](load/evidence/sqlite-stress.json) had 135 failed foreground writes out of 2,300, two truncated searches and a refresh conflict. CPU throttling affected every accounting period of the control phase. The phase barrier and long drain left no foreground call that both started and completed within either batch. It is an adverse outcome, separate from the continuous primary comparison.

**INFERRED** · Zero notices do not rule out sub-millisecond waits, a slow query plan, CPU or IO contention, connection queues or a different mix of rank queries. The trials establish no six-hour throughput guarantee. Successful ingest also does not imply successful catch-up.

## Add a real full rebuild

**EXECUTED** · A second [PostgreSQL run](load/evidence/pg-full.json) started with 1,014,987 files and 23 epochs. The actual full pass took 350.13 seconds. All 7,020 scheduled calls completed, including 5,265 reads with p95 of 198.60 ms and no logged reader lock waits. A foreground write waited 155.233 ms on rebuild. Rebuild waited 8.085 seconds behind a 10,000-file batch. The following batch waited 14.635 seconds behind rebuild. Publication alone took 147.76 seconds. [The index decision](index-strategy.md) traces that work to changing indexed rows.

**EXECUTED** · The PostgreSQL store finished that pass with 10,292 dirty files. A quiet refresh in 12.39 seconds brought the dirty count to zero and the live lexical documents to 1,035,934, equal to the chunk count. Summed segment statistics still reported 1,053,943. The excess 18,009 matches the obsolete documents removed. [SQLite's control](load/evidence/sqlite-full.json) ran without competing foreground traffic on 1,015,200 files, cleared 11,122 dirty files and ended at 1,026,817 documents in 171.03 seconds. An internal writer still encountered contention.

**INFERRED** · The second run directly rejects the no-writer-wait condition beside rebuild. Its workload and CPU availability differ from the primary before-and-after trial, so the point estimate is not a causal latency comparison. Counting completed batches alone misses both debt and lock dependency.

## Put inference, traffic and maintenance on one store

**EXECUTED** · [The combined runs](landing/mix/README.md) started each engine with 1,010,273 files, 1,021,273 populated 256-dimensional vectors, a local provider and a real search mix. The prototype indexed pending vectors independently and omitted the PostgreSQL HNSW graph for exact authorized reads. With 20 foreground calls/s and two batches of 10,000 ten-cell notebooks, both refreshes finished within their 200-second intervals on each engine. All 9,200 foreground calls completed successfully. PostgreSQL logged no reader wait and three foreground writer waits. SQLite recorded 58 foreground write retries. Each of the last 100,000 notebook vectors matched fresh inference.

**EXECUTED** · [Repeating on those populated stores](landing/mix/README.md#repeat-with-a-full-rebuild) placed a full rebuild across the second batch instead of refreshing it immediately. PostgreSQL's rebuild took 277.21 s, SQLite's 205.13 s. All 6,900 reads succeeded on each engine. All 2,300 PostgreSQL writes succeeded, with eight logged foreground writer waits and no logged read wait at the one-millisecond threshold. The [server log](landing/mix/waits.jsonl) corroborated seven transaction waits and one relation-extension wait, all on entry updates. SQLite committed **2,236 of 2,300** foreground writes. Sixty failed as unavailable and four as conflicts. The version count reconciled with all successes. In the first 200-second interval SQLite write p95 reached 56.37 s.

**INFERRED** · Separate service completion from isolation. A successful batch can coincide with failures in unrelated callers. The experiments reject a guarantee of zero writer waits even on populated stores where all reads happened to complete. The same rate on a realistic hundred-million-vector graph remains unverified.

## The serialization point survives batching

**EXECUTED** · [Hot creates](load/README.md#the-shared-directory-is-a-serialization-point) used 320 one-file calls per trial. At 1, 2, 4, 8 and 16 callers, PostgreSQL logged 0, 4, 54, 62 and 311 queued calls in the shared directory. Distributing the creates among separate directories gave zero at every level. At 16 callers those rates were 85.91/s shared and 103.91/s separate. SQLite recorded 67 and 83 queued begins and completed 48.19/s and 57.61/s. Neither engine needed a VFS retry in the hot trials.

**EXECUTED** · [Forced overlaps](locks/README.md#proving-the-waiters) covered 21 direct pairs and two further wait edges per supported PostgreSQL major, including caller revision, topology, stamp, uniqueness and maintenance cases. While holders were paused, 1,575 PostgreSQL and 315 SQLite calls across three identities and five read verbs finished before release. PostgreSQL separately demonstrated the posture change → waiting create with a locked parent → waiting delete holding topology → unrelated waiting delete dependency. A shared proof lock is compatible with another shared proof.

**EXECUTED** · One PostgreSQL batch incremented the common parent just once for 10,000 sibling creates. A 10,000-file replacement instead locked 1,362 entries after its first update page and all 10,000 by the first history update. The same-target competing change queued while an unrelated one could finish. The [timed and held trials](locks/README.md) separate when the lock starts from an artificially extended wait. On SQLite, splitting statements while retaining a single write transaction did not release the writer.

## Budget statements by the transaction they serve

**EXECUTED** · For a warm named caller writing a file in an existing directory, the [trace and full ledger](locks/README.md#what-a-single-write-costs) include direct COPY, checkout work and transaction boundaries where applicable. Each pair is create / replace.

| Count boundary | PostgreSQL | SQLite |
|---|---:|---:|
| Cursor executions | 19 / 15 | 23 / 21 |
| Native statements | 26 / 20 | 25 / 23 |
| Native with a matching allow policy | 32 / 26 | 32 / 30 |
| Native with transaction-aware bulk transport | 21 / 17 | 25 / 23 |
| Native for 10,000 files in one current request | 56 / 34 | 50,044 / 50,018 |

**INFERRED** · One earlier admission read, seven independent mutations, one later revision proof and two transaction boundaries yield a conditional minimum of 11 commands for the existing mutation split. This lower bound assumes reads can be combined, excludes auxiliary engine work and is not an achieved implementation. Within the narrower design that only changes transport, the lowest observed counts above are attainable. A stored routine or a new data model changes the premise. Applying one-file costs to every file of a large batch substantially misprices PostgreSQL.

**EXECUTED** · A guarded transaction check before COPY removed five or three PostgreSQL commands and retained rollback. Blindly skipping the transaction prologue leaked a row in a deliberately adverse first-command case. Delaying the parent increment until after result assembly shortened one observed PostgreSQL critical interval from 119.1 to 5.3 ms while the whole call took longer. A separate [counter experiment](load/README.md#testing-a-shared-parent-guard) removed 1,428 waited acquisitions at 16 callers, then failed a four-call precondition test on both engines. A directory stat, sibling create and conditional directory copy using the old version allowed an unexpected copy of the new child. The ordinary implementation rejected it. Folding the counters restored rejection.

**INFERRED** · Test guarded COPY and later acquisition first. Retain the final authorization proof and parent guards. Reject writer-only counter substitution. Removing the single parent version update requires an effective version that every stat, returned mutation, conditional operation, move and deletion sees consistently. That replacement needs the same stale-version, rollback and overlapping topology tests. On SQLite permit smaller commit units only when callers permit partial progress. Splitting an atomic write would be a semantic change. Price the delay for the actual batch size without imposing a new user limit.
