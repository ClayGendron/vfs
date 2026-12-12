# Every call is a row, and a change to rights or to the trash keeps its caller's name: the work in nine parts

A plan, written on 2026-12-12 against `dev` at `e1a5c77f` and accepted the same day, with its four choices ruled on the side taken. It is not a spec, and nothing is built. It writes out spec 2 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "Every call is a row", as nine parts. Part 1 is this page. Each of parts 2 to 9 is a spec in this folder, written to [the spec template](../templates/spec.md) in the order below, and each reads this page first. The work is converted from four earlier specs, which stay as sources: [the action log](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), [the rights history](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md), [the trash history](../2026-12-05-a-delete-a-restore-and-a-destroy-leave-their-callers-name-in-the-mount/spec.md) and [how a principal id is printed](../2026-12-04-a-principal-id-is-printed-as-signed-control-characters-included/spec.md). All four were checked against a `dev` of 2026-12-05, and the tree has moved since; what moved is listed below.

## The outcome wanted

An operator is whoever holds SQL access to the database a deployment runs on. The operator opens that database and answers four questions with plain SQL, and no vfs method is needed for any of them.

- What happened: who called which verb, on which paths, how it fared and how long it took. Reads are included.
- Who let them: every grant, revoke, posture change and membership change, with who made it and what it replaced.
- Who removed it: who deleted a file, who put it back, and who destroyed it for good.
- Is the first answer complete: for a window of time, whether any row of the first table was lost, by which writer, and how many.

## The one idea: two kinds of record

The whole design rests on one split. A record is either certain or cheap, and no record here is both.

- **A certain record is written by the mount, in the transaction of the change.** The change and its record both happen or neither does. It costs one statement inside the change. Only a change can afford it. The rights history and the trash history are certain records, and the version rows that `dev` already keeps are the precedent (`src/vfs/models/rows.py:559-572`).
- **A cheap record is written behind the call.** The call puts a row in a buffer in memory and returns. A background task writes the buffer later, in a transaction of its own. The call sends no statement for its row and never waits for it. A row can be lost: the process can die before the flush, or the buffer can overflow. The call log is a cheap record, and it says in SQL what it lost.

The reason is the scale. The reference deployment makes about 150,000 verb calls a day, and about three in four are reads. A row written inside each call would make every read a writer: [the cost study](../2026-11-21-what-a-log-row-per-call-costs/research.md) measured a read's median going from 70 ms to 856 ms on SQLite during a batch. A rights change is a person's act a few times a day, and a delete is about 5,000 a working day, so each can pay for one certain statement.

Said again, in one table:

| Question | Table | Kind of record | Kept by | Can a row be lost |
|---|---|---|---|---|
| What happened | `vfs_calls` | cheap, written behind | the kernel store, in the root's database | yes, and the loss is counted |
| Is that complete | `vfs_call_writers`, `vfs_call_losses` | cheap, written behind | the kernel store | a writer that never landed a flush is not seen |
| Who let them | `vfs_rights_history` | certain | each mount | no |
| Who removed it | `vfs_trash_history` | certain | each mount | no |

Nothing resumes from the call log and no rights decision reads it. A feature that needs a record it cannot lose writes its own.

## Rulings in force

Each was ruled on 2026-12-05 unless dated, and is recorded in [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md) under the number given. A part's spec restates the ones it rests on as decisions with their reasons.

- 2 and 15: the call log is one row for every verb call, reads included, on by default, in a documented table, kept a year by default; a host sets `log_lifetime`.
- 13: every row of the call log is written behind, a change's as a read's.
- 14 and 23: a lost row is recorded where a reader of the table can see it, as one row for each writer and one row for each episode of loss.
- 16: the history of rights changes is kept by the mount, in the transaction of the change, and is built for 0.1.0.
- 17, 20, 21, 22 and 33: a row holds its call's arguments, a shell line's text, the first 8,192 characters of each stream the line printed and its error's message; a body is never copied, and the row names the version instead; printed file text is kept and outlives a `destroy` of the file; `log_text=False` leaves all text out.
- 18: `add_mount`, `remove_mount` and `update_mount` each leave a row.
- 19: the log is read with plain SQL, and no `fs.calls` is made.
- 24: the tables are named `vfs_calls`, `vfs_call_writers` and `vfs_call_losses`.
- 25: a raised call's row holds the exception's class name and none of its text.
- 26: a call that changed one entry names its version on its own row; a line's text has a column of its own. Its first clause, subjects as JSON text in one column, was reversed on 2026-12-12 (see "Rulings made while the parts were written").
- 72, ruled on 2026-12-06: the log keeps the name and version an MCP client reports about itself, as one text column documented as not verified and never read for rights.

