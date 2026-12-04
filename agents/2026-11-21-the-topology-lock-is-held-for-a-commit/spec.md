# A topology verb waits only behind a verb that touches the same subtree

A draft, written on 2026-11-21 from a defect the inventory of the drop found by reading, and rewritten on 2026-12-04 after a spike that ran it. It is not reviewed, and nothing is built. It is written against the shape of the delete, restore and retention verbs on the branch `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings` (pull request 65, `38b97f05`), which merges before it: there the retention verb is `destroy`, and on `dev` (`bd9bc4d1`) it is `sweep`. Each verb named here takes the lock the same way on both. The second defect the first draft held, a relabel that rewrites rows already at their level, was split out and built as [a relabel writes only the rows whose level changes](../2026-12-04-a-relabel-writes-only-the-rows-whose-level-changes/spec.md).

## The outcome wanted

On Postgres, while a 10,000-target delete runs its body, a delete, restore, destroy, move or copy on the same mount whose targets share no subtree with it returns before the first commits; one whose targets lie inside or above the first's targets waits for it, as it does today. Reads and searches never wait on either, as today, and a write or an edit waits only where it changes a row the delete deletes. On SQLite nothing changes: its single writer transaction is the lock, and every writer waits behind every other.

## Terms

- **The topology lock**: the one row of `vfs_lock`, read `FOR UPDATE` by `serialize()` (`src/vfs/storage/backends/database/serialized.py:115`) as the first statement of every delete, restore, destroy (sweep on `dev`), move and copy. Nothing else reads it.
- **A topology verb**: one of those five.
- **A row-lock level**: Postgres takes one of four levels on a row. `UPDATE` of a column in a unique key takes `FOR UPDATE`; any other `UPDATE` takes `FOR NO KEY UPDATE`; `SELECT … FOR KEY SHARE` takes the weakest. `FOR KEY SHARE` conflicts with `FOR UPDATE` alone. On `vfs_entries` the unique keys are `(path, name_generation)` and `(parent_id, name_generation, name)` (`src/vfs/models/rows.py:474-475`), so a delete (it writes `name_generation`), a restore, a move (it writes `path`, `parent_id`, `name`) and a destroy (it deletes the row) take `FOR UPDATE` on each row they change, and a parent bump, an edit and a relabel (they write `version`, a body column or `everyone_level`) take `FOR NO KEY UPDATE`.
- **The anchors of a call**: every live row at an ancestor of a path the call names, and at that path where the call does not change it: for a delete, the ancestors of each target; for a restore, the ancestors of each target's stored path; for a move, the ancestors of each source and of each destination's parent, and that parent; for a copy, the source and its ancestors, and the destination's parent and its ancestors; for a destroy at a trash path, the ancestors of the stored path. The retention pass names no path and has no anchors.

## What the code does today

Every topology verb runs under `READ COMMITTED` on Postgres (`topology_isolation`, `dialects.py:425`). Its first statement is the lock; every read and every refusal check runs after it, so each check judges what every earlier topology verb committed, and a later target in a batch sees an earlier target's effects. Writes, edits and mkdirs are not serialized with it; each claim a topology verb makes is guarded on the version it read, and every write's parent bump is guarded on its parent being live at the path the write read (`writes.py`, module docstring), so a rival write inside the window redrives one side whole.

What the lock alone protects, read from the code on both branches, is the set of conflicts between two topology verbs that no guard sees, because a topology verb changes rows without bumping their versions:

1. A delete's descendant stamp (`_tombstone_descendants`) and a move's descendant rewrite (`_apply_rewrites`) change no version. A move's claim on its source is guarded on `entry_id` and `version` alone, not on the live side (`topology.py`, `_execute_move`), so without the lock a move could carry a row a concurrent cascade had just tombstoned out of its deleted tree.
2. A move's and a copy's parent bumps (`bump`) and a restore's (`bump_many`) are unguarded, so without the lock a move or a restore into `/d` could commit a live row under a `/d` a concurrent delete had tombstoned.
3. A delete of `/a/b` judged before a concurrent move of `/a` to `/z` commits claims `/a/b` by id and version, which the move's path rewrite did not change, then stamps `/a/b/%`, which now matches nothing: the children stay live under a deleted `/z/b`.

Each of these is a conflict between two calls whose subtrees overlap. Two topology verbs on disjoint subtrees have nothing to protect from each other, and the lock serializes them all the same.

