# Every verb call leaves one row in a documented table, written behind the call and kept a year

A draft, written on 2026-12-05. It is not reviewed, and nothing is built. It was checked against `dev` at `64179203`. It serves roadmap story H0, gate b ([the roadmap](../../context/standards/roadmap.md), `:300-312`). No earlier spec is converted: the story had none. It rests on the kernel store as built on `dev` (`src/vfs/kernel_store/`), on [the study of what a log row per call costs](../2026-11-21-what-a-log-row-per-call-costs/research.md), on the rulings of 2026-12-05 that decisions 1, 3 and 16 state, and on two probes run for this spec on SQLite 3.53.1 with SQLAlchemy 2.0.52 and Python 3.13.18. The probes and what they printed are in [probes/](probes/output.md). No Postgres server was reached in writing it.

## The outcome wanted

An operator opens the database vfs already runs on and reads one table, `vfs_calls`. The table holds one row for every verb call of the last year: who called, which verb, on which path or how many paths, how many rows came back, how many changed, whether the call was refused and with which error kind, when it began and how long it took. A read leaves a row as a write does. A 10,000-file write leaves one row, not ten thousand. A shell line leaves one row, and each verb it called leaves one more that names the line.

The operator asks plain SQL: calls per actor per day, the slowest verbs, the refusals of one caller this week, everything one line did. No vfs method is needed to read the table, and the table's columns are documented and promised.

The caller pays nothing it can see. No call sends a statement for its row before it returns, no call is failed by its row, and a host that will not pay for the log turns it off with one argument.

## Builds on

- **The kernel store, built on `dev`.** `KernelStore.put_behind` adds a row to a buffer, sends nothing and awaits nothing (`src/vfs/kernel_store/store.py:395`). One task for each file system empties the buffer, at most `FLUSH_ROWS` (1,024) rows a flush (`src/vfs/kernel_store/behind.py:44`), and the buffer holds at most `BEHIND_CAPACITY` (16,384) rows and drops its oldest past that (`behind.py:47`, `:172-190`). The destroy pass removes expired rows a `DESTROY_CHUNK` (5,000) at a time, a commit a chunk (`src/vfs/kernel_store/destroy.py:41`, `:101-131`). [The kernel store's spec](../2026-11-22-the-kernel-keeps-records-of-its-own/spec.md) decides all of it: decision 4 (the place on SQLite is the mount's own file), 13 (one buffer, one task), 14 (every record written behind may be dropped), 15 (a failed flush is held or dropped), 17 (only the public act removes).
- **The cost study, done.** [What a log row per call costs](../2026-11-21-what-a-log-row-per-call-costs/research.md) answered GO for rows written behind and NO-GO for a synchronous row for each call (`:9`, `:15`). This spec takes its bar: a read adds no synchronous statement.
- **`owner_key`, specified on `dev` and not built.** [The session spec](../2026-11-22-a-session-is-stored-named-and-forked/spec.md), decision 6, defines `owner_key(authority)`: the SHA-256, in hexadecimal, of the canonical JSON of `["vfs.owner.v1", actor.sub, sorted subject names]`, 64 characters. This spec stores that value. Whichever of the two is built first adds `owner_key` to `src/vfs/authority.py`, exactly as decision 6 of that spec words it; the other uses it.
- **The lines the kernel module must give back, specified on `dev` and not built.** `src/vfs/base.py` is 3,222 lines and its entry in `MODULE_LINE_BASELINE` is 3,222 (`tests/lint/allowlist.py:31`), so one more line fails the lint. [The kernel module gives back the lines its records added](../2026-11-24-the-kernel-module-gives-back-the-lines-its-records-added/spec.md) frees about thirty. This spec adds about ten lines to `base.py` (decision 23). Build order: that spec first, then this one.
- **Sessions, turns, jobs and keyed calls, specified on `dev` and not built.** This spec declares the four columns they fill (`session_id`, `turn_id`, `job_id`, `request_key`) and the one seam they fill them through (decision 11). None of them is waited for. The widths are theirs: a session id and a turn id are at most 255 characters ([the session spec](../2026-11-22-a-session-is-stored-named-and-forked/spec.md) `:244`, [the turns spec](../2026-11-22-a-session-works-in-turns-and-rewinds-or-forks-at-one/spec.md) `:172`), a job id is `String(32)` ([the jobs spec](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md) `:133`), a request key is at most 255 ([the keyed-call spec](../2026-11-25-a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back/spec.md) `:34`).
- **The automatic emptying of the trash, specified on `dev` and not built.** Nothing on `dev` calls the destroy pass unasked ([the trash is emptied without being asked](../2026-11-24-the-trash-is-emptied-without-being-asked/spec.md)). This spec does not wait for it: until it is built, rows are removed when a host calls `destroy` on the root's trash (decision 19).

## Terms

- **A call.** One entry into one routed op of a file system (`ALL_OPS`, 25 names, `src/vfs/ops.py:118`) or into `cli` (`FRONT_METHODS`, `ops.py:126`), from its first line to its return, its raise or its cancellation.
- **The log.** The table `vfs_calls` and the code that writes it. The roadmap calls it the action log.
- **Written behind.** Put in the kernel store's buffer by `put_behind` and written later by the store's task, in a transaction of the store's own.
- **The place.** The database the kernel store keeps its records in, which the root storage names (`RecordPlace`, `src/vfs/storage/protocol.py:715`). It is durable when it outlives the process.
- **The destroy pass.** The kernel store's removal of expired records, `KernelStore.destroy_expired` (`store.py:457`).
- **An operator.** Whoever holds SQL access to the database a deployment runs on.

## What the code does today

- **No call is recorded.** The kernel store builds one table, `vfs_kernel_meta` (`src/vfs/models/kernel_rows.py:61-70`). No kind is registered to be written behind and no destroyer is registered, so `destroy_expired` returns 0 at once (`store.py:467-468`). A file system that only reads and writes never opens the store's engine (`tests/kernel_store/test_store.py:129`).
- **Every call enters through a public coroutine of `AsyncVirtualFileSystem`.** `read` is at `src/vfs/base.py:831`, `write` at `:965`, `destroy` at `:1215`, `cli` at `:1792`, `run` at `:1812`. The sync face forwards to the same coroutines on a loop of its own. Every storage is reached through one function, `_call_storage` (`base.py:2984`).
- **A shell line calls the public verbs.** `cli` runs the line in `run_cli`, and the line's host awaits `fs.write`, `fs.read` and the rest on the caller's task (`src/vfs/shell/host.py:473`, `:598`). A line makes at most `verb_calls` verb calls, 10,000 by default (`host.py:270`; the default was read from the extension by a probe).
- **The kernel calls its own verbs twice.** `add_mount` calls `self.mkdir` as the caller (`base.py:403`). `remove_mount` calls `self.delete` as the admin authority (`base.py:451`).
- **Who called is an `Authority`.** It holds an actor, subjects, a provenance and an optional source identity (`src/vfs/authority.py:169-173`). A principal's kind is one of `user`, `service`, `system`, `anonymous` (`:48`) and a provenance one of `edge`, `constructed`, `system` (`:53`). There are at most 64 subjects (`:73`) and a principal's name is at most 255 characters (`:77`). `Principal("a\x00b")` is accepted (run), though neither a NUL nor an unpaired surrogate can be stored in a Postgres text column (`:86`). `caller_for` names the caller of a call and writes a `DEBUG` record when it falls back to the default (`:336-353`).
- **A result says how a call fared.** `Result.observations` are the rows, each with a status of `created`, `updated`, `unchanged`, `deleted`, `destroyed` or none (`src/vfs/models/entry.py:487`). `Result.errors` holds classified errors, each with a kind and `is_fatal` (`src/vfs/result_errors.py:421`, `:454`). `LineResult` adds `exit_code` (`host.py:175`).
- **Version rows already say who changed a body.** `vfs_versions` holds the actor, the provenance and the source identity of each stored version, and `vfs_version_subjects` its subjects (`src/vfs/models/rows.py:546-578`). Nothing says who read, listed, searched or was refused, nor how long anything took.
- **Three lints bound where the log's code may live.** Only `src/vfs/deadline.py` and the renderers may name the monotonic clock (`tests/lint/test_code_shape.py:672-690`). No file under `src/vfs/kernel_store/` may read a second clock or hold the word "sweep" (`:692-710`). `base.py`, the session and the sync face import no SQLAlchemy (`:712`).
- **`KernelStore.upsert_rows` holds the event loop while it compiles.** A flush of 1,024 rows of 26 columns through `upsert_rows` is one statement of 26,624 bind parameters, and the loop's thread was paused 199.6 ms while it was compiled (run, [probes/output.md](probes/output.md)).

