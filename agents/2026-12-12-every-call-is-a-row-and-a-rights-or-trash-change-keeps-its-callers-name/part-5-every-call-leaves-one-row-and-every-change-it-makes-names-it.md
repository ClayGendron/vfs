# Every call leaves one row, and every change it makes names it

A draft, written on 2026-12-12. It holds no open choice: three were asked and ruled that day, and every other is decided below with its reason. It is not reviewed by a second reader, and nothing is built. It was checked against `dev` at `e1a5c77f`. It is part 5 of [the plan for spec 2](plan.md), and it is built after [part 2](part-2-a-principal-name-is-one-every-engine-stores-and-every-listing-prints-on-one-line.md), [part 3](part-3-a-rights-change-leaves-one-history-row-in-its-own-transaction.md) and [part 4](part-4-a-trash-change-leaves-its-callers-name-once-and-one-short-row-for-each-file.md). It is written out from decisions 1 to 11, 14, 15 and 21 to 23 of [the action log's spec](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), read against the tree as it stands now. Its measurements are [one probe](probes/part_5_what_the_subjects_and_the_lookups_cost.py) and [what it printed](probes/part_5_output.md).

## The outcome wanted

An operator opens the database the root runs on and asks what was called, by whom, for whom, on what, how it fared and how long it took. Two tables answer.

- `vfs_calls` holds one row for each call: a verb, a shell line or a change to the mounts.
- `vfs_call_subjects` holds one row for each principal a call was made for.

Every call is a row, a read as a write. A refused call is a row. No call waits for its row: the row is written behind the call, after the call has returned.

The second half is on the mounts. Every version row, every rights change and every trash change names the call that made it, in a `call_id` column written in the change's own transaction. So the files one 10,000-file write changed are found by that one call, and that link is certain even when the call's own row was lost.

The two halves differ on purpose. The call's row is the cheap record: it may be lost, and part 6 counts what was. The `call_id` on a change is the certain record: it commits with the change.

## Builds on

- **The plan.** It assigns this part its tables, its columns and its choices ([plan.md](plan.md), "What each part owns" and "Choices by part").
- **Part 2.** Every name an authority holds can be stored as given, so this part writes the actor and the subjects with no check of its own (part 2, decision 7).
- **Part 3 and part 4.** Each makes a history table and leaves the `call_id` column to this part (part 3, decision 12; part 4, "Builds on").
- **The kernel store.** It keeps the kernel's own tables in the root's place and writes rows behind a call through one buffer and one background task (`src/vfs/kernel_store/behind.py:44-78`, `src/vfs/kernel_store/store.py:396-404`).
- **Part 6, part 7 and part 8, not written.** Part 6 counts lost rows. Part 7 fills the text columns and the two columns that name a changed entry's version. Part 8 adds the off switch and removes old rows.

## Terms

- **Call.** One entry into a routed op, into `cli`, or into one of the three methods that change the mounts. It is the thing a row records.
- **Routed op.** One of the 28 verbs of `ALL_OPS` (`src/vfs/ops.py:294`).
- **Line.** A line of shell handed to `cli` (`src/vfs/base.py:2301`). The verbs it runs are calls of their own.
- **Written behind.** Handed to the kernel store's buffer when the call ends, and written to the table later by the store's background task. No statement is sent for it before the call returns.
- **Flush.** One transaction in which the background task writes up to 1,024 waiting rows (`behind.py:44`).
- **Kernel store.** The tables the kernel itself keeps, in the place the root storage names (`src/vfs/base.py:397`).
- **Job.** The job of spec 3: a shell line's run that can be interrupted and resumed. It is not built.

## What the code does today

Each fact was read at `e1a5c77f`.

- **No call leaves a row.** The kernel store makes one table, `vfs_kernel_meta`, at format 1 (`src/vfs/models/kernel_rows.py:27`, `:61-66`). Nothing outside `src/vfs/kernel_store/` registers a kind of row to write behind.
- **A call has no id.** No value names one call. A verb called inside a line knows the line's text and working directory through `CallContext.via` (`src/vfs/decisions.py:239`), and holds no id for it.
- **A call is entered through public coroutines.** Each of the 28 ops is a coroutine of the file system (`read` at `src/vfs/base.py:961`, `write` at `:1191`). `cli` is one more (`:2301`). `add_mount`, `remove_mount` and `update_mount` change the mounts (`:405`, `:498`, `:538`). The sync face runs the same coroutines on its own loop (`src/vfs/sync.py:997`). A session's handle forwards each of its 29 calls to them with its authority filled in (`src/vfs/session.py:105-107`).
- **A typed step exists, but not for every call.** `steps.build` makes a frozen `Step` from a call's checked arguments (`src/vfs/steps.py:835-858`). The kernel builds one only when a host policy matches the verb, and never for a call refused before its arguments were checked (`src/vfs/base.py:2553-2648`).
- **Each op declares its parameters once.** `PARAMS` holds a row for each parameter of each op, with a kind such as `path`, `path_seq`, `pairs`, `entries` and `edges` (`src/vfs/steps.py:93-109`, `:826`).
- **An answer is an `Outcome`.** `success` is true when no error is fatal (`src/vfs/results/envelope.py:149`, `:204-206`). A `Rows` adds a tuple of rows (`:566`, `:618`). `cli` and `exec` answer a `Run`, which holds an exit code and no rows (`src/vfs/results/execution.py:54`). A changed row carries a `status` of `created`, `updated`, `unchanged`, `deleted` or `destroyed` (`src/vfs/models/entry.py:684-700`).
- **A host policy can refuse a call.** The refusal is an answer whose errors are of the kind `vfs.permission_denied.policy`, each naming its policy in its data (`src/vfs/judging.py:103-117`, `src/vfs/result_errors.py:126`).
- **A session has an id and a call does not carry it.** The handle holds the id (`src/vfs/session.py:76`) and passes the authority alone.
- **Eleven verbs take a `request_key`** (`src/vfs/ops.py:146-148`), checked by `request_key_violation` (`src/vfs/storage/request_keys.py:29`).
- **Nothing reads what an MCP client says it is.** The served tools resolve a caller's authority (`src/vfs/mcp/serve.py:718`) and read nothing else of the connection. The MCP library keeps the client's reported name and version on the server's session.
- **A version row names its caller and no call.** One function fills the caller's columns of every version row (`src/vfs/storage/backends/database/versions.py:1139-1170`). The rows of one write share a `created_at` and nothing else ([the probe of 2026-12-12](../2026-12-12-the-files-one-write-call-changed-are-found-by-that-call/probes/output.md)).
- **Every id of a mount is 16 bytes.** `ULIDKey` stores a 26-character ULID as a native `uuid` on Postgres and as `BINARY(16)` elsewhere (`src/vfs/models/rows.py:246-263`).

## The problem

Nothing records a read, a refusal, a count or a time. Who wrote a version is recorded; that a caller listed a directory a thousand times, was refused forty times, or waited nine seconds is recorded nowhere.

Nothing ties a change to its call. A 10,000-file write leaves 10,000 version rows, each naming the caller, and no value that says they were one write.

## Decisions

### 1. Every call leaves exactly one row

A call is one entry into a routed op, into `cli`, or into `add_mount`, `remove_mount` or `update_mount`. Each leaves one row, whatever it touched and however it fared. This is the action log's decision 2, read against 28 ops.

- **A read is a row,** and so is each page of a listing.
- **A refused call is a row.** A call refused for its arguments, for its rights or by a policy is a row with what it was refused for (decision 8).
- **A verb called inside a line is a row.** A line of five verbs leaves six rows: the line's, and five whose parent is the line's (decision 10).
- **A verb a program runs under `exec` is a row,** whose parent is the row of `exec`.
- **A verb the kernel calls for itself is a row.** The delete that `remove_mount` makes is a row by the authority it ran as, and its parent is the row of `remove_mount`.
- **A call by the system actor is a row,** and so is a call that names no caller. Reason: the system actor passes every check, which is the reason to see what it did.
- **Not a call:** `install_extensions`, `close`, `locate`, `locate_edge` and `open_mounts` (`ops.py:300-311`), which route no op; and any method called on a storage object directly, such as a rebuild or an index pass. Reason: no router is entered, and the index passes and the daily rebuild then add nothing to the log.
- **The sync face and a session's handle add no row.** Each forwards to the kernel's coroutine, where the one row is made.

### 2. The row is written behind, and no call sends a statement for it

The row is built when the call ends and handed to `put_behind`. Nothing is written before the call, and nothing is written with it. This is the action log's decision 3, ruled on 2026-12-05, and its reasons stand: a call is never failed or delayed by its record, and what must be certain is written by the mount, in the change's own transaction (decision 12).

### 3. Two kernel tables, `vfs_calls` and `vfs_call_subjects`

Both are made with the kernel's other tables, in the root's place. `KERNEL_TABLE_PREFIXES` gains `"vfs_call"` (`kernel_rows.py:30`), `KERNEL_FORMAT_VERSION` becomes 2 (`:27`), and `KernelTables` gains the fields `calls` and `call_subjects` (`:37-41`). A kernel store of the earlier format is refused with `vfs.unavailable.schema`, as the store refuses every format but its own (`src/vfs/kernel_store/store.py:752`, `:822-825`); its refusal's words become "no session, job or call is kept until it is made again". Nothing migrates a kernel table. Part 6 adds `vfs_call_writers` and `vfs_call_losses` under the same prefix.

### 4. The columns of `vfs_calls`

Thirty-six columns. Twenty-four are filled by this part. Twelve are declared here and left null until what owns them is built: `turn_id` and `job_id` wait for the turn and the job, the eight text columns are part 7's, and so are the two that name a changed entry's version. Changed on 2026-12-12 when part 7 was written: the action log's `entry_id` column is not made, because `call_id` on the version row (decision 12) is the exact join it was added for (part 7, decision 9).

| Column | Type | What it holds |
|---|---|---|
| `call_id` | `ULIDKey`, primary key | The call's id (decision 10). |
| `parent_call_id` | `ULIDKey` | The id of the call this one was made inside; null at the top. |
| `started_at` | `DateTime(timezone=True)`, not null | When the call began, by the store's clock. |
| `elapsed_ns` | `BigInteger` | How long the call ran, in nanoseconds. |
| `verb` | `String(32)`, not null | The op's name, `cli`, or the mount method's name. |
| `status` | `String(16)`, not null | `ok`, `error`, `raised` or `cancelled`. |
| `error_kind` | `String(64)` | The kind of the first fatal error; null when there is none. |
| `exit_code` | `Integer` | The exit code of a `cli` or an `exec`; null for every other verb. |
| `rows` | `Integer` | How many rows the answer held; null where the answer holds none. |
| `rows_changed` | `Integer` | How many of them changed something; null for a read. |
| `actor` | `BytewiseString(255)`, not null | The actor's name. |
| `actor_kind` | `String(16)`, not null | `user`, `service`, `system` or `anonymous`. |
| `provenance` | `String(16)`, not null | `edge`, `constructed`, `attested` or `system`. |
| `owner_key` | `BytewiseString(64)` | `owner_key(authority)`: one value for "this actor with exactly these subjects". |
| `source_identity` | `String(255)` | The upstream identity the caller came from, where it has one. |
| `mount` | `BytewiseString(1024)` | The path of the one mount the call asked; null when it asked none or several. |
| `mounts` | `Integer`, not null | How many distinct mounts the call itself asked. |
| `path` | `BytewiseString(1024)` | The path, when the call named exactly one. |
| `target` | `BytewiseString(1024)` | The second path of a single move, copy or edge. |
| `path_count` | `Integer`, not null | How many paths the call named. |
| `paths` | `Text` | The first paths of a batch, as a JSON array; null unless the call named more than one. |
| `session_id` | `BytewiseString(255)` | The session, when the call was made through a session's handle. |
| `turn_id` | `BytewiseString(255)` | The turn, when one was open. Null until turns are built. |
| `job_id` | `BytewiseString(32)` | The job, when one made the call. Null until the job is built. |
| `request_key` | `BytewiseString(255)` | The caller's key for a keyed call. |
| `client` | `String(255)` | What an MCP client said it is, as `name/version`. Not verified, and never read for rights. |
| `arguments`, `line`, `stdout`, `stderr`, `error_message` | `Text` | Part 7's. Null. |
| `stdout_chars`, `stderr_chars` | `Integer` | Part 7's. Null. |
| `clipped` | `Boolean`, not null | Part 7's. False. |
| `version`, `vid` | `Integer`, `BytewiseString(20)` | The version a call left its entry at, when it changed exactly one. Part 7's. Null. |

Against the action log's table: `subjects` is gone, because the subjects are rows (decision 5); `client` is added, by ruling 72; the two ids are 16 bytes, by the ruling of 2026-12-12; and `provenance` has a fourth value.

Statements sent and bytes moved are not columns. This rules the action log's choice 5 as it was taken. Reason: a count of statements needs a hook on every engine of every mount for every call, and `rows` and `elapsed_ns` already say how much a call did and how long it took. Either can be added as a column later.

### 5. Who called: five columns, and one row for each subject

The caller is the authority the call ran as: the one it named, else the file system's default, else the anonymous caller. `src/vfs/authority.py` gains `effective_caller(authority, default)`, which returns that authority and logs nothing; `caller_for` (`authority.py:414`) calls it, so a logged call writes no second `DEBUG` record.

`actor`, `actor_kind`, `provenance`, `owner_key` and `source_identity` are on the call's row. An authority has exactly one actor (`authority.py:185`).

`vfs_call_subjects` holds the subjects, by the ruling of 2026-12-12:

| Column | Type | What it holds |
|---|---|---|
| `call_id` | `ULIDKey`, key | The call. |
| `principal_id` | `BytewiseString(255)`, key | One subject's name. |
| `started_at` | `DateTime(timezone=True)`, not null | The call's `started_at`, copied. |

A call by the system actor has no subject and writes no row here. A call for 64 subjects, the most an authority holds (`authority.py:79`), writes 64.

`started_at` is copied onto the subject's row so that "every call made for this principal last week" is one range of one index (decision 14). Measured: without the copy, a heavy caller's day took 38 ms on SQLite and 44 ms on Postgres; with it, 8 to 11 ms on both.

The values are made once for each authority, behind `functools.lru_cache(maxsize=1_024)` keyed on the authority, which is hashable. A principal's scopes are never written.

### 6. What was asked: the verb, and a bounded summary of its paths

`verb` is the op's name. The paths are read from the call's own arguments, before the verb runs, by one table declared in the call log's module:

| Verbs | One path | Second path | A batch |
|---|---|---|---|
| `read`, `stat`, `ls`, `versions`, `delete`, `restore`, `chmod`, `traverse`, `edit` | `path` | | `paths` |
| `write` | `path` | | `entries` |
| `tree`, `mkdir`, `destroy`, `accept_body`, `exec`, `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` | `path` | | |
| `move`, `copy` | `src` | `dest` | `moves`, `copies` |
| `mkedge`, `rmedge` | `source` | `target` | `edges` |
| `glob`, `grep`, `search` | | | `paths` |
| `cli` | `cwd` | | |
| `add_mount`, `remove_mount`, `update_mount` | the mount's path | | |

- **One path.** `path` holds it, `target` holds the second where there is one, `path_count` is 1 and `paths` is null.
- **A batch.** `path_count` is the batch's length. `path` holds the path when the length is 1. `paths` holds the first paths when it is more: at most `LOG_PATHS = 16`, and at most `LOG_PATHS_CHARS = 2_048` characters of JSON. An element's path is the element when it is a string, else its `path`, `src` or `source`.
- **No path.** A `grep` with no `paths` has `path_count` 0 and both columns null.
- **A path that does not normalize** is counted and not stored.
- **A batch that is not a list.** The wrapper makes a list of an iterable that is neither a list nor a tuple, and hands the list on. Reason: the log may not use up an iterator the verb must read.

**A call is not described by its `Step`.** This rules the plan's choice. Reasons: a `Step` is built only after the arguments are checked and only when a policy matches, so a call refused at the gate has none; and building one for a 10,000-file batch converts 10,000 paths to keep sixteen. The drift a second description would bring is held by a test instead: every name in the table above is a parameter of that op in `PARAMS`, of a path-shaped kind, and every op is in the table.

Every other argument is part 7's.

### 7. Which mount: the one mount asked, and how many

`_call_storage` (`base.py:3760`) tells the current call the mount path of each storage it reaches. `mounts` is the number of distinct mounts the call itself asked, and `mount` is that mount's path when the number is 1. A call refused before any storage has `mounts` 0. A line asks no storage itself, so its row has `mounts` 0 and the rows beneath it hold the mounts.

### 8. How it fared: a status, the first fatal kind, an exit code and two counts

- **`status`.** `ok` when the answer's `success` is true. `error` when it is false. `raised` when the call raised. `cancelled` when it was cancelled. The raise and the cancellation pass through unchanged.
- **`error_kind`.** The kind of the first fatal error; null when there is none, and null for `raised` and `cancelled`.
- **`exit_code`.** A `Run`'s exit code, for `cli` and `exec`. A line whose command exited 1 is `status = 'ok'` with `exit_code = 1`, as `Run` already keeps the two apart.
- **`rows`.** The length of a `Rows` answer; null for a `Run` and for an answer that holds no rows.
- **`rows_changed`.** The rows whose `status` is `created`, `updated`, `deleted` or `destroyed`; null for an op of `READ_OPS` and for a `Run`, so a read's rows are never walked.

**A policy's refusal reads as any refusal does.** `status` is `error` and `error_kind` is `vfs.permission_denied.policy`. The policy's name gets no column. This rules the plan's choice. Reason: the kind already tells a policy's refusal from a rights refusal, which is the question asked of a whole log; the name is in the error's data, and whether the row keeps it as text is part 7's rule for `error_message`.

A batch that was partly refused shows as `status = 'error'` with `rows` below `path_count`.

### 9. When and how long

`started_at` is `KernelStore.now()` read when the call begins (`store.py:223`), the one clock every kernel record compares with and the one a test replaces. `elapsed_ns` comes from a new `Stopwatch` in `src/vfs/deadline.py`: it reads that module's `monotonic` (`deadline.py:25`) at the start and at the end, and answers whole nanoseconds. Reason for the module: it is the one place the monotonic clock is read, so one patched clock drives every test. The length is the whole call as its caller saw it, waits included.

### 10. A call has an id, a parent, and four labels

- **The id.** A ULID made from `started_at` when the call begins, with 80 random bits. So the key and the time index grow at the same edge, and the id of a call sorts by when it began.
- **Stored in 16 bytes.** Ruled on 2026-12-12. `call_id` is a `ULIDKey` in the call log and on every mount, the type of every other id of the tree. In Python it is the 26-character text; in a SQL shell it shows as a uuid on Postgres and as a blob on SQLite. The reference page gives the expression that turns the printed id into each. Measured: 46 bytes a call less than text on SQLite, 68 on Postgres.
- **The current call.** A new module, `src/vfs/call_ids.py`, holds one context variable with the current `Call`, and `current_call()` and `current_call_id()` to read it. It imports the standard library and `python-ulid` only, so a storage may read it.
- **The parent.** A call that begins while another call of the same file system is current takes that call's id as its `parent_call_id`. A call made through one file system from inside a call of another has no parent. Reason: a parent in another database's table names a row the reader cannot find.
- **The labels.** A `Call` carries `session_id`, `turn_id`, `job_id`, `request_key` and `client`. The first, fourth and fifth are filled by this part (decision 11).

A row is put when its call ends, so a parent's row is put after its children's. The table promises no order and no parent row. Many processes each buffer for themselves; two rows collide only if two ULIDs do, and a reader orders by `started_at`.

### 11. What fills the labels

- **`session_id`: filled now.** The session's handle names its session around each call it forwards, through a context variable of `call_ids`, and a call takes the name when it begins. A verb run by a line that a session called carries the session too. Reason: the handle and its id are built (`session.py:50-76`), and the id is already a checked name.
- **`request_key`: filled now.** This rules the plan's choice. A keyed verb's row holds the key the caller sent, when `request_key_violation` finds nothing wrong with it. Reason: keyed calls are built, and the key is how a caller finds its own call again.
- **`client`: filled now, from the MCP connection.** This rules the plan's choice. The served tools read the name and version the client gave when it connected, from the MCP library's session, and name them around each call as `name/version`. The value is kept only when it passes part 2's `lawful_name`; else the column is null. A call not made over MCP has null. Reason: the client's word is text a stranger wrote, and `lawful_name` is the one rule for text that is stored and printed on one line.
- **`job_id`: declared, and filled by the spec that builds the job.** Ruled on 2026-12-12: a job is the job of spec 3, a shell line's run that is interrupted and resumed. A night's batches are not named as one run, by a session or by any label. Until the job is built, a write made inside a line is tied to the line by `parent_call_id`.
- **`turn_id`: declared, and filled by the spec that builds turns.**

### 12. Every change names its call, in its own transaction

Ruled on 2026-12-12. Three tables of a mount gain a `call_id` column, a nullable `ULIDKey`:

| Table | Index on `call_id` | What it answers |
|---|---|---|
| `vfs_versions` | `ix_vfs_versions_call` | Which files did this call write. |
| `vfs_trash_history` | `ix_vfs_trash_history_call` | Which trash change did this call make. |
| `vfs_rights_history` | none | Which rights change did this call make. |

- **How it is filled.** The storage reads `current_call_id()` once, where it reads the change's time, and writes it on each row the change makes. A version row gets it in the one function that fills its caller's columns (`versions.py:1139-1170`).
- **It is certain.** The column commits with the change. A reader who holds a `call_id` finds the files of that call whether or not `vfs_calls` still holds the call's row.
- **A version keeps the call that wrote it.** An overwrite adds a row with the new call's id; the earlier version's row keeps its own.
- **A call that reaches several mounts** writes its one id on each mount's rows.
- **Null means no call.** A method called on a storage directly, and the retention pass a rebuild runs, write null.
- **The call's row keeps `version` and `vid`** for a call that changed one entry, as ruled on 2026-12-05. Both links stand. The row keeps no `entry_id`: a reader joins `vfs_versions.call_id` to the call.
- **No index on the rights history.** It gains a few rows a day, so a year of it is read whole in less time than an index saves.
- **The job is reached through the call.** A file's version names its call, and the call's row names its job. `job_id` is not written on a mount. Reason: the job is not built, and the spec that builds it keeps its own certain record.

`SCHEMA_FORMAT_VERSION` rises by one from where part 4 leaves it (`src/vfs/models/rows.py:143`). A mount of an earlier format is refused at first touch, as at every format change before the first release.

### 13. A flush is two single-row statements, each run by the driver for every row

The kind is `CALLS`, registered with `key=("call_id",)`. One buffered record is one call with its subjects inside it, so a call and its subjects are written together or dropped together.

Its write sends `INSERT INTO vfs_calls (…) VALUES (…) ON CONFLICT (call_id) DO NOTHING`, compiled once for each dialect and run as the driver's `executemany` over the flush's calls. It then sends the same shape for `vfs_call_subjects`, on its key `(call_id, principal_id)`, over the flush's subject rows. A flush with no subject rows sends the first alone.

- **No statement grows with the flush.** Each is 36 and 3 bind parameters at any size.
- **A resend adds nothing.** A flush held for a retry sends its rows again, and `DO NOTHING` makes the second send leave what the first wrote.
- **Not the store's `upsert_rows`.** Its multi-row form was measured holding the event loop about 200 ms at 1,024 rows, and at 36 columns it passes SQLite's 32,766 variables (the action log's decision 14). The store gains `insert_new_rows(transaction, table, rows, *, key)` for the single-row form.

Measured at 1,000,000 standing calls: a flush of 1,024 calls with their subjects took 85 ms on SQLite and 54 ms on Postgres. With the subjects in a JSON column and no lookup index it took 22 and 33 ms.

### 14. Five indexes, and no more

| Index | On | Serves |
|---|---|---|
| the key of `vfs_calls` | `call_id` | The resend, and a lookup by id. |
| `ix_vfs_calls_started_at` | `started_at` | Every query that names a time. Part 8's removal goes by the key. |
| `ix_vfs_calls_actor` | `actor`, `started_at` | Every call one actor made, newest first or in a window. |
| the key of `vfs_call_subjects` | `call_id`, `principal_id` | The resend, and the subjects of one call. |
| `ix_vfs_call_subjects_principal` | `principal_id`, `started_at` | Every call made for one principal. |

The third and fifth are the ruling of 2026-12-12. Measured on both engines at 1,000,000 calls: an ordinary caller's day is found in 1 to 2 ms and a heavy caller's in 3 to 11 ms. Through the time index alone, each took 21 to 34 ms, because it reads every caller's rows of that day.

No index is made on `parent_call_id`, `session_id`, `job_id` or `request_key`. The calls of one line or one session are found within a time window, through the time index. Reason: each index is paid on every one of 150,000 calls a day. The spec that builds the job decides whether a job's calls want an index of their own.

### 15. A call is never failed, delayed or changed by its row

The wrapper builds the row after the verb has answered, raised or been cancelled, and returns the answer or re-raises exactly as it found it. A failure while building or putting the row is logged once at `WARNING` and the row is dropped. Until part 6 lands, a dropped row is counted in `KernelStore.dropped` (`store.py:209-211`) and in the process's log, as the plan says.

### 16. The log is kept where the kernel store keeps its records

Changed on 2026-12-12 by a ruling that [part 8](part-8-a-calls-row-is-kept-a-year-and-removed-by-destroy-and-a-host-may-keep-no-log.md) holds (its decision 3). The first form kept no log where the kernel store is not durable, and had the wrapper do nothing there.

The log's tables are the kernel store's, and they are made and written wherever the store is, in memory too. The wrapper gives every call an id and makes it the current call, whether or not a row is written (part 8, decision 2). Part 8 adds `log=False` and the removal of old rows. Until part 8 lands, the log is on everywhere and nothing removes a row.

### 17. Where the code lives

- **`src/vfs/call_ids.py`, new.** `Call`, the context variables for the current call and for a session's or a client's name, `current_call`, `current_call_id`, and the function that makes an id from a time. On the lint's ladder it joins the rung of `vfs.deadline` and `vfs.ops` (`tests/lint/test_code_shape.py:66`).
- **`src/vfs/call_log.py`, new.** `CallLog`, made from a kernel store; the path table of decision 6; the row of decisions 4 to 9; `LOG_PATHS` and `LOG_PATHS_CHARS`; and the class decorator `logs_calls`, which wraps every method named in `ALL_OPS | FRONT_METHODS` and the three mount methods with `functools.wraps`. It imports no SQLAlchemy. It joins the rung of `vfs.listing` and `vfs.shell`.
- **`src/vfs/models/kernel_rows.py`.** The two tables, the three indexes, the prefix and the format.
- **`src/vfs/kernel_store/calls.py`, new.** The kind `CALLS` and its write.
- **`src/vfs/kernel_store/store.py`.** `insert_new_rows`.
- **`src/vfs/deadline.py`.** `Stopwatch`.
- **`src/vfs/authority.py`.** `effective_caller`.
- **`src/vfs/base.py`.** The decorator on the class, one line that makes the `CallLog`, and one line in `_call_storage` that notes the mount.
- **`src/vfs/session.py`.** The session named around each forwarded call.
- **`src/vfs/mcp/serve.py`.** The client named around each served call.
- **`src/vfs/models/rows.py`.** The three `call_id` columns, the two indexes and the format.
- **`src/vfs/storage/backends/database/`.** `call_id` written by `versions.py`, by part 3's `rights_history.py` and by part 4's `trash_history.py`.

Reason for a decorator and not a line in each verb: 32 methods need the same begin and end, the drift test already pins the public surface to `ALL_OPS`, and a new op is then logged without being remembered.

## Cost

Named by the multiplier each rides on. The measurements are [the probe's](probes/part_5_output.md): 1,000,000 standing calls over seven days, 1,000 callers of whom 10 make 15% of the calls, one subject a call, text columns null, SQLite and PostgreSQL 16.16 on one machine.

| What | Per | Figure |
|---|---|---|
| A statement before the call returns | verb call | None. |
| Rows written behind | verb call | One call row and, on average, about one subject row: 150,000 and about 150,000 a day, 55 million of each at a year. |
| A flush | 1,024 calls | Two statements in one transaction. 85 ms on SQLite, 54 ms on Postgres, on the background task. At the peak of 20 calls a second, 1,024 calls arrive in 51 seconds. |
| Bytes standing, text aside | verb call | 551 on SQLite and 597 on Postgres: 83 to 90 MB a day and 30 to 33 GB at a year. |
| Of which the subjects table, its key and the two lookup indexes | verb call | 254 on SQLite and 303 on Postgres: 14 to 17 GB at a year. The call row with its key and time index is 297 and 295. |
| `call_id` on a version row | file write | 16 bytes in the row and one index entry, about 30 bytes as the 16-byte key measured: about 50 MB a day at a million writes. No statement is added: the column rides the insert the write already sends. |
| `call_id` on a trash change | trash change | 16 bytes and one index entry, 5,000 times a day. |
| A lock | everyone | None that a caller waits on. The flush holds the kernel store's writer for its own length; on SQLite that is the root's one writer, as for every kernel record. |

By arithmetic from part 4's measurement, not run: an index over 10,000 new rows cost about 20 ms there, against a 10,000-file write of 6 to 9 seconds.

## Left as it is

- **`vfs_version_subjects` and the caller's columns of a version row.** A version row still names its caller on every row. Whether a write names its caller once is [the spec on a write's files](../2026-12-12-the-files-one-write-call-changed-are-found-by-that-call/spec.md), choice 3.
- **`vfs_replays`.** A keyed call's stored answer gains no `call_id`. A call answered from it is a call of its own, with a row of its own.
- **`CallContext`.** The policy machinery's context is unchanged, and the parent link is the call log's own. Reason: `via` holds a line's text, and the row wants the line's id.
- **The answer a caller gets.** No answer gains a field. A caller does not learn its call's id from the answer.

## Tests

Each is written and seen failing before the code that passes it. The names are the tests' own.

In `tests/test_call_log.py`, on a file system over SQLite, with the store's clock and the deadline module's clock replaced:

- `test_every_op_leaves_exactly_one_row`, over every op of `ALL_OPS`, `cli` and the three mount methods.
- `test_a_read_is_a_row_and_a_refused_call_is_a_row`.
- `test_no_statement_is_sent_for_the_row_before_the_call_returns`, by counting the kernel store's statements.
- `test_a_verb_inside_a_line_names_the_lines_row_as_its_parent`, and `test_a_call_through_another_file_system_has_no_parent`.
- `test_the_row_names_the_actor_and_each_subject_is_a_row`, and `test_the_system_actor_writes_no_subject_row`.
- `test_the_first_sixteen_paths_of_a_batch_are_kept_and_all_are_counted`, at 10,000 entries.
- `test_an_iterator_given_as_a_batch_still_reaches_the_verb`.
- `test_a_policys_refusal_is_an_error_of_the_policy_kind`.
- `test_a_line_that_exits_one_is_ok_with_exit_code_one`.
- `test_a_raise_and_a_cancellation_pass_through_and_are_rows`.
- `test_rows_changed_counts_what_changed_and_is_null_for_a_read`.
- `test_a_call_through_a_session_names_the_session`, and `test_a_keyed_call_names_its_key`.
- `test_a_failure_while_building_the_row_changes_no_answer`.
- `test_every_name_in_the_path_table_is_a_path_parameter_of_its_op`, and `test_every_op_is_in_the_path_table`.

In `tests/kernel_store/test_calls.py`, on SQLite and, where its URL is set, on Postgres:

- `test_a_flush_of_1024_calls_sends_two_statements`.
- `test_a_flush_sent_twice_leaves_each_row_once`.
- `test_a_call_and_its_subjects_are_dropped_together`.
- `test_a_days_calls_of_one_actor_read_the_actor_index`, and `test_a_days_calls_for_one_subject_read_the_subject_index`, each by the engine's plan.
- `test_a_kernel_store_of_the_earlier_format_is_refused`.

In `tests/support/storage_contract.py`, so every storage that keeps versions answers alike:

- `test_every_version_a_call_writes_names_that_call`, at 3 files and, marked `slow`, at 10,000.
- `test_an_overwrite_names_the_new_call_and_the_old_version_keeps_its_own`.
- `test_a_write_on_a_storage_called_directly_names_no_call`.
- `test_a_rights_change_and_a_trash_change_name_their_call`.
- `test_a_write_adds_no_statement_for_its_call_id`, by count.

In `tests/mcp/`: `test_a_served_call_names_the_client`, and `test_a_client_name_that_is_not_lawful_is_left_null`.

## Scope

- `src/vfs/call_ids.py`, `src/vfs/call_log.py` and `src/vfs/kernel_store/calls.py`, new.
- `src/vfs/models/kernel_rows.py`, `src/vfs/kernel_store/store.py`, `src/vfs/deadline.py`, `src/vfs/authority.py`, `src/vfs/base.py`, `src/vfs/session.py`, `src/vfs/mcp/serve.py`.
- `src/vfs/models/rows.py`, and `versions.py`, `rights_history.py` and `trash_history.py` under `src/vfs/storage/backends/database/`.
- The tests above, and `tests/lint/test_code_shape.py` for the two new modules' rungs.

Not in scope:

- **Counting lost rows.** Part 6.
- **The text columns, and `version` and `vid`.** Part 7.
- **`log=False`, `log_lifetime` and the removal of old rows.** Part 8.
- **Filling `job_id` and `turn_id`.** The specs that build the job and the turn.
- **A method that reads the log.** The tables are read with plain SQL (the action log's decision 20, ruled).

## What the docs must say

- The reference page gains the two tables with every column, the five indexes, and the two queries "every call one actor made" and "every call made for one principal".
- It says that the log may lose rows and that a change's `call_id` may not, and shows the query from a call's id to the files it wrote.
- It gives the expression that turns a printed call id into the stored value on each engine.
- It says `client` is the client's own word, not verified.

## Earlier decisions this reverses

- **The action log's decision 6 and ruling 26's first clause:** subjects as JSON text. Reversed by the ruling of 2026-12-12; they are rows.
- **The action log's decision 11, on the id's type:** 26 characters of text. Reversed by the ruling of 2026-12-12; 16 bytes.
- **The action log's decision 15:** two indexes and no more. The ruling of 2026-12-12 adds one by actor and one by subject.
- **The action log's choice 13, in part:** the version on the call's row and not the call on the version's row. Ruled on 2026-12-12 that both stand.
- **The action log's decision 11, on what fills the columns:** `session_id` and `request_key` left for later specs. Both are filled here, because the handle and the keyed verbs are built.

## Not checked

- **The wrapper's own cost.** What building a row adds to a call was not measured here. The action log measured its parts on its own draft: 2.7 microseconds for an id, and 0.45 ms to count a 10,000-row result.
- **The log at a year.** The probe stood at 1,000,000 calls, a week. The lookups and the flush were not run at 55 million.
- **More than one subject a call.** The probe wrote one. A deployment whose callers act for many subjects writes that many more rows.
- **The index on `vfs_versions`.** Its cost on a 10,000-file write is arithmetic from part 4's probe and was not run.
- **Postgres versions other than 16,** and Postgres under psycopg.
- **The MCP library's field.** That its session keeps the client's name and version was read in the installed library, version 2.3.0, and not run against a client.
- **That a context variable set by the sync face's caller reaches the call.** The call begins inside the kernel's coroutine, which needs none; a session's handle on the sync face was not run.
- **This draft has had no review by a second reader.**

## One line

Every call leaves one row in the root's database, written behind it and found by actor or by subject through an index; and every version, rights change and trash change names its call in its own transaction, so the files of one write are found by that write for certain.