## The measurement

Run on 2026-12-04 by [the probe](probes/lock_window.py) against Postgres 19 with pgvector, `dev` at `bd9bc4d1`, and against SQLite. Phase 1 deletes 10,000 files alone and counts the statements its connection issues between the lock read and the commit. Phase 2 freezes a second 10,000-file delete at its claim window (`delete:post-collect`: the lock held, every read done, nothing written), starts one call of each kind on paths that delete never touches, waits two seconds, and reads `pg_stat_activity` joined to `pg_locks` for every backend waiting on a lock.

| Engine | Statements between the lock read and the commit, 10,000-target delete | Lock held, of the whole call | Delete, restore, sweep, move, copy on a disjoint subtree | Read, glob, search | Write of a new file, edit of an existing file |
|---|---|---|---|---|---|
| Postgres 19 | 3: the snapshot select, the claim `UPDATE … FROM (VALUES …)`, the parent bump | 1.66 s of 1.67 s | all five waited the whole freeze, and returned after it, each `ok` | returned during the freeze | returned during the freeze |
| SQLite | 6: the same three, and the statistics savepoint, `PRAGMA optimize` and its release | 1.01 s of 1.08 s | all five waited | returned during the freeze | waited |

On Postgres `pg_stat_activity` showed five backends waiting, all on `vfs_lock`: the first rival waited on the frozen delete's transaction id (`ShareLock`), and the other four queued behind it on the row's tuple lock (`AccessExclusiveLock`), each blocked by the ones ahead of it. No reader, search or writer waited. The body is few statements, but each carries the whole batch, so the lock is held for essentially the whole call: the count of statements is not the cost; the rows each statement carries are.

On SQLite the lock row is inert: the writer transaction (`BEGIN IMMEDIATE`) already serializes every write, so a new file and an edit wait as the topology verbs do, and reads in WAL mode pass. No placement of any lock changes that; only a batch cut into several transactions would, which changes what a batch promises.

## What each verb would check again if the lock moved last

Read from both branches. Each verb's reads run under `READ COMMITTED`, so with the lock as its last statement every read below runs before it, and must be judged again under it to keep the verb's answer and its writes right.