## The problem

An operator of the reference deployment cannot answer the first questions asked of a governed store: who read this file, what did this caller do yesterday, which calls were refused, which verb is slow. The rule of 2026-10-28 makes analytics, and the elapsed time of every call, a must for 0.1.0 (`context/standards/roadmap.md:304`), and the log was the largest piece of 0.1.0 with no spec ([the ranking](../2026-11-26-the-backlog-ranked-on-a-path-to-0-1-0/ranking.md) `:130`).

The scale sets the shape. The reference deployment makes about 150,000 verb calls a day, about 20 a second at peak, and three in four are reads. A row for each call is about 55 million rows standing at a year. A row written inside the call would make every read a writer: the study measured a read's median going from 70 ms to 856 ms on SQLite during a batch (`research.md:15`). So the row must cost the call nothing synchronous, the table must stay small enough to index twice and no more, and its removal must be a bounded statement that no reader waits behind.

## Decisions

### 1. Every verb call leaves one row, reads included; the log is on by default; rows are kept a year; the table is documented so that an operator can query it

Decided 2026-12-05: every verb call leaves one row, reads included; the log is on by default; rows are kept a year; the table is documented so an operator can query it. The reason given with the ruling is the question the log must answer: who did what, to how many rows, how long it took, for every call made. The lifetime was first ruled as 30 days, the roadmap's lean, and was ruled again the same day as a year. Reason for a year: a deployment that must account for what its callers did is commonly asked for twelve months of it, and a year of rows is about 1% of the bytes of the bodies they describe (Cost). Two forms were not taken: a log of mutations and tool calls only, and moving the log to 0.2 (`ranking.md:130`, choice 6). Every later decision is this spec's way of meeting the ruling.

### 2. A call is one entry into a routed op or into `cli`, and it leaves exactly one row

One row is written for each call, never for each row touched, each mount asked or each statement sent. A page of a listing is a call, so each page is a row. Reason: the ruling counts calls, and roadmap rule (i) says the same (`roadmap.md:304`). The edges are decided so:

- **A verb called inside a line is a row.** A line of five verb calls leaves six rows: the line's and five that name it (decision 11). Reason: the line's host calls the public verbs, and a row for each is what tells an operator what a line did.
- **A verb the kernel calls for itself is a row.** The `mkdir` of `add_mount` and the `delete` of `remove_mount` are rows by the authority they ran as, with no parent. Reason: they are entries into a routed op, and a delete by the admin authority is a fact an operator wants.
- **A management method is not a call.** `add_mount`, `remove_mount`, `update_mount`, `install_extensions`, `close`, `locate` and `locate_edge` (`ops.py:121-123`) leave no row of their own. Reason: the ruling says verb call, and they route no op.
- **A method called on a storage directly is not a call.** A rebuild, an index pass and any other method a host calls on a storage object leave no row. Reason: no router is entered. The consequence is costed below: the index passes and the daily rebuild add nothing to the log.
- **The sync face and a session add no row.** Each forwards to the kernel's coroutine, where the one row is made.

### 3. Every row is written behind, a change's as a read's; no call sends a statement for its row before it returns

Decided 2026-12-05, against roadmap rule (iii): every row is written behind, and the log is a record for analytics that may lose rows, not a ledger and not the record a stopped run resumes from. The row is built when the call ends and handed to `put_behind`. No claim is written before a change and no completion is written with it. This departs from roadmap rule (iii), which claims an effect before it is entered and completes it after, synchronously (`roadmap.md:304`), from the story's "the log is the checkpointer" (`roadmap.md:304`), from the overview of the jobs and sessions specs ("A change writes its records with the change", [overview](../2026-11-22-the-specs-for-jobs-and-sessions/overview.md) `:101`), and from the kernel store's spec, which expected the log to write twice for each change (`spec.md:174`). The reasons:

- **A claim would not make the log certain.** A crash between a claim and its completion leaves a row marked as running, which says that a change may or may not have happened. A record is certain only when it is written in the transaction of its change, so that both happen or neither does. The log cannot be: its table is in the root's place, and a change commits on its own mount.
- **What must be certain is written with the change, by the mount.** `vfs_versions` already is. A rights change is not: a revoke and a member's removal each delete their row and leave nothing behind (`src/vfs/storage/backends/database/rights.py:1058`, `:1208`). That history is the mount's to keep, in the change's own transaction, and [a spec of its own](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md) holds it.
- **Nothing resumes from the log.** The jobs and sessions specs keep what a stopped call resumes from in tables of their own (`vfs_jobs`, `vfs_job_pages`, `vfs_job_replies`), and a keyed call's answer is stored on its mount with its change. None of them reads `vfs_calls`.
- **The precedent for a record of every call is a bounded buffer that may drop.** The Kubernetes API server's webhook audit backend batches by default, holds 10,000 events and drops past that, and offers a blocking mode as a setting ([Kubernetes auditing](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/)). SQL Server Audit queues for one second by default and is synchronous only when `QUEUE_DELAY` is 0 ([CREATE SERVER AUDIT](https://learn.microsoft.com/sql/t-sql/statements/create-server-audit-transact-sql)). The systems that write synchronously for every step, Temporal and DBOS, do so because the record is what a run replays from.
- **A call is never failed by its log.** A claim written first can only be honoured by refusing or delaying the change when the claim cannot be written. On SQLite the claim would wait for the file's one writer, which a 10,000-file batch holds for about 8 seconds (kernel store spec `:181`).
- **Two synchronous statements have a measured price.** On Postgres under 32 callers they moved a one-file write's median from 188 ms to 338 ms (`research.md:11`). The reference deployment makes about a million file writes a day.
- **A body change is attributed already.** `vfs_versions` is written in the change's own transaction and names its actor. The log adds reads, refusals, counts and times; it is not what proves a write happened.
- **This side is the one that can be tightened later.** A synchronous record for some verbs can be added without changing a column. A synchronous record once promised cannot be taken away.

What follows from it: a row is a record that may be dropped (decision 16), and the log is not a ledger that a later feature may replay from. A feature that needs a record that cannot be lost writes one of its own with `commit` or `record_after`, keyed by this call's id (decision 11).

