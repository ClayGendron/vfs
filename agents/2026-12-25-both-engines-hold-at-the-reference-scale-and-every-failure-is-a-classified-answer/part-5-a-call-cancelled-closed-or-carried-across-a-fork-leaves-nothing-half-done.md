# A call cancelled, closed or carried across a fork leaves nothing half done

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-5-spec-review.md) is answered in the text. Nothing is built. It is part 5 of [the plan](plan.md), and it belongs to spec 9 of [the ten](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves story K7 of [the roadmap](../../context/standards/roadmap.md), the storage seam as the kernel. Its sources are [cancelled calls](../2026-11-21-a-cancelled-call-is-whole-on-every-path/spec.md), [the kernel store's commit](../2026-12-03-a-kernel-store-commit-whose-connection-drops-is-not-retried-blindly/spec.md), [the fork](../2026-12-22-a-file-system-carried-across-a-fork-is-refused-and-never-hangs/spec.md), [the close test](../2026-12-24-the-close-out-of-budget-test-holds-on-a-slow-postgres-leg/spec.md), [the kernel store's side files](../2026-12-04-the-kernel-stores-close-test-left-side-files-once-in-a-full-run/spec.md), [the pass that splits text](../2026-12-24-the-pass-splits-text-outside-sqlites-writer-transaction/spec.md), and the held event loop of `upsert_rows`, which the page of the ten records and no spec holds. It rests on part 2, and part 3 rests on it.

EXECUTED marks a fact shown by a probe that is named beside it. READ marks a fact read at `path:line` at `0b0dbfda`. INFERRED marks a conclusion that was not run. Files named with no folder are under `src/vfs/storage/backends/database/`.

## The outcome wanted

A program may give up on a call, close a file system, or fork, at any moment. What it finds afterwards is whole.

- **A cancelled index run leaves no lease.** The next `rebuild()` runs at once, wherever the first was cut.
- **A caller with two cancellers is told by both.** It is raised the first cancellation when its call has ended, and the second at its next `await`, but for the cases that decision 1 names.
- **A caller cancelled in a queue is back at once.** It does not wait for a connection it will not use.
- **A kernel record whose commit is in doubt is said to be in doubt.** `KernelStoreUnavailable` carries `vfs.unavailable.in_doubt`, its flag is false, and nothing is sent a second time blindly.
- **A flush of the kernel store holds the event loop for few calls, and never waits for a worker while it holds a writer.**
- **A file system opened before a fork is refused in the child.** Each call answers one error and does not hang, and the parent's connections are not touched.
- **An index pass no longer holds a writer while it splits text.** On SQLite a write that arrives while a slice splits is answered before that split ends.

It is seen by the tests below, which count connections, leases, rows and statements.

## Builds on

- **Part 2, specified and not built.** Its rule is that `classified` takes `retryable: bool | None = None`, that a closed file system passes `False`, and that the line follows the flag. A forked storage answers a transient kind with a false flag, so it needs that rule. Part 2 also sets the kinds of refusals in `src/vfs/kernel_store/store.py`, and changes no name there.
- **Part 3, which lands after this part.** It runs a lost connection once more in `with_retry`. That is safe only where each commit under `with_retry` is guarded, and decision 9 guards the last one.
- **The guarded commit**, `commits.py`, built. It raises `CommitInDoubt` when an engine did not say whether a commit landed.
- **The attempt out of reach**, `attempts.py`, built. On SQLite an attempt runs in a task that a cancellation does not enter, and a cancelled one is marked and refused its next statement.
- **The seams**, `seams.py`, built. Each is a named point where a test can hold or cut a call.
- **Part 8 decides one lock order**: ascending path, in `"C"` order. Decision 15 follows it. Neither part waits on the other.
- **Part 6 moves `gather_settled`** from `src/vfs/listing.py` to `src/vfs/gathering.py`. Decision 4 edits its body and leaves its name and argument. Whichever lands second merges the first.
- **Part 9 of [the search plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md)** owns how a body is decoded in the pass.

## Terms

- **Attempt**: one run of a call's transaction. A retry is another attempt.
- **Lease**: the row of `vfs_index_state` that names the one index run allowed. A lease that is not renewed frees itself after its time to live, the **TTL**.
- **Doubt**: a commit was sent and the connection was lost before the engine's reply, so whether it landed is unknown.
- **Slice**: at most 256 entries of an index pass, cut also by bytes and by the time their parses take.
- **Split**: the work of cutting a slice's bodies into chunks and reading their links. It is processor work and sends no statement.
- **Written behind**: put in the kernel store's buffer and written later by its one task. A **flush** is one transaction of that task, at most 1,024 rows.
- **Keyed kind**: a sort of row written behind whose rows have a key, so that writing one twice leaves one row.
- **Side files**: `-wal` and `-shm`, which SQLite keeps beside a database in its write-ahead mode and removes at the last close.

## What the code does today

**Cancellation.** `_wait_out` (`attempts.py:239-260`) keeps one cancellation for each message, raises one, and hangs the others behind it as `__context__`. A caller that swallows the first never sees a second. EXECUTED on Python 3.11 and 3.13, [two cancellers](probes/part-5/outputs/what_two_cancellers_each_see_output.md): a plain `await` raises both, and today's wait raises one. With a time limit inside a scope, today's wait loses the `TimeoutError`. Under a cancelled scope one wait of 1,000 turns of the loop took 1,001 cancellations.

**A queue.** EXECUTED, [the queued call](probes/part-5/outputs/what_a_cancelled_pass_and_a_queued_call_leave_output.md): on SQLite a caller cancelled in the pool's queue is not back while another call holds the connection. On asyncpg and psycopg it is.

**Several storages at once.** EXECUTED, [a cancelled `tree`](probes/part-5/outputs/what_a_cancelled_tree_raises_output.md): a `tree` over two mounts, cancelled with a message, raised a `CancelledError` without the message in 2 of 12 runs. `gather_settled` (`src/vfs/listing.py:93-113`) awaits `asyncio.gather`, which raises an error of its own making.

**The lease.** `rebuild` and `refresh` claim it before they enter `_held_index_lease` (`maintenance.py:169-173`, `213-217`), and the release at the end is an ordinary call (`maintenance.py:340-347`). EXECUTED, the same probe as the queue: a run cut after the claim's commit, or before the release's commit, leaves the lease held. The next rebuild answers `vfs.conflict`. It is so on aiosqlite, asyncpg and psycopg. Every other cut that was tried leaves it free. A claim that landed and lost its reply leaves the lease too, with no cancellation. EXECUTED, [the claim in doubt](probes/part-5/after-review/what_a_claim_in_doubt_leaves_output.md): `rebuild` and `refresh` answer `vfs.unavailable.in_doubt`, and the next run answers `vfs.conflict`, on the three drivers. READ: such a claim answers and does not raise, since `_mutate` catches the doubt (`backend.py:2536`).

**The kernel store's commit.** `_transact` commits bare (`src/vfs/kernel_store/store.py:813`). EXECUTED, [a store commit in doubt](probes/part-5/outputs/what_a_store_commit_in_doubt_does_today_output.md): a commit that landed and lost its reply answers `vfs.unavailable.backend` with a true flag, so the caller is told to send it again. On SQLite one lost with a retryable code is run twice and adds two rows. `record_after` says the record "was not written" while its row stands. A flush in doubt is sent again whole, and three rows with no key became six.

**A flush's compile.** EXECUTED, [the upsert](probes/part-5/outputs/what_an_upsert_compiled_on_a_worker_writes_output.md): `upsert_rows` makes about 506,000 Python calls on the event loop's thread for 1,024 rows on SQLite, and about 714,000 on Postgres, almost all to compile one statement. READ: `write_stamps` (`src/vfs/kernel_store/stamps.py:164`) is the only caller that sends many rows, and it does not read the count that comes back. The others send one row, or the few open losses of the call log (`src/vfs/kernel_store/calls.py:102-116`).

**A fork.** The source ran SQLite and saw a hang. EXECUTED on Postgres, [a forked worker](probes/part-5/outputs/what_a_worker_forked_after_a_call_gets_on_postgres_output.md): with asyncpg the child's first call raises a raw `RuntimeError`. With psycopg the child is served, over the parent's own socket. In both, the parent's next read then fails, because its connection was spoiled.

**A slice.** `chunk_dirty` (`indexing.py:348-496`) reads, splits and writes in one transaction. SQLite's writer is held for all three. EXECUTED, [the slice](probes/part-5/outputs/what_a_change_between_a_slices_read_and_write_leaves_output.md): a write begun in slice 1 of 10 was answered at slice 10. On Postgres a change lands between the read and the write, and the slice goes on with what it read. After an edit the old chunk and the old link stand until the next pass. After a delete the next pass leaves both standing. After a purge, chunk rows stand for an entry that is gone. After a move of its folder, a file loses its relative link and is stamped as done.

**Two close tests.** Decisions 18 and 19 give their causes.

## The problem

A lease left behind refuses every index run for one TTL, and a partial pass is due each 15 minutes. A record written twice, or said to be missing when it stands, makes the kernel's records untrue. A worker forked late spoils its parent, which is how a web server with several workers fails at its start. And at the reference deployment the partial passes alone visit about a million files a day, each inside SQLite's one writer while its text is split. A write must never wait for a parse.

On Postgres the harm of a slice is wrong rows and not a wait. A grep or a search then finds text that nobody can read any more.

## Decisions

### Cancellation

### 1. A second cancellation is delivered at the caller's next `await`

Decided 2026-12-25 by the plan. A plain `await` raises both, and this is the nearest a wait that must end first can come.

- **Which is raised at once does not change.** It is the first that carries a message, or the first of all when none does. It is the same object, and nothing is hung behind it as `__context__`.
- **Which is owed** is the first other cancellation whose arguments differ from those of the raised one. A cancellation with no message counts as another each time, since two cannot be told apart.
- **How it is delivered.** At the raise, the wait notes `caller.cancelling()` as `count` and schedules a function with `loop.call_soon`. The function does nothing if the caller is done, or if `caller.cancelling()` is now below `count`. Otherwise it calls `caller.uncancel()` and then `caller.cancel(*later.args)`.
- **Why the count is compared.** A time limit or a task group takes its request back with `uncancel()` when it has been served. A cancellation delivered after that would be spurious. The `uncancel()` before the `cancel()` keeps the count as it was, so `asyncio.timeout` still recognises its own.
- **A third is dropped**, as asyncio folds the cancellations that reach a task before it runs.

EXECUTED, the two cancellers' probe: over twelve cases this rule was never worse than today's, and it gave the second cancellation and the lost `TimeoutError` back. In three cases neither rule is as good as a plain `await`. There a scope is cancelled first, and a canceller outside it second, in the same wait. The scope lets the error pass, so the outer canceller is served at once and not at the next `await`, and the code between the scope and the outer canceller is not reached. No cancellation is lost.

**One case is left as it is today.** On Python 3.11 and 3.12 a task group that is cancelled by its own child takes its request back. A second canceller outside the group, in the same wait, is then not told: the group's `uncancel()` takes the count below `count`, and the delivery does nothing. EXECUTED, [the limit around a group](probes/part-5/after-review/what_a_limit_around_a_failed_task_group_sees_output.md), on 3.11.18, 3.12.3 and 3.13.18: a time limit around the group is not raised on the first two, in either order, by this rule or by today's wait, and a plain cancel is lost the same way. From 3.13 the group passes the second on, and both are told. The count cannot tell a request that was served from one that is still owed, and a looser comparison would cancel a caller whose canceller had been served. A wrong delivery is worse than a missed one.

### 2. The wait takes a scope's cancellation once

After the first cancellation the wait goes on inside `anyio.CancelScope(shield=True)`. A cancelled scope of anyio cancels its task again at every turn of the loop, and a shield stops that. Asyncio's own `Task.cancel` still enters, so a second canceller is still seen. EXECUTED, same probe: 1,001 cancellations become 1. `anyio>=4.16` is a dependency already (`pyproject.toml:98`).

### 3. One function holds the wait

The rule of decisions 1 and 2 is needed twice: by an attempt, and by a gathering of calls. It goes in a new module, `src/vfs/cancellation.py`, which imports asyncio and anyio alone:

```python
async def wait_out(
    tasks: Collection[asyncio.Future[Any]], on_cancel: Callable[[asyncio.CancelledError], None]
) -> asyncio.CancelledError | None:
    """Wait until every task is done, through each cancellation of the caller; the one to raise, or None."""
```

It calls `on_cancel` at each cancellation it takes, and it has scheduled the delivery of decision 1 when it returns. `tasks` is not empty. `_wait_out` in `attempts.py` keeps its name and arguments, calls `wait_out` with a function that marks the attempt, reads what the dropped task raised, and raises what it was given. `run_out_of_reach` and `run_to_its_end` both go through it, so both follow the rule.

### 4. A call over several storages raises its caller's own cancellation

`gather_settled` makes a task of each call and awaits `wait_out`. `on_cancel` cancels each task with the arguments of the cancellation. When `wait_out` returns a cancellation, the function reads what each task raised, so that none is reported as never retrieved, and raises it. When it returns none, the answers and faults are judged as today: a cancellation that a call raised by itself is raised, then the faults, alone or as a group. With no calls it returns an empty list, as today.

This corrects the source, which says that `tree` makes the error. READ: no `CancelledError` is made in `base.py` or `listing.py` today. The error is made by `asyncio.gather`, and every verb over several storages shares it. EXECUTED, the cancelled `tree`'s probe: with this function in place every run raised the caller's own.

### 5. A wait in a queue ends at the cancellation

Decided 2026-12-25 by the plan. A checkout that has begun runs to its end as today, since cutting it costs the connection.

- **The pool's queue.** A new module, `queues.py`, holds `LeavableQueuePool(AsyncAdaptedQueuePool)`. Its `_queue_class` is a subclass of SQLAlchemy's `AsyncAdaptedQueue` whose blocking `get` runs under `ended_with_the_caller(task.cancel)`, where `task` is the current one. The block is only the queue's `get`, so a cancellation that comes while the attempt waits cannot land in a checkout.
- **An attempt already marked is refused before the block.** The blocking `get` calls `refuse_a_marked_attempt()` before it enters it. `ended_with_the_caller` calls `cancel` at once for a marked attempt, and a `get` that finds a connection does not suspend, so the cancel would land in the checkout. EXECUTED, [the marked attempt](probes/part-5/after-review/what_a_marked_attempt_does_to_the_pool_output.md): without the call the idle connection is invalidated and another is opened, and with it none is touched. Every storage session is refused before that already (`attempts.py`, `_at_first_use`), so the call covers a checkout made without a session.
- **Where it is used.** `EngineCore.__init__` passes it as `poolclass` when the profile has `attempts_out_of_reach`, the host gave neither `pool` nor `poolclass`, and the dialect's own choice, `dialect.get_dialect_pool_class(url)`, is `AsyncAdaptedQueuePool`. That is a SQLite file. A host that passes its own keeps today's wait.
- **The turn in memory.** `SerializedSession.__aenter__` (`oneconnection.py:46`) acquires its lock under the same `ended_with_the_caller`. A cancelled `Lock.acquire` holds nothing.
- **Postgres changes nothing.** Its attempts are not out of reach, and its queue already ends at the cancellation.

`_queue_class` is an underscored name of SQLAlchemy, at 2.0.52. Two tests pin it: one that the pool's queue is this class, and the behaviour itself. EXECUTED, the queue's probe: the caller is back while the connection is held, nothing stays checked out, and the next read is served.

### The lease

### 6. The claim is made inside the block that releases it

`_held_index_lease` takes the claim's arguments and makes the claim itself. It yields a small named tuple, `HeldLease(claimed: Maintenance, lost: asyncio.Event)`. `rebuild` and `refresh` return the refusal inside the block when `claimed` did not succeed, and no beat is started then.

- **The claim stays an ordinary attempt.** A cancelled caller waits for the attempt in hand and no longer.
- **When the claim raises anything, or answers `vfs.unavailable.in_doubt`, the release for this token runs through `run_to_its_end`,** and the error is then raised or the answer returned. Any other refused claim wrote nothing, and sends no release. `release_index_lease` names the token, so it frees only this run's lease, and it does nothing when the claim did not land or a rival holds it.

This departs from the plan's word "shielded claim" in one point. A shielded claim would make a cancelled caller wait through up to four tries of five seconds on a busy SQLite. A release by token gives the same end. EXECUTED, the lease's probe: with this shape the four cuts around the claim and the release leave the lease free on all three drivers. EXECUTED, the probe of the claim in doubt, with this shape: the lease is free, the next run runs, and a claim refused for a rival sends no release and leaves the rival's lease.

Two cases are left to the TTL: a release that cannot reach the database, and a claim whose commit the server completes only after the release has run.

### 7. The end of a run is one step that a cancellation does not enter

The `finally` cancels the beat and then runs one function through `run_to_its_end`. The function waits for the beat with `asyncio.wait({beat})`, reads the exception the beat ended with, and makes the release.

The `suppress(asyncio.CancelledError)` around `await beat` (`maintenance.py:344`) goes away. It could not tell the beat's cancellation from the caller's, so it swallowed the caller's. The beat still ends before the release, so no beat renews a released lease. A beat that ended with a defect does not stop the release: the function releases first and raises the defect after.

The TTL remains the guarantee for a process that dies.

### The kernel store's commit

### 8. The guarded commit serves both stores

`commits.commit` gains a keyword, `op: str = "mutate"`, which names its two seams: `{op}:before-commit` and `{op}:after-commit`. The kernel store passes `"kernel-store"`. The seam `kernel-store:before-commit` keeps its name and is now inside the guard, and `kernel-store:after-commit` is new. Two copies of the judgement of a doubt would part ways, so there is one.

### 9. A kernel commit in doubt raises `vfs.unavailable.in_doubt`, and is not run again

Decided 2026-12-25 by the plan. `_transact` commits through the guard. `CommitInDoubt` is no SQLAlchemy error, so `with_retry` does not run it again, and `_transact` names it in the `except` that makes a `KernelStoreUnavailable`. `classify_failure` already answers it as `in_doubt` with a false flag (`core.py:256-258`).

- **The commits of first touch and of the making of a store stay bare.** A second run finds what the first made.
- **A claim in doubt** is raised to its caller, which sends nothing. The claim may stand with no completion, as a claim whose process died does. This also removes the false `ClaimConflictError` seen on SQLite, where a claim met itself.
- **No caller of `commit` changes.** READ: sessions, claims, forks, turns and rewind each handle `KernelStoreUnavailable`. Part 2 decides what a tool call answers for a claim in doubt.

### 10. `record_after` says what it knows

For a doubt the warning has the kind `vfs.unavailable.in_doubt` and says: "the change is committed, and the kernel's record of it may or may not have been written: …". For any other failure it keeps today's kind and "was not written", since the record is then known to be missing. The severity stays a warning in both, because the change itself stands. The flag is false in both, as part 2 sets it.

### 11. A flush in doubt keeps its keyed rows and counts the others as lost

Decided 2026-12-25 by the plan. Ruling 13 of 2026-12-05 lets a log row in doubt be dropped and no history row, and history is never written behind.

- `FlushOutcome` gains `doubt: KernelStoreUnavailable | None`. `_flush` sets it when the failure's kind is `in_doubt`, before it asks `_can_clear`. A second try that ends in doubt sets it too.
- `_settle` parts the batch. Rows of a keyed kind go back to the head of the buffer, as a held flush's do, and the next flush sends them. Rows of a kind with no key are counted in `store.dropped`, logged with one `ERROR` for each kind, and their account is told `never_lands`.
- Outside a close, a flush in doubt waits for the next put, drain or destroy pass, as a held one does.
- At close there is no next flush. Every row of the batch is then dropped with the reason `close`, as for a held flush. `_flush_at_close` (`src/vfs/kernel_store/behind.py:517-539`) treats a doubt as it treats a held flush: it stops, and sends no last flush of the accounts, since that flush would count as lost rows that may stand.
- A drain that waits for one of the rows raises the doubt, as it does for a held flush today.

The four kinds of today, `calls`, `session_touch`, `stamps` and `stamp_trims`, all have a key, so no row of theirs is lost by this. The rule for a kind with no key is what a later kind meets.

### 12. `upsert_rows` compiles off the event loop

Withdrawn 2026-12-25: a hop to the offload pool inside a flush waits with the flush's transaction open, and on SQLite that transaction holds the file's one writer. The pool serves its queue in order and the whole process shares it, so the wait grows with what every other caller has queued. EXECUTED, [the one-row statements](probes/part-5/after-review/what_an_upsert_sent_one_row_at_a_time_writes_output.md): with one worker and 20 jobs queued, the flush ended after all 20, and a write of the mount waited behind it. Decision 20 takes its place, and `upsert_rows` does not change.

### The fork

### 13. A file system opened before a fork is refused in the child

Decided 2026-12-25 by the plan: the nine decisions of [the source](../2026-12-22-a-file-system-carried-across-a-fork-is-refused-and-never-hangs/spec.md) stand. They are restated here, so that this page is enough to build from.

1. `EngineCore._opened_in` is the id of the process that asked for the first session, and `None` before that. A session asked for in any other process is refused before anything is opened, awaited or locked. A core never used is served in whichever process uses it first.
2. The refusal is raised, and no new engine is made in the child. A new engine over a SQLite file that the parent holds open is unsafe, by SQLite's own advice on forks.
3. It is `StorageOpenedElsewhere(StorageClosed)` in `closing.py`. Its words are "the storage was opened before this process was forked; make the first call of the file system in the worker, after the fork". It is answered as `vfs.unavailable.backend` with a false flag. `StorageClosed.__init__` takes the words as an argument with today's as the default.
4. The check is one property, `EngineCore.opened_elsewhere`. It is asked at three places: in a wrapper that is the outermost around `session_factory` in `EngineCore.__init__`, at the head of `EngineHost.ensure_ready`, and at the head of `KernelStore._first_touch`, where it becomes `KernelStoreUnavailable`. The second and third stand before a lock that a task of the parent may have held at the fork. `KernelStore.warm_confirm` opens its connection with `connection()` on a session of `confirm.session_factory`, and no longer through `confirm.engine.connect()` (`src/vfs/kernel_store/store.py:358`), so that its core is marked as every other is.
5. A close in the child disposes nothing and waits for nothing. `EngineCore.close` returns. `EngineHost.close` shuts its gate and returns. `KernelStore.close` judges by its main core, which first touch has always used. In the child it waits for nothing in flight and disposes neither that core nor the confirm core. The connections belong to the parent, and closing one would end the parent's session.
6. Rows the child inherited in the store's buffer, and the rows of its refused calls, are lost. The two warnings that exist say so.
7. The rule is the same on both engines, on a file and in memory.
8. The process id is compared, and no fork hook is registered. `os.getpid()` is a read of the process.
9. The answer 126 of a program started in such a child stays as its own work left it.

The Postgres probe was not run when the source was written. It makes decision 1 stronger: under psycopg the child is served today, and the parent pays.

### The slice

### 14. A slice is three steps, and only the last is a writer

Decided 2026-12-25 by the plan, on both engines. `_chunk_slices` runs them in turn.

| Step | Where it runs | What it does |
|---|---|---|
| `read_slice` in `indexing.py` | `context.execute`, a transaction that is no writer and ends | The size read, the choice of ids and the read of the bodies, as today. It fills the `_ReadSlice` it is handed and answers `Maintenance`, since `context.execute` runs a function that answers an `Outcome` (`maintenance.py`, `_Runner`). Each run of it sets every field, so a retry leaves nothing of the run before. |
| `split_slice` in `indexing.py` | the offload pool, with no transaction open | Sets apart the rows beneath `/tmp` for a keeper, runs `_assess_and_split`, and works out where the cursor stands next. |
| `chunk_dirty`, which keeps its name | `context.execute_leased` under `lease_fenced`, as today | Writes what decision 15 allows. |

- `_ReadSlice` holds `rows`, `kept`, `candidates` and `short`, whether the size read found fewer than it asked for. `chunk_dirty` takes it with the `_ChunkWork` of the split, and no longer takes an executor or the grammar pool.
- **A read that finds nothing ends the pass.** No writer transaction is opened for it. Today a pass with nothing pending opens one that writes nothing, and so does a pass whose last read found exactly as many as it asked for (`indexing.py`, `cursor.done`).
- **A read that fails** ends the pass with its answer, as a failed slice does today.
- **`WorkerShortage`** answers `unavailable` with a true flag, as today, and nothing has been written.
- **A cancellation enters the split's `await` at once**, since no attempt is around it. The `finally` of `_chunk_pass` stops the grammar workers and waits for them, as today. `ended_with_the_caller(grammars.stop)` goes away here.
- **The cursor's `next_*` values** are set by the split and the write, and adopted only when the write has committed.
- **The seams.** `{verb}:before-chunk-split` stands between the read and the split, with no transaction open. `{verb}:before-chunk-flip` stands in the write, after its locking read.

### 15. The write step writes for the entries that still stand as they were read

- **It begins with one locking read** of the slice's entries: `locked_lookup(entry.c.id, …)` ordered by `entry.c.path`. A slice is at most one membership chunk, so it is one statement. The order is the one that part 8 gives to the locking reads of the topology verbs and to the parents of a write. EXECUTED on Postgres 16: the plan sorts by path under the lock step. On SQLite the read locks nothing, and the writer is held already. Where part 8 has landed, `locked_lookup` orders by its key, so the slice clears that order with `.order_by(None)` before it orders by `entry.c.path`, and it takes the default level, `FOR NO KEY UPDATE`, since it changes no key column.
- **Postgres may still stop a slice or a write with `40P01`.** The update of a batch's own files has no row order (`writes.py`, `_update_materials`), and a path can change while its lock is awaited. The code is in the retryable set (`dialects.py:431`), so `with_retry` runs that one again, and a slice keeps its split. Today's flips have no order either.
- **An entry stands** when its row is live and its version and path are those that were read. The path is compared because a move of a folder changes the path of each file below it and leaves the version alone (`writes.py:917`), and a relative link is resolved from the path.
- **For the entries that stand, and for no other, it does what the slice does today**: the flips, the clearing of `indexed_epoch`, the carried embeddings, the delete and insert of chunk rows, the links, and the stamps of the rows beneath `/tmp`. On a refresh it runs `reclaim_encoded` for those last rows, as today. A unique violation in the insert of chunk rows still raises `StaleSnapshot`. The flips keep the guard on version and on being live. An entry that does not stand is not written at all.
- **An entry that does not stand stays pending**, because its writer cleared `chunked` or its row is not live. A file whose folder moved keeps `chunked` false as well, since this slice did not turn it. The next pass takes each one.
- **`resplit` holds only the entries written**, so the embed step visits no other.
- **A retry of the write runs again from the locking read, with the split it has.** The function changes nothing it was handed.
- **Entry rows are taken before chunk and link rows**, as today, which is the order of a purge.

EXECUTED, the slice's probe, over a model of these steps: after an edit, a delete, a purge or a move in between, nothing of the old text is left, and the next pass is right. A moved file gets its link back.

The lock is held for the write alone. On Postgres an edit of a file of the slice waits for that long, as it waits for the flips today.

### 16. The turn given to a waiting writer goes away

`WRITER_TURN` (`maintenance.py:111`), the sleep that uses it, `_ChunkWork.slow` and `ChunkCursor.next_slow` are removed. They gave a writer 0.15 seconds after a slow slice. Every split now leaves the writer free for its whole length. `SLICE_SECONDS` stays: it bounds one split, so that a lost lease is seen and the cursor moves.

EXECUTED, the same probe, on SQLite with no such turn: a write begun in slice 1 was answered at slice 3, against slice 10 today.

### Two close tests

### 17. The connections were counted before anything was changed

Decided 2026-12-25 by the plan, for the test that found side files. EXECUTED, [the side files](probes/part-5/outputs/what_a_close_leaves_beside_a_sqlite_file_output.md): when `fs.close()` returned, no connection was open, in each of 60 runs. So a connection left open is not the cause.

Two plain SQLite connections on one file, closed one after another, left one file in 600 of 600 runs. Closed at the same moment they left `-shm` and `-wal` in 6 of 600, with no connection open. INFERRED: the connection that closes removes the log only if it can lock the file alone, and each of two sees the other. `AsyncVirtualFileSystem.close` closes the root storage and the kernel store at the same time (`src/vfs/base.py:1106`), and on SQLite they are two engines on one file.

The failure was not seen through `fs.close()`: with two driver closes let go together, 200 runs left one file each. So the cause is the likeliest one and not a proven one.

### 18. Engines on one SQLite file are disposed in turn

`EngineCore.close` disposes under an `asyncio.Lock` that the engines on one database file share in one event loop. The locks are held in `closing.py`, by loop and by the resolved path of `url.database`, weakly, so that a lock lives as long as a close that uses it.

- **Only the dispose is under the lock.** The wait for sessions in hand is before it.
- **A close cancelled while it waits its turn disposes at once, without the turn,** and is then raised its cancellation. A dispose that is skipped would leave a connection open, which is worse than a side file.
- **A database in memory and Postgres take no lock.** Neither has a side file.
- **Not covered**: two processes, two event loops, and a try that a close overtook and that ends its own connection later (`store.py:842`).

It is right whatever the cause of the one failure was, since the plain connections show that a pair of closes can leave the files.

### 19. The close test spends its budget on the stepped clock alone

The cause of the failure on a slow Postgres leg is in the test, and the store's record was true. `Deadline` reads a clock that the test steps, but `asyncio.wait` waits on the loop's own clock. The test gives a budget of three real seconds. When the first flush takes longer, the close cuts the writer short while that flush is in hand. The three waiting rows are dropped, the writer's row is ended, and a reader is told `lost`. EXECUTED, [the overtaken flush](probes/part-5/outputs/what_a_flush_the_close_overtakes_records_output.md): that is the failure of the CI run, on SQLite and on asyncpg.

- The test passes `close_timeout=600.0`, and its seam steps the clock past that. Only the stepped clock then ends the budget.
- The overtaken close is a behaviour of its own, and gets a test of its own.
- No code of the close changes.

### The wide upsert of a flush

This decision belongs to the commit of the kernel store's group.

### 20. A flush of stamps is one single-row statement, run by the driver for each row

Decided 2026-12-25, in place of decision 12. `KernelStore` gains:

```python
async def upsert_many(
    self, transaction: Transaction, table: Table, rows: Sequence[Mapping[str, object]],
    *, key: Sequence[str], update: Sequence[str],
) -> None:
```

- It sorts the rows by *key* and raises `ValueError` for a key given twice, before a statement is sent, as `upsert_rows` does. The two share one private helper, `_in_key_order(rows, key, op)`, where *op* is the name the error gives. No rows send no statement. Every row has the same fields.
- It sends one single-row `INSERT … ON CONFLICT (key) DO UPDATE` with the list of rows, so the driver's `executemany` runs it, as `insert_new_rows` does (`src/vfs/kernel_store/store.py:442`). The statement has one row's binds at any size, so nothing is cut.
- It returns nothing. The drivers of Postgres do not count the rows of an `executemany`. A caller that needs the count, `newest`, or an update of nothing keeps `upsert_rows`, whose docstring says that it is for few rows.
- `write_stamps` calls it. A flush and a rewind both reach it there.

Nothing wide is compiled, so nothing leaves the loop, and no transaction waits for a worker. It departs from the plan's word that `upsert_rows` compiles off the event loop, and keeps its end.

EXECUTED, the probe that decision 12 names, 1,024 rows of 23 fields, inserted and then updated: one statement each time, every row stored as sent, and about 8,500 Python calls on the loop's thread on SQLite, 7,900 on asyncpg and 26,500 on psycopg. Today's are about 506,000 and 714,000. A flush that began behind the same 20 queued jobs ended with none of them done. EXECUTED: four tests of `tests/kernel_store/test_stamps.py`, with `write_stamps` patched to a model of this, pass on SQLite, asyncpg and psycopg. One of them, two flushes that overlap, runs on the two Postgres drivers alone.

## Cost

| Added | Rides on | Arithmetic | Bound |
|---|---|---|---|
| One more transaction for a slice, the read that ends | an index visit | 11,000,000 visits a day in slices of at most 256 are about 43,000 transactions a day, and more where the bytes cut first | 256 entries, `CHUNK_SLICE_BYTES` and `SLICE_SECONDS`, as today |
| One locking read for a slice | an index visit | about 43,000 statements a day. EXECUTED: nine slices sent 56 statements and send 64 on asyncpg | one membership chunk |
| The bodies and the split of a slice, held through the write | an index visit | the same bytes as today, held once and not for each slice of the pass | about 6.1 times the slice's text, as the docstring states today |
| `os.getpid()` and one comparison | a session | no statement | |
| Two tasks and one wait | a call over several storages | `asyncio.gather` makes the same tasks today | |
| One run of a one-row upsert for each stamp, in one `executemany` | a flush | the same rows as today's one wide statement, and one statement compiled, whose compile is cached | `FLUSH_ROWS`, 1,024 rows; one row's binds |
| One release | a claim in doubt | one statement, only after a lost connection | |
| One lock for a dispose on a SQLite file | a close | no statement | the length of another dispose |

- **Per lock.** SQLite's writer is held for a slice's statements and never for its split. In a pass of ten slices a write waits for a part of one. No read waits on anything added here.
- **A flush** sends its statements and hops nowhere, so its writer is held for them alone.
- **A slice whose write fails for a rival** repeats the statements and not the split.

## Left as it is

- **The build of an epoch and of a delta** (`build_epoch`, `build_delta`) reads and compiles postings inside a writer transaction. It is another long hold of SQLite's writer. No source names it, and it needs its own design.
- **The cancellation of a call on Postgres** enters the call, as today. The rule of the attempt out of reach is SQLite's.
- **The TTL and the beat of the lease.**
- **The words of the store's other warnings**, and the second try a kind at a time for a row that can never land.
- **Five other close tests that open a gate after a number of turns of the loop** were read. None ends a budget on two clocks, so none changes.

## Tests

Each is written first and fails on the code of today, unless it says otherwise. None reads a clock. "Both engines" means `BOTH_ENGINES` of `tests/support/kernel_store.py` for the kernel store, and SQLite with `VFS_TEST_POSTGRES_URL` and the psycopg URL for a storage.

### Cancellation

1. `tests/test_cancellation.py`, new, over `wait_out` with plain futures:
   - `test_a_second_cancellation_is_raised_at_the_next_await[a then b]` and `[two with no message]`.
   - `test_a_limit_inside_a_cancelled_scope_still_raises_its_timeout`.
   - `test_a_canceller_that_took_its_request_back_is_not_followed_by_another`.
   - `test_the_callers_count_of_requests_is_unchanged`, by `cancelling()`.
   - `test_a_limit_around_a_failed_task_group_raises_its_timeout`, on Python 3.13 and later by a marker, in both orders. Today's wait passes the same case.
   - `test_a_cancelled_scope_wakes_the_wait_once`, which counts the calls of `on_cancel`.
2. `tests/storage/database/test_attempts.py`, class `TestACancelledCaller`. The four tests of what is behind the raised error (lines 228, 248, 257 and 261) now assert that nothing is behind it, and which cancellation the next `await` raises. The others stand.
3. `tests/storage/test_cancelled_call.py::TestACallerCancelledWhileItsAttemptWaitsForAConnection` is rewritten: `test_it_is_back_while_the_connection_is_still_held`. Nothing is checked out after, and the next call is served. A second test does the same in memory, `test_it_leaves_the_turn_of_a_database_in_memory`. A third, `test_a_pool_the_host_passed_keeps_its_own_wait`, holds today's behaviour and passes before.
4. `::test_the_pool_of_a_file_waits_in_a_queue_that_can_be_left`, in `tests/storage/database/test_queues.py`: it pins `_queue_class`. In the same file, `test_a_marked_attempt_costs_no_idle_connection`: a marked attempt that checks out with no session is refused, and the pool's `invalidate` event is counted 0 times.
5. `tests/test_listing.py::test_gather_settled_raises_the_cancellation_its_caller_was_cancelled_with`, over two held calls, let go in both orders. It asserts the message, that both calls ended, and that the second of two cancellations is raised at the next `await`.
6. The class `TestACallerCancelledOnPostgres` in `tests/storage/test_cancelled_call.py`, on asyncpg and psycopg: a `write` cut at each of its round trips changed nothing or landed whole, the next write lands, and no connection stays checked out. It may pass before. It closes a gap the page on cancellation states.
7. The same `write`, cut once through the synchronous face, and once under uvloop. The uvloop case is skipped by a marker where uvloop is not installed, and it is not a dependency today.

### The lease

8. `tests/storage/database/test_indexing.py::test_a_run_cut_at_its_claim_or_its_release_leaves_no_lease[rebuild|refresh]`, both engines, cut before and after the first commit and the last. `index_state.lease_holder` is null and the next run succeeds.
9. `::test_a_cancelled_run_is_raised_its_own_cancellation_while_its_beat_ends`: the caller is cancelled while the beat is awaited.
10. `::test_a_claim_that_failed_frees_no_rivals_lease`. It passes before. `::test_a_claim_in_doubt_leaves_no_lease[rebuild|refresh]`, both engines: the claim's commit lands and its reply is lost, staged at `mutate:after-commit`. The answer is `vfs.unavailable.in_doubt`, `lease_holder` is null and the next run succeeds.

### The kernel store

11. `tests/kernel_store/test_store.py::test_a_commit_in_doubt_is_said_to_be_and_is_run_once`, both engines, with and without a retryable code. It counts the rows, the runs of `fn`, the kind and the flag.
12. `::test_a_record_in_doubt_may_or_may_not_have_been_written`: the row stands, and the warning has the kind and the words.
13. `tests/mcp_servers/test_claim.py::test_a_claim_in_doubt_sends_nothing_and_is_no_conflict`.
14. `tests/kernel_store/test_behind.py::test_a_flush_in_doubt_sends_its_keyed_rows_again_and_counts_the_others_as_lost`, both engines, with one kind of each sort. Each keyed row stands once and no other row stands twice. `store.dropped` counts the rows with no key.
15. `::test_a_flush_in_doubt_at_close_drops_every_row_with_the_reason_close`. The flush carries rows of a kind with an account that owes: no flush follows the doubt, and the account's stored `rows_written` is not lowered.
16. `tests/kernel_store/test_stamps.py::test_a_wide_flush_of_stamps_compiles_one_row`, both engines: 1,024 stamps send one `INSERT`, whose text is that of a flush of one stamp. It is read at `before_cursor_execute`, which is given 1,024 sets of values. `tests/kernel_store/test_store.py::test_upsert_many_stores_each_row_and_refuses_a_key_given_twice`, both engines: new rows and taken keys are stored as sent, keys go in order, no rows send no statement, and a key given twice raises `ValueError` with nothing sent.
17. `tests/kernel_store/test_forks.py::test_a_making_whose_commit_raised_frees_its_row_by_name_and_life` (line 640) raises at `kernel-store:before-commit`, which is now inside the guard. It expects `in_doubt`.

### The fork

18. `tests/storage/database/test_opened_elsewhere.py`, new. The tests that fork run in a fresh interpreter, as `tests/programs/test_two_engines.py` does, with `signal.alarm` in the child to end a hang.
    - `test_a_child_forked_after_a_call_is_refused[file|memory|asyncpg|psycopg]`. A read and a write in the child each hold one error with a false flag. The child closes and ends with 0. The parent's next call is served.
    - `test_a_child_forked_before_the_first_call_serves`. It passes before.
    - `test_a_storage_opened_elsewhere_opens_no_connection`, on both engines, by `Connections` of `tests/support/kernel_store.py`.
    - `test_a_first_touch_held_at_the_fork_is_refused_and_not_waited_for`.
    - `test_a_close_elsewhere_disposes_nothing_and_leaves_a_session_in_hand`.
    - `test_a_start_elsewhere_is_refused`.
    - `test_a_store_warmed_before_the_fork_keeps_its_confirm_connection`: `warm_confirm` has run, and a close elsewhere leaves the confirm pool's one connection open.

### The slice

19. `tests/storage/database/test_chunk_slices.py`, new, both engines. Each holds the pass at `rebuild:before-chunk-split`:
    - `test_a_change_while_a_slice_splits_leaves_nothing_of_the_old_text[edit|delete|restore|purge|move of its folder]`. It reads the chunk rows, the links and the flags after the pass, and again after the next one.
    - `test_a_write_is_answered_while_a_slice_splits`. On SQLite it fails today.
    - `test_a_retried_write_keeps_its_split`: `_assess_and_split` is counted once over two tries.
    - `test_a_lease_taken_while_a_slice_splits_writes_nothing`.
    - `test_a_pass_with_nothing_pending_opens_no_writer_transaction`.
    - `test_a_slice_locks_its_entries_in_path_order`, Postgres, by the statement sent.
20. `test_grammar_pass.py`: `test_an_ordinary_slice_gives_no_turn` and the helper `_turns` go away. `test_a_slow_slice_is_cut_and_its_rest_carried` and `test_an_empty_slice_never_happens` lose their counts of turns.
21. `test_indexing.py`, `test_refresh.py`, `test_races.py` and `test_offload.py`: tests that replace `chunk_dirty` take its new arguments, and a test that counts slices loses the empty one where its pass has one. The nodes read are `test_indexing.py` 416, 432, 1703, 1802, 1824, 1884 and 2092, `test_refresh.py` 669, 830 and 1068, and `test_races.py` 1565 and 2024. What each asserts of a store's rows does not change.

### The closes

22. `tests/test_call_log_losses.py::test_a_close_out_of_budget_reads_lost_or_unknown_and_never_complete`: the same name, with the budget of decision 19 and the same assertions. It passes before on a fast machine.
23. `::test_a_close_that_overtakes_its_flush_reads_lost`, both engines. The flush is held until the close has cut the writer short. One loss of 3 rows with the reason `close` stands, and a reader is told `lost`. It passes before, and it pins what the CI run saw.
24. `tests/storage/database/test_closing.py::test_two_engines_on_one_file_are_disposed_in_turn`: the dispose is spied on, and the two never overlap. `::test_a_close_cancelled_in_its_turn_disposes_all_the_same`. `test_close_leaves_one_file_and_no_side_file` stands.

The rows of `context/standards/mutant-ledger.md` that name `WRITER_TURN`, the slice's statements or the chain of cancellations are amended in the same change.

## Scope

In, in one pull request, one commit for each group of decisions, in the order above:

- `src/vfs/cancellation.py`, new. `tests/lint/test_code_shape.py`: `LAYERS` gains `vfs.cancellation` on the rung of `vfs.deadline`, and `IMPORTS_NO_VFS_MODULE` gains it. `src/vfs/listing.py`, `gather_settled` alone, or `src/vfs/gathering.py` if part 6 has landed.
- `attempts.py`, `queues.py` (new), `oneconnection.py`, `closing.py`, `commits.py`.
- `core.py`: the constructor, `opened_elsewhere` and `close`. `with_retry` and `classify_failure` are part 3's and are not edited.
- `engine.py`: the head of `ensure_ready` and of `close`.
- `maintenance.py`: `rebuild`, `refresh`, `_held_index_lease`, `_chunk_pass` and `_chunk_slices`. `indexing.py`: the slice.
- `src/vfs/kernel_store/store.py`: `_transact`, `record_after`, `upsert_many` (new), `_in_key_order` (new) and its use in `upsert_rows`, `_flush`, `warm_confirm`, the head of `_first_touch`, and `close`. `src/vfs/kernel_store/behind.py`: `FlushOutcome`, `_settle` and `_flush_at_close`. `src/vfs/kernel_store/stamps.py`: the last statement of `write_stamps`.
- The tests and pages named here.

Out:

- A second attempt for a lost connection: part 3.
- How a body is decoded: part 9 of the search plan.
- A bounded wait for a slow mount: part 7. The lock order of the other verbs: part 8.
- A long hold by the epoch and delta builds: a spec of its own, after 0.1.0.
- A new file system made in a child over a SQLite file that the parent used. The rule cannot see it, and the page warns of it.
- The shell's engine, the engine of programs, and `Session.fork`, which have rules of their own.

## What the docs must say

- `documentation/maintainers/cancellation.md`. "How an attempt runs out of reach": the second cancellation is delivered at the caller's next `await`, with two exceptions. When a scope is cancelled before a canceller outside it, in the same wait, the outer canceller is served at once and the code between the two is not reached. On Python 3.11 and 3.12, a canceller outside a task group whose own child failed in the same wait is not told. What that section says today of the others behind the error as its `__context__`, and of what an `except` block does to them, goes away. "What it costs": the two paragraphs on the queue and on 135,379 cancellations are replaced. "Not covered": Postgres is now tested.
- `documentation/maintainers/kernel-store.md`. The commit in doubt, the two warnings of `record_after`, a row for a doubt in the table of a flush, and a row for `upsert_many` in the table of statements for many rows, with the word "few" in the row of `upsert_rows`.
- `documentation/how-to/take-vfs-to-production.md:300`: a worker forked too late is refused, what the answer says, and that a new file system over the same SQLite file is not safe there either.
- `documentation/reference/python-api/storage.md`, "Closing a Storage and Starting It Again": a storage opened before a fork is refused in the child, and starting it again there does not help.
- `documentation/reference/call-log.md:118`: `never_lands` also covers a row with no key whose commit was in doubt.
- The docstring of `run_out_of_reach` and the module docstring of `attempts.py` say the same of the second cancellation, with both exceptions, and no longer speak of `__context__`. The docstring of `wait_out` says it too.
- The docstrings of `commits.commit`, `chunk_dirty`, `_held_index_lease`, `KernelStore.commit`, `record_after`, `warm_confirm`, `upsert_rows` and `write_stamps`.
- The docstring of `src/vfs/offload.py`: "A forked child may write" becomes "A forked child may write through a file system that was first used after the fork".

## Earlier decisions this reverses

- **The cancellations behind the one raised are its `__context__`.** `attempts.py` states it and four tests hold it. Decision 1 replaces it, because a chain that no canceller reads serves nobody.
- **A caller in the pool's queue waits for a connection.** The page on cancellation says a shorter wait "is not built", and a test pins it. Decision 5 builds it.
- **A slice is one transaction.** The docstring of `chunk_dirty` states it. Decision 14 replaces it.
- **A slow slice gives a writer a turn.** Decision 16 removes it.

## Not checked

- No test was written, and no file of the suite was run. The probes run models of decisions 1, 2, 4 to 7, 14, 15 and 20, patched over the tree. Decisions 9 to 11, 13 and 18 were not modelled. Four tests of the suite were run, against the model of decision 20.
- The failure of the side files was not reproduced through `fs.close()`. Its cause is inferred.
- Postgres was run at 16 alone. Python was run at 3.13, and at 3.11 and 3.12 for the cancellers alone. 3.14 and 3.15 were not run. uvloop is not installed here.
- What 1,024 runs of a one-row upsert cost the Postgres server, beside one statement of 1,024 rows, was not measured. Nor was the number of round trips each driver makes of them.
- A claim that the server commits after its release has run was not staged.
- The locking read of a slice was not run beside a batch that part 8 has ordered, since part 8 is not built.
- SQLite's advice on forks is stated from general knowledge, as in the source.

## Choices to confirm

1. **Whether the claim of the lease is shielded.** Options: shield it, or release by token when it raises or is in doubt. Side taken: release by token. A cancelled caller then never waits for a busy writer. It departs from a word of the plan.
2. **Whether the path is part of the guard.** The plan names version and being live. Side taken: the path too, because a moved folder otherwise loses links for good, as the probe shows.
3. **Whether `record_after` softens its words for every failure.** Side taken: for a doubt alone. A known failure keeps "was not written".
4. **Whether engines on one file are disposed in turn on an inferred cause.** Options: build it, or leave the test and wait for a second failure. Side taken: build it. It costs one lock at a close and is one function to remove.
5. **How a wide flush leaves the event loop free.** Options: one single-row statement run by the driver, or a wide statement compiled on a worker before the transaction begins. Side taken: the single-row statement. The other needs each kind to give its rows before the flush opens, which is the larger change. It departs from a word of the plan.
6. **The reason a keyless row in doubt is counted under.** Options: `never_lands`, or a sixth reason. Side taken: `never_lands`, which changes no table and no reader. No kind of today meets it.
7. **Whether the builds of an epoch and a delta join this part.** Side taken: no. They hold SQLite's writer long too, but no source or plan names them.
8. **The refusal after a fork is in 0.1.0**, as the plan takes it.

## One line

A call that is cancelled, closed or forked away leaves no lease, no lock and no record written twice, each says plainly when it does not know, and a slice of text is split with no transaction open.
