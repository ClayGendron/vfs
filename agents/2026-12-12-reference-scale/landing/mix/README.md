# Foreground calls and notebook refresh on the same million-file store

**EXECUTED** · [study.py](study.py) puts a real local provider on the [mixed-load fixture](../../load/method.md) and drives the [pending-vector prototype](../../embedding/README.md). The two [PostgreSQL](pg.jsonl) and [SQLite](sqlite.jsonl) runs each started with 1,010,273 files, 1,021,273 chunks, no missing vectors and no dirty entries. An independent traffic process scheduled 20 calls/s for 460 seconds. Another process wrote and refreshed 10,000 notebooks twice, with the ordinary VFS verbs, on separate mounts. Both engines ran to completion with 230 foreground creates, 2,070 foreground replacements and all 6,900 reads.

**EXECUTED** · Seeding copied a real three-byte file and its existing 256-dimensional embedding one million times in 20 groups. The hot set included 10,000 distinct 4 KiB text files and 16 small desk files. PostgreSQL had its default graph removed **only on the fresh disposable database**. The bootstrapped state, the measured endpoint and the settled check each verified graph absence. The provider was configured on all mounts, including reads. SQLite uses its exact path. The narrow desk scope is unchanged. A partial missing-vector index and page-local deduplication were enabled on both engines. No change to vector transport was applied.

**EXECUTED** · The producer used a named principal to create ten-cell notebooks in the existing bulk directory at second 30 and replace them all at second 230. Each commit triggered an immediate refresh. Other files in that directory remained readable controls. The traffic held the same mix as the [plain-text test](../../load/traffic.py), with 4,124 point reads, 1,380 listings, 920 globs, 460 greps and 16 scoped searches. Both legs used a pool of 1,000 named identities. The observations check success and expected cardinality for each call and status on writes. The reads are a load stimulus. Full field and recall oracles are separate [visibility tests](../../visibility.md).

**EXECUTED** · Each pair below gives p95 scheduled latency in milliseconds for reads / foreground writes, including dispatch delay. The first and last controls are 30 seconds each. Each batch column covers the full 200-second window, including idle time after the refresh. The short controls were variable and all clocks share a host with other experiments.

| Engine | Before | Create and refresh | Replace and refresh | After |
|---|---:|---:|---:|---:|
| PostgreSQL | 452.37 / 464.90 | 188.72 / 210.43 | 216.48 / 265.34 | 196.72 / 132.55 |
| SQLite | 390.80 / 517.31 | 367.09 / 5,374.32 | 38.16 / 1,571.52 | 25.93 / 43.52 |

**EXECUTED** · PostgreSQL logged no read wait at the one-millisecond threshold. Three foreground write calls waited in UPDATE on another transaction, the longest for 223.33 ms. There were no application retries. SQLite's foreground writers encountered 10,098 busy responses at WAL writer offset zero and 58 retries of the VFS call. Reader connections saw zero busy shared-lock attempts and 172 busy attempts at other exclusive offsets. No read retried at the VFS layer. The longest scheduled search took 1.996 s on PostgreSQL and 4.568 s on SQLite. Different read mixes, scopes, contention and start states could change these clocks.

| Engine | Create s | First refresh s | Overwrite s | Second refresh s | Pending files before quiet pass | Null vectors before quiet pass |
|---|---:|---:|---:|---:|---:|---:|
| PostgreSQL | 13.00 | 63.48 | 12.10 | 72.84 | 225 | 188 |
| SQLite | 10.45 | 50.45 | 6.21 | 37.10 | 235 | 86 |

**EXECUTED** · Each pass embedded 100,000 fresh vectors in 49 requests, plus some cache hits. Both revision counts finished within their respective 200-second intervals. Foreground writes kept arriving after refresh ended. A separate quiet pass drained those edits with 225 and 235 cache hits respectively. Before draining, the verifier streamed every notebook path and chunk in order, checked the last intended text and compared 100,000 stored float32 vectors against normalized fresh local inference. Both streams gave the same SHA-256. After draining, both stores had 1,020,503 files, 1,032,573 versions, 1,121,886 chunks, zero unencoded entries and zero null vectors.

**INFERRED** · This is direct evidence that two paced, ten-chunk batches can coexist with the foreground in this configuration. The test omits a mutable HNSW graph, uses repetitive cold content and a narrow search scope, and refreshes after every batch. It does not establish a sustained six-hour rate or serve as a latency guarantee. The observed waits directly reject the unconditional no-wait claim.

## Repeat with a full rebuild

**EXECUTED** · [PostgreSQL](pg-full.jsonl) and [SQLite](sqlite-full.jsonl) continued on the settled stores. Each ran the same foreground mix for 460 seconds, using unused create names, and two further notebook overwrites. The first overwrite triggered refresh as before. A separate process began an actual VFS rebuild at second 165. The second batch was due at second 230. Its refresh was deferred to allow the full pass to finish. All clocks in this section are measured from the common start, except durations and latencies, which are labeled separately. A background process outside the fixture was constructing another database's graph. PostgreSQL and SQLite ran in separate time windows.

