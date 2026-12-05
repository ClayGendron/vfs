# A rights change leaves a history row in its own transaction

A draft, written on 2026-12-05 from the ruling of that day on [the action log's spec](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), decision 3. It is not reviewed, and nothing is built. The facts were read on `dev` at `64179203`; nothing was run. It serves no roadmap story: the roadmap has none for a history of rights. It is short on purpose: it states the facts that show the work and the choices it leaves, and it is written out in full before it is reviewed.

## The outcome wanted

An operator asks the mount's database who gave whom what, who took it away, who changed a posture and who changed a group, and when, for as far back as the history is kept. Every answer is certain: a rights change and its history row are written in one transaction, so both happened or neither did. No crash leaves a change without its row or a row without its change.

## Builds on

- **The rights tables, built on `dev`.** `vfs_grants` and `vfs_memberships` each name who made the row and when, in `granted_by` and `granted_at` (`src/vfs/models/rows.py:844`, `:860`). A posture is the grant rows of the principal `*`.
- **The version rows, built on `dev`.** `vfs_versions` names the actor, the provenance and the source identity of each stored version, and `vfs_version_subjects` its subjects, written in the transaction of the change (`rows.py:546-578`). This is the shape followed here: the record of who changed a thing is the mount's, and it commits with the change.
- **The action log, specified and not built.** Its decision 3 rules that the log writes every row behind and may lose rows, and that a record that must be certain is the mount's to write with the change. Its row for a rights change holds the path and the caller and never the principal, the level, the posture, the group or the member (its decision 12).

## What the code does today

- **A live grant says who made it, and a revoked one says nothing.** A revoke deletes the grant's row (`src/vfs/storage/backends/database/rights.py:1058`). After it, no row says that the grant existed, who made it, or who removed it.
- **A member's removal is the same.** It deletes the membership's row (`rights.py:1208`).
- **A posture change overwrites.** `set_posture` is at `rights.py:1113`. What the posture was before, and who set it, was not read.
- **A delete names no one.** An entry that is deleted is stamped `deleted_at`, and no column names who deleted it (`rows.py:466`).

## The problem

Changes to rights are the first thing a security review asks a governed store to account for, and they are the one kind of change vfs keeps no history of. The present state is certain and the past is gone: a grant that was made on Monday and revoked on Tuesday has left nothing by Wednesday. The action log will hold a row for each of those calls, but it may lose rows, and it never holds who was given what. So the question "who could read this file last month, and who made it so" has no certain answer anywhere.

## Decisions

1. **Decided 2026-12-05: the history of rights changes is kept by the mount, in the transaction of the change.** Reason: a record is certain only when it commits with its change, and only the mount holds that transaction. A row in the kernel's store, claimed before the change and completed after it, leaves a crash's row in doubt, and it is written in another database when the mount is not the root.
2. **One row for each change, added and never updated.** A grant, a revoke, a posture change, a member added and a member removed each add one row: what was done, on which path or group, to which principal, at which level, by which actor with which provenance, and when. Reason: an added row cannot be made wrong by a later change, and the five verbs are a person's act a few times a day.
3. **Both engines keep it, by the same statement shape.** One insert in the change's own transaction, on SQLite and on Postgres.

## Cost

- **Per rights change: one insert of one row.** The reference deployment makes a few rights changes a day. The row rides the transaction the change already holds, takes no lock of its own, and adds no statement to any read, write or index visit.
- **Rows standing.** A few a day: thousands a year. No index beyond the key and the time is costed here.

## Tests

Named when the spec is written out. Each change's test asserts, in one transaction's terms, that the change and its row are both present after a commit and both absent after a fault injected before it, on SQLite and on the Postgres leg. A leak test shows that no verb returns a history row to a caller.

## Scope

In, when written out: `src/vfs/models/rows.py`, `src/vfs/storage/backends/database/rights.py`, their tests, and a reference page.

Out: the action log's own row for a rights call, which stays as its spec has it. A verb that reads the history. A history of the entries a posture change relabels.

## Not checked

- Whether a grant made again at another level updates the row in place, and so overwrites `granted_by`.
- What `set_posture` keeps of the posture it replaces.
- Whether a delete writes a version row or any other record that names its caller, and whether `restore` and `destroy` do.
- How a mount that is not a database storage would keep a history.
- Nothing was run.

## Choices to confirm

1. **In 0.1.0, or after.** Not taken: the build waits for a ruling. The table adds a mount table, so adding it after a release is a change to the mount's format.
2. **Who deleted a file: here, or a spec of its own.** Taken: a spec of its own, after the facts under Not checked are read. A delete is not a rights change, and at 5,000 deletes a day it rides a different multiplier.
3. **Kept forever, or for a lifetime the host sets.** Taken: forever. At a few rows a day the table never needs a destroy pass, and a history that expires is not one an audit can rest on.
4. **Read with plain SQL from a documented table, or through a verb.** Taken: plain SQL, as the action log is read. A verb is additive later.
5. **The subjects of the caller: recorded, or the actor alone.** Taken: recorded, as `vfs_version_subjects` records them for a version.
6. **One table for the five changes, or one beside each rights table.** Taken: one table. One place to read and to document.

## One line

Each grant, revoke, posture change and membership change adds one row to a history table of its mount, in the change's own transaction, so that who changed whose rights is certain and is still there after the right is gone.
