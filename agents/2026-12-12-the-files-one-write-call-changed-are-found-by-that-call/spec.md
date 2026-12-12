# The files one write call changed are found by that call

A draft, written on 2026-12-12 from a question asked while [part 4 of spec 2](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/part-4-a-trash-change-leaves-its-callers-name-once-and-one-short-row-for-each-file.md) was written. It is not reviewed, and nothing is built. The facts were read and run at `dev` `e1a5c77f` on SQLite with Python 3.13.18: [the probe](probes/what_a_batch_write_records_today.py) and [what it printed](probes/output.md). It is listed in [the ten specs for 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) so that the design is revisited before the first release. It is short on purpose: it states the facts that show the work and the choices it leaves, and it is written out in full before it is reviewed.

## The outcome wanted

An operator opens the database a mount runs on and sees that 10,000 files were written by one job: which files, by whom, and that they belong together. Today each file's row stands alone.

## Builds on

- **The version rows, built on `dev`.** Every body a write creates or replaces gets one row in `vfs_versions` with the actor, the provenance, the source identity and the time, and one row a subject in `vfs_version_subjects` (`src/vfs/models/rows.py:557-599`, `src/vfs/storage/backends/database/versions.py:439-475`, `:1227-1231`).
- **Spec 2, part 5, not yet written.** It makes the id of a call and adds a `call_id` column to the rights history and the trash history ([the plan](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/plan.md), rulings of 2026-12-12). Nothing yet adds it to `vfs_versions`.
- **Spec 2, part 4, a draft.** It writes a trash change's caller once, in a row of its own, and one short row for each file. [Its research memo](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/research-part-4-how-others-record-who-for-a-change-to-many-objects.md) found that systems built around a change to many objects store the caller once.
- **Ruling 26, in force.** A call that changed one entry names that entry's version on its own row of the call log. A call that changed many names none.

## What the code does today

Each fact was run by the probe unless marked READ.

- **A write of three files in one call wrote three version rows and three subject rows,** each naming the caller. An overwrite of the three by another caller wrote three more of each. A second write of the same bodies wrote none.
- **No column ties the rows of one call together.** READ: the columns of `vfs_versions` are the entry, the version number, the payload, the hash, the sizes, the actor, the provenance, the source identity, the grant revision, the time, the source, the line counts, and the bodies. None is an id of the call.
- **The rows of one call share one `created_at`.** Three rows by one caller held one distinct time. READ: the write stamps one reading of the clock on every row (`versions.py:1168`). So the rows of a call are grouped today by actor and time, which is a coincidence of the clock and not a key: two calls by one actor in the same microsecond cannot be told apart.
- **A 10,000-file write took 6.1 to 6.6 seconds on SQLite and 8.2 to 8.8 on Postgres 16** ([part 4's probe output](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_4_output.md)). How much of that the version rows and the subject rows take was not measured.

## The problem

A pipeline writes in batches of 10,000 files, a hundred batches a night at the reference deployment. After the fact, the mount can say who wrote each file and when, one file at a time. It cannot say "these 10,000 files were one write", and it cannot say "these hundred writes were one job". The call log of spec 2 will hold one row for the call, but it may lose that row, and it does not name every file of a batch.

The version rows also use the layout part 4 turned away from: the caller is repeated on every file's row, and each file has its own subject rows. A 10,000-file write for one caller stores that caller 20,000 times.

## Choices this leaves

Each is asked before the spec is written out. None is taken here.

1. **What "the same job" means. Ruled on 2026-12-12: a job is the job of spec 3, a shell line's run that is interrupted and resumed, and a night's batches are not named as one.** The call's row declares `job_id` and the spec that builds the job fills it ([part 5 of spec 2](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/part-5-every-call-leaves-one-row-and-every-change-it-makes-names-it.md), decision 11). The choice as first written: one call, which is one batch of up to 10,000 files and one transaction a mount. Or a run of many calls, such as a night's hundred batches, which no id in the tree names today: it would be an id the caller gives, or the id of a job or a session from the specs that store them.
2. **Where the link lives. Ruled on 2026-12-12: a `call_id` column on `vfs_versions`, with an index** (part 5 of spec 2, decision 12). Whether the caller is also written once a write stays choice 3. The choice as first written: a `call_id` column on `vfs_versions`, added by part 5 beside the two it already adds: additive, 16 bytes a row, and certain, since it commits with the write even when the call's row is lost. Or a row of its own for each write call that holds the caller once, with the version rows pointing at it and dropping their own actor, provenance, source identity and subject rows, as part 4 lays out the trash history: smaller and consistent, and a change to every statement that writes or reads a version.
3. **Whether the caller is written once a write call.** It follows from choice 2. It wants a measurement first: the share of a 10,000-file write that the version and subject rows take, and the bytes they stand at. The version row is mostly about the file, so the saving may be small.
4. **A lookup by call. Ruled on 2026-12-12: served by an index on the id.** The choice as first written: whether "every file this call wrote" is served by an index on the id, at the cost of an index entry on every version row written.
5. **A write that crosses mounts. Decided 2026-12-12 in part 5 of spec 2: the rows of every mount it touched carry the one id.** The choice as first written: whether the rows of every mount it touched carry the same id.
6. **In 0.1.0.** A column or a table added after the first release is a migration.

## Not checked

- Postgres was not run for the three-file probe.
- The share of a batch write's time and space that the version and subject rows take was not measured.
- What reads `vfs_versions` today, and so what a change of its columns would touch, was not listed beyond `history.py`, `versions.py`, `trash.py` and `retention.py`.
- An edit, an append, a move, a copy and a restore were not run; only a write was.

## One line

A batch write records every file it changes but nothing that says the files were one write, and the design of that record is revisited before 0.1.0 so that a 10,000-file write is seen as one job.
