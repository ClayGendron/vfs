# A trash change leaves its caller's name once, and one short row for each file

A draft, written on 2026-12-12. It holds no open choice: four were asked and ruled that day, and every other is decided below with its reason. It is not reviewed by a second reader, and nothing is built. It was checked against `dev` at `e1a5c77f`. It is part 4 of [the plan for spec 2](plan.md), and it is built after [part 3](part-3-a-rights-change-leaves-one-history-row-in-its-own-transaction.md). It is written out from [the trash history's draft](../2026-12-05-a-delete-a-restore-and-a-destroy-leave-their-callers-name-in-the-mount/spec.md), which stated facts and five choices and no design. It rests on [a research memo](research-part-4-how-others-record-who-for-a-change-to-many-objects.md) that read 27 other systems, and on two probes run on SQLite and on PostgreSQL 16.16 with Python 3.13.18: [what a trash change leaves today](probes/part_4_what_a_trash_change_leaves_today.py), [what each layout costs a batch](probes/part_4_what_each_layout_costs_a_batch.py), and [what both printed](probes/part_4_output.md).

## The outcome wanted

An operator opens the database a mount runs on and asks who deleted a file, who put it back, and who destroyed it for good. Three tables answer.

- `vfs_trash_history` holds one row for each change: which verb, when, and who made it.
- `vfs_trash_history_subjects` holds one row for each principal the change was made for.
- `vfs_trash_history_entries` holds one short row for each file the change acted on.

Every answer is certain. The rows are written in the transaction of the change, so both happened or neither did. A restore adds a row and erases none. A destroy's row outlives the file it removed.

A call that deletes 10,000 files for one caller writes the caller once, not 10,000 times. A call that writes or overwrites files writes nothing here.

## Builds on

- **The trash, built on `dev`.** A delete stamps `deleted_at` and `trash_root_id` on the row it names and on every live row beneath it. A restore clears them. A destroy removes a deleted root with its set, and the retention pass does so for every root past the window (`src/vfs/storage/backends/database/trash.py:1-62`).
- **The retention pass, built on `dev`.** It runs in short serialized slices, each a commit of its own, in four phases: expired roots, then orphaned bodies, blobs and versions (`src/vfs/storage/backends/database/retention.py:60`, `:215-280`). It is run by a `destroy` at the trash's head and at the end of every rebuild (`src/vfs/storage/backends/database/backend.py:1074`, `:1531`).
- **Part 3, a draft.** It owns the shape that says who made a change: the columns `actor`, `actor_kind`, `provenance` and `source_identity`, and a child table with one row for each subject (part 3, decision 3). This part uses that shape unchanged.
- **Part 2, accepted and not built.** Every value an authority holds can be stored on both engines, so this part writes them as given.
- **Part 5, not yet written.** It makes the id of a call and adds a `call_id` column to `vfs_trash_history` (the plan, rulings of 2026-12-12). This part builds no such column.
- **`bulk_insert`, built on `dev`.** It pages rows by the engine's parameter budget, and on Postgres with asyncpg it streams them by `COPY` (`src/vfs/storage/backends/database/bulk.py:87`).

## Terms

- **A trash change.** One commit that puts files into the trash, brings files back from it, or removes files from it for good.
- **A root.** The row a delete named. Everything live beneath a deleted directory carries that row's id as its `trash_root_id`.
- **A change row, a subject row, a file row.** A row of `vfs_trash_history`, of `vfs_trash_history_subjects`, of `vfs_trash_history_entries`.
- **A slice.** One serialized transaction of the retention pass.

## What the code does today

Each fact was run by the first probe at `e1a5c77f` on SQLite unless marked READ.

- **A delete, a restore and a destroy name no one.** One caller made a delete, a restore, a second delete, a delete of a directory and a destroy. Afterwards no column of any table of the mount held the caller's name. The only names were the creator's, in `vfs_entries.owner_id`, `vfs_versions.actor` and `vfs_version_subjects.principal_id`.
- **The delete drops its authority on its first line.** READ: `del authority` (`trash.py:217`). The restore reads the authority only to find the row the caller owns (`:518`), and the destroy only to decide whether the caller may remove rows below an open posture (`:658`, `:709`).
- **A destroy removes every row of the file.** After `destroy /.vfs/trash/w/a.md`, no row of `/w/a.md` was left.
- **A move that replaces a live file puts that file in the trash.** After a move onto the live `/w/b.md` with `replace=True`, two rows stood at `/w/b.md`: the moved file, live, and the file it replaced, deleted and its own root. READ: `src/vfs/storage/backends/database/topology.py:582-598`. No other statement outside `trash.py` sets a tombstone.
- **A deleted directory is one root.** Deleting `/w/dir` stamped the directory as its own root and its two files as members of it.
- **The unmount deletes as the system actor.** READ: `remove_mount` judges its caller's right to unmount, then deletes the mount point as `Authority.system()` (`src/vfs/base.py:179`, `:529`).
- **The retention pass acts as its caller or as the system actor.** READ: a `destroy` at the trash's head passes the caller's authority, and a rebuild passes the system actor (`backend.py:1074-1079`, `:1531-1536`).
- **A 10,000-file delete takes 1.7 seconds on SQLite and 2.5 on Postgres, and a 10,000-file write takes 6 to 9.** Run by the second probe, once on each engine in each of two runs.

## The problem

The trash is how a governed store recovers from a mistake, and "who deleted this" is the first question asked when it is used. Today the mount answers when, never who. A destroy erases even when. A destroy is the one act that cannot be undone, and it is the one whose record cannot live on the file's own row, because the destroy removes that row.

The call log of parts 5 to 8 will hold a row for each of these calls, but it may lose rows and it does not hold every path of a batch.

The scale sets the shape. The reference deployment makes about 5,000 deletes a working day, and one call may delete 10,000 files. A batch must not be slowed by its record, and the record must still answer for each file.

## Decisions

### 1. The history is three tables of the mount, written in the transaction of the change

The mount keeps the record, as it keeps the version rows and the rights history. Reason: only a row that commits with the change is certain, and a name kept on the file's own row is lost when the file is restored or destroyed. The memo found that every system with a lasting record keeps it in a log of its own (the memo, finding 5).

### 2. The caller is written once a change, and each file gets one short row

Decided 2026-12-12. One change row says who, which verb and when. One file row for each file points at it.

Reasons:

- **It is what systems built around a change to many objects do.** Delta Lake, Iceberg, Subversion, Hibernate Envers and pgMemento all store the caller once and keep one short record an object beside it. The systems that repeat the caller on every row are those whose hook sees one object at a time, and they are the ones with reported cost on bulk work (the memo, findings 1 and 2).
- **It measured at about half the cost.** For a 10,000-file delete it added 6 to 8% to the verb's time, where one wide row a file added 10 to 17%, and it took a little over half the space (the second probe).
- **The file row keeps "who deleted this file" a lookup.** A record with no row for each file cannot answer it, and names nested inside one record make it a scan.

The price is on the read side: "who deleted this file" joins two tables, where a wide row would answer alone.

### 3. The three tables

`vfs_trash_history`, one row a change:

| Column | Type | Null | What it holds |
|---|---|---|---|
| `change_id` | id, key | no | The change's id, made from `changed_at`, so the key's order is the order of time. |
| `changed_at` | timestamp with zone | no | The one reading of the clock the change stamps on its files. |
| `verb` | 16 characters | no | `delete`, `move`, `restore`, `destroy` or `expire`. |
| `actor` | 255 characters | no | Who made the call. |
| `actor_kind` | 16 characters | no | `user`, `service`, `system` or `anonymous`. |
| `provenance` | 16 characters | no | How the caller was proven: `edge`, `constructed`, `attested` or `system`. |
| `source_identity` | 255 characters | yes | The upstream identity the caller came from, where it has one. |

`vfs_trash_history_subjects`, one row a subject, none under the system actor:

| Column | Type | Null | What it holds |
|---|---|---|---|
| `change_id` | id, key | no | The change. |
| `principal_id` | 255 characters, key | no | One principal the change was made for. |

`vfs_trash_history_entries`, one row a file:

| Column | Type | Null | What it holds |
|---|---|---|---|
| `change_id` | id, key | no | The change. |
| `entry_id` | id, key | no | The file's id, the value of `vfs_entries.entry_id`. |
| `kind` | 32 characters | no | The row's kind. A `directory` stands for everything that was beneath it. |
| `path` | a path, 1,024 bytes | no | Where the file stood when the change was made, relative to the mount. |
| `to_path` | a path, 1,024 bytes | yes | Where a restore put the file, when that is not `path`. Null otherwise. |

The ids are the tree's id type, binary on SQLite and `uuid` on Postgres, so `entry_id` joins to `vfs_entries` and `vfs_versions` with no cast (`src/vfs/models/rows.py:246-263`).

Reason for the id made from the time: the file rows carry no time of their own, and old rows are removed by age. A key that sorts by time lets one comparison on the key find every row older than a moment, with no index on a time column and no join (decision 9).

Reason for `path` on the file row: after a destroy no other row of the mount holds it.

A file row repeats one thing, the 16 bytes of `change_id`. The memo found that what a line repeats decides its cost (finding 3).

### 4. The keys, and four indexes for the lookups asked

| Table | Key | Index | The question it serves |
|---|---|---|---|
| `vfs_trash_history` | `change_id` | `(actor, change_id)` | Every trash change one actor made, newest or oldest first. |
| `vfs_trash_history_subjects` | `(change_id, principal_id)` | `(principal_id, change_id)` | Every trash change made for one principal. |
| `vfs_trash_history_entries` | `(change_id, entry_id)` | `(entry_id, change_id)` | Everything that happened to one file, from its id. |
| | | `(path, change_id)` | Who deleted or destroyed the file at a path, and everything under a path by a range on the prefix. |

Reason for the two on a caller: a lookup by actor and a lookup by subject are each ruled to be served by an index (the plan, rulings of 2026-12-12). Reason for the one on `path`: after a destroy an operator has the path and nothing else. Measured: the four indexes together added 5 to 35 ms to the insert of a 10,000-file change.

A file appears at most once in a change, so `(change_id, entry_id)` is unique: a delete claims each target once (`trash.py:239-268`), and a file a move replaced is no longer live for a later pair to replace.

### 5. What each change writes

`changed_at` is the reading of the clock the verb already takes to stamp its rows.

| Change | `verb` | A file row for | `path` | `to_path` |
|---|---|---|---|---|
| A delete | `delete` | each root the delete claimed | the file's path | null |
| A move that replaces live files | `move` | each live file the move replaced | the path it stood at | null |
| A restore | `restore` | each row the call named and restored, a root or a member of a deleted directory | the path it stood at in the trash | the destination, where the restore moved it |
| A destroy at a trash path | `destroy` | the root | the root's path | null |
| A slice of the retention pass | `expire` | each expired root the slice destroyed | the root's path | null |

A change writes one change row, one subject row for each subject of the caller, and its file rows.

- **No row for a descendant.** A file beneath a deleted directory is named by its root, and the root's row has `kind = 'directory'`. Reason: the memo found a folder recorded as one item in Subversion, HDFS, Nextcloud and Seafile (finding 4), and a row a descendant would make a directory delete cost in proportion to the tree.
- **No row for a target the batch covered.** A target inside another target's cascade is not claimed and gets no row (`trash.py:245-255`).
- **No row for a parent a restore made.** That is a create.
- **The caller is the authority the storage acted as.** It is the value of `self._named(authority)`, which is the system actor when a direct call names none (`backend.py:1564-1566`).
- **The rows are the transaction's last writes.** They are inserted after every claim has held, so a verb that redrives from a fresh snapshot writes them once.

### 6. A call that changes nothing writes nothing

- A refused call rolls back, and its rows with it.
- A keyed delete or restore sent again answers from the kept result and runs no statement of the verb.
- A slice of the retention pass that finds no expired root writes no change row.
- The orphan phases of the retention pass remove bodies and version rows that belong to no entry. They write no row, since no file is acted on.

### 7. The retention pass records every file it destroys

Decided 2026-12-12. Each slice that destroys roots writes one change row with `verb = 'expire'` and one file row for each root. The actor is the caller of the `destroy` at the trash's head, or the system actor when a rebuild runs the pass.

Reason: the history then says for certain that a file is gone, when, and by which pass. Worked out from the delete's row and the window, it would be wrong whenever the window had been changed.

A slice destroys at most one membership budget of roots (`trash.py:656`, `retention.py:314`), so its file rows are one `bulk_insert` of bounded size.

### 8. The unmount's delete names the system actor

Decided 2026-12-12. Removing a mount deletes its mount point as the system actor, and the change row says so. Part 5's `call_id` leads from the row to the call log, where the unmount's own row names the caller.

Reason: the row names the authority the storage acted as, as every record of the mount does and as part 3 rules for a membership change. Naming the caller would need an authority that runs with the system's rights under a caller's name, which no door builds.

### 9. Rows are kept for the history's lifetime, a year by default, and removed by the retention pass

Decided 2026-12-12: the trash history is kept for the call log's lifetime, not for the life of the mount. After it, nothing in the mount says a destroyed file existed.

- **The lifetime is a value of the mount, `history_days`, 365 by default.** `DatabaseStorage(history_days=365)` seeds it at first touch into `vfs_meta.history_days`, and `set_history_days(days)` changes it, as `trash_days` is seeded and changed (`backend.py:234`, `:1463-1487`; `rows.py:691-693`). Reason: a rebuild runs the retention pass on a storage with no file system in reach, so the value must be the mount's. Its default is the call log's default. A file system given `log_lifetime` does not set it on its mounts: ruled on 2026-12-12, part 8's decision 9.
- **A row is never removed before the trash window ends.** The cutoff is the later of `history_days` and `trash_days` before now. Reason: a file still in the trash keeps the row of its delete.
- **The pass gains a fifth phase, `history`, after the four it has.** It runs last, so a root destroyed in this pass has its `expire` row written before any old row is removed.
- **A history slice removes at most 5,000 file rows, oldest first, in a commit of its own.** It reads the 5,000th file row older than the cutoff, in key order. It deletes the file rows up to and including that one, then the subject rows and the change rows whose `change_id` is below it. When fewer than 5,000 are left it deletes every row below the cutoff and the phase ends. Each statement carries at most three binds.
- **A history slice is gated as an orphan slice is.** It takes the serialization point, runs the caller's gate, and runs for a named caller only where no posture of the mount is below `read_write` (`retention.py:130-134`).
- **The pass reports the count.** `RetentionReport` and the pass's own outcome gain `history_removed`, the number of file rows removed (`src/vfs/results/maintenance.py:75-88`).

No other statement of vfs removes a row of the three tables. An operator who must erase a name or a path sooner deletes rows with SQL.

### 10. The tables are read with plain SQL, and their columns are promised

No verb, no shell program and no MCP tool reads the history. Reason: the same as part 3's decision 10. Whoever can read the mount's database can read it.

From the first release no column is renamed, removed or changed in meaning. Columns may be added.

### 11. The mount's format rises by one

The format rises by one from where part 3 leaves it (`rows.py:143`). A mount of the earlier format is refused at first touch with the message that names both formats. No migration is written, because nothing is released.

### 12. No statement grows with a batch

A change writes one row to `vfs_trash_history`, at most 64 to the subjects, and its file rows through `bulk_insert`, which pages them by the engine's parameter budget. A 10,000-file delete's file rows are five values each, 50,000 in all, which is two pages on SQLite and one `COPY` on Postgres.

A move collects the files it replaced and inserts their rows once, after its last pair.

### 13. Every storage that keeps a trash keeps the history

Every storage in `src/` that keeps a trash is a `DatabaseStorage`. The docstring of the `SupportsMutation` protocol gains two sentences: a storage that keeps a trash keeps a record of each change to it, committed with the change; and the database storage keeps it in `vfs_trash_history` and its two tables.

### 14. Where the code lives

- **`src/vfs/storage/backends/database/trash_history.py`, new.** `change_row(verb, authority, now)`, which mints the id from the time; `file_rows(change_id, rows, to=None)`; `record(session, tables, change, subjects, files)`, which inserts the three; and `remove_expired(session, tables, cutoff, limit)`, the slice of decision 9. The subject rows are built as part 3's are, one for each of `authority.subject_names`.
- **`src/vfs/storage/backends/database/trash.py`.** `delete_rows` keeps its authority and records its claims. `restore_rows`, `destroy_rows` and `destroy_expired_roots` record theirs.
- **`src/vfs/storage/backends/database/topology.py`.** A move records the files it replaced.
- **`src/vfs/storage/backends/database/retention.py`.** The fifth phase and its count.
- **`src/vfs/storage/backends/database/backend.py`.** `history_days`, `set_history_days`, and the authority handed to the delete and the restore.
- **`src/vfs/models/rows.py`.** The three tables, the four indexes, `vfs_meta.history_days` and the format number.
- **`src/vfs/results/maintenance.py`** and **`src/vfs/storage/protocol.py`.** The count and the two sentences.

## Cost

Measured by the second probe on one four-core machine, as the median of five inserts in a transaction beside the delete. The proportions are what is read from it.

| A 10,000-file delete for one caller | SQLite | Postgres 16 |
|---|---|---|
| The delete, as built | 1,656 to 1,740 ms, 20 statements | 2,506 to 2,536 ms, 14 statements |
| The history's rows, with the four indexes | 132 to 133 ms, 3 inserts | 143 to 167 ms |
| Added to the verb | 8% | 6 to 7% |
| Space | 2,432 KiB, 243 bytes a file | 3,192 KiB, 319 bytes a file |

- **Per verb call and per file write: nothing.** No read touches the tables. A write, an edit and an overwrite write no row. A 10,000-file write took 6 to 9 seconds and gains nothing.
- **Per trash change.** One insert of the change, one of its subjects, and one paged insert of its files: about 13 to 17 microseconds a file. A delete of one file adds three single-row inserts.
- **Rows standing.** About 5,000 deletes and 5,000 expired roots a working day is about 10,000 file rows a day and about 5,000 change rows, or 3.7 million and 1.8 million at a year.
- **The ceiling for a batch job.** A nightly job that stages a million files and moves them onto live ones puts a million files in the trash a night, and writes a million file rows in 100 changes: about 15 seconds across the night, and about 300 bytes a file beside a whole replaced file kept for the trash window. A job that overwrites in place pays nothing.
- **Per corpus.** The history phase removes a day's rows in two or three slices of 5,000, each a few statements of at most three binds.
- **The lock.** The trash verbs take the mount's serialization point as their first statement and hold it to their commit, as today (`trash.py:220`). The history's inserts lengthen that hold by the 6 to 8% above. Only another delete, restore, destroy, move, copy or retention slice on the same mount waits behind it. No read, write or edit takes it.

## Left as it is

- **The trash view names no deleter.** A listing of `/.vfs/trash` is unchanged. A verb that reads the history is additive later.
- **`vfs_entries` gains no column.** The memo's finding 5 is the reason.
- **A descendant restored out of a deleted directory, then deleted again,** is recorded as each of its own changes is. Nothing joins them but the file's id.

## Tests

Each is written before the code and seen failing. Each test of `tests/support/storage_contract.py` runs on SQLite and on the Postgres leg.

- `tests/support/storage_contract.py::test_each_trash_change_writes_its_caller_once_and_a_row_for_each_file`: for each row of decision 5's table, the change adds one change row, the caller's subject rows and the file rows the table names, with every column's value.
- `::test_a_deleted_directory_is_one_file_row`: a delete of a directory with files beneath it writes one file row of kind `directory`, and a batch that names a directory and a file beneath it writes one.
- `::test_a_move_that_replaces_a_live_file_records_the_file_it_replaced`: the change's verb is `move`, and its file row is the replaced file's id at the destination's path.
- `::test_a_restore_to_another_path_records_both_paths`.
- `::test_a_destroy_leaves_its_row_after_the_file_is_gone`: after a destroy, no row of `vfs_entries` holds the file, and the delete's and the destroy's file rows are still read by its path.
- `::test_a_call_that_changes_nothing_writes_no_history`: a refused delete, a keyed delete sent again, and a `destroy` at the trash's head with nothing expired each leave the three row counts as they were.
- `::test_the_history_names_who_made_the_change`: a service actor acting for two subjects writes its actor, kind, provenance and source identity, and two subject rows; the system actor writes none; an unmount's delete names the system actor.
- `::test_the_retention_pass_records_every_root_it_destroys`: a pass over three expired roots writes `expire` rows naming all three and the pass's caller.
- `tests/storage/database/test_commits.py::test_a_trash_change_and_its_history_commit_together`: a failure injected before the commit leaves neither the tombstone nor any of the three rows, for each verb.
- `tests/storage/database/test_slices.py::test_old_history_is_removed_in_slices_of_a_fixed_size`: with 12,000 file rows older than the cutoff across changes of 1, 100 and 11,899 files, three slices remove them oldest first, no slice removes more than 5,000 file rows, no subject or change row is left without its files, and a row younger than the cutoff is kept.
- `::test_history_is_kept_while_the_trash_window_runs`: with `history_days` below `trash_days`, the row of a file still in the trash is kept.
- `tests/storage/database/test_bulk.py::test_a_ten_thousand_file_delete_adds_a_counted_number_of_statements`, marked `slow`: the inserts into the three tables are counted and do not rise with the batch beyond the engine's pages.
- `tests/storage/database/test_schemas.py::test_each_history_lookup_reads_its_index` (SQLite only): the plan of each of decision 4's four lookups names its index.
- `tests/storage/database/test_engine.py::test_a_mount_of_the_earlier_format_is_refused`, and `::test_history_days_is_seeded_and_changed_as_trash_days_is`.

No leak test is named: no verb reads the tables, so no caller can reach a row through vfs.

## Scope

In: the source files of decision 14, the tests above, and a section of the reference page for the tables an operator reads, which part 9 completes.

Out:

- **`call_id`.** Part 5.
- **Whether a file system's `log_lifetime` sets a mount's `history_days`.** Part 8 holds the ruling: it does not.
- **A verb or a listing that reads the history.** No spec; it is additive later.
- **An authority that names the caller of an unmount.** No spec.

## What the docs must say

The reference page lists the three tables and what each column holds. Before the list it says who can read them and what they keep: who deleted, restored and destroyed each file, and the paths of files since destroyed. It gives five queries: who deleted the file at a path, everything that happened to one file, every trash change one actor made, every trash change made for one principal, and the files of one change. It says that a deleted directory is one row that stands for everything beneath it, that a move can put a file in the trash, that an `expire` row is the retention pass's, that an unmount's delete names the system actor, and that rows are removed after `history_days`.

The docstrings of `DatabaseStorage`, `set_history_days`, `delete`, `restore` and `destroy` say that the change is recorded and for how long.

## Earlier decisions this reverses

- **The trash history's draft, choice 1,** in part. It took one row for each root with the five authority columns on it. Decision 2 here writes the caller once a change.
- **The trash history's draft, choice 2.** It kept rows for the life of the mount. Decision 9 here keeps them for the history's lifetime.
- **The trash history's draft, choice 3,** in part. It kept the subjects as JSON on each row. They are rows of a child table, by the plan's ruling of 2026-12-12.

## Not checked

- No read was measured: not the join of a file row to its change, and not any of the four lookups at the tables' standing size.
- Only a delete was timed. A restore, a destroy, a retention slice, a replacing move and a delete of one file were not.
- The probe inserted the history's rows in a transaction beside the delete, not inside it, and with three columns on the file row where decision 3 has five.
- The history slice's statements were not run on either engine. That the read of the 5,000th row uses the key was reasoned, not seen in a plan.
- Postgres 16 alone was run, of the versions the project supports.
- What waits behind the serialization point was read from the call sites, not measured.
- The bytes a row of a one-file change were not measured; the 243 and 319 bytes are a batch's, where one change row serves 10,000 files.

## One line

A delete, a restore, a destroy, a replacing move and the retention pass each write who made the change once and one short row for each file, in the change's own transaction, at 6 to 8% of a 10,000-file delete, and the rows are kept a year.
