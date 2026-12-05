# A delete, a restore and a destroy leave their caller's name in the mount

A draft, written on 2026-12-05 from what [the rights history's spec](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md) found and left out of its scope (its choice 2). It was reviewed the same day beside that spec ([the review](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/reviews/2026-12-05-spec-review.md), its section on this spec), Not yet on CS-H1 and CS-H2, and this version answers them: its choices now meet its outcome, and the unmount's delete is decided as a choice to confirm. Nothing is built. The facts were read on the branch `the-rights-history-spec-answers-its-review` at `4ae38934`, whose `src/` is that of `dev` at `64179203`, and the absence of the caller's name was run on SQLite by that spec's probe ([its output](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/probes/output.md), section 4). It serves no roadmap story. It is short on purpose: it states the facts that show the work and the choices it leaves, and it is written out in full before it is reviewed again.

## The outcome wanted

An operator asks the mount's database who deleted a file, who put it back, and who destroyed it for good, and gets a certain answer: the name is written in the transaction of the change, as the rights history and the version rows are, and it outlives the restore that undoes a delete and the destroy that removes the file's rows.

## Builds on

- **The trash, built on `dev`.** A delete stamps `deleted_at` and `trash_root_id` on the row and its live descendants, and a descendant tombstoned earlier keeps its own root and time; a restore clears them and bumps the row's version; a destroy removes the rows of a deleted root, with their content, versions, chunks, segments and edges, and its retention pass does so for every root aged past the window (`src/vfs/storage/backends/database/trash.py:1-51`, `:834-838`).
- **The version rows, built on `dev`.** They name the actor, the provenance, the source identity and the subjects of a body change, in its transaction (`src/vfs/models/rows.py:539-579`).
- **The rights history, specified and not built.** One table of the mount, one row a change, in the change's transaction ([its spec](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md), decisions 2 and 3). Its five authority columns, `actor`, `actor_kind`, `provenance`, `source_identity` and `subjects`, are the shape followed, and what they do with a name no column can hold is that spec's choice 13, which binds this table too.
- **The action log, specified and not built.** It holds a row for each delete, restore and destroy call, with the caller and the first paths of a batch, and it may lose rows ([its spec](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), decisions 3 and 7).
- **`bulk_insert`, built on `dev`.** It pages rows by the dialect's parameter budget (`src/vfs/storage/backends/database/bulk.py:87`).

## What the code does today

- **A delete names no one.** `delete_rows` drops its authority: "a delete changes no ownership" (`trash.py:166-177`). The row keeps `owner_id`, which names its creator (`rows.py:457`).
- **A restore names no one.** `restore_rows` reads the authority only to find the newest deleted row the caller owns at a path (`trash.py:365`).
- **A destroy names no one, and removes what there was.** `destroy_rows` reads the authority only to decide whether the caller may remove rows below an open posture (`trash.py:479`). Its purge deletes the entry and its version rows (`trash.py:834-838`), so after a destroy no row of the mount says the file existed.
- **The kernel's unmount deletes as the system actor.** `remove_mount` judges its caller's right to unmount, then deletes the mount point as `_ADMIN_AUTHORITY`, which is `Authority.system()` (`src/vfs/base.py:164`, `:420`, `:451`). An authority whose actor is the system acts for no subject (`src/vfs/authority.py:192-193`).
- **Run.** After a delete, a restore, a second delete and a destroy by one caller, no column of any table of a SQLite mount held the caller's name (the probe above).

## The problem

The trash is how a governed store recovers from a mistake, and "who deleted this" is the first question asked when it is used. Today the mount answers when, never who, and a destroy erases even when. The action log will answer who for most calls, but it may lose rows and does not hold every path of a batch. A destroy is the one act that cannot be undone, and it is the one whose record a column on the entry cannot keep, since the destroy removes the entry.

The scale sets a different shape from the rights history's. The reference deployment makes about 5,000 deletes a working day, and a batch may delete 10,000 roots in one call. A record per root rides the per-file-write multiplier; a record per call rides the per-verb-call one. Whatever is written must stay one bounded statement for each chunk the trash verbs already send, never a statement per row.

## Choices to confirm

1. **Where the name lives: a column on the entry, a table of trash changes, or both.** Taken: a table of the mount, `vfs_trash_history`, with one row for each root a delete, a restore or a destroy acts on, the retention pass included: the verb, the root's entry id and its path, the time, and the rights history's five authority columns, written in the verb's own transaction by `bulk_insert`, one chunk for each chunk of roots the verb already claims. A descendant gets no row: it is named by its `trash_root_id`, and one already tombstoned keeps its own root, so its deleter is the row of its own earlier delete, not the ancestor's. Reason: it is the only form that meets the outcome, since a restore adds a row and erases none, and a destroy's row survives the rows it removes. Cost: about 5,000 deleted roots and about as many reclaimed a working day, some 10,000 rows a day and 3.7 million a year at about 200 bytes each, under a gigabyte a year beside the deployment's terabytes of bodies; a 10,000-root batch adds about four inserts at the 32,700-parameter budget. The other: a column `deleted_by` on `vfs_entries`, one bind in each statement the delete already sends and no row, which answers only who deleted what is in the trash now, is erased by a restore and is removed by a destroy; a column added now would not stop a table being added beside it.
2. **How long its rows are kept.** Taken: for the life of the mount, as the rights history keeps its own, with an operator's `DELETE` as the only removal; the reference page says a destroyed path's name stays in the table. Reason: the record of a destroy is worth having only while it outlives the destroy. The other: a lifetime the host sets, as the action log keeps a year, which bounds the table at the price of the record an audit asks for after it.
3. **The actor alone, or the five authority columns.** Taken: the five, as the rights history keeps them, so an operator reads one shape for who changed a thing in both tables, and a service actor's delete names the subjects it was done for. The other: the actor alone, as `owner_id` names one principal, one column instead of five.
4. **Whom the unmount's delete names.** Taken: the system actor, the authority the storage acted as, as every record of the mount names the authority it ran under; the caller of `remove_mount` is named by the action log's row for that call, which may be lost, and the full write-out says so on the reference page. The other: the caller of `remove_mount`, which needs the kernel to hand the storage an authority that runs with the system's rights and names a caller, a thing no door builds today, or to delete as the caller, which would make the unmount ask the caller for a delete right in the parent mount that it does not ask today and so change what an unmount answers.
5. **In 0.1.0, or after.** Taken: in 0.1.0, built with the rights history so the mount's format changes once. A table added after the first release is a migration.

## Not checked

- Postgres was not run. The cost of one more chunked insert in each trash verb was reckoned, not measured. Which indexes the table needs to answer "who deleted this path" and "who destroyed what was under this path" was not worked through; the full write-out decides them against the 5,000-a-day rate.

## One line

A delete, a restore and a destroy record nothing of who made them, and a destroy erases the rest; the mount should write one row for each root they act on, with the caller, in the verb's own transaction and chunked with it, so that who deleted, who restored and who destroyed are certain and outlive the rows they name.
