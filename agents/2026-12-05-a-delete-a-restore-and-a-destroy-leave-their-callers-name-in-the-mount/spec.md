# A delete, a restore and a destroy leave their caller's name in the mount

A draft, written on 2026-12-05 from what [the rights history's spec](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md) found and left out of its scope (its choice 2). It is not reviewed, and nothing is built. The facts were read on the branch `the-rulings-of-2026-12-05-are-written-into-their-specs` at `a9867c86`, whose `src/` is that of `dev` at `64179203`, and the absence of the caller's name was run on SQLite by that spec's probe ([its output](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/probes/output.md), section 4). It serves no roadmap story. It is short on purpose: it states the facts that show the work and the choices it leaves, and it is written out in full before it is reviewed.

## The outcome wanted

An operator asks the mount's database who deleted a file, who put it back, and who destroyed it for good, and gets a certain answer: the name is written in the transaction of the change, as the rights history and the version rows are.

## Builds on

- **The trash, built on `dev`.** A delete stamps `deleted_at` and `trash_root_id` on the row and its live descendants; a restore clears them and bumps the row's version; a destroy removes the rows of a deleted root, with their content, versions, chunks, segments and edges (`src/vfs/storage/backends/database/trash.py:1-51`, `:834-838`).
- **The version rows, built on `dev`.** They name the actor, the provenance, the source identity and the subjects of a body change, in its transaction (`src/vfs/models/rows.py:539-579`).
- **The rights history, specified and not built.** One table of the mount, one row a change, in the change's transaction ([its spec](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md), decisions 2 and 3). Its column set for the caller is the shape to follow.
- **The action log, specified and not built.** It holds a row for each delete, restore and destroy call, with the caller and the first paths of a batch, and it may lose rows ([its spec](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), decisions 3 and 7).

## What the code does today

- **A delete names no one.** `delete_rows` drops its authority: "a delete changes no ownership" (`trash.py:166-177`). The row keeps `owner_id`, which names its creator (`rows.py:457`).
- **A restore names no one.** `restore_rows` reads the authority only to find the newest deleted row the caller owns at a path (`trash.py:365`).
- **A destroy names no one, and removes what there was.** `destroy_rows` reads the authority only to decide whether the caller may remove rows below an open posture (`trash.py:479`). Its purge deletes the entry and its version rows (`trash.py:834-838`), so after a destroy no row of the mount says the file existed.
- **Run.** After a delete, a restore, a second delete and a destroy by one caller, no column of any table of a SQLite mount held the caller's name (the probe above).

## The problem

The trash is how a governed store recovers from a mistake, and "who deleted this" is the first question asked when it is used. Today the mount answers when, never who, and a destroy erases even when. The action log will answer who for most calls, but it may lose rows and does not hold every path of a batch.

The scale sets a different shape from the rights history's. The reference deployment makes about 5,000 deletes a working day, and the nightly batch may replace by deleting in 10,000-file calls. A record per entry rides the per-file-write multiplier; a record per call rides the per-verb-call one. Whatever is written must stay one bounded statement for each chunk the trash verbs already send, never a statement per row.

## Choices to confirm

1. **Where the name lives: a column on the entry, a table of trash changes, or both.** Taken: a column `deleted_by` on `vfs_entries`, `String(255)` like `owner_id`, stamped by the same set-based updates that stamp `deleted_at` on a root and its descendants. Reason: it costs one bind in each statement the delete already sends and no row, so a 10,000-file delete stays the handful of statements it is. The other: a row for each deleted root in a table of trash changes, which survives a destroy and says who restored and who destroyed, at 5,000 rows a working day and a chunked insert in each batch. A column added now does not stop a table being added beside it.
2. **What a restore and a destroy record.** Taken: a restore clears `deleted_by` with `deleted_at`, and a destroy is recorded by the action log alone. The other: `restored_by`, and the table of choice 1 for a destroy, which is the only place a destroy's caller can survive the rows it removes.
3. **The actor alone, or each subject.** Taken: the actor alone, as `owner_id` names one principal. The other: the subjects as sorted JSON, as the rights history keeps them.
4. **In 0.1.0, or after.** Taken: in 0.1.0, built with the rights history so the mount's format changes once. A column added after the first release is a migration.

## Not checked

- Postgres was not run. The cost of one more bind on each chunk of the tombstone update was not measured. Whether the kernel's `remove_mount`, which deletes as the admin authority (`src/vfs/base.py:451`), should be recorded as that authority or as its caller was not worked through.

## One line

A delete, a restore and a destroy record nothing of who made them, and a destroy erases the rest; the mount should write the caller's name with the change, in a form chosen for 5,000 deletes a day and 10,000-file batches.