## What moved in the tree since the four specs were checked

Each fact was read at `e1a5c77f`. Two were then run: the counts of ops, step classes and keyed verbs, and the three gates' answers to an odd name, which [part 2's probe](probes/part_2_output.md) records.

- **There are 28 routed ops, where the action log counted 25.** `ALL_OPS` is twelve mutations, nine reads, `exec` and six rights ops (`src/vfs/ops.py:71-88`, `:120`, `:131`, `:134`, `:294`). `run` is renamed `exec`, and `versions`, `chmod` and `accept_body` are new.
- **An answer is an `Outcome` or a `Rows`, not a `Result` with observations** (`src/vfs/results/envelope.py:147`, `:507`). The action log's decision 9, which counts rows and reads the first fatal kind, is read against the new types.
- **Every verb has a typed step class.** A `Step` holds the verb, the caller, the paths the call reaches and each argument under its own name and type (`src/vfs/steps.py:227-262`). The kernel builds one only when a host policy matches the verb (`src/vfs/base.py:2583-2643`). The action log designed its own summary of a call's arguments; a typed description of every call now exists.
- **A call already knows the shell line it came from.** `CallContext.via` carries the line's text and working directory to every verb the line calls (`src/vfs/decisions.py:239-262`, `src/vfs/shell/host.py:284`). The action log designed a parent link of its own.
- **A host policy can refuse a call** (`src/vfs/base.py:2644-2648`). This is a way to fare that no source spec names.
- **A caller's provenance has a fourth value, `attested`** (`src/vfs/authority.py:57`).
- **vfs is served over MCP.** A served call enters through the same public coroutines as any other (`src/vfs/mcp/line_tool.py:168`). Nothing under `src/vfs/mcp/` reads the client's reported name, so ruling 72's column has no source yet.
- **Keyed calls are built.** Eleven verbs take a `request_key` (`src/vfs/ops.py:146-148`). The action log left that column for a later spec to fill.
- **`owner_key` is built** (`src/vfs/authority.py:496`). The action log said it was not.
- **No lint holds a module to a line count.** `MODULE_LINE_BASELINE` appears nowhere under `tests/`. The action log's rule "the spec that frees lines in `base.py` lands first" no longer binds, and the rights history's choice 15 is moot.
- **The trash empties in slices, and a rebuild runs the pass.** A retention pass commits one bounded slice a transaction, and `trash_days` is stored on the mount (`src/vfs/storage/backends/database/retention.py:1-21`, `backend.py:1511`). The trash history and the action log's decision 19 both predate it.
- **The mount's format is 36** (`src/vfs/models/rows.py:143`). The rights history planned around 29 to 31, and its choice 14, on which of three specs lands first, is moot.
- **Three gates check a principal's name, and no two agree.** The `Principal` constructor refuses a blank or reserved name and nothing else (`src/vfs/authority.py:117-139`). The token door also refuses a name over 255 characters, a NUL and an unpaired surrogate (`:524-531`). The grant gate refuses a reserved, blank or over-long name and admits a NUL (`src/vfs/storage/backends/database/rights.py:1505-1509`).
- **The kernel store is as the action log found it.** It makes one table, `vfs_kernel_meta`, at format 1 (`src/vfs/models/kernel_rows.py:27`, `:62`). Nothing outside `src/vfs/kernel_store/` puts a row behind. A flush is at most 1,024 rows, the buffer holds 16,384, and a destroy chunk is 5,000 (`behind.py:44`, `:47`, `destroy.py:41`).

## The nine parts

Each sentence is what is true when the part is done.

