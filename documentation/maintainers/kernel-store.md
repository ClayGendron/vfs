# The Kernel's Store

This page says where the kernel keeps its own records, how the code reaches them, and why. It is for people who change VFS, and above all for a change that adds a record.

## What it is

A record is a row the kernel keeps about calls: a [session](../reference/glossary.md#session), a [turn](../reference/glossary.md#turn), a [job](../reference/glossary.md#job), what a session saw. A record is not an [entry](../reference/glossary.md#entry). It has no path, it adds no kind, and no verb reads, lists, greps or searches it. The `/.vfs` view does not show it.

The kernel's store is the one object, for each file system, through which every record is read and written. In code it is `KernelStore`, in `src/vfs/kernel_store/store.py`. The kernel builds it in its constructor, with no I/O, and keeps it at `fs._kernel_store`.

**There is one store for each file system, because the store belongs to the kernel and not to a storage.** A storage only names where the records go. It writes no record and no statement for them. A third-party storage need provide nothing, and a mount that is not the root carries no machinery nothing calls.

**The store is private.** No public method returns it, and a session, a policy or a tool holds nothing that reaches it. It judges no rights and is handed no authority, because every call on it is the kernel's own. Which caller may see a record is decided by the code that owns the record. A test keeps a session from reaching the store, as one keeps it from reaching a mount.

## Where the records live

The root storage names a place through `record_place`, a `RecordPlace` of a URL, a label, the engine arguments, a schema and whether it is durable. The kernel asks once, in its constructor. A storage with no such attribute, or one that returns `None`, gets a place in memory.

| The root storage | Where the records are |
|---|---|
| A SQLite file | The mount's own file, in tables of their own, on an engine of the store's own |
| Postgres | The mount's own database and schema, on a pool of the store's own of the mount's size |
| In memory | A second database in memory, with its own connection and its own turn lock |
| No `record_place`, or `None` | A second database in memory |

Every kernel table's name begins with one of `KERNEL_TABLE_PREFIXES`: `vfs_kernel_`, `vfs_session`, `vfs_job`, `vfs_call` or `vfs_audience`. **No mount table's name does, but one.** The exception is `vfs_session_changes`, the record of what sessions changed on a mount, which "A session's changes on a mount" describes. Its name is the constant `MOUNT_SESSION_TABLE`, and no kernel table may take it. Two tests in `tests/models/test_kernel_rows.py` hold this: one for the kernel's tables, and one that lets a mount have that one name and no other. The store never reads or writes a mount's table, and a storage never reads or writes a kernel table.

**A store transaction is never a mount's transaction and never rides a mount's connection.** The store builds its engine on the same `EngineCore` a mount's engine host is built on, in `storage/backends/database/core.py`, with the vector extension left out. So on SQLite its attempts run out of a cancelled caller's reach, its failed cursors close, its database in memory takes turns, and its close leaves no side file, by the code that already does each for a mount.

**On SQLite the store shares the file's one writer with the mount.** A store write waits behind a mount's write, and a mount's write behind a store write, each for a commit's length. Behind a batch on the mount, a store write waits its four tries of five seconds and then fails as unavailable. A read of the mount never waits on the store, because WAL serves a reader beside the writer. This price was ruled acceptable because SQLite serves demos and local applications, and a load that holds its writer for longer than about 20 seconds belongs on Postgres.

**On Postgres every store transaction runs at READ COMMITTED,** whatever the role, the database or the server defaults to. A counter must read what a rival committed while it waited for the rival's row lock. Without the pin, and with a default of REPEATABLE READ, two stores taking numbers were refused `40001`.

A file system whose records are in memory, and which holds a mount whose storage names a durable place, logs one `WARNING` under `vfs.kernel_store` at the first record it writes while such a mount is held. That is the one shape where the files outlive the process and the records do not.

## First touch

The tables are made at the store's first use, not when it is built, so a file system that keeps no record makes no table and opens no connection. `KernelStore.ensure_ready` runs it, and `query` and `commit` run it when it is needed.

First touch sends the file settings, then opens one writer transaction at a serialization point: `BEGIN IMMEDIATE` on SQLite, and on Postgres an advisory lock on a key made from the meta table's qualified name, which is not the mount's key. It makes the tables when the meta table is missing, reads the meta row, and writes one under a savepoint when there is none, so a rival's is harmless. A first touch that fails is not remembered, and the next call tries again.

The meta table `vfs_kernel_meta` holds one row, with `KERNEL_FORMAT_VERSION`. A change that adds or changes a kernel table adds one to that constant, in `src/vfs/models/kernel_rows.py`. Nothing migrates a table and nothing drops one. A store of another format is refused with `vfs.unavailable.schema`, and the file verbs go on. The refusal names the tables to drop, in the order they are to be dropped, and never a prefix: an application's own table can take a prefix, and a person told to drop by prefix would drop it too.

On Postgres, first touch needs `CREATE` on the schema once. A refusal for want of a privilege, SQLSTATE `42501`, is `vfs.unavailable` and not retryable, and never the `vfs.internal` the core's classifier would give it. It names the grant and each table.

## The two transactions

```python
await store.query(fn)
await store.commit(fn)
```

`fn` takes a `Transaction`, which is SQLAlchemy's `AsyncSession` under the one name the store gives it. In VFS a session is something else, so the store's code never calls this object a session.

- `query` reads. On SQLite it begins with a plain `BEGIN`, so it is no writer. Its `fn` writes nothing: a SQLite transaction that reads and then writes is refused whenever another connection committed in between.
- `commit` opens a writer transaction, `BEGIN IMMEDIATE` on SQLite, and commits when `fn` returns. An exception from `fn` rolls back and is raised as it is.
- Each runs `fn` under the core's retry, so `fn` runs again from its first statement when the engine asks. It waits as a mount's write does: four tries, and on SQLite five seconds a try.
- A store failure is one exception, `KernelStoreUnavailable`, whose `error` is a classified `ResultError`. Retries that run out are `vfs.unavailable` and retryable, not the `vfs.conflict` a mount's write answers, because no precondition of a caller's is stale.

Several functions can share one `commit`: `fn` hands its transaction to each. `transaction.info` is a dictionary that begins empty and ends with the transaction, and a retry starts with an empty one.

There is one more read, `query_once`. It is a `query` in one try, under a deadline, on connections the store keeps for it alone. Only the confirm of a change through a session uses it, and "A session's changes on a mount" says why it has no retry.

## A record that goes with a change

A record that goes with a change is written in a transaction of the store's own, never inside the mount's. The change may be on a mount that is not the root, and a storage commits inside its own method, so a promise of one transaction could not hold for every mount. There are two forms, and code that writes a record beside a change says which it uses.

**Record after.** The storage commits the change. Then `record_after(fn)` commits the record.

| The process dies, or the call is cancelled | What is left |
|---|---|
| before the change commits | nothing |
| after the change commits and before the record commits | the change, and no record |
| after the record commits | both |

A record exists only if its change landed. A landed change may lack its record. `record_after` never raises for a store failure: it returns a warning of kind `vfs.unavailable`, severity `warning`, which the caller adds to the change's result. Its tries run to their end out of the caller's reach, as [Cancellation](cancellation.md) says, so the second row of the table is a crash's width and not a cancellation's.

**Claim before.** `commit(claim)` writes a row that says what is about to be done. Then the change runs. Then `record_after(completion)` marks the claim done, or not done when the change was refused.

| The process dies, or the call is cancelled | What is left |
|---|---|
| before the claim commits | nothing |
| after the claim commits and before the change commits | the claim, and no change |
| after the change commits and before the completion commits | the claim and the change, and no completion |
| after the completion commits | all three |

A change exists only if its claim was committed first. A claim with no completion is in doubt, and the code that owns the claim settles it by reading the entry against what the claim recorded. This form is for a step that must not be carried out twice or by two callers. Both forms are pinned by child processes that leave through `os._exit` between two commits.

## Statements for many rows

A batch of 10,000 records is a supported call, so the store owns the chunking.

| Member | What it sends |
|---|---|
| `next_number` | One `UPDATE … SET counter = counter + :count … RETURNING`; the last number of the block, or `LookupError` when no row matches |
| `insert_rows` | The adapter's `bulk_insert`: `COPY` on Postgres, the driver's `executemany` on SQLite, paged under the live parameter budget |
| `upsert_rows` | Rows sorted by key, cut by `rows_per_statement`, one `INSERT … ON CONFLICT` a chunk; the rows written, and `ValueError` for a key given twice |
| `key_chunks` | Slices of keys for an `IN` list under the membership budget, at `width` binds a key |
| `row_chunks` | Slices of rows for a statement of a caller's own, under the parameter budget |
| `delete_where` | `DELETE … WHERE key IN (SELECT key … LIMIT :limit)`, whose binds do not change with the rows it removes |
| `delete_expired` | `delete_where` with the expiry as its filter and its order; a null expiry never expires |

The check for a key given twice is what keeps the engines alike: Postgres refuses a statement that updates one row twice, and SQLite stores the later row. Sorted keys make two processes lock rows in one order.

## Written behind

A record that may be dropped is written behind. `put_behind` adds rows to a buffer in memory, wakes the store's task, and returns. **It sends nothing and awaits nothing**, so a read verb whose whole dealing with the store is `put_behind` adds no statement and never waits for one. The writer is `src/vfs/kernel_store/behind.py`.

```python
store.register_behind(kind)
store.put_behind(kind, rows, scope=session)
await store.drain(session)
```

- **A kind** is a `BehindKind`: a name, the `write` function that writes a batch of its rows in the flush's transaction, and an optional `key`. The kernel registers each kind once, when it is built, and the kinds are flushed in that order, so a kind that needs another kind's rows is registered after it. A row of a keyed kind replaces a waiting row of that kind with the same key, in that row's place, and a keyed kind is handed its rows sorted by key. The store sorts them inside the flush, so keys that cannot be ordered fail as the kind's own `write` would, and only that kind is dropped. A deferred task is a kind too: its row names the task, and its key is what the task is for, so many requests become one run.
- **The task** is one background task for each store, named `vfs-kernel-store`. It starts at the first put, on the running loop, in a context of its own, so it carries no call's context variables and no attempt's mark. A put on another loop moves it there.
- **A flush** takes up to `FLUSH_ROWS`, 1,024 rows, from the head of the buffer and writes every kind's rows in one `commit`. The task flushes while the buffer holds anything, and then waits for the next put, `drain`, destroy chunk or `close`. There is no row count to reach and no timer, so rows put in one turn of the loop ride one flush, and batches grow with load.
- **What waits** can be read and withdrawn. `waiting_behind` returns the rows of a kind, by scope or by key, that are buffered or in the flush in flight. `discard_behind` takes rows out of the buffer, and a row of the flush in flight is stored all the same. `drain(scope)` waits until the rows of that scope put before the call are written or dropped, and raises when the flush that carried one of them failed, or when a flush ahead of them was held for a retry, since no row moves past the head of the buffer. A drain that is cancelled loses no row.

**Every record written behind may be dropped, and a record that may not be dropped is never written behind.** The buffer holds at most `BEHIND_CAPACITY`, 16,384 rows, and drops its oldest rows past it, counted in `store.dropped`. A process that dies loses its buffer and the flush in flight.

| A flush meets | What happens to its rows |
|---|---|
| a failure a retry can clear: the store cannot be reached, the writer is held past the retries, a connection is lost, or a privilege the role lacks | They go back to the head of the buffer, and the next put, drain, destroy chunk or close tries again. One `WARNING` at the first failure after a good flush, and one `INFO` at the first good flush after it |
| a failure no retry can clear: a broken constraint, a statement defect, a value over the engine's cap, or a kind's own code that raises | The flush is tried once more in one transaction, a kind at a time, each under a savepoint. The kinds that fail again are dropped, with one `ERROR` each, and the others are written |
| a store of another format | The whole flush is dropped, with no second try, under first touch's one `WARNING` |

A row that can never land would otherwise block the head of the buffer until every row behind it was dropped. A flush carries the rows of every kind and every session, so the second try keeps one broken row from costing the rows of kinds that have nothing wrong with them.

## The destroy pass

**Expired records are removed only when the public `destroy` is called.** `AsyncVirtualFileSystem.destroy()` on the root's trash, its default path, runs the trash's retention and, when that succeeded, runs the kernel's routine for sessions and then awaits one pass of the store, `KernelStore.destroy_expired`. Nothing else starts either: no count of writes, no timer and no close, and the task removes no expired record. A root that masks `destroy`, a storage that declares none, a `destroy` at a trash path beneath the head, and a caller refused at the root's trash run neither. A caller other than the system actor is refused there wherever a posture of the mount is below `read_write`, so a deployment schedules the pass as the system actor. The routine and the pass each add one error of severity `warning` to the destroy's result when they fail, and the routine adds one when it leaves a session it could not end.

**The kernel's routine for sessions runs before the store's pass.** It is `_end_sessions` in `vfs.base`, and its statements are `end_sessions` in `src/vfs/kernel_store/sessions.py`. It first drains the store, so that a session's use that waits behind is stored before the session's age is judged. When the drain fails it skips the expiry, because a use may be among the rows that wait, and still does the rest. Then it closes and frees every session last used longer ago than `session_lifetime`, `SESSION_EXPIRY_CHUNK`, 256, to a round. It reclaims every marker, and every row left closing for longer than `SESSION_CLOSE_GRACE`, one hour. It ends each audience left with no session, `AUDIENCE_END_CHUNK`, 64, to a transaction. "The end of a session" has the steps. It is a routine of the kernel and not a destroyer, because ending a session reaches a mount, and a destroyer is handed one transaction of the store. The store's pass runs after it whether or not it ended everything. A place that holds no kernel table has no session to end, and the routine makes no table there.

Expiry does not wait for the destroy pass. Every read of a table that expires filters on its expiry against `store.now()`, so a record past its expiry reads as absent before it is removed, and a null expiry never expires. The pass only gives the space back. It is `src/vfs/kernel_store/destroy.py`. A session is the one exception, which rule 4 below names: it is found and used until the routine closes it.

- **A destroyer** is registered by the code that owns a table with an expiry, with `register_destroyer`, in the order its parents and dependents need. It is handed the store, a transaction, the pass's one reading of the clock, a limit and a `PassCursor` of its own for the pass, and removes at most that many rows. What a destroyer carries from one chunk to the next it stages on that cursor, which keeps a staged place only once its chunk commits; a destroyer keeps no state of its own. `expiry_destroyer(table, key=..., expires=..., dependents=...)` is the common case ready-made: it removes the rows of each dependent table that name an expired parent, then the expired parents that have none left.
- **A pass**, `destroy_pass`, calls each destroyer in a `commit` of its own with `DESTROY_CHUNK`, 5,000, until a call removes no row. Each chunk is a transaction of its own, so a lock is held for a commit's length, and a pass that is cancelled or fails has removed whole chunks and nothing else.
- **The task's flush goes first.** Between two chunks the pass wakes the task when rows wait, waits for that one flush, landed or failed, and goes on. So rows written behind wait a chunk and not a pass.
- **Two passes at once** remove each row once: on SQLite they take turns on the one writer, and on Postgres the second waits for the first one's row locks and then finds the rows gone.
- **A place that holds no kernel table** is swept of nothing, and no table is made in it.

## The clock

Every time a record stores, and every expiry it is compared with, comes from `store.now()`, which calls `store.clock`. The default reads the system's time, and a test replaces it with a clock it steps, from `tests/support/kernel_store.py`. No statement names the engine's own clock. A lint allows one line of the package to read the system clock, and none to read the monotonic clock: the budget of `close` is a `Deadline`.

## Close

`AsyncVirtualFileSystem.close()` closes the store as one more target of the gather it runs for its storages, within the same `close_timeout`.

1. The store stops taking rows and transactions. A put after this is dropped and counted. A `query` or a `commit` raises `vfs.unavailable.backend`, "the filesystem is closed", and a `record_after` returns its warning.
2. A transaction or a flush that began before ends the try it has in hand and starts no other.
3. The task flushes what the buffer holds, **one try for each flush and not four**. On SQLite that try waits for the file's writer at most the smaller of the connection's `busy_timeout`, 5 seconds by the profile, and half of what is left of the budget. The store carries that wait in an execution option, and the engine core lowers `busy_timeout` to it before it sends the `BEGIN IMMEDIATE`. A flush that fails ends the flushing, and the rows left are dropped and counted with one `WARNING`. Nothing is raised for them, since every such row may be dropped.
4. The task ends, and is awaited and never interrupted. At the same time the store waits for its transactions in flight.
5. The engine is disposed, in a `finally`.

The budget is `close_timeout` less one second, which is kept for the dispose, and never less than half of it. It is a `Deadline` made once when `close` is entered, so the store reads no clock of its own, and a test passes `within=0` for a budget that is spent at once. The task is told the budget with the signal that tells it to close, before the close awaits anything, so no flush of its own starts after the close. Four tries behind a writer held by another process would take about 21 seconds against a timeout of 10; one try ends in about 5.

**A close that is cut short leaves nothing open.** When the budget is spent, when the kernel's timeout fires first, or when the close is cancelled, the task starts no further flush, the rows left are dropped and counted, and the engine is disposed. A flush or a transaction still running closes its own connection when it ends and returns it to no pool, as an analysis pass a close left running does, so SQLite's side files go when it does. A cancelled close keeps the store, as it keeps a storage, and a second `close()` waits for what is still in hand and disposes again. A store that was never used has no engine and no task, and its close does nothing.

## What a session keeps

What a session keeps is in three places. Most of it is records here, in the five tables below. Its [session folder](../reference/glossary.md#session-folder) is files in the root storage, and [Session Folders](session-folders.md) describes it. The record of what it changed is a table of each mount, and "A session's changes on a mount" describes it. The store's statements for sessions are in `sessions.py`, `turns.py`, `stamps.py`, `rewinds.py`, `forks.py` and `session_children.py` of `vfs.kernel_store`.

| Table | What a row is |
|---|---|
| `vfs_audiences` | One [audience](../reference/glossary.md#audience): its key, the digest of the set of its members, and a mark that it may hold no session any more |
| `vfs_audience_members` | One member of one audience |
| `vfs_sessions` | One session: its key, its [owner id](../reference/glossary.md#owner-id) and its id, its life, when it was last used, the counter its turns are numbered from, and, for a [fork](../reference/glossary.md#fork), the session it came from and the cut |
| `vfs_session_turns` | One turn: the session's key, the turn's number, the id the host gave it, and the state the session's shell was left in. The row numbered 0 has no id and holds the state kept outside every turn |
| `vfs_session_stamps` | One [stamp](../reference/glossary.md#stamp): the session's key, a path and a turn's number, with the vid the session holds there, or null when it holds none |

**A session has a name, a key and a life, and each does one job.** The name is the owner id and the id. A handle holds it, and a call finds the session by it. The key is a number the table hands out, and every row that depends on the session is stored under it. The life is 26 characters made from 128 random bits when the row is made. A name that is removed and made again is another session, with another key and another life. The life is what names a session outside this store: on its folder's row, and in the record on a mount.

A session's row is live, then closing, then a marker, then gone. The close sets `removed_at` and keeps the name, so nothing is made under the name while what the name finds is ended. The free sets `id` to null. What is left is a marker, which keeps the key and the life. The reclaim deletes the rows that depend on the marker, and then the marker goes. "The end of a session" has the whole order.

**No row is ever written under a dead key.** A handle holds a `SessionRef`, which is the name and the people of the call that made the handle, and never the key. Code that writes a row under a session's key takes the key from `resolve`, in the same transaction that writes the row. `resolve` answers live sessions alone. On Postgres it holds each row `FOR KEY SHARE` until its transaction ends. The free changes a column of the name's unique key, so it waits for every transaction that resolved the session. The reclaim comes after the free, so it removes whatever those transactions wrote. On SQLite the write, the free and the reclaim each hold the file's one writer, so they never overlap. `find` is the same read with no lock, for use inside a `query`. A ref that has no key means the session is not stored. A row written behind is then dropped at its flush, and a call that must store something is refused with `vfs.not_found`. A record never makes a session: only `fs.session` and a fork do.

**`serialize_on` is how two makings of one thing take turns.** `store.serialize_on(transaction, name)` takes a serialization point named by a text. It is taken in a `commit` and held until that transaction ends, and outside a `commit` it raises `RuntimeError`. On Postgres it is an advisory lock keyed by the name, which only another writer of the same name waits for. On SQLite it sends nothing, because the `commit` already holds the file's one writer. A transaction that takes several points takes them all before its first write, in the order of their names, so two holders never wait on each other in a ring. A session is made under the point of its people's set, `vfs.audience:` and the set's digest. So two first calls for one set of people leave one audience and one session. A session of the system authority has no set and takes no point. A change of an audience's members takes the points of both sets, the old and the new, and the end of an audience takes its set's.

**A turn is stored at once, and is never written behind.** `start_turn` is one read when the turn is stored. When it is not, it is one `commit`: the key from `resolve`, the next number from `next_number` on the session's `turn_counter`, and the row. The counter never goes back, so a removed turn's number is never given again. A number is live when it is 0 or a row of the session holds it. Every row of this store that is filed under a turn tests that where it is written, because a [rewind](../reference/glossary.md#rewind) removes turns by their numbers.

**The shell's state is one column of a turn's row.** It is the shell's directory and its exported variables, as one text in `shell_state`. A line through a session reads it in one `query` before it runs: the state of the nearest turn at or below its own. When the line ends with another state, `record_after` stores it, as a record after. Storing it is an update of the turn's row, so a turn that a rewind removed stores nothing and is not made again. The state kept outside every turn is in the row numbered 0, which is made the first time a state is kept there.

## Stamps

**A stamp may be dropped, so it is written behind, by two kinds.** `stamps` carries the stamps themselves. Its key is the session's name and the path, which is coarser than the table's key, so a later stamp of a path replaces a waiting one whatever its turn. `stamp_trims` names a session whose stamps are due to be measured. It is registered after `stamps`, so one flush writes a session's stamps and then trims them. A session keeps at most `SESSION_STAMP_BYTES`, 16 MiB, of stamps as the store charges them. A trim that finds a session over that removes its lowest turns first, down to three quarters of it.

A read's whole dealing with the store is `put_stamps`, which sends nothing and awaits nothing. A change finds what its session holds with `stamps_in_turn`. That reads the rows that still wait in this process, with `waiting_behind`, and sends one `query` for the rest.

**The current stamp of a path is the one stored last.** `write_stamps` first deletes, for each row it is about to write, the path's stamps filed under a higher turn number. Then it upserts. So the row of the highest number left is always the one stored last, and `current_stamps` reads that row. The upsert takes no `newest`: the last stamp to arrive wins, because every stamp is a version the session was shown or left itself. A stamp also has no counter that could order two of them. A flush drops a row whose session is not stored, and a row filed under a turn that a rewind removed. It reads the live turns before any delete, so a late stamp of a removed turn deletes nothing and is never current.

**A stamp is written synchronously in two places, and each drains first.** `drain(scope)` waits until the session's stamps put before the call are written or dropped, so none of them can land after the synchronous write and replace it.

- A delete or a move of a directory forgets what is beneath it. `forget_beneath` runs in a `record_after`: it deletes the stamps above its turn number in those ranges, and writes a null stamp for each path whose current stamp holds a vid. A drain that fails does not stop it.
- A rewind that put files back moves their stamps. The next section has it.

A stamp put behind in another process is not drained. It lands when that process flushes it, and it is then the one stored last.

## A rewind and a fork

**A rewind is one `commit`.** It holds the session's row, `FOR UPDATE` on Postgres, reads the cut, and deletes the stamps and then the turns numbered at or above it. The hold waits for every transaction that resolved the session, and makes each later one wait for the rewind. So a flush of stamps, a start of a turn, a shell's state and a removal are each wholly before the rewind or wholly after it, and no read waits. A plain rewind drains nothing, because a stamp of a removed turn that lands later is dropped at its flush.

**A rewind that put files back also moves their stamps, in the same `commit`.** A file put back is the same entry at a later version, so a kept stamp names a vid the file no longer has, and the session's next change of it would be refused. The kernel drains the session's waiting stamps and then runs the commit. After its deletes, the commit reads the current stamp of each file put back, with `current_stamps`. Each stamp that holds the vid the file had before the removed turns is written again with the file's vid now, by `write_stamps`, under the highest turn that is kept, or 0. A stamp that holds anything else is left, and that change is refused until the file is read again.

**A fork copies inside the engine, `FORK_CHUNK`, 5,000, rows to a `commit`.** Each chunk copies with one `INSERT … SELECT`, so no row comes into the process and no commit grows with the session. The rows that wait behind for the parent are drained first. The fork is built around a forming row: the new session's row, written closed with its name kept. No find, record or listing sees a forming row, and a second making of the name is told it is busy. Each chunk holds the forming row and resolves the parent. So a free of either waits for the chunk, and a rewind of the parent is wholly before a chunk or wholly after it. The last `commit` compares the copy with the parent as it stands, and opens the row only when no rewind and no change of the parent's people came between. A fork that stops before its opening frees its name, and the pass reclaims what it copied as it reclaims any marker. People who were all in the parent are given the turns with their shell states and every stamp below the cut. Anyone else is given the turns alone.

**A new table under a session's key needs three things.** It needs a function in `session_children.py`, listed in `SESSION_CHILDREN` of `sessions.py`, so that the reclaim removes its rows. When its rows are filed under a turn, it needs a delete in `rewind_turns` and the test of a live number where it is written. When a fork should carry it, it needs a copy in `forks.py` that is cut by `FORK_CHUNK`.

## The end of a session

A session ends in one order. `remove_session` runs it for one session, and the kernel's routine runs it for every session past its lifetime and for every row an earlier call left.

1. **The close.** `removed_at` is set and the name is kept. A removal then takes the session's rows that wait behind out of this process's buffer, with `discard_behind`.
2. **The endings by name** run while the row is closing. There is one, where the root keeps session folders: the end of the session's folder.
3. **The free.** `id` is set to null, and the name can be made again.
4. **The reclaim.** `reclaim_markers` deletes at most `DESTROY_CHUNK`, 5,000, dependent rows to a `commit`, through each function of `SESSION_CHILDREN`: the stamps, then the turns.
5. **The endings by life** run with the marker's life. There is one: the end of the session's record on every mount.
6. **The marker is deleted.** Its audience is marked, and is ended under its set's point when no row of a session names it.

An ending answers what it could not end. A name not ended stays closing, and a life not ended keeps its marker, and the next removal or the next pass runs the ending again. A closing row is left to the call that closed it for `SESSION_CLOSE_GRACE`, one hour. After that another removal or the pass takes it on. The pass logs one `WARNING` under `vfs.kernel_store.sessions` when it leaves anything. The line names each row left closing and counts the markers kept.

## A session's changes on a mount

**One record of a session is not in the store: `vfs_session_changes`, a table of each mount.** A row is one entry that a change through a session made, wrote, moved, deleted, restored or destroyed, or one edge it changed, with what the entry was before. It is filed under the session's life and the turn's number. **It is on the mount because it is written in the change's own transaction.** So a change and its record commit together or not at all, which is the one promise a record of the store cannot make, as "A record that goes with a change" says. A storage keeps the record when it declares the trait `session_changes` as `recorded`. A change through a session at a storage that does not is refused as `vfs.unsupported`.

**A row names its session by the life and by nothing else.** A mount may be another database than the root's, where the session's key means nothing. A name passes to the next session made under it. A life is never given twice. So a row that outlives its session is read by nothing and passes to no later session.

**The record is ended from the marker, after the free.** `_end_session_changes` in `vfs.base` is the kernel's one ending by life. It calls `end_session_changes` on every mount that keeps the record, for every life it is handed, whether or not the life holds a row there. Each transaction takes the life's point whole as its first statement, and then deletes at most `END_CHUNK`, 5,000, rows. On Postgres it runs at READ COMMITTED, and never at the REPEATABLE READ that a mount's reads keep. At READ COMMITTED the delete takes its snapshot after the wait for the point, so it reads what a change committed during the wait. A REPEATABLE READ snapshot is taken at the point's own statement, before the wait, and would miss those rows.

**The point and the confirm keep a change in flight from outliving its ending.** The life's point is an advisory key made from `vfs.session_life:` and the life. The kernel reads the session's life from the store, in a `query`, before it calls the storage, and refuses the change when the session is not stored. The storage's wrapper, `recorded` in `storage/backends/database/session_changes.py`, then does four things in the change's transaction.

1. It asks the point shared and without a wait, with `try_shared_point`.
2. It awaits the confirm: one more read of the store, which passes only when the session of that life still stands.
3. It runs the body of the change.
4. It writes the body's rows of the record, in one bulk insert, as the last statements.

The shared point is held to the commit. An ending takes the point whole, so it waits for every change of that life still in flight, and then removes what they committed. A session is closed before its record is ended, so a change that confirms after the close is refused. A try that is refused means an ending holds the point or waits for it. The confirm then finds no session, and the change is refused at once. Only where the keys of two lives meet does the confirm pass after a refused try. The change then waits for the point, with `shared_point`, and confirms once more. An engine on the generic floor has no point, and both calls send nothing there.

**The confirm comes before the body, so that a change it refuses has sent nothing and a slow store holds up as little as it can.**

| Engine | What the change holds while it confirms |
|---|---|
| Postgres | The life's point, shared, which only an ending of that one life waits for, and one connection of the mount's pool. It holds no lock of its body, which has not begun |
| SQLite | The mount's one writer, which is the point there. Every other writer of that file waits for the confirm, so the deadline is what bounds it |

**The confirm is `query_once`: one try, under `CONFIRM_DEADLINE`, 2.0 seconds.** A retry inside the change's transaction would hold the change for the store's whole ladder of waits, so there is none; two seconds sits above a CPython generation-2 garbage-collection pause (measured at 137 to 580 ms in a process carrying SQLAlchemy and Pydantic) while still cutting off an unreachable store quickly. A confirm that is cut off refuses its change with a retryable `vfs.unavailable`, nothing is changed, and the caller sends the call again. On SQLite the try runs out of its caller's reach, with its wait for the file capped at half of what is left of the deadline. On Postgres it runs under the deadline.

**The confirms read on connections of their own.** Before the first session change enters its mount's transaction, `_filing` warms the second engine core's first connection with `warm_confirm`, built from the place's URL and its engine arguments (or at the first direct `query_once` if called first). The place's pool arguments are put aside for a queue pool of `CONFIRM_CONNECTIONS`, 4, with no overflow. A gate admits four confirms at once, and the wait for the gate ends at the deadline. So a confirm never waits for a connection of the store's own pool, which the store's writers that a change holds up may all hold. **This adds at most 4 connections for each file system**, opened as confirms need them and kept until the store closes. A store in memory has one connection, which the confirm uses, and its wait for its turn there is not cut by the deadline.

**A mount that refuses every ending is named in the log.** `_end_session_changes` logs one `WARNING` under `vfs.base` for each mount that could not end a life, each time it runs. The line holds the mount's path, the error's code and how many lives the mount answered. It holds no life and no name, because a life names a session's record, and a log is read by more people than the store. Those sessions keep their markers, and every later removal and every later pass runs the ending again, until the mount can be ended.

## Rules for code that keeps a record

1. Its table is added to `build_kernel_tables`, its name begins with one of `KERNEL_TABLE_PREFIXES`, and the change adds one to `KERNEL_FORMAT_VERSION`.
2. Its statements are in a module of `vfs.kernel_store`, never in `vfs.base` or `vfs.session`. A lint holds that the kernel and its faces import no SQLAlchemy.
3. A read verb calls `put_behind` and nothing else of the store, unless a policy stops it: a read that is interrupted has read nothing, and its job is stored with `commit`.
4. Every stored time and every expiry compared comes from `store.now()`, and every read of a table that expires filters on the expiry. A session is the exception to the second half. No read of `vfs_sessions` filters on its age: a session past `session_lifetime`, 365 days by default, is found, listed and used until a destroy closes it, and a use renews it. The reason is that a session is whole or gone. One hidden by its age would be absent to its owner while its turns, its stamps and its folder still stood. The lifetime is the file system's own value and is stored on no row.
5. Many rows are written with the members above, or by a statement of its own whose binds are fixed or whose rows are cut by `row_chunks`.
6. A record written beside a change names its form, record after or claim before.
7. A kind's `key` is its statement's conflict key or coarser. A kind that is also written synchronously makes its upsert keep the newest with `newest`, or, where its rows have no counter, reads `waiting_behind` before its synchronous write, calls `discard_behind` for the keys it writes, and states what a row of the flush in flight can then do. The stamps do a third thing, which "Stamps" states: their synchronous writes drain the session first, and their flush drops a row of a removed turn.
8. A table that expires has a destroyer. `vfs_sessions` is the exception. It has none, and neither have its audiences, its turns or its stamps. The kernel's routine for sessions ends them, and `destroy` runs it before the store's pass, as "The destroy pass" says. A destroyer is handed one transaction of the store, and the end of a session must also end its folder and its record on every mount.

## What the kernel registers

The kernel registers every kind and every destroyer in its constructor, with no I/O. The kinds flush in the order of this table.

| Kind | Its key | What a flush does with its rows |
|---|---|---|
| `calls` | `call_id` | Inserts the rows of the [call log](../reference/glossary.md#call-log) and keeps its writer's row. It is registered only while `log` is on |
| `session_touch` | `session_key` | Moves `last_used_at` of a live session that was last used a window ago, so a session's use is written at most once a window. The window is one hour, or half of the lifetime when that is less |
| `stamps` | `owner_id`, `id`, `path` | Writes stamps, as "Stamps" says |
| `stamp_trims` | `owner_id`, `id` | Measures a session's stamps and trims a session that is over its bound |

There are two destroyers, and both are the call log's: `calls` and `call_writers`. They are registered while `log` is on and `log_lifetime` is not `None`. [Call Log](../reference/call-log.md) describes that record. Sessions register no destroyer, by the exception to rule 8.

## Not built yet

The job that will keep records here is not built. [Jobs and Interrupts](../reference/planned-api/jobs-and-interrupts.md) has its design. `vfs_job` is kept among `KERNEL_TABLE_PREFIXES` for it, and no table's name begins with it yet.