### 4. The table is `vfs_calls`, a kernel table in the root's place

The table is built with the kernel's other tables, in the place the root storage names: the mount's own file on SQLite and the root's schema on Postgres. `KERNEL_TABLE_PREFIXES` gains `"vfs_call"` (`kernel_rows.py:30`), and no table of a mount begins so (every table name under `src/` was listed). `KERNEL_FORMAT_VERSION` rises by one (`kernel_rows.py:27`), as the maintainers' page requires of a change that adds a kernel table (`documentation/maintainers/kernel-store.md:42`). `KernelTables` gains the field `calls`. The store's refusal of another format (`store.py:782-783`) says "no session, job or call is kept until it is made again". Reason for the place: the ruling of 2026-11-23 put every kernel record in the root's place (kernel store spec, decision 4), and an operator finds the log in the database already run. Reason for a name of its own and not `vfs_kernel_calls`: this is the one kernel table an operator is told to read, and `vfs_session` and `vfs_job` already have prefixes of their own.

### 5. The table has 26 columns

Every column but `call_id`, `started_at`, `verb`, `status`, `actor`, `actor_kind`, `provenance`, `subjects`, `owner_key`, `mounts` and `path_count` may be null. `BytewiseString` is the tree's type for text compared byte for byte (`rows.py:170`).

| Column | Type | What it holds |
|---|---|---|
| `call_id` | `BytewiseString(26)`, primary key | The call's id: a ULID as 26 characters of text. |
| `parent_call_id` | `BytewiseString(26)` | The id of the call this one was made inside; null at the top. |
| `started_at` | `DateTime(timezone=True)` | When the call began, by the store's clock. |
| `elapsed_ns` | `BigInteger` | How long the call ran, in nanoseconds; null only when the stopwatch could not be read. |
| `verb` | `String(32)` | The op's name, or `cli`. |
| `status` | `String(16)` | `ok`, `error`, `raised` or `cancelled`. |
| `error_kind` | `String(64)` | The kind of the first fatal error; null when there is none. |
| `exit_code` | `Integer` | A line's exit code; null for every verb but `cli`. |
| `rows` | `Integer` | How many observations the result held; null for `cli` and where no result came back. |
| `rows_changed` | `Integer` | How many of them changed something; null for a read op and for `cli`. |
| `actor` | `BytewiseString(255)` | The actor's name. |
| `actor_kind` | `String(16)` | `user`, `service`, `system` or `anonymous`. |
| `provenance` | `String(16)` | `edge`, `constructed` or `system`. |
| `subjects` | `Text` | The subjects' names as canonical JSON, sorted. |
| `owner_key` | `BytewiseString(64)` | `owner_key(authority)`. |
| `source_identity` | `String(255)` | The authority's source identity. |
| `mount` | `BytewiseString(1024)` | The path of the one mount asked; null when none or several were. |
| `mounts` | `Integer` | How many distinct mounts the call itself asked. |
| `path` | `BytewiseString(1024)` | The path, when the call named exactly one. |
| `target` | `BytewiseString(1024)` | The second path of a single move, copy or edge. |
| `path_count` | `Integer` | How many paths the call named. |
| `paths` | `Text` | The first paths of a batch, as a JSON array; null unless the call named more than one. |
| `session_id` | `BytewiseString(255)` | The session, when one made the call. |
| `turn_id` | `BytewiseString(255)` | The turn, when one was open. |
| `job_id` | `BytewiseString(32)` | The job, when one made the call. |
| `request_key` | `BytewiseString(255)` | The caller's key for a keyed call. |

Reason for one wide table and no child table: one insert for each row and one table to document. The departure from `vfs_version_subjects`, which keeps subjects as rows (`rows.py:572-578`), is named in decision 6. Reason for text ids and not the tree's binary `ULIDKey` (`rows.py:241`): the reader is an operator with a SQL prompt, and [the run record's spec](../2026-11-25-every-shell-call-leaves-a-run-record-as-rows-in-the-root-bindings-storage/spec.md) already words the call id as 26 characters of text (`:32`).

### 6. Who called: the actor, its kind, the provenance, the subjects as sorted JSON, the owner key and the source identity

The caller is the authority the call ran as: the one it named, else the file system's default, else the anonymous caller. `subjects` is `json.dumps(sorted(names), ensure_ascii=False, separators=(",", ":"))`, so the calls of one actor acting alone are `subjects = '["alice"]'` on both engines, and each engine's JSON functions read the rest. `owner_key` is the equality key for "this actor with exactly these subjects". A principal's scopes are never written. Reasons:

- **JSON text and not a child table.** A child table doubles the inserts of a flush and multiplies the rows by the subjects of a call. The widest value is bounded by the authority: 64 names of 255 characters, about 16 KB.
- **`owner_key` beside the names.** The sessions and jobs specs key ownership on it, so a join from a session or a job to its calls is an equality on one column.
- **A silent naming of the caller.** `caller_for` writes a `DEBUG` record each time it falls back to the default (`authority.py:351`). `src/vfs/authority.py` gains `effective_caller(authority, default)`, which returns the same authority and logs nothing, and `caller_for` calls it. The log calls `effective_caller`, so a logged call writes no second `DEBUG` record.
- **Built once for each authority.** The six values are made by one function behind `functools.lru_cache(maxsize=1_024)`, keyed on the authority, which is hashable (run). A thousand callers fit, and the rows of one caller share one `subjects` string in memory.

### 7. What was asked: the verb and a bounded summary of its paths

`verb` is the op's name. The paths are read from the call's own arguments, by the table below, before the verb runs. Each is normalized with `resolve_path` (`src/vfs/paths.py:400`); a path that does not resolve is counted and not stored.

| Verbs | One path | Second path | A batch |
|---|---|---|---|
| `read`, `stat`, `ls`, `delete`, `restore`, `edit`, `traverse` | `path` | | `observations` |
| `write` | `path` | | `entries` |
| `tree`, `mkdir`, `destroy`, `run`, `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` | `path` | | |
| `move`, `copy` | `src` | `dest` | `moves`, `copies` |
| `mkedge`, `rmedge` | `source` | `target` | `edges` |
| `glob`, `grep`, `search` | | | `paths`, else `observations` |
| `cli` | `cwd` | | |

- **One path.** `path` holds it, `target` holds the second where there is one, `path_count` is 1 and `paths` is null.
- **A batch.** `path_count` is the batch's length. `path` holds the path when the length is 1. `paths` holds the first paths when it is more: at most `LOG_PATHS = 16`, and at most `LOG_PATHS_CHARS = 2_048` characters of JSON, the list ending before the path that would pass it. An element's path is the element when it is a string, else its `path`, `src` or `source`, else the first of a pair.
- **No path.** A `grep` with no `paths` has `path_count` 0 and both columns null.
- **A batch that is not a list.** The kernel already makes a batch argument a list once, so that a generator is not used up by its checks (`base.py:1947-1957`). The log's wrapper makes that list first, inside the call, when the argument is an iterable that is neither a list nor a tuple, and hands the list on. Reason: the log may not read a once-only iterable that the verb must read again.

Reason for sixteen: roadmap rule (ii) leans to it (`roadmap.md:304`), and with the character bound it holds a row under about 6 KB of text at its worst. Reason for the first and not a sample: the first cost no pass over the batch.

### 8. Which mount: the one mount the call asked, and how many it asked