| # | Part | What is true when it is done | Converted from |
|---|---|---|---|
| 1 | The plan | This page is accepted, and every open choice of the four sources is assigned to the part that rules it. | none |
| 2 | A name can be stored and printed | Every principal name vfs admits can be stored in a text column on both engines and prints as one visible line. | the principal-id spec; the rights history's choice 13; the action log's decision 13 |
| 3 | Rights history | Every grant, revoke, posture change and membership change leaves one row in `vfs_rights_history`, written in the change's own transaction, and replaying the table gives back the rights tables exactly. | the rights history |
| 4 | Trash history | Every delete, restore and destroy leaves its caller's name in `vfs_trash_history`, written in the verb's own transaction, and the row outlives the destroy. | the trash history |
| 5 | One row per call | Every verb call, shell line and mount change leaves one row in `vfs_calls` saying who, what, where, how it fared and how long, and no call sends a statement for its row before it returns. | the action log, decisions 1 to 11, 14, 15, 21 to 23 |
| 6 | Loss is counted | A call is never failed or delayed by its row, and a second SQL query says which window of time is complete, which writer lost rows, and how many. | the action log, decision 16 |
| 7 | What was asked and printed | A row holds its call's arguments, a line's text and the first 8,192 characters it printed, never a file body, and `log_text=False` leaves the text out. | the action log, decisions 12 and 13 |
| 8 | Lifetime and the off switch | Rows older than `log_lifetime` are removed by `destroy` in bounded chunks that no reader waits behind, `log=False` keeps no log and every call still has an id, and a root in memory keeps its log in memory. | the action log, decisions 17 to 19 |
| 9 | Written down and held | Three reference pages document every column of the nine tables, their example queries run as tests on both engines, and a test fails when a column and a page disagree. | the action log, decision 20; the rights history, decision 12 |

## The order, and what waits on what

- Part 2 is first. Every table stores names, so the rule for a name is settled before any column is made.
- Parts 3 and 4 follow part 2 and change the mount's storage. Parts 5 to 8 follow part 2 and change the kernel. The two tracks share no code and can be built side by side.
- Part 5 before 6, 7 and 8. Part 6 before part 7, because part 7 sheds text when rows are waiting, and it counts the waiting rows through part 6's account.
- Part 9 is built last and read first. Each earlier part writes its own section of its reference page as it lands, in the shape part 9 fixes; part 9 adds the tests that hold the pages to the tables.

Each part is one pull request that leaves the tree green. Part 5 lands before part 6, and until part 6 lands a lost row is counted only where it is counted today: in `KernelStore.dropped` and in the process's log.

## What each part owns

A name, a table or a rule is decided by exactly one part. Every other part cites it and does not decide it again.

- **Part 2** owns the rule for which principal names are admitted, the one function that checks it, and what each gate answers for a name it refuses.
- **Part 3** owns `vfs_rights_history`, its columns and key, and the shape that says who made a change: the four columns `actor`, `actor_kind`, `provenance` and `source_identity`, and a child table holding one row for each subject. Part 4 uses that shape as part 3 writes it.
- **Part 4** owns `vfs_trash_history` and its two tables of subjects and of files, which files get a row, what the retention pass writes, and the mount's `history_days`.
- **Part 5** owns `vfs_calls` and every column that is not text, the id of a call, the `call_id` column it adds to the two history tables and to `vfs_versions`, the child table of a call's subjects, the link from a verb's row to its line's row, where a call begins and ends in the kernel, the stopwatch, the flush statement and the indexes, which include one that serves a lookup by actor and one that serves a lookup by subject. It declares the text columns and leaves them empty.
- **Part 6** owns `vfs_call_writers` and `vfs_call_losses`, the account of rows landed and dropped, the order of work at close, and the query that says whether a window is complete.
- **Part 7** owns what fills the text columns, the 8,192-character bound, which arguments are kept and which are written as a size, the note of the entry a call changed, when text is shed, and `log_text`.
- **Part 8** owns `log`, `log_lifetime`, the removal of old rows, and what a place that is not durable does.
- **Part 9** owns the three reference pages' shape and the tests that hold them.

## Where each open choice is ruled

A choice is asked and ruled before its part's spec is written, so that a spec holds decisions only and no list of choices to confirm. The numbers are each source's own.

| Part | Choices it rules |
|---|---|
| 2 | The principal-id spec's one choice (refuse at the gates, escape where printed, or leave as is). The rights history's choice 13 (what a rights change answers for a name no column can hold). |
| 3 | The rights history's choices 3 to 12 and 16, each taken on one side and not ruled. Whether a history row carries the id of its call, which is choice 11 seen again now that part 5 makes that id. |
| 4 | The trash history's choices 1 to 5. Which indexes the table needs. What the sliced retention pass writes. |
| 5 | The action log's choice 5 (no statement or byte counts). Whether a call is described by its `Step`. How a policy's refusal reads in a row. Where ruling 72's client column gets its value. Whether `request_key` is filled now. Whether `call_id` is also added to `vfs_versions`, and what names a job of many calls ([the spec that asks](../2026-12-12-the-files-one-write-call-changed-are-found-by-that-call/spec.md), choices 1 and 2). |
| 6 | The action log's choices 15, 20, 21, 22, 25, 26 and 27. |
| 7 | The action log's choices 16, 18, 23, 28, 29, 30, 31 and 32. |
| 8 | The action log's choices 7, 8 and 11. Whether old rows are removed by the trash's retention pass, now that a rebuild runs it. Whether a file system given `log_lifetime` also sets `history_days` on its mounts (part 4, decision 9). |