| Engine | First refresh ended, s | Full pass interval, s | Publication interval, s | Second batch interval, s | Full duration, s | Full worker peak KiB |
|---|---:|---:|---:|---:|---:|---:|
| PostgreSQL | 119.76 | 165.00–442.21 | 215.15–308.15 | 230.10–243.44 | 277.21 | 943,216 |
| SQLite | 75.57 | 165.10–370.23 | 211.04–235.16 | 230.09–241.48 | 205.13 | 3,613,588 |

**EXECUTED** · The rebuild stamped 1,020,585 entries on PostgreSQL and 1,020,586 on SQLite. Both rebuilds reported success. Each had one published epoch when the foreground stopped. Publication and the second batch overlapped on both engines. That overlap did not guarantee a PostgreSQL batch lock wait. The batch process logged none. SQLite recorded 58 busy WAL writer attempts on its second batch.

| Engine | Successful reads | Successful foreground writes | Read p95, first / second window ms | Write p95, first / second window ms | Foreground writer retries |
|---|---:|---:|---:|---:|---:|
| PostgreSQL | 6,900 | 2,300 | 235.39 / 211.79 | 197.46 / 123.87 | 0 |
| SQLite | 6,900 | 2,236 | 37.22 / 160.50 | 56,368.98 / 9,734.69 | 289 |

**EXECUTED** · PostgreSQL recorded no reader waits at one millisecond, eight foreground writer waits and no batch or maintenance waits. [The wait records](waits.jsonl) retain only the lock data from the private server log for the interval 02:41–02:46 EST. Match the LOG lines for waiting and acquisition using backend id, lock mode and target, then attach the holder, queue, tuple and command kind from DETAIL, CONTEXT and STATEMENT. All eight commands updated `vfs_entries`. Seven waited on transaction IDs while updating distinct tuples. One waited 5.883 ms to extend a relation, whose OID resolved to `vfs_entries` in that database. There were two holder backend ids. Four waits reached the same transaction in a queue of length four. The longest took 843.696 ms. The trace identifies the table and holders. No sampled application names associate these holder ids with specific roles, so the counts alone cannot attribute every wait to maintenance.

**EXECUTED** · SQLite logged 25,816 failed attempts to acquire the WAL writer lock in the foreground writer. Reader connections had 494 busy attempts at other exclusive offsets and zero busy shared-lock attempts. All reads succeeded without a VFS retry. The first window had 60 foreground errors marked unavailable and four conflicts, plus one warning. At its boundary 246 scheduled calls were unfinished. The slowest foreground write took 79.55 seconds including dispatch latency. The final SQL version count reconciled exactly to 1,032,573 initial versions plus 20,000 notebook writes and 2,236 successful foreground writes. Of 230 intended new small files, 222 existed. The snapshot lacks per-request traces for those failures. No inference about the precise blocking owner of each failure follows.

**EXECUTED** · Both full passes left **all 10,000 later notebook revisions pending**. The PostgreSQL foreground ended with 10,275 dirty files and SQLite with 10,267. A quiet refresh took 71.90 and 34.96 seconds, respectively. Before this refresh each engine had as many mapped documents as its indexed count. Afterward each had zero pending notebooks, no dirty entries, no null vectors, and 100,254 or 100,256 excess documents in its summed statistics. The verifier checked all 100,000 notebook cells against revision four and fresh normalized vectors after the drain. The cross-engine digest matched.

**INFERRED** · This is evidence of retained debt across a successful full pass. A rebuild cutoff must be named and later work must remain discoverable. Treat the long SQLite tail and lost foreground writes as failures of concurrent service. The data do not establish a safe fixed scheduling interval. The PostgreSQL read and write clocks in the short controls varied substantially, including a read p95 of 1,319.57 ms in the initial control here. The on-disk state, machine contention and timing of critical sections differ across runs.

## Reproduce

**READ** · Use the [provider setup](../../embedding/README.md), [load extension](../../load/method.md) and a new private PostgreSQL database with pgvector or an unused SQLite file. The code checks for an empty mount and removes the PostgreSQL graph there. Avoid any existing application store. Use fresh paths for the line-delimited results. The full test continues from the first run, including the quiet drain. For the extra PostgreSQL lock detail retain the test server log with lock logging and a prefix containing timestamp and pid.

```bash
b=agents/2026-12-12-reference-scale
export PYTHONPATH="$b/load:$b/embedding" LOAD_WAL="$out/wal.so"
export RAYON_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
# Set LOAD_URL as in load/method.md, e.g. postgresql+asyncpg:///coupled_pg
# or use sqlite+aiosqlite:///$out/coupled.db with an absolute out directory.
engine=pg  # use sqlite for the other run
study="$b/landing/mix/study.py"
timeout 1800 uv run --no-sync python "$study" seed --model "$WORK/potion" --save "$out/$engine.jsonl"
timeout 1320 uv run --no-sync python "$study" live --model "$WORK/potion" --save "$out/$engine.jsonl"
timeout 1740 uv run --no-sync python "$study" live --full --model "$WORK/potion" --save "$out/$engine-full.jsonl"
timeout 20 uv run --no-sync python "$b/landing/mix/check.py"
```

**READ** · The [offline checks](check.py) use the committed observations, including the exact observed failure counts. They are evidence integrity tests. A different arrival trace, machine or replay need not reproduce a particular retry count. Phase and wait clocks have no performance assertion.