`_call_storage` tells the current call the mount path of each storage it reaches. `mounts` is the number of distinct mounts the call itself asked. `mount` is that mount's path when the number is 1. A call refused before any storage has `mounts` 0. A line asks no storage itself, so its row has `mounts` 0 and the rows beneath it hold the mounts. Reason: the mount is where a deployment's cost and rights are divided, and a fan-out to forty mounts is one fact, not forty names.

### 9. How it fared: a status, the first fatal kind, and two counts

- **`status`.** `ok` when the result's `success` is true. `error` when it is false. `raised` when the verb raised. `cancelled` when it was cancelled. The raise and the cancellation pass through unchanged.
- **`error_kind`.** The kind of the first error whose `is_fatal` is true; null when there is none, and null for `raised` and `cancelled`. No message is stored.
- **`exit_code`.** `LineResult.exit_code`, for `cli` only.
- **`rows`.** `len(result.observations)`; null for `cli`, whose verbs hold their own.
- **`rows_changed`.** The observations whose status is `created`, `updated`, `deleted` or `destroyed`; null for the ops of `READ_OPS` and for `cli`, so a read's rows are never walked. The walk over a 10,000-row result took 0.45 ms (run).

Reason for two counts: "to how many rows" has two honest answers for a write that found a third of its files unchanged. A batch that was partly refused shows as `status = 'error'` with `rows` below `path_count`. Statements issued and bytes moved are not columns (roadmap rule (ii) names both): counting statements needs a hook on every engine of every mount for every call, and neither is named by the ruling. Both can be added as columns later.

### 10. When and how long: the store's clock for the start, a stopwatch in the deadline module for the length

`started_at` is `KernelStore.now()` read when the call begins (`store.py:214`), the one clock every kernel record compares with, and the one a test replaces. `elapsed_ns` comes from a new `Stopwatch` in `src/vfs/deadline.py`: `Stopwatch.start()` reads that module's `monotonic` once, and `elapsed_ns()` reads it again and returns whole nanoseconds. Reason for the module: it is the one home of the monotonic clock under the lint, and "a test drives all of them through one fake clock patched here" (`deadline.py:14-16`). Reason for nanoseconds as an integer: the roadmap names `elapsed_ns`, and integers sum exactly in SQL. The length is the whole call as its caller saw it, waits included.

### 11. How rows are tied together: a call id, a parent, and four columns other work fills

- **`call_id`.** `str(ULID())` from `python-ulid`, already a dependency, made when the call begins. It took 2.7 microseconds (run).
- **`parent_call_id`.** A `ContextVar` in `src/vfs/call_log.py` holds the current `Call`. A call that begins while another call of the same file system is current takes that call's id as its parent. A call made through one file system from inside a call of another has no parent. Reason: a parent in another database's table would name a row the reader cannot find.
- **The seam.** `current_call()` returns the current `Call` or `None`. A `Call` has `call_id`, `parent_call_id` and four fields that may be set until it ends: `session_id`, `turn_id`, `job_id` and `request_key`. The session, turns, jobs and keyed-call specs set them when they are built; until then the four columns are null. Reason for declaring them now: a column added later is a format change, and the four ids are already specified with their widths.
- **A line's steps.** The rows of a line are the rows whose `parent_call_id` is the line's `call_id`. The line's own row never holds the line's text (decision 12).

A row is put when its call ends, so a parent's row is put after its children's and may be written in a later flush, or dropped while they are kept. The table promises no order and no parent row.

### 12. What is never written