Moot, and dropped: the rights history's choices 14 and 15, for the reasons under "What moved".

## Cost at the reference deployment

Each figure is rows standing or statements added, at the centre of the reference deployment. Each part's spec carries its own measured cost; these are the orders of magnitude the plan is filtered through.

| Table | Rows a day | Rows standing | Statements it adds |
|---|---|---|---|
| `vfs_calls` | about 150,000 | about 55 million at a year | none in any call; the background task writes at most 1,024 rows a flush |
| the call log's subjects | about 150,000, one for each subject of each call | about 55 million at a year | none in any call; one more insert in the flush the task already sends |
| `vfs_call_writers`, `vfs_call_losses` | a few for each process | thousands | written inside a flush the task already sends |
| `vfs_rights_history` and its subjects | a few | thousands | one key lookup and at most two inserts in each rights change |
| `vfs_trash_history` and its two tables | about 5,000 changes and 10,000 file rows | about 1.8 million and 3.7 million, kept a year by default | three inserts a change, the file rows paged by the engine's budget |

The multiplier that decides the design is per verb call. Nothing in parts 5 to 8 may add a statement, an awaited lock or a wait to a call. The per-file-write multiplier binds part 4: a 10,000-root delete adds one bounded insert a chunk, never one a row.

## Rulings made while the parts were written

- Decided 2026-12-12: a part's spec holds no open choice. Each choice that the rulings on record, the tree and precedent do not settle is asked before the spec is written, and the spec states the answer as a decision.
- Decided 2026-12-12: a row of the rights history and of the trash history names the call that made it, in a `call_id` column. Part 5 adds the column to both tables and fills it. Held by part 3, decision 12.
- Decided 2026-12-12: rows of the rights history are kept for the life of the mount. Held by part 3, decision 9.
- Decided 2026-12-12: a membership change is recorded under the system actor, and who may change a membership is not changed. Held by part 3, decision 8.
- Decided 2026-12-12: the subjects of a call, of a rights change and of a trash change are rows of a child table, one row for each subject, as `vfs_version_subjects` keeps a version's, and the parent row keeps no JSON copy. This reverses the first clause of ruling 26. Reason: a lookup by principal is the common question, and as rows it is an equality that an index serves on both engines. Held by part 3, decision 3, for the rights history; part 4 and part 5 hold it for their tables.
- Decided 2026-12-12: in the call log, a lookup of every call one actor made and a lookup of every call made for one subject are each served by an index over the whole log. This adds to the action log's decision 15, which made two indexes and no more. Part 5 holds it and measures what the two indexes cost. An authority has exactly one actor (`src/vfs/authority.py:185`), so the actor stays one column.
- Decided 2026-12-12: a version row names the call that wrote it. `vfs_versions` gains a `call_id` column and an index on it, written in the write's own transaction, so the files one call wrote are found by that call whether or not the call's own row was kept. The call's row keeps `version`, `vid` and `entry_id` for a call that changed one entry, as ruled on 2026-12-05. Part 5 holds it. This rules choice 2 of [the spec on a write's files](../2026-12-12-the-files-one-write-call-changed-are-found-by-that-call/spec.md).
- Decided 2026-12-12: the id of a call is stored as every other id of the tree is, in 16 bytes (`ULIDKey`, `src/vfs/models/rows.py:246-263`), in the call log and in every `call_id` column of a mount. This reverses the action log's decision 11 on the column's type and no more. Reason: measured at 1,000,000 standing calls, the log is 46 bytes a call smaller on SQLite and 68 on Postgres ([the output](probes/part_5_output.md)), and a mount's `call_id` then has the type of the ids beside it.
- Decided 2026-12-12: a run of many calls, such as a night's batches, is given no name: not a session's, and no label of its own. A job is the job of spec 3, a shell line's run that is interrupted and resumed. The call's row declares `job_id`, and the spec that builds the job fills it. Until then a write made inside a line is tied to the line by `parent_call_id`. Part 5 holds it. This rules choice 1 of the spec on a write's files.
- Decided 2026-12-12: a writer of the call log that dies before its first flush lands is not seen, and no call waits to close that gap. The writer's own row is started when its first call begins, and the reference page states the gap with its measured size. This rules the action log's choice 20 with its first option. Part 6 holds it.
- Decided 2026-12-12: the arguments a caller hands a tool through `exec` are kept in the call's row as given, inside the row's bound, with the costs accepted for now: a secret or a file's text passed to a tool is stored for the log's lifetime. An environment's values are never kept. This rules the action log's choice 23 with its first option. Part 7 holds it.
- Decided 2026-12-12: what a program run by `exec` printed is kept as a line's is, the first 8,192 characters of each stream. Part 7 holds it.
- Decided 2026-12-12: a row of the call log past its lifetime is removed only by the public `destroy` of the root's trash, as every other expired record of the kernel is. The log's writer never removes, and a rebuild removes nothing of the log. The lifetime is therefore a floor: a row lives until the first such `destroy` after it. Part 8 holds it.
- Decided 2026-12-12: a file system given `log_lifetime` does not set `history_days` on its mounts. They are two settings with one default, a year, and a host that shortens one sets the other. Part 8 holds it.
- Decided 2026-12-12: every call has an id whether or not it leaves a row. With `log=False` a version row, a trash history row and a rights history row still name their call. This reverses one sentence of the action log's decision 17. Part 8 holds it.
- Decided 2026-12-12: the log is kept wherever the kernel store keeps its records, so a root in memory keeps its log in memory, as roadmap rule (iv) had it. This reverses the action log's decision 18 and its choice 7, and part 5's decision 16. Part 8 holds it, with what a log in memory costs.
- Decided 2026-12-12: the nine tables are documented on three reference pages in one group, one for the call log, one for the rights history and one for the trash history, and not on one page. Each part that makes a table writes its section in the shape part 9 fixes, so part 9's spec is read before part 3 is built. Part 9 holds it.
- Decided 2026-12-12: a page's list of columns is written by hand and a test compares it with the table in the code: every column, its order, its type, its key and its null rule. No column list is generated. Part 9 holds it.
- Decided 2026-12-12: an example query on a page is followed by the rows it returns wherever those rows hold no id and no time of a mount, and a test compares them exactly on both engines. Every other query is run on both engines and checked by the test. Part 9 holds it.
- Decided 2026-12-12: rows of the trash history are kept for the call log's lifetime and not for the life of the mount. After it, nothing in the mount says a destroyed file existed. Part 4 holds it.
- Decided 2026-12-12: the retention pass records every file it destroys. Part 4 holds it.
- Decided 2026-12-12: the delete that an unmount makes is recorded under the system actor, the authority the storage acted as, and the row's `call_id` leads to the call that names the caller. Part 4 holds it.
- Decided 2026-12-12: the trash history writes its caller once a change and one short row for each file, in three tables. [The research memo](research-part-4-how-others-record-who-for-a-change-to-many-objects.md) holds what other systems do and what each layout measured. Held by part 4, decision 2.
- Decided 2026-12-12: each table of subjects carries an index that leads with the subject's name. Part 3, decision 4, holds it for the rights history, and part 4 for the trash history, where it also decides the index by actor.