| Verb | Reads before the lock | Checked again under the lock |
|---|---|---|
| Delete | the gate's target and subtree rights; the snapshot of targets and ancestors; the live-child counts without cascade | each target's row by id, version, path and live side (the claim already proves id, version and side, not path); each claimed parent still live at its path (the bump proves nothing); for a cascade, no live row left under each root after the stamp, since a move into the subtree committed after the stamp's snapshot is not stamped; without cascade, the counts again |
| Restore | the gate; the live and the newest deleted rows at each stored path and its ancestors; the owner's second seek; the live rows beneath each directory | each root still deleted at its path with its version (the claim proves it); each parent still a live directory at its path (the re-point and the bump prove nothing); still no live row at the path and beneath it (the name key catches the path alone) |
| Destroy | the gate; the newest deleted row at the trash path, or the expired roots; the postures below `read_write` | each root still deleted (the purge's tombstone proof already checks it); the postures again for a caller other than the system actor |
| Move | the batch snapshot; per pair the source, the destination's parent chain, the occupant, the subtree and the destination's postures | the source by id, version, path and live side (the claim proves id and version alone); the destination parent still a live directory at its path (the bump proves nothing); the subtree again, since a descendant moved in or out, or tombstoned, after the select is rewritten wrongly or missed; the destination's postures, which it stamps on every row it rewrites |
| Copy | per pair the source, the destination's parent chain, the occupant, the subtree, the postures | the destination parent still a live directory (the bump proves nothing); the subtree's directories (the body guard covers the files); the postures |

Moving the lock last is sound only with every row of the right-hand column, and the subtree checks are the whole subtree read again under the lock. For a 10,000-target delete that is the snapshot select run a second time, a statement that carries the whole batch, as the measurement shows each statement does, so the lock would still be held for a batch-sized statement and not for a commit.

## The problem

A large delete stalls every other topology verb on the mount, whatever it touches. At the reference deployment that is about 5,000 deletes a working day and the moves, copies and restores beside them, and the nightly batch runs 100 batches of 10,000 files inside six hours. A delete of one of those batches holds the lock for its whole body, and every agent's single-file delete, move or restore on the mount queues behind it. The working agreement's rule is that a lock other callers need is held for the length of a commit, never for a batch's body. The callers who wait here do not need the lock: their subtrees share nothing with the batch's.

## Decisions

1. **The mount lock goes; a topology verb locks its roots and its anchors instead.** Where `serialize()` stands today, a verb issues two locking reads before any other statement, each one statement per membership chunk, in path order: its roots `FOR UPDATE` (the live rows at a delete's targets and a move's sources; the deleted rows at a restore's stored paths and at a destroy's trash path), then its anchors `FOR KEY SHARE`. Every read and refusal check stays after them, in the order it has today, so no ladder changes. A root is a row the verb changes at a key column anyway, so it takes the lock it would take at its claim, only earlier. A `FOR KEY SHARE` lock conflicts only with `FOR UPDATE`, so the anchors stop a delete, move, restore or destroy of an ancestor of the call's work until the call commits, and stop nothing else: a write's parent bump, an edit, a relabel and every read pass them. A rival topology verb working inside a root needs that root as an anchor, so it waits at its own first statement, before it reads anything, and never redrives. Two topology verbs on disjoint subtrees no longer wait for each other. *Why:* the lock moves from what every verb shares to what two verbs actually contend for, and each verb's reads still run after the lock, so its correctness argument stays the one it has today. *Refused:* taking the mount lock last (the first draft's decision 1). It is sound only with every check in the table above, which reads each subtree again under the lock; a 10,000-target delete would hold it for a batch-sized select instead of for a commit, every verb would carry its ladder twice, and two disjoint verbs would still wait for each other's commit. *Refused:* no lock at all, with every guard tightened and a redrive on a miss. It is sound with the guards in decision 2 and a predicate check after each subtree write, but a 10,000-target batch that loses to any rival single-file delete in its subtree redrives whole, up to four attempts, and then answers a retryable conflict: the batch starves where it should wait. *Refused:* a lock row per subtree in a lock table. It needs a rule for which subtree a call locks and a second table to keep in step with the namespace; the entry rows are already that table.
2. **Every topology claim is also guarded on the live side, and every parent bump a topology verb makes is guarded on its parent being live at the path it read.** A move's root claim gains `deleted_at IS NULL` and `path = :judged`; `bump`, as a move and a copy call it, and `bump_many`, as a restore calls it, gain the write family's guard, and a miss raises `StaleSnapshot`. *Why:* decision 1 serializes the verbs that share an anchor; these guards make the three conflicts listed under What the code does today a redrive even where two calls' anchors are computed from paths a third call changed between them, and they are the discipline writes already follow. The cost is a predicate per statement already issued, no new statement.
3. **Anchors are locked in path order, in one statement per chunk, before any other statement.** *Why:* two calls that take their anchors in the same order cannot deadlock on them. A deadlock between one call's anchors and another's mid-body claim stays possible (a call that deletes `/a` and `/b/c` against one that deletes `/b` and `/a/c`); Postgres detects it after `deadlock_timeout`, one side aborts with `40P01`, which `retryable_sqlstates` already redrives (`dialects.py:328`). At the reference deployment's rate of topology verbs, a few a minute, such a pair is rare, and the test that pins it counts the redrive.
4. **The retention pass keeps a lock of its own.** It names no path, purges whatever has aged past the window, and its slicing is [a spec of its own](../2026-11-25-the-trash-retention-pass-reclaims-in-short-slices-one-transaction-each/spec.md). Until that lands it takes the mount lock as today, and a topology verb no longer takes it, so a retention pass waits for no verb and holds up none; its rows are deleted rows, which no other verb but restore and destroy at a trash path changes, and those claims are already guarded on the tombstone side (`trash.py`, `destroy_rows`). *Why:* the retention pass is the one verb whose reach is the whole trash, so an anchor set would be the whole trash.
5. **SQLite is unchanged.** Its writer transaction (`BEGIN IMMEDIATE`) is already the lock and is held for the body of every write; moving any lock changes nothing there, as the measurement shows. The anchor statement is spelled for SQLite as a plain select, as `lock_rows` already spells a locking read there, so both engines run one verb body with the same results.

## Cost

