# What blocks a write

**EXECUTED** · The strongest version of the concurrency promise fails. On PostgreSQL 15 through 19 one sibling create waited for the other to increment the same directory version. A delete in another directory waited for the topology row. A held change to the default rights on a path blocked a create, that create blocked a delete, and that delete blocked an unrelated delete. On SQLite a single open writer excluded a second writer even on distinct files. All 1,575 PostgreSQL and 315 SQLite [read controls](#proving-the-waiters) returned before the holder was released.

**INFERRED** · Separate the amount of traffic the engine can serve from the locks every call needs. A million successful overwrites say little about a burst of sibling creates. The [mixed workload](../load/) measures arrival rates and observed delays. These experiments force the dependency at each critical statement, including dependencies that a timed sample may never see.

## What a single write costs

**EXECUTED** · [Native traces](commands.json) on PostgreSQL 17.12 with asyncpg and SQLite 3.46.1 with aiosqlite, at `e1a5c77f`. The named principal `member` has the default read/write posture, an existing directory `/d`, no request key, no custom policy, a warm rights cache and a pooled connection. A new text file and a replacement with different text take these counts. The public router without policies matched the storage method exactly.

| Counted boundary | PostgreSQL create | PostgreSQL replace | SQLite create | SQLite replace |
| --- | ---: | ---: | ---: | ---: |
| SQLAlchemy cursor executions | 19 | 15 | 23 | 21 |
| Native commands including transaction boundaries | **26** | **20** | **25** | **23** |
| Native with one matching allow policy | 32 | 26 | 32 | 30 |
| Native with singleton inserts in place of bulk transport | 21 | 17 | 25 | 23 |
| Native retaining COPY with a driver transaction check | 21 | 17 | 25 | 23 |

**EXECUTED** · PostgreSQL session logging counted `execute` and `statement` messages, including binary COPY and transaction boundaries. SQLite's connection trace counted every execution including each binding of `executemany`, omitting optimizer-internal SQL prefixed by `--`. The SQLite checkout checks `sqlite_stat1` before the transaction. The SQLite cursor hook sees the explicit begin and misses the fingerprint query and commit. PostgreSQL's hook misses BEGIN, COMMIT and direct COPY. A native execution count measures neither rows affected nor network packets.

**EXECUTED** · Ordinals in the native trace follow. A pair on a PostgreSQL bulk row means `SELECT 1` followed by COPY. [Full parameterized SQL](inventory.json) is under `calls.write.sql` and `calls.overwrite.sql`. The statement purposes follow the source paths below.

| Operation, with the `vfs_` prefix omitted | PG create | PG replace | SQLite create | SQLite replace |
| --- | ---: | ---: | ---: | ---: |
| Checkout statistics fingerprint | — | — | 1 | 1 |
| BEGIN, immediate on SQLite | 1 | 1 | 2 | 2 |
| Read grant revision from meta | 2 | 2 | 3 | 3 |
| Check cached caller rights against maximum applicable principal revision | 3 | 3 | 4 | 4 |
| Read pending relabel regions | 4 | 4 | 5 | 5 |
| Read live target and ancestor facts for permission checks | 5 | 5 | 6 | 6 |
| Read covering grants for permission checks | 6 | 6 | 7 | 7 |
| Read committed entries for staging, including versions and hashes | 7 | 7 | 8 | 8 |
| Watch the everyone revision | 8 | — | 9 | — |
| Read grants for the new row's everyone label | 9 | — | 10 | — |
| Savepoint for mutation | 10 | — | 11 | 9 |
| Insert with uniqueness arbitration or update subject to live path and base version | 11 | 8 | 12 | 10 |
| Release savepoint | 12 | — | 13 | 11 |
| Insert path segments | 13–14 | — | 14 | — |
| Insert filesystem edge | 15–16 | — | 15 | — |
| Read prior payload from entries joined to content and blobs | — | 9 | — | 12 |
| Archive prior payload into versions | — | 10 | — | 13 |
| Insert current version | 17–18 | 11–12 | 16 | 14 |
| Insert version subject | 19–20 | 13–14 | 17 | 15 |
| Delete prior text, then binary representation, including the empty peer | — | 15–16 | — | 16–17 |
| Insert new text | 21–22 | 17–18 | 18 | 18 |
| Increment existing parent's version under id, live and path checks | 23 | — | 19 | — |
| Recheck caller and everyone revision maximum by plain read | 24 | 19 | 20 | 19 |
| Recheck everyone stamp, FOR SHARE on PostgreSQL | 25 | — | 21 | — |
| Statistics savepoint, PRAGMA optimize, release | — | — | 22–24 | 20–22 |
| COMMIT | 26 | 20 | 25 | 23 |

**READ** · Under [the database backend](../../../src/vfs/storage/backends/database/), `authorized.py` opens and rechecks the rights basis, `labels.py` watches and proves newly minted labels, `writes.py` stages and applies the mutation and `versions.py` preserves history. `bulk.py` starts the driver transaction before direct COPY. `engine.py` checks pooled SQLite connections and `dialects.py` defines connection and transaction settings. [The router](../../../src/vfs/base.py) calls `_admit` when a policy matches. The measured additional read transaction runs the cached admission check first, then rolls back.

**INFERRED** · A useful floor has to say which design must survive. Keep one independently issued command per existing mutation, the application admission decision before mutation, a separate post-mutation revision proof and explicit boundaries. Creation needs seven mutations across entry, segment, edge, version, subject, body and parent. Replacement needs seven under the existing archive and replace protocol, including the two deletes. One earlier read, one later proof and two boundaries give a **lower bound of 11** under those constraints. Achieving this bound remains unproven. It assumes reads can be combined and omits the optional policy call, SQLite checkout, savepoints and statistics work. A different storage protocol, writable CTE, trigger or server routine changes the premise.

**EXECUTED** · A tighter, attainable floor for the existing independent statements with only the transport varied is **21/17 on PostgreSQL and 25/23 on SQLite**. The scratch variant used SQLAlchemy Core inserts for singleton pages. Both versions read back their original bodies, an `if_absent` collision failed, and the version count stayed at two. Those savings remove five or three PostgreSQL prologues. No guard or mutation disappears.

**EXECUTED** · [cost.py](cost.py) alternated the two transports for 32 warm pairs after two warm-ups. Median/p95 milliseconds for creation and replacement respectively on the shared four-core host were PostgreSQL 128/294 and 151/247 for current transport, 130/318 and 155/256 for inserts. SQLite was 71/117 and 81/171 for current transport, 79/141 and 74/101 for inserts. Timing runs had session statement logging off. A PostgreSQL creation spent at most the observed 28.8/112.6 ms median/p95 from submitting the parent increment to pool checkin, and 11.3/67.9 ms from submitting the stamp check. SQLite's corresponding writer interval was 70.4/110.6 ms.

### Why COPY needs a transaction check

**READ** · In `bulk.bulk_insert` PostgreSQL sends `SELECT 1` before each group of raw COPY pages. The SQLAlchemy adapter can open the underlying driver transaction lazily. A transaction object in application code alone is insufficient evidence that a direct driver command will participate.

**EXECUTED** · The second scratch variant intercepted just this prologue. It omitted the SQL only when asyncpg's `is_in_transaction()` returned true, preserving COPY, page selection, payloads and all guards. [The isolated rollback probe](cost.py) wrote one disposable row and inspected it from a second connection after rollback. Cases used a first-command bulk insert, an insert after an adapter SELECT, and a savepoint rollback followed by outer commit. Both current and guarded variants left **zero** rows in all three cases on both engines. A negative control that unconditionally skipped the prologue **leaked one row on PostgreSQL** in the first-command case and zero in the other two. SQLite never took the COPY path and leaked zero rows. The leaking control touched only the throwaway table. The shipping implementation preserved rollback.

**EXECUTED** · Another 32 alternating pairs, with different competing load, gave PostgreSQL current/guarded median and p95 milliseconds of 13.0/31.2 versus 13.1/34.1 for create and 16.5/42.0 versus 14.3/34.1 for replace. SQLite, where the change has no effect, measured 22.2/64.0 versus 21.4/85.9 and 13.5/55.0 versus 13.8/127.9. Only pairs within a run shared the schedule.

**INFERRED** · The count saving is real. The timings provide no basis for a general speedup claim. If reducing round trips, retain the prologue on an unopened driver transaction. Restrict this inference to the tested asyncpg path. A driver or adapter change needs the same rollback challenge.

## What a batch changes

**EXECUTED** · [batches.py](batches.py) traced one named write of 10,000 distinct text files under an existing directory, then a second write replacing all their bodies in that directory. Both listings found 10,002 entries including two pre-existing siblings. [Command frequencies](batches.json) count the complete transaction.

| Engine and operation | Cursor calls | Native commands | COPY commands | Parent version increments |
| --- | ---: | ---: | ---: | ---: |
| PostgreSQL create | 43 | 56 | 11 | 1 |
| PostgreSQL replace | 24 | 34 | 8 | 0 |
| SQLite create | 53 | 50,044 | 0 | 1 |
| SQLite replace | 26 | 50,018 | 0 | 0 |

**EXECUTED** · Repeating both batches with the driver transaction check retained all 11 and eight PostgreSQL COPY commands but removed five and three prologues respectively. Native counts became **51 and 31**, cursor counts **38 and 21**. SQLite's counts were unchanged. Both engines returned the same listing counts and parent increments as before.

**EXECUTED** · PostgreSQL inserted the new entries in nine statements with nine savepoint pairs, then copied five kinds of dependent records in eleven pages. SQLite inserted the same five kinds once per file. For replacement, SQLite executed 10,000 updates of entries, 10,000 updates of archived versions and 30,000 inserts for versions, subjects and text. The parent version changed once for the whole creation transaction.

**INFERRED** · Daily command cost depends on actual batching. As an illustration, 100 such replacements plus 50,000 singleton creations cost 1,303,400 PostgreSQL or 6,251,800 SQLite native executions. The same 1,050,000 files in singleton creations would cost 27,300,000 or 26,250,000 respectively. These are arithmetic scenarios. Policies, keyed requests, retries, differing payloads, routing and maintenance change the total.

## When an overwrite blocks the first and last files

**EXECUTED** · [overlap.py](overlap.py) used 10,000 distinct, compressible 4,096-byte text bodies under one directory in a fresh store. [Counts](overlap.json) come from a deliberately paused overwrite, separately from the clocks. After the first of eight entry UPDATE pages PostgreSQL held 1,362 No Key Update locks. A chmod requesting the existing mode of the last file returned unchanged. The same call for the first file waited. By the first history UPDATE all 10,000 entries were locked. The first chmod still waited and a second chmod for the last file now waited too. Both waits were verified against the batch backend by transaction id. An unrelated chmod still returned. After release both contenders completed unchanged.

**EXECUTED** · SQLite sent the guarded entries as one executemany. Both after that submission and after the first history UPDATE a separate writer probe received SQLITE_BUSY. On **each** engine reads returned both formerly committed bodies at both pauses. Both endpoints then showed the new body after commit. All 10,000 version numbers advanced once in each overwrite.

| EXECUTED, unpaused overwrite, seconds to connection checkin | PostgreSQL | SQLite |
| --- | ---: | ---: |
| From call start | 7.359 | 3.711 |
| After first entry update call | 5.957 | 2.230 |
| After last entry update call | 3.147 | 2.230 |
| After first history update call | 2.569 | 2.041 |
| After last history update call | 0.703 | 1.105 |

**INFERRED** · Queueing can start well before a batch has finished archiving and replacing bodies. The times show the work remaining after each statement and include connection return. They are not direct waiter durations. Concurrent readers on these files saw a consistent earlier version in the paused run.

## Shortening the parent hold

**READ** · `writes._apply` bumps the parent after all dependent data but before `writes._finish` constructs returned rows. `staging.derive_bumps` deduplicates existing parents. `writes._bump_parents` must prove the previously seen parent id still names that live path. Returned rows for a parent can depend on the bump.

**EXECUTED** · [late.py](late.py) deferred just that guarded update past result construction for a batch of new files under one existing directory, ahead of the final revision checks and commit. [The counted evidence](late.json) checks all 10,000 paths, version ids and version numbers against committed stat results. Each run incremented the parent once. The PostgreSQL and SQLite cursor counts stayed at 43 and 53. Both moved **10,000 to zero** returned-row observations under the parent update.

| EXECUTED, one pair under competing load | Call to checkin, s | Parent statement completion to checkin, ms | Stamp completion to checkin, ms | SQLite writer completion of BEGIN to checkin, s |
| --- | ---: | ---: | ---: | ---: |
| PostgreSQL current | 37.52 | 1,207.5 | 9.0 | — |
| PostgreSQL delayed | 36.09 | 32.6 | 11.4 | — |
| SQLite current | 28.67 | 1,335.6 | — | 28.38 |
| SQLite delayed | 14.95 | 76.0 | — | 14.21 |

**EXECUTED** · A second pair reproduced every operation count and race outcome in [late.json](late.json). PostgreSQL's parent interval fell from 119.1 to 5.3 ms while the whole call increased from 7.01 to 7.37 s. SQLite's parent interval went from 121.8 to 24.8 ms, the writer interval from 5.49 to 5.02 s and the whole call from 5.57 to 5.12 s.

**EXECUTED** · A PostgreSQL move of the parent after constructing eight answers and before the delayed check committed first. The write returned eight `vfs.not_found` errors, zero answers and zero leaked children. A second SQLite connection could not acquire the writer slot. Injecting a moved path inside SQLite's first transaction forced rollback and retry, with eight answers, two attempted bumps and one committed increment.

**INFERRED** · The interval after SQL execution is a proxy for residual lock time. It excludes acquisition and includes connection return. Total call times in both pairs confound scheduling and load. Delaying the increment is worth considering for this narrow case. It preserves a serial parent increment and leaves SQLite's writer reservation at the transaction boundary. The experiment does not establish safety for adoption after a create race, mixed updates, keyed answer encoding or returned parent versions.

## Where the locks are taken

**EXECUTED** · [inventory.json](inventory.json) is the statement-by-statement inventory for 53 call shapes on each engine. [inventory.py](inventory.py) samples granted PostgreSQL table modes in `pg_locks` and PID-specific tuple modes with `pgrowlocks` after each cursor execution and each direct COPY. A number before a mode gives the statement first observed holding that mode or changing its row count. A commit or rollback line gives the final statement of that transaction. A released savepoint preserves the locks of the surviving work. A rolled-back attempt can have an entirely different trace.

**EXECUTED** · Inventory ordinals omit PostgreSQL BEGIN and COMMIT and include direct COPY. Thus parent 22 in this section is command 23 of the native create above. SQLite includes BEGIN and omits the checkout probe and COMMIT. SQLite `busy` counts statements after which a separate zero-timeout `BEGIN IMMEDIATE` returned `SQLITE_BUSY`. A successful probe rolled back immediately. Background statistics statements are excluded from the trace, but the writer-slot probe detects any holder, including concurrent statistics work. Two initial rebuilds each issued 121 cursor statements and showed 112 and 109 busy samples. This measures ordinary mount tables, tuple modes and transaction boundaries. It cannot enumerate internal latches, index-page locks, DDL on a fresh cluster, or every error path. An uncommitted insert can block a uniqueness check without appearing as an updated tuple. The next section challenges such inserts directly.

**READ** · The operation isolation settings in `dialects.py` are REPEATABLE READ on PostgreSQL, with READ COMMITTED for file writes and topology. SQLite files use WAL, FULL synchronous mode and a default 5,000 ms busy timeout. `core.py` starts writer transactions with BEGIN IMMEDIATE. An in-memory SQLite mount uses a single connection and is a different concurrency profile.

**EXECUTED** · All 17 read-only shapes, including a replay hit, used only AccessShareLock on the PostgreSQL mount tables, ended by rollback and yielded zero busy probes on SQLite. The file read, stat, directory listing, tree, glob, version history, grep, lexical search and traversal all read entries and the rights state. Text read joined content. Explicit binary projection joined blobs. Grep additionally touched index state, epochs, gram postings and content. Search used index state, epochs, lexical statistics, postings, documents and chunks. Traversal touched edges.

**READ** · PostgreSQL ordinary DML acquires RowExclusiveLock on each target table. That mode permits other RowExclusiveLock holders. FOR UPDATE and FOR SHARE also acquire RowShareLock on the selected table. An EXCLUSIVE table lock admits plain AccessShareLock reads but blocks RowShareLock and RowExclusiveLock. A conflicting tuple update can wait for the transaction id of the existing holder. See [PostgreSQL explicit locking](https://www.postgresql.org/docs/17/explicit-locking.html) and [pg_locks](https://www.postgresql.org/docs/17/view-pg-locks.html).

**EXECUTED** · The table summarizes the retained locks most likely to make other writers wait. All ordinals in a group run through that transaction's end. A second, unpaused run without lock sampling measured each statement's time from submission until connection checkin. These milliseconds are upper bounds on lock residence in that run, including the acquiring statement and client overhead. Each is a single observation under shared load. The PostgreSQL time follows the first highlighted lock in each row. SQLite time follows the writer BEGIN, or the longest such interval for a multi-transaction call. The two runs had the same statement counts per call.

| Call or phase | PostgreSQL acquisition → final statement | PG ms | SQLite writer ms |
| --- | --- | ---: | ---: |
| Warm create | Parent 22, shared stamp 24 → 24 | 7.5 | 9.3 |
| Cold caller create | Parent 26, stamp 28 → 28 | 6.7 | 13.9 |
| Root child create | Parent 20, stamp 22 → 22 | 3.4 | 31.3 |
| System create | Parent 16, stamp 17 → 17 | 28.1 | 22.8 |
| Keyed create | After replay miss, head claim 4, parent 27, stamp 30 → 30 | 32.0 | 13.6 |
| Same-body unchanged write | No updated tuple, commit at 8 | — | 5.0 |
| Changed text | Entry 7, prior version 9, old text 14 → 18 | 54.4 | 10.9 |
| Binary create | Parent 22, stamp 24 → 24 | 5.1 | 19.4 |
| Binary replacement | Entry 7, prior version 9, old blob 15 → 18 | 14.7 | 22.5 |
| Append | Target FOR UPDATE 6, entry 8, version 10, text 15 → 19 | 37.0 | 56.5 |
| Edit one | Target FOR UPDATE 6, entry 8, version 9, text 14 → 18 | 20.7 | 27.5 |
| Edit two | Entries 7, versions 8, texts 13 → 17 | 18.6 | 70.8 |
| chmod | Target FOR UPDATE 1, entry 7 → 8 | 10.0 | 29.2 |
| mkdir | Parent 16, stamp 18 → 18 | 4.7 | 55.5 |
| mkedge | Both endpoints FOR UPDATE 7 → 13 | 13.7 | 17.4 |
| rmedge | Deleted edge 9 → 10 | 2.4 | 12.4 |
| accept_body | Read transaction ends 2, then entry FOR UPDATE 3, content 4, version 6, entry 8 → 8 | 19.7 | 19.6 |
| copy | Topology 1, parent 30, stamp 33 → 33 | 96.5 | 73.7 |
| move | Topology 1, edge 20, segment 21, entries 23–24, stamp 27 → 27 | 48.4 | 94.5 |
| delete | Topology 1, target 8, parent 9 → 10 | 32.9 | 104.1 |
| restore | Topology 1, entries mutation 8, updated entry visible at 10 → 12 | 26.7 | 372.5 |
| Move, delete, restore a subtree | Topology 1 → 21, 1 → 6, 1 → 10 | 36.8, 40.6, 23.8 | 32.5, 44.5, 28.6 |
| Destroy one | Topology 1, entries 5, text 6, versions 8, subjects 9, chunks 10, segments 11, edges 13 → 14 | 18.9 | 60.8 |
| Destroy trash | Topology 1 → 14, 15 → 17, 18 → 19, 20 → 22, then two cleanup commits | 11.2 first | 51.3 |
| Set trash days | Meta 1 → 1 | 1.8 | 7.7 |
| Grant, revoke | Meta 1 → 7, meta 1, grant 4, stamp 5 → 5 | 38.7, 10.1 | 43.3, 12.8 |
| Add, remove member | Meta 1, stamp 6 → 7, meta 1, membership 3, stamp 4 → 4 | 11.8, 9.4 | 11.8, 14.9 |
| Set posture | Meta 1, table EXCLUSIVE 4, stamp 5 → 9. Meta 10, entries 16–17, relabel 18 → 20. Meta 21 → 23 | 8.9, 42.3, 3.6 | 23.0 |
| Refresh | Lease 1 → 1. Entry for chunks 8 → 14. Publication entry 33, epoch 36 → 37. Lease release 38 → 38 | 5.8, 48.9, 13.4, 0.9 | 89.5 |
| Initial rebuild | Lease 1 → 1. Eight entries for chunks 7 → 13. Eight for publication 29 → 30. Four separate topology holds at 45, 49, 53, 56. Lease release 62 → 62 | 6.3, 17.7, 3.5 | 336.1 |
| Dirty rebuild | Lease 1 → 1. Entry for chunks 7 → 13. Eight entries for publication 31 → 32. Old gram, lexical and epoch deletes 34 → 39. Topology 47 → 50, 51 → 54, 55 → 57, 58 → 61. Lease release 64 → 64 | 2.3, 13.7, 5.4, 13.9 | 69.9 |

**EXECUTED** · In the keyed case the parent interval was 16.0 ms on PostgreSQL. The table EXCLUSIVE interval was 7.4 ms and the stamp update interval 7.0 ms in the initial posture transaction. The first rebuild's four topology intervals were 110.8, 169.2, 44.2 and 25.2 ms. The dirty rebuild's were 2.4, 7.5, 1.5 and 2.4 ms. Neither rebuild had a large trash backlog. Installing already-present extensions showed no ordinary mount-table locks. First touch of a second mount is challenged separately below.

**READ** · The following code paths give the meaning and scope of those observations.

- `serialized.serialize` takes `vfs_lock[1] FOR UPDATE`. `topology.py`, `trash.py` and `retention.py` call it before the body of each relevant transaction. A keyed miss can claim its request first.
- `writes.py` and `modes.py` use locking reads on single targets. `edges._endpoint_rows` locks both endpoints for edge creation. `acceptance.py` locks the entry and matching live body for acceptance after a separate read.
- `revision.py` serializes rights administration through `vfs_meta[1]`. `labels.open_relabel` takes `LOCK TABLE vfs_principal_revisions IN EXCLUSIVE MODE` before stamping everyone. Admin changes additionally queue behind the meta row. Creates, mkdir, moves and copies that prove new labels take the shared everyone stamp at the end. Ordinary existing-file edits only recheck the caller basis. Relabeling runs later in separately committed chunks.
- `maintenance.py` claims `vfs_index_state[1]` and checks the lease again at phase boundaries. `indexing._flip_flags` updates entries. `segments.repair_segment_drift` and `edges.repair_edge_drift` re-read affected entries FOR UPDATE before correcting stale mirrors.
- `replays.py` reads the head and pages first. On a miss it inserts a new head or updates an expired one, briefly applying a 1,000 ms PostgreSQL claim lock timeout, and writes answer pages before commit. Reclamation uses FOR UPDATE SKIP LOCKED on expired heads and then unreferenced pages.
- `engine._verify_or_provision` and `core.serialization_point` use a transaction advisory lock keyed by the qualified entry table during PostgreSQL first touch. A provisioned SQLite file uses its writer transaction.

## Proving the waiters

**EXECUTED** · [waits.py](waits.py) suspended a real storage call immediately after its designated statement. For every PostgreSQL wait, the observer required the expected backend in `pg_blocking_pids`, an ungranted `pg_locks` request from the rival and `pg_stat_activity.wait_event_type = 'Lock'` at the same sample. The rival had to remain unfinished. The test released the blocker and checked the outcomes. [waits.json](waits.json) gives the SQL prefixes and modes. [servers.json](servers.json) holds each PostgreSQL record's differences from 17.12 and the digest of the complete record. [check.py](check.py) reconstructs and checks every one.

**EXECUTED** · All 21 pairs below blocked as forced on **each** of PostgreSQL 15.20, 16.16, 17.12, 18.7 and 19.0. The holder column gives the point at which execution stopped. A waiter on a transaction id requested ShareLock on that id, including for uniqueness arbitration. PostgreSQL 17 used pgvector 0.8.0 and the other four used 0.8.7. The fixtures use small public files, a writable posture, an additional directory for unrelated controls and real index builds. These are deliberately scheduled dependencies. Their frequencies in traffic must be measured separately.

| Holder and point reached | Waiting operation | PostgreSQL wait target |
| --- | --- | --- |
| Create after parent increment | Sibling create's increment | Transaction id |
| Create after shared stamp | Posture's EXCLUSIVE table lock | Principal revisions relation |
| Create after inserting new entry | Same-name `if_absent` insert | Transaction id |
| New request key claimed | Second send, same key | Transaction id |
| Expired request key renewed | Second renewal, same key | Transaction id |
| Overwrite after guarded update | chmod on same file | Transaction id |
| Edit after locking target | Append to same file | Transaction id |
| Delete after topology lock | Delete in another directory | Transaction id |
| Grant after meta increment | Add member | Transaction id |
| Posture after EXCLUSIVE table lock | Create at final stamp, requesting RowShareLock | Principal revisions relation |
| Relabel after updating descendants | Overwrite in that region | Transaction id |
| mkedge after locking endpoints | Delete an endpoint | Transaction id |
| accept_body after locking entry and text | chmod on same entry | Transaction id |
| Refresh after claiming index state | Another refresh | Transaction id |
| Refresh after updating chunk flag | Overwrite same file | Transaction id |
| Refresh after updating encoded flag | Overwrite same file | Transaction id |
| Rebuild after updating encoded flag | Overwrite same file | Transaction id |
| Rebuild repairing missing path posting under FOR UPDATE | Overwrite same file | Transaction id |
| Rebuild repairing missing filesystem edge under FOR UPDATE | Overwrite same file | Transaction id |
| Rebuild retention after topology lock | Delete in another directory | Transaction id |
| Cold mount after acquiring transaction advisory lock | Another cold mount of the same schema | Advisory key |

**EXECUTED** · The posture case also showed two indirect edges. A named create under `/d` already held the parent increment while waiting to prove its label. A delete of `/d/b.txt` held the topology row and waited on the parent. A delete of `/e/x.txt` waited on that topology row. After release the new posture denied the create and both deletes completed. Per server, 20 transaction-id, two relation and one advisory waits made **23 wait edges**. Across the five servers that is **115**.

**EXECUTED** · Before starting each rival, the holder remained suspended while system, named and anonymous callers each ran read, ls, glob, grep and lexical search. All 315 calls per server, **1,575 of 1,575**, returned nonempty results before release. With the PostgreSQL posture table lock held, 15 of 15 additional edits on distinct existing files returned. Six unrelated creates per server returned during held parent, stamp, topology, admin, refresh-publication and lease cases. During an expired-key renewal the trash sweep issued both SKIP LOCKED statements and returned while the old uncommitted renewal still had a head. The duplicate name returned `vfs.exists`. The duplicate lease returned `vfs.conflict`. One duplicate key returned `vfs.conflict` on the 15.20 run, the other four succeeded. This does not isolate a version effect.

**EXECUTED** · SQLite ran the same 21 pairs with the holder paused immediately after its first writer BEGIN. In 21 of 21 the rival reached its BEGIN IMMEDIATE and remained incomplete while a third connection's zero-timeout BEGIN IMMEDIATE reported SQLITE_BUSY. All **315 of 315** read controls returned. This checks the writer slot, with no claim that the rival reached PostgreSQL's later row-level operation. The [load methodology](../load/method.md) separately instruments SQLite WAL lock attempts.

**INFERRED** · The counted controls show those readers could finish independently of the paused critical section. They cannot rule out short waits, CPU contention, checkpoint pressure or exhausted connections in service. A shared stamp by itself does not serialize ordinary creates. The parent can, the topology row does across directories, and the administrative and maintenance rows serialize their own classes. A posture change can extend the wait to operations that never touch the posture table.

## Reproduction

**EXECUTED** · The experiments used the checkout's built Rust extension and locked Python 3.13 environment with both database drivers. Run from the repository root. Use a disposable PostgreSQL database on a private server with vector and pgrowlocks installed, normal `PGHOST`, `PGPORT` and `PGUSER` environment variables, and permission to configure session logging. The synthetic sessions log statements with parameter logging disabled. Each test makes a unique schema and drops only that schema on exit. SQLite uses temporary files. Output directories must be separate from the checked-in evidence. Timeouts are experiment safety deadlines.

```bash
d=agents/2026-12-12-reference-scale/locks
# Existing evidence, about 3 s
timeout 6 uv run --no-sync python "$d/check.py" "$d"

# Fresh server and empty output directory, about 5 s
export LOCK_DB=locks
out=$(timeout 3 mktemp -d)
timeout 10 createdb "$LOCK_DB"
timeout 10 psql -v ON_ERROR_STOP=1 -d "$LOCK_DB" -c 'CREATE EXTENSION vector' -c 'CREATE EXTENSION pgrowlocks'
timeout 5 psql -d "$LOCK_DB" -Atc "SELECT current_setting('server_version'), extversion FROM pg_extension WHERE extname='vector'" > "$out/versions"

# Approximate seconds 75, 30, 90, 90, 90, 180, 200, 210 and 3
timeout 150 uv run --no-sync python "$d/inventory.py" "$out"
timeout 60 uv run --no-sync python "$d/inventory.py" "$out" --timings
timeout 180 uv run --no-sync python "$d/waits.py" "$out"
timeout 180 uv run --no-sync python "$d/cost.py" "$out" --timings
timeout 180 uv run --no-sync python "$d/cost.py" "$out" --timings --guarded
timeout 360 uv run --no-sync python "$d/batches.py" "$out" 10000
timeout 400 uv run --no-sync python "$d/overlap.py" "$out" 10000 4096
timeout 420 uv run --no-sync python "$d/late.py" "$out" 10000
timeout 6 uv run --no-sync python "$d/check.py" "$out"
```

**EXECUTED** · For each additional server, prepare the database as above, direct `PGHOST` and `PGPORT` to that server and repeat the version query into its own directory. Run `timeout 180 uv run --no-sync python "$d/waits.py" "$other" --postgres-only` for each. To validate all five and produce the compact matrix, run `timeout 6 uv run --no-sync python "$d/check.py" "$out" "$v15" "$v16" "$out" "$v18" "$v19"` with the directories of the four additional runs supplied as variables. The primary output directory is the 17.12 run. No assertion depends on elapsed time.

**INFERRED** · The practical target is to keep the final shared stamp proof, shorten the work under the parent, and account explicitly for the topology and SQLite writer queues. A single PostgreSQL database cannot guarantee independent progress for all writers with this protocol.