## Rulings on the plan

These are the plan's own. Each was ruled on 2026-12-12 on the side named.

1. **New specs in this folder, or the four sources edited in place.** Taken: new specs here, each converted from its source and checked against `dev` today. A source is marked superseded at its top when the part that replaces it is fit to build. The other side keeps one document a behaviour, and leaves a 148 KB spec that was checked against a tree a week older to be corrected line by line.
2. **Nine parts, or fewer.** Taken: nine, so that each spec is short enough to read in one sitting and each pull request does one thing. The other side joins parts 3 and 4, which share five columns and a landing would raise the mount's format once and not twice; before a release a format number costs nothing.
3. **A choice is ruled with its part, or all are ruled first.** Taken: with its part. The other side rules about thirty choices before any design is on the page.
4. **Each part writes its section of the reference page, or part 9 writes the page.** Taken: each part writes its own, as the ten-spec plan says of every spec, and part 9 holds the page with tests.

## Not checked

- Every fact under "What moved" was read, and only the two named there were run.
- The four sources were not reread in full for this page. The action log's decisions were read by their headings, with decisions 3 and 23, its Scope and its Choices read whole. The rights history's outcome and choices were read; its decisions were read by heading. The trash history and the principal-id spec were read whole to their choices.
- The two reviews of 2026-12-05 were not read.
- No Postgres claim of any source has been run, by its own account.
- The 55 million rows is 150,000 a day for 365 days. It leaves out the nightly batch's calls, which are 100 calls a night.

## One line

Two certain tables kept by the mount and one cheap table written behind every call, built in nine parts: settle what a name is, record rights and trash changes, record every call, count what was lost, keep what was asked, expire it, and hold the page to the tables.