Per topology call, two locking reads per membership chunk, on the same paths the snapshot fetch already reads, plus a predicate on statements it already issues: for a 10,000-target delete, two statements where the mount lock was one. Per lock: a root is locked for the call's body instead of from its claim to the commit, and only a call that changes that row, or works beneath it, waits for it; a write into a deleted directory waits for the delete's body where it waited from the claim, and is refused either way. An anchor is held `FOR KEY SHARE` for the body, and only a delete, move, restore or destroy of that directory or one above it waits for it; at about 5,000 deletes a working day, few target a directory with a batch running beneath it. A nightly 10,000-file delete holds its 10,000 roots and the share locks on their few parent directories and those directories' ancestors, and nothing a reader, a writer elsewhere or an unrelated topology verb needs.

## Tests

All counted, none timed. Each runs on SQLite and on the Postgres leg unless it says otherwise.

1. A topology verb's first statements are the root and anchor reads, in that order, and no statement reads `vfs_lock`; the retention pass still reads it first: a statement spy over one call of each kind, in `tests/storage/database/test_topology.py`.
2. On Postgres, while a 10,000-target delete under `/bulk` is frozen at `delete:post-collect`, a delete, a restore, a move and a copy under `/other` each return before it is released, and no backend is waiting on a lock (`pg_stat_activity`): `test_topology.py`, Postgres only.
3. On Postgres, while a delete of `/a` is frozen at its claim window, a move of `/a/x` and a delete of `/a/y` have not returned when the frozen delete is released, return after it, and the move answers `not_found` with the trashed hint: `test_topology.py`, Postgres only.
4. Each of the three conflicts under What the code does today, staged at the verb's seam with a rival committed inside the window, ends with no live row under a deleted row and no deleted row outside its root's tree, and the counted redrives are one: `test_topology.py` and `tests/storage/database/test_trash.py`.
5. Two calls that delete `/a` with `/b/c` and `/b` with `/a/c`, frozen so each holds its anchors, both succeed or refuse honestly after at most one counted redrive: `test_topology.py`, Postgres only.
6. On SQLite the probe's phase 2 is pinned as it stands: every writer waits for the frozen delete and every read returns, counted by which calls are done when it is released: `test_topology.py`.

## Scope

In: `serialize()` and its callers in `trash.py` and `topology.py`, the anchor statement beside it in `serialized.py`, the guards of decision 2, and the tests above. Out: the retention pass's slicing, the posture change's own lock (`labels.py`), and the write family, whose parent bump is already guarded. A suspected gap read in the write family and not run: a write that creates `/a/b/new` commits while a cascade delete of `/a` waits on `/a/b`'s row lock, and the stamp, whose snapshot was taken before the write committed, does not see the new row. It is the same under the lock and without it, and it is written as a spec of its own when it is run.

## Landings

1. Decision 2, the guards, alone: no lock moves, each conflict test of test 4 is written first and fails only where today's lock would have hidden it (run with the lock disabled in the test), and the tree stays green. Small.
2. Decisions 1, 3, 4 and 5: the anchor statement replaces `serialize()` in the four verbs that name paths, tests 1, 2, 3, 5 and 6. Medium.

## Not checked

- The anchor statement's plan on Postgres at 10,000,000 rows. It is a membership seek on the live path index, as the snapshot fetch is; it was not run at that size.
- Whether a `FOR KEY SHARE` lock on a directory makes a multixact when two calls share it. They do, as every shared row lock does; the cost at the reference deployment's rate of topology verbs was not measured.

## Choices to confirm

1. **Whether decision 1 lands at all, or landing 1 alone.** Options: (a) both landings; (b) landing 1 only, keeping the mount lock. Recommended: (a). Landing 1 makes the verbs sound without the lock; landing 2 is what lets a call stop waiting behind a batch it does not touch.
2. **Whether the retention pass keeps the mount lock until its slicing spec lands.** Options: (a) it keeps it, as decision 4 says; (b) it takes anchors over the roots it purges, read first. Recommended: (a). Its purge is guarded on the tombstone side already, and its slicing spec is where its lock is decided.
3. **Whether a move's destination parent is an anchor `FOR KEY SHARE` or locked `FOR NO KEY UPDATE` up front.** Options: (a) `FOR KEY SHARE`, as decision 1 says, so writes into the destination pass during the move's body and the bump at its end waits for them; (b) the stronger lock, so the move never waits at its bump. Recommended: (a). A move's bump waiting on a write is a commit-length wait; a write waiting for a move's body is not.

## One line

A topology verb locks the rows above its own work, not one row for the whole mount, so a 10,000-target delete holds up only the calls that touch its subtree, and every claim it makes is guarded on the live side so a missed overlap redrives.