No row holds any of: a body (`content`, `data`, an edit's `old` and `new`, `stdin`); a pattern of `glob` or `grep`, a `search` query, or any filter argument; the text of a shell line, its `stdout` or its `stderr`; a tool's `arguments`; the principal, the level, the posture, the group or the member of a grant op; an error's message or an exception's text; a scope, a token, a credential or a URL. Reasons: a body and a pattern are the user's content, and a search query is as often a question in the caller's own words as a name; a line's text holds whatever its author typed, a here-document included; an error's message may quote any of them. Roadmap rule (ii) says "Never a body, never a credential, never a token". What the log keeps of a call's arguments is its paths, and nothing else.

### 13. Every text value is made storable before it is put

Before a row is put, each text value is clipped to its column's width and has each NUL and each unpaired surrogate replaced with U+FFFD. Reason: one value Postgres refuses would fail the whole flush it rides in, the store would then try each kind alone and drop every row of this kind in that flush (kernel store spec, decision 15), and a principal's name may hold a NUL today (run). The function, `storable`, lives beside the kind in `src/vfs/kernel_store/calls.py`.

### 14. A flush is one single-row statement, compiled once and run by the driver for each row

The kind is `CALLS`, registered with `key=("call_id",)`. Its write is one `INSERT INTO vfs_calls (…26 columns…) VALUES (…26 binds…) ON CONFLICT (call_id) DO NOTHING`, built once for each dialect and executed with the flush's rows as the driver's `executemany`. Reasons:

- **No statement grows with the batch.** The statement is 26 bind parameters at any flush size, against budgets of 32,700 and above. A flush of 1,024 rows is one execution of it over 1,024 rows (run).
- **`upsert_rows` holds the event loop.** The store's own multi-row upsert compiled 26,624 binds on the loop's thread and paused it 199.6 ms at 1,024 rows. The single-row form paused it 11.1 ms, and a flush of one row 0.9 ms (run).
- **A resend must add nothing.** A flush held for a retry sends its rows again (`behind.py:481-489`), and the store's plain `insert_rows` would then fail the flush on the primary key. With `DO NOTHING` three rows flushed twice left three rows (run).
- **A key marks the kind safe to send again.** [The spec for a store commit whose connection drops](../2026-12-03-a-kernel-store-commit-whose-connection-drops-is-not-retried-blindly/spec.md) leaves open what the writer does with a doubt, and says a resend "is safe only for a kind with a key" (`:29`). This kind has one, whichever way that is ruled.

### 15. Two indexes: the primary key and `started_at`

The primary key serves the resend and a lookup by id. `ix_vfs_calls_started_at` serves the destroy pass and every query that names a time window. No other index is made. Reasons: each index is paid at every insert, 150,000 to 200,000 times a day, and both of these grow at their right edge, because a ULID begins with its millisecond and time moves forward. Measured on SQLite at 152,053 rows, each cost 40 bytes a row, and a day's calls for each actor took 50.7 ms and one caller's day 19.6 ms through the time index alone (run). The calls of one line are found by `parent_call_id` within the line's own time window: 0.8 ms, against a scan of the whole table with no window (run). An index on `(actor, started_at)` or on `parent_call_id` is the operator's to add where a workload wants it; the reference page says so. Each would add about a tenth to the table's size.

### 16. A call is never failed, delayed or changed by its row; what is lost is counted and said

- **The buffer is full.** Past 16,384 waiting rows the oldest are dropped (`behind.py:172-190`). The newest calls are kept.
- **The store cannot be written.** The flush is held and tried again while a retry can clear the failure, and the rows wait in memory up to the bound (kernel store spec, decision 15). On SQLite this is what a batch that holds the file's writer does to the log.
- **The process ends.** A `close` flushes what waits within its budget and drops and counts the rest (`store.py:502`). A crash loses the buffer and the flush in flight: at most 16,384 rows, and in ordinary running a handful.
- **The log's own code fails.** The wrapper catches any exception raised while a row is built or put, counts it in `CallLog.failed`, and writes one `ERROR` record with the traceback on the logger `vfs.call_log` the first time. The call's result or raise is returned as it was.
- **How a loss is counted.** `KernelStore.dropped` counts every row dropped, for any reason (`store.py:200`). The store's writer says each loss on the loggers under `vfs.kernel_store`: a `WARNING` when a flush is first held, an `INFO` with the count when it is written again, an `ERROR` when a flush can never land, and a `WARNING` with the count at close (`behind.py:55-61`).
- **One gap is closed.** A row dropped by the bound alone, with no failed flush, is counted today and said by no record. `BehindWriter.put` gains one `WARNING`, the first time the bound drops a row while no flush is held: "the kernel store at %s is written more slowly than records arrive; the oldest are dropped past %d". When the buffer is next emptied it writes one `INFO` with the count dropped since. One pair for each episode, however many rows it loses.

Decided 2026-12-05, against the side first taken: a loss is recorded where a reader of the table can see it, and not in the process's log alone. As first written, no row in SQL recorded a loss, so a reader could not tell from the table that rows were missing. Reason: a log that may lose rows (decision 3) is honest only when it says that it did, and a gap nobody can see is worse than a gap. The form of that record, a row, a column or a table of its own, is not yet decided; this decision, the tests of a dropped row and the reference page are rewritten when it is, and until then this paragraph wins over the bullets above where they differ.

### 17. On by default, turned off by `log=False`

`AsyncVirtualFileSystem` and `VirtualFileSystem` gain `log: bool = True`. With `log=False` the file system makes no row, registers no kind and no destroyer, wraps no call beyond one check, and never opens the store's engine on the log's account. `current_call()` then returns `None`. Rows an earlier run left are not removed by such a file system; they are removed by one with the log on, or by the operator's own `DELETE`. Reason: the ruling makes it the default, and roadmap rule (v) names the argument. Reason that off means nothing at all: a host that turns the log off is saying it will not pay for it, and a destroy of the trash must not open a store that nothing else uses.

### 18. A place that is not durable keeps no log

When the root's place is in memory (`RecordPlace.durable` false, `protocol.py:736`, `:741`), the file system makes no row and registers nothing, as with `log=False`. Reason: the log is read with SQL and by nothing else (decision 20), and no SQL reader can reach a private database in the process's memory, so every row would be written for nobody. It also keeps a second engine and a flush out of every demo and every in-memory test. This departs from roadmap rule (iv), under which such a root "logs in process only". No warning is written; the reference page and the production guide say that the log needs a root on a database.

### 19. Rows are removed after `log_lifetime`, a year by default, by the destroy pass

Both constructors gain `log_lifetime: timedelta | None = timedelta(days=365)`; the default is the constant `LOG_LIFETIME` in `src/vfs/call_log.py`. `None` keeps every row until the operator removes it. A lifetime that is not above zero raises `ValueError` at construction. When the log is on, the place is durable and a lifetime is set, the file system registers one destroyer, named `calls`:

- **The statement.** `delete_where(calls, key=call_id, where=started_at <= now - log_lifetime, limit=limit, order_by=started_at)` (`store.py:344`): one `DELETE` of three bind parameters that removes at most 5,000 rows, oldest first, in a commit of its own. It ran in 15.3 ms on SQLite and used the time index (run).
- **Who runs it.** The destroy pass, which only the public `destroy` of the root's trash calls (`base.py:1250`, `store.py:457-475`). Nothing is removed until a host calls it. The production guide says to call it daily. When the trash is emptied unasked, the log's rows go with it and this spec changes nothing.
- **What bounds a pass.** The pass reads the clock once (`destroy.py:120`), so it removes what had expired when it began and does not chase what expires while it runs. Each chunk is one transaction, and the store's own flush goes between two chunks (`store.py:474`). A pass that is cancelled or fails has kept every chunk it committed, and the next pass goes on.
- **A root that cannot destroy.** A root that masks `destroy` runs no pass (`base.py:1238`). Its operator removes rows with `DELETE FROM vfs_calls WHERE started_at < …`, which the reference page gives.

Reason for a `timedelta`: the store's other lifetimes are `timedelta`s (`job_lifetime`, `session_lifetime`), and an operator who wants seven days or ninety writes it without a second unit. The roadmap's `LOG_RETENTION_DAYS` is not made. Reason for no row cap on a pass: a cap would become a ceiling on the calls a day that a daily pass can keep up with.

### 20. The table is read with plain SQL; no method and no path reads it

No `fs.calls`, no `/.vfs/log`, no served tool and no program reads the log. This departs from roadmap rule (vi) and from D53 as amended, which add a management method for the system actor ([decisions b](../2026-11-25-the-backlog-converted/decisions/b-the-durable-run-and-the-action-log.md) `:91-97`). Reasons:

- **The ruling asks for a table an operator can query.** SQL already filters, groups, joins and pages, on tools the operator has. A method would be a second query language with seven arguments, a page key, a rights rule and a refusal for `log=False` to specify, test and freeze.
- **The constitution's first article is kept by adding nothing.** Everything first-class is addressable by a path in the one namespace ([constitution](../../context/standards/constitution.md), Article 1, `:11-21`). The kernel store's decision 1 already rules that a record is not first-class and has no path (`spec.md:94`). The log is a record. A method that named rows by anything but a path would be the parallel naming system the article forbids.
- **It is the additive side.** A method or a view can be added in any release. A method once frozen cannot be removed.

The promise, from the first beta: no column of `vfs_calls` is renamed, removed or changed in meaning, and columns may be added. Until the first release a format change refuses the store whole, as for every kernel table, and names `vfs_calls` among the tables to drop. The table names files and callers, so `SELECT` on it is the operator's to grant: on Postgres it lies in the root's schema and follows that schema's rights, and on SQLite whoever can open the file can read it. The reference page says both.

### 21. The system authority's calls and the default authority's calls are rows like any other

A call by the system authority is a row with `actor_kind = 'system'` and `provenance = 'system'`. A call that names no authority is a row by the default authority, or by the anonymous caller. Nothing is left out. Reason: the system authority passes every rights check, which is the reason to see what it did, and "every verb call" has no exception in the ruling.

### 22. Each process buffers for itself, and the table promises no order

Many processes on one database each hold a buffer and a task, and each writes its own rows. Two rows collide only if two ULIDs do: 80 random bits within one millisecond. A collision would silently keep the first row. Rows arrive out of order across processes and within one flush, so a reader orders by `started_at` and never by arrival.

### 23. Where the code lives

- **`src/vfs/models/kernel_rows.py`**: the table, its index, the prefix and the format version.
- **`src/vfs/kernel_store/calls.py`**, new: the kind `CALLS`, its statement, `storable`, and `calls_destroyer(lifetime)`. It reads no clock; the pass hands it `now`.
- **`src/vfs/kernel_store/behind.py`**: the two records of decision 16.
- **`src/vfs/call_log.py`**, new: `CallLog` (made by `CallLog.for_kernel(store, log=, lifetime=)`, which returns `None` when nothing is kept), `Call`, `current_call`, the path table of decision 7, `LOG_PATHS`, `LOG_PATHS_CHARS`, `LOG_LIFETIME`, and the class decorator `logs_calls`, which wraps every method named in `ALL_OPS | FRONT_METHODS` with `functools.wraps`. It imports no SQLAlchemy. In the lint's ladder it joins the rung of `vfs.listing` and `vfs.shell`, above the kernel store and below `vfs.base` (`test_code_shape.py:59-87`).
- **`src/vfs/deadline.py`**: `Stopwatch`.
- **`src/vfs/authority.py`**: `effective_caller`, and `owner_key` if the session spec has not added it.
- **`src/vfs/base.py`**: the decorator on the class, the two constructor arguments with their docstring lines, one line that makes the `CallLog`, and one line in `_call_storage` that notes the mount. About ten lines, after the lines given back.
- **`src/vfs/sync.py`**: the same two constructor arguments, forwarded.

Reason for a decorator over the ops and not a line in each verb: twenty-six methods each need the same begin and end, the drift test already pins the public surface to `ALL_OPS` (`ops.py:118`), and a new op is then logged without being remembered.

## Cost

Every figure marked run is in [probes/output.md](probes/output.md); every time there is a memo figure from one four-core machine.

- **Per verb call, in the call: no statement.** A `read` sent 5 statements on the mount's engine and 0 on the store's, and the same 5 and 0 with a row put behind inside it, counted before it returned (run). In the interpreter a call pays one id (2.7 microseconds), one row of 26 values (12.5 for the stand-in), one put (1.9), and the path summary of at most 18 paths. At about 30 microseconds a call, 150,000 calls are about 5 seconds of one core a day.
- **Per verb call, behind it: at most one small transaction.** The store's task flushes as soon as it is free, so calls that trickle each ride a flush of their own: at most 150,000 store transactions a day, about 20 a second at peak, never two at once. Calls that arrive faster share a flush, up to 1,024 rows. A flush of one row took 2.8 ms and of 1,024 rows 19.1 ms on SQLite (run).
- **Per lock: the SQLite writer, for a commit.** On SQLite a flush begins `BEGIN IMMEDIATE` on the mount's file, on a connection of the store's own. At peak that is 20 flushes of about 3 ms: about 6% of the one writer's time, each held for one commit. A write on the mount may wait those milliseconds; a read never waits, in the call or behind a flush. While a batch holds the writer the flush is held and the rows wait: at 20 calls a second the buffer lasts 13 minutes, against a batch's hold of about 8 seconds. On Postgres there is no shared writer: a flush is one transaction on one connection of the store's pool and takes row locks on its own new rows only. No table lock is taken anywhere.
- **Per file write: nothing more.** A write is a call. The million file writes of the nightly batch are 100 calls and 100 rows. The 50,000 organic single-file writes are 50,000 rows, most of them already among the 150,000.
- **Per batch: one row.** A 10,000-entry write is one row of 26 values, with 16 paths at most and the count.
- **Per shell line: one row more than its verbs.** A line adds 1 row to the rows of the verb calls it makes, and makes at most 10,000 of them by default. If every one of the day's verb calls came from a line of its own the day would hold 300,000 rows, not 150,000.
- **Per index visit and per corpus: nothing.** The partial index passes and the daily rebuild are methods of a storage and leave no row. The path that is paid eleven million times a day gains nothing.
- **Rows standing.** 150,000 to 200,000 a day at the centre: 55 to 73 million at a year. SQLite measured 446 bytes a row here, 366 in the table and 80 in the two indexes (run), which is 22.7 GiB at 55 million and 30.3 GiB at 73 million by arithmetic; the table was measured at one day's rows and not at a year's. The study measured 572 bytes on SQLite and 604 to 620 on Postgres with other values (`research.md:115`), so 30 to 45 GB is the figure to plan on. By rows it is of the order of the 100 million chunk rows; by bytes it is about 1% of the 3 to 7 TB of bodies. A host that wants less sets `log_lifetime`: 30 days is 4.5 to 6 million rows and 2.5 to 3.5 GB.
- **Memory.** The buffer is the store's: at most 16,384 rows. An ordinary row is a dictionary of 26 values, under 2 KB: about 30 MB when full. The widest row holds 2 KB of `paths` and three paths of 1 KB: about 6 KB, so about 100 MB when the store cannot be written and every call is a widest batch. `subjects` is shared for each caller by the cache of decision 6, itself at most 1,024 entries of at most 16 KB.
- **Per destroy pass.** A daily pass removes a day's rows: 30 to 40 chunks and one that finds nothing, each one `DELETE` of 3 binds. A chunk took 15.3 ms on SQLite here; the study measured a median of 21 ms on SQLite and 67 ms on Postgres (`research.md:118`). That is one to three seconds inside the `destroy` call, a chunk's commit at a time. A first pass after a gap pays for the gap at the same price a chunk. On Postgres the space is reused after autovacuum has run, not at once (`research.md:119`).
- **The test suite.** Every file system on a SQLite file or a Postgres schema now opens the store's engine and builds the kernel's tables at its first flush. Tests on an in-memory root pay nothing (decision 18). The build measures the suite before and after and reports the two figures with its pull request.

## Left as it is

- **When the store's task flushes.** It flushes as soon as it is free (kernel store spec, decision 13). A wait that gathers rows into fewer transactions would need a clock in the store, which the lint refuses, and belongs to the store's own spec.
- **`KernelStore.upsert_rows`.** It still compiles a multi-row statement on the loop's thread. This kind does not use it. The kinds that will are the sessions' and the jobs'; the finding is named under Scope.
- **`Result`.** It gains no call id, no count and no time. The run record's spec adds `LineResult.call_id` when it is built.
- **The version rows.** `vfs_versions` still holds who wrote each version. The log does not replace it and is not joined to it.
- **The `DEBUG` record of `caller_for`.** Unchanged for the kernel's own asks.
- **An authority's narrowing.** Not a column. It can be added.

## Tests

Each is written before the code and counts statements, rows or states. None reads a clock: the store's clock is injected and the deadline module's is patched. Statements are counted with `tests/support/statements.py` on the mount's engine and on the store's.

`tests/base/test_call_log.py`, new:

- `test_a_read_sends_no_statement_for_its_row_before_it_returns`: for each op of `READ_OPS`, as the first call on a new file system, the store's engine has sent 0 statements when the call returns, and the mount's engine has sent what the same call sends with `log=False`.
- `test_a_change_sends_no_statement_for_its_row_before_it_returns`: the same for each op of `MUTATING_OPS` and each grant op.
- `test_every_routed_op_and_cli_leaves_one_row`: each name of `ALL_OPS | FRONT_METHODS` is called once and, after a drain, has exactly one row with that `verb`; the names are read from `vfs.ops`, so an op added without a row fails.
- `test_a_ten_thousand_entry_write_is_one_row` (`slow`): `rows == 10000`, `path_count == 10000`, `paths` holds 16.
- `test_a_row_says_who_called`: a named caller with two subjects, the default authority, the anonymous caller and the system authority each give the six values of decision 6; `subjects` is sorted; no scope is anywhere in the row.
- `test_a_row_names_the_paths_asked`: one case for each line of decision 7's table, with the four columns it gives.
- `test_a_batch_given_as_a_generator_is_counted_and_written_whole`: the write stores every entry and the row counts them.
- `test_a_path_that_does_not_resolve_is_counted_and_not_stored`.
- `test_the_first_paths_stop_at_sixteen_and_at_the_character_bound`.
- `test_a_row_names_the_mount_asked`: one mount; two mounts (null and 2); a call refused before any storage (0); a line (0, with the mount on its verbs' rows).
- `test_a_refused_call_is_a_row_with_its_first_fatal_kind`.
- `test_a_raised_call_is_a_row_and_the_exception_is_raised_unchanged`.
- `test_a_cancelled_call_is_a_row_and_stays_cancelled`.
- `test_rows_changed_counts_what_changed_and_is_null_for_a_read`: a write of three entries, one unchanged, gives 3 and 2.
- `test_the_start_is_the_stores_clock_and_the_length_the_patched_stopwatch`: a patched clock moved a quarter second inside the call gives `elapsed_ns == 250_000_000`.
- `test_a_line_leaves_one_row_and_one_for_each_verb_beneath_it`: each verb's `parent_call_id` is the line's `call_id`; the line's row holds its `exit_code`.
- `test_a_verb_the_kernel_calls_for_itself_is_a_row_with_no_parent`: `add_mount` leaves one `mkdir` row and no row of its own.
- `test_a_call_through_another_file_system_has_no_parent`.
- `test_the_current_call_can_be_given_its_session_turn_job_and_request_key`: values set through `current_call()` inside a verb are in the row.
- `test_no_row_holds_a_body_a_pattern_a_query_a_line_or_a_message`: one marker string for each thing decision 12 names is passed through every verb that takes it; after a drain no column of any row contains a marker.
- `test_a_name_that_cannot_be_stored_costs_no_flush`: an actor with a NUL and a path with an unpaired surrogate; the rows land and `dropped` is 0.
- `test_log_false_keeps_no_row_and_opens_no_engine`: a write, a read and a close connect the store's engine 0 times; `current_call()` is `None` inside a verb.
- `test_an_in_memory_root_keeps_no_log`.
- `test_a_defect_in_the_log_fails_no_call_and_is_counted`: a row builder made to raise leaves the call's result as it was, `failed == 1`, and one `ERROR` record for two failures.
- `test_a_store_that_cannot_be_written_fails_no_call`: every flush fails; 100 reads succeed and their rows wait.
- `test_close_writes_the_rows_that_wait`.
- `test_a_destroy_of_the_roots_trash_removes_rows_past_the_lifetime`: with an injected clock, a row 366 days old is gone and one 364 days old is kept.
- `test_log_lifetime_none_removes_nothing` and `test_a_log_lifetime_not_above_zero_is_refused`.
- `test_no_verb_shows_the_call_table`: the leak test. By the system authority, `ls`, `tree`, `glob`, `grep`, `search`, `stat` and `read` return no row of `vfs_calls` and no entry named for it, after calls by two other callers; it stands beside `tests/base/test_kernel_store.py::test_no_verb_shows_a_kernel_table` (`:359`).
- `test_the_reference_pages_queries_run_on_sqlite`: each `sql` block of the reference page runs against a log of known calls and returns the rows the page says.

`tests/kernel_store/test_calls.py`, new, on every leg of the `place` fixture (`tests/kernel_store/conftest.py`: a SQLite file, SQLite in memory, and Postgres under asyncpg and under psycopg):

- `test_a_flush_is_one_statement_of_one_rows_binds`: 1 row is one `INSERT` of 26 binds; 1,024 rows are one execution of the same statement over 1,024 rows; 1,025 rows are two flushes.
- `test_a_flush_sent_twice_adds_no_row`.
- `test_a_stored_row_reads_back_as_it_was_put`: a zoned time, a 64-bit length, nulls and a path that is not ASCII.
- `test_a_full_buffer_drops_the_oldest_calls_and_counts_them`.
- `test_rows_of_two_writers_on_one_place_do_not_collide`: two stores put 1,000 rows each and 2,000 are stored.
- `test_a_destroy_chunk_is_one_delete_of_three_binds_and_at_most_the_chunk`.
- `test_a_pass_removes_only_what_had_expired_when_it_began`.
- `test_the_destroy_statement_reads_the_time_index` (SQLite only): the plan names `ix_vfs_calls_started_at`.

Elsewhere:

- `tests/kernel_store/test_behind.py::test_a_drop_by_the_bound_alone_is_said_once_and_counted_when_the_buffer_empties`.
- `tests/kernel_store/test_store.py::test_a_file_system_that_keeps_no_record_makes_no_file` (`:129`) is given `log=False`, and `test_a_file_system_that_logs_makes_no_file_of_its_own` joins it.
- `tests/models/test_kernel_rows.py::test_the_call_table_has_the_documented_columns`: the 26 names, types and nullability in order, and the two indexes; the existing prefix test (`:13`) holds with `vfs_calls`.
- `tests/models/test_kernel_rows.py::test_the_format_version_rose_with_the_call_table`.
- `tests/test_deadline.py::test_a_stopwatch_reads_the_patched_clock`.
- `tests/test_authority.py::test_the_effective_caller_is_named_without_a_record`.
- `tests/test_sync.py::test_a_sync_call_leaves_one_row` and `test_the_sync_constructor_takes_log_and_log_lifetime`.
- `tests/shell/test_host.py::test_a_line_ended_by_its_verb_budget_leaves_no_more_rows_than_the_budget_and_one`.
- `tests/lint/test_code_shape.py`: `LAYERS` gains `vfs.call_log`, and the list of modules that import no SQLAlchemy gains it; the two clock lints hold unchanged.

## Scope

In: `src/vfs/models/kernel_rows.py`, `src/vfs/kernel_store/calls.py`, `src/vfs/kernel_store/behind.py`, `src/vfs/kernel_store/store.py` (the refusal's words), `src/vfs/kernel_store/__init__.py`, `src/vfs/call_log.py`, `src/vfs/deadline.py`, `src/vfs/authority.py`, `src/vfs/base.py`, `src/vfs/sync.py`, the tests named above, and the pages named below.

Out:

- **A method, a view or a served tool that reads the log.** Decision 20. A later spec, if a ruling asks for one.
- **A record that cannot be lost.** A claim before an effect and a completion with it belong to the feature that needs them: the run record, the durable run, a tool call with an outside effect. Each writes its own with `commit` or `record_after`.
- **Filling `session_id`, `turn_id`, `job_id` and `request_key`.** The four specs that own them.
- **Rows for management methods, for a storage's own methods, and for a tool's or a guest's inner steps.** Tools and guests are not built; when they are, their verb calls are rows already.
- **Statements issued and bytes moved.** Decision 9.
- **An OpenTelemetry exporter.** 0.2, as the roadmap has it (`roadmap.md:1195`).
- **A fix to `KernelStore.upsert_rows`.** Found here and not done: it pauses the event loop about 200 ms for a full flush of a 26-column kind. It is work for a spec of its own, due before the first kind that upserts is built.

## What the docs must say

- **`documentation/reference/call-log.md`, new, in `documentation/navigation.json`.** What a call is and what leaves no row; the 26 columns with their types and meanings on each engine, among them that `started_at` is stored in UTC and is text on SQLite; what is never written; that a row may be lost and where a loss is said; the promise of decision 20; who can read the table; the two indexes and the two an operator may add; and example queries, each run by a test: calls per actor per day, the slowest verbs by mean and maximum `elapsed_ns`, refusals by `error_kind`, one caller's calls in a window, every call of one line, and the `DELETE` for a root that cannot destroy. A percentile query is given for Postgres and marked as not run.
- **`documentation/how-to/take-vfs-to-production.md`.** The log is on; the root must be on a database for it; what it costs in rows and bytes at a deployment's own call rate; `log_lifetime`; that `destroy` on the root's trash must be called for rows to go, daily; that autovacuum returns the space on Postgres; how to turn it off.
- **`documentation/maintainers/kernel-store.md`.** The first kind written behind and the first destroyer; why the kind writes a single-row statement; the two new records of the writer.
- **Docstrings.** The two constructors (`log`, `log_lifetime`); `Stopwatch`; `effective_caller`; `current_call` and `Call`; the module docstring of `src/vfs/call_log.py`, which states what is never written. None names this spec.
- **`context/standards/roadmap.md`.** Story H0's state line, and the rules and criteria named in the next section.

## Earlier decisions this reverses

- **Roadmap H0, rule (iii) and criterion 3** (`roadmap.md:304`, `:307`): an effect's claim and completion, written synchronously. Reversed by decision 3.
- **Roadmap H0, rule (ii)**: `run_id`, statements issued and bytes moved are not columns; `job_id` stands where `run_id` did.
- **Roadmap H0, rule (iii) and criterion 2**: `LOG_FLUSH_ROWS = 256` is not made; the store's `FLUSH_ROWS` of 1,024 is the bound, and the store flushes when free.
- **Roadmap H0, rule (iv)**: a root without a durable place keeps no log, where the rule had it log in process.
- **Roadmap H0, rule (v) and criterion 6, and D52 as amended** (`decisions/b…md:77-83`): `LOG_RETENTION_DAYS` and chunks of `membership_budget` give way to `log_lifetime` and `DESTROY_CHUNK`; the default is a year where both leaned 30 days; `fs.calls()` answering `vfs.unsupported` is not made.
- **Roadmap H0, rule (vi), criteria 1 and 7, and D53 as amended** (`decisions/b…md:91-97`): no `fs.calls`. The documented table and its promise stand.
- **Roadmap H0, criterion 8**: the page is `documentation/reference/call-log.md`, and its percentile query is not run on SQLite, which has no percentile function.
- **The roadmap's story H0**, "the log is the checkpointer" and "The durable run (H4) reads it to resume: a run's steps are its rows" (`roadmap.md:304`): nothing resumes from the log; the jobs and sessions specs keep that record.
- **The overview of the jobs and sessions specs**, "A change writes its records with the change" (`overview.md:101`): it stands for sessions and jobs and does not hold for the log.
- **The kernel store's spec**, "The action log, when it is built, shares the same writer and writes twice for each change" (`spec.md:174`): the log writes nothing with a change, so the price that line asks to be costed is not paid.
- **The run record's spec**, decisions 2 and 3 and choice 4 (`spec.md:30`, `:32`, `:92`): it waits for the log to supply a claim before the first stage and a completion commit that can carry its files. The log supplies the outer id, through `current_call()`, and neither of the others. That spec must write its own claim and completion in the kernel store.
- **The spec for a connected MCP server as a directory**, decision 11 and choice 3 ([spec](../2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts/spec.md) `:78`, `:123`): it obtains "its own H0 call id/claim before send". The id is there; the claim is that spec's to write.
- **The cost study's flush**, 256 rows of 15 columns in one statement of 3,840 binds (`research.md:57`): the flush is a single-row statement of 26 binds.

## Not checked

- **Postgres.** No server was reached. The statement of decision 14 was compiled for Postgres and never sent. That asyncpg and psycopg each run it as one batch, the bytes a row, the time of a flush and of a destroy chunk, and the plans are unmeasured for this table; the Postgres figures above are the study's, for a 15-column table.
- **The table at a year's rows.** The probe filled one day, 152,053 rows. The bytes at 55 to 73 million rows are arithmetic from that day, and no insert, query, plan or destroy chunk was run against a table of that size on either engine.
- **The real wrapper.** The probes put stand-in rows from inside a patched storage call. No decorator was written, so the cost of wrapping 26 methods, and that the docs export and `ty` read a wrapped method's signature as before, are unverified.
- **The stand-in's types and values.** The probe's table uses `String` where decision 5 says `BytewiseString`, and its rows hold made-up paths and names. Bytes a row will differ with real ones.
- **The suite's time with the log on**, and the Postgres legs' connections with a second pool in each file system. The size of the store's pool was not read.
- **A pass that is cancelled between two chunks.** Read in `destroy.py`, not run.
- **The reference page's queries as literal text.** The probe's queries were built with SQLAlchemy and bound values.
- **Whether the sessions, turns, jobs and keyed-call specs name a different seam for the four ids.** Their column widths were read; their code plans were not re-read for a hook.
- **The 10,000 default of `verb_calls`** was read from the built extension by a probe, not from the crate's source.
- **`tests/lint`** was run over the tree with this file in it. No other test was run.

## Choices to confirm

Each is taken on the side that adds less and is cheaper to reverse, and the build goes on that side.

1. **Every row behind, or a synchronous record for a change. Ruled on 2026-12-05: every row behind (decision 3).** The other was roadmap rule (iii), a claim before each change and a completion after it, which costs two store transactions a change, lets the store's failure refuse the change, and still leaves a crash's row in doubt. A setting that makes chosen verbs wait for their row can be added later with no column changed. What must be certain is kept by the mount with the change, and the rights history that is missing today has [a spec of its own](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md).
2. **No reading method, or `fs.calls` for the system actor.** Taken: none (decision 20). The other: D53's method, paged and frozen. Additive later.
3. **Patterns, queries and a line's text left out, or kept.** Taken: left out (decision 12). The other: keep them, clipped, for debugging; it puts user content and whatever a line holds into a table read with SQL. A column can be added; a written secret cannot be unwritten.
4. **Grant arguments left out, or kept.** Taken: a grant's row holds its path and not the principal or the level. The other: add `detail` as a small JSON column for the grant ops, since "who gave whom what" is an audit question the grants table answers only for the present.
5. **No statements or bytes columns, or both.** Taken: neither (decision 9). The other: the roadmap's two counts, at the price of a statement hook on every mount's engine.
6. **A loss said in the process's log, or recorded in SQL. Ruled on 2026-12-05, against the side first taken: recorded in SQL, beside the process's log and `KernelStore.dropped`** (decision 16). The form is not yet decided: a row or a column that records how many rows a writer dropped, or a table of its own.
7. **An in-memory root keeps no log, or keeps one in memory.** Taken: none, and no warning (decision 18). The others: an in-memory log nobody can query, or one `WARNING` when a mount on a database sits under an in-memory root.
8. **`log_lifetime` as a `timedelta`, or `LOG_RETENTION_DAYS`.** Taken: the `timedelta` (decision 19).
9. **The name `vfs_calls`, or `vfs_kernel_calls`.** Taken: `vfs_calls`, with a prefix of its own (decision 4). The name is frozen at the first beta, so it is the one choice here that grows dearer with time.
10. **Subjects as JSON text, or as rows of a child table.** Taken: JSON text (decision 6).
11. **No row cap on a destroy pass, or one.** Taken: none; a pass removes what had expired when it began (decision 19). The other: a cap for each pass, which bounds the `destroy` call and becomes a ceiling on calls a day.
12. **Management methods leave no row, or leave one.** Taken: none (decision 2); the ruling says verb call. The other: a row for `add_mount`, `remove_mount` and `update_mount`, which change what every caller can reach.

## One line

Every call of a routed op or of `cli` puts one 26-column row behind itself, with who, what, how many and how long and never a body, a pattern or a line; the row is written by the kernel store's task to `vfs_calls` in the root's database, costs the call no statement and can never fail it, is removed after a year by the destroy pass, and is read with plain SQL from a documented table.
