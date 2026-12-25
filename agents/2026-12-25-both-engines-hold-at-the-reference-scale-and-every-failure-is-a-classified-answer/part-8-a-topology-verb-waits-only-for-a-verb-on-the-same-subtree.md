# A topology verb waits only for a verb on the same subtree

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-8-spec-review.md) is answered in the text. Nothing is built. It is part 8 of [the plan](plan.md), which cuts up what is left of spec 9 of [the ten](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves story K7 of [the roadmap](../../context/standards/roadmap.md) and that file's row "Writers beside one another". Its sources are [the topology lock is held for a commit](../2026-11-21-the-topology-lock-is-held-for-a-commit/spec.md), [two batches that bump the same parents](../2026-12-04-two-batches-that-bump-the-same-parents-take-their-row-locks-in-path-order/spec.md), and the draft on eight first makes, which stands only on the branch `origin/claude/kind-keller-2rolsb`, at `agents/2026-12-23-eight-first-makes-at-once-all-answer-on-every-postgres/spec.md`. It rests on nothing that is not built. READ marks a fact read in the named file at `0b0dbfda`; a bare file name is under `src/vfs/storage/backends/database/`. EXECUTED marks a fact run by a named probe, whose output lies beside it. INFERRED marks a conclusion from those.

## The outcome wanted

On Postgres a batch delete of 10,000 files under `/bulk` runs. Beside it, other callers work on the same mount.

| A call made while the delete runs | Today | After |
|---|---|---|
| a delete, restore, move or copy under `/other`, or a destroy of `/.vfs/trash/other/x` | waits for the whole delete | returns |
| a delete of another file in a directory the batch deletes from | waits | returns, until the batch reaches its last statements |
| a move of a directory above a deleted file, or a move of a deleted file | waits | waits |
| an edit of a file the batch names | returned, and the whole batch ran again | waits, and is told the file is gone |
| a read, a listing, a grep, a search | returns | returns |
| a grant, a revoke or a change of membership, with a posture change over the batch's files in between | returns, until the batch claims its files | returns |

- **On SQLite nothing changes.** One writer transaction is its lock, and every writer waits behind every other.
- **No answer, right or refusal changes**, but for one repair: a posture change reaches every row beneath it, where today it can leave some at their old level (decision 14). The order of the checks is today's.
- **Eight callers that make the first session folder at once all answer**, on every Postgres, however slow the machine.

## Builds on

- READ: the serialized-verb kit, `serialized.py`: `serialize` (`:129`), `claim` (`:146`), `claim_rows` (`:176`), `bump` (`:239`), `bump_many` (`:244`), `dest_parent_id` (`:280`).
- READ: the verbs, `trash.py` (`delete_rows`, `restore_rows`, `destroy_rows`, `delete_by_life`, `purge_slice`) and `topology.py` (`transfer_rows`, `:336`).
- READ: the retention pass in three slices, `retention.py`, which the topology source waited for and which is built.
- READ: `left_nothing_live` (`authorized.py:362`), which proves after a stamp or a rewrite that no live row is left beneath, and makes the verb run again where a create slipped in.
- **[Part 9](plan.md) comes after this one** and replaces the body of `transfer_rows` by sets. Decision 6 says what it inherits.

## Terms

The plan's terms hold. This part uses these.

- **A topology verb**: a delete, a restore, a move, a copy, or a destroy of a named trash path. Each changes which path a row lies at, or whether a row is live.
- **The mount lock**: the one row of the table `vfs_lock`. `serialize()` reads it `FOR UPDATE` as the first statement of every topology verb and every retention slice.
- **A root of a call**: a row that the call names by its path and changes at a key column. The directory `/` is never a root.
- **An anchor of a call**: a live directory above a path the call works at, which is not itself a root.
- **A claim**: an update that names the version it was judged at, and is proved to have changed as many rows as it was given. **A guard** is each condition in it.
- **Held**: said of a path whose live row the call has locked, as an anchor or as a root.
- **Redriven**: run again whole, from a fresh read. A call has four attempts. A guard that misses raises `StaleSnapshot`, and that redrives.
- **To bump a directory**: to add one to its version, because its list of children changed.
- **The three row locks used here**, from Postgres. `FOR UPDATE` is the strongest, and an update of a unique key's column takes it by itself. `FOR NO KEY UPDATE` is what any other update takes, a bump among them. `FOR KEY SHARE` is the weakest: it says "this row keeps its key", and only `FOR UPDATE` conflicts with it.

## What the code does today

- EXECUTED: while a delete of 500 files is held at `delete:post-collect`, a delete, a restore, a destroy of a named path, a move and a copy elsewhere all wait, and a write, an edit, a read and an `mkedge` return ([what_two_locking_reads_let_through](probes/part-8/what_two_locking_reads_let_through.py), first table of [its output](probes/part-8/what_two_locking_reads_let_through_output.md)).
- EXECUTED: the held delete then failed. The edit had moved the version of one target, the delete ran again behind the queue, and by then a rival had taken a target away. The first rival to touch one file of a batch costs the batch its whole work.
- READ: a claim is guarded on the row's id, its version and its live or deleted side, and never on its path (`serialized.py:384`). A move's claim names the id and the version alone (`topology.py`, `_execute_move`). The bumps of these verbs carry no guard and no order. The paths beneath a moved directory are rewritten by id alone (`topology.py:893`).
- READ: `(path, name_generation)` and `(parent_id, name_generation, name)` are unique keys of `vfs_entries` that cover deleted rows too (`src/vfs/models/rows.py`). So a delete, a restore, a move and a purge each take `FOR UPDATE` on every row they change. A bump, an edit and a change of label do not.
- READ: `mkedge` locks both ends `FOR UPDATE` through `locked_lookup` (`edges.py:434`, `membership.py:68`), and so do two repairs of the full rebuild (`edges.py:384`, `segments.py:237`). A single-target edit, an append and a `chmod` lock their rows through it too (`writes.py:496`, `modes.py:141`), and `accept_body` locks its row through `lock_rows` (`acceptance.py:344`). None of these four changes a key column. The docstring of `locked_lookup` promises one order, and its statement has no `ORDER BY`.

## The problem

One lock stands for the whole mount and is held for a whole batch. [AGENTS.md](../../AGENTS.md), "Per lock", forbids that: a lock other callers need is held for the length of a commit, never for a batch's body. The nightly load runs almost without a break, so in the night a delete by one caller waits for another caller's batch.

The lock cannot simply go. EXECUTED ([what_breaks_when_the_mount_lock_goes](probes/part-8/what_breaks_when_the_mount_lock_goes.py), [output](probes/part-8/what_breaks_when_the_mount_lock_goes_output.md)): with `serialize` made a no-op, each of these pairs answered `ok` twice and left damage.

| The verb | The rival, inside its window | What was left |
|---|---|---|
| move `/a/x` to `/z/x` | delete `/a` | a deleted row moved away from the path it was deleted at |
| move `/q/x` into `/d` | delete `/d` | a live file under a deleted directory |
| delete `/a/b` | move `/a` to `/z` | both of the above |
| copy `/s` to `/t` | delete and destroy `/s/x` | a live file with no body |
| move `/s` to `/z` | delete `/s/d/x`, between the read of the rows beneath `/s` and their rewrite | a deleted row moved away |

EXECUTED ([what_a_purge_reports_when_a_row_leaves_its_set](probes/part-8/what_a_purge_reports_when_a_row_leaves_its_set.py), [output](probes/part-8/what_a_purge_reports_when_a_row_leaves_its_set_output.md)): once a restore no longer takes the mount lock, a destroy and a retention slice report as destroyed a file that the restore saved. The rows are right and the answer is wrong. The guard on the deleted side does not see this, because the row left the set before the purge collected it.

Deleted rows have the same trouble among themselves. A **delete set** is every row that one delete stamped: its root and all that lay beneath. No live directory stands above its members, so no anchor joins two calls that work on one set. EXECUTED ([what_two_restores_out_of_one_set_leave](probes/part-8/after-review/what_two_restores_out_of_one_set_leave.py), [output](probes/part-8/after-review/what_two_restores_out_of_one_set_leave_output.md)): with the locks of decision 7 and no more, each of these pairs answered `ok` twice.

| The restore | The rival, inside its window | What was left |
|---|---|---|
| `/a` and `/a/d/z` in place, where `/a/d/z` was deleted first | restore `/a/d` to `/m/d` | a live file with no live parent |
| `/a` to `/k0/n` | restore `/a/d/f` to `/m/f` | a live file whose postings are not those of its path |
| `/a/d` to `/k0/n/d` | a `purge_slice` of one row beneath `/a` | postings of an entry that is not there |
| `/a` in place, between its notes and the clearing of the set | restore `/a/d` to `/m/d` | three notes `restored_with` for rows the call did not bring back |

Decision 13 closes these.

## Decisions

The three commits of the one pull request are: decisions 1 to 4 and 13, and the sentence of decision 10 on the versions phase, the guards; decisions 5 to 11 and 14, the locks; decision 12, the first makes. Each commit leaves the tree green.

### 1. Every claim of a topology verb is guarded on the path it was judged at

- `Claim` becomes `Claim(entry_id, version, path)`, and both forms of `claim_rows` add `path = <the judged path>`. So `tombstone_roots`, `_hold_covered` and `_restore_roots` carry it.
- `_execute_move` adds the path and the live side to its claim. `_execute_replace_copy` and `_restore_moved_entry` add the path.
- A miss is `StaleSnapshot`, as today.

Decided 2026-12-25: a path guard, because a move of a directory rewrites the paths beneath it and bumps no version there. A version alone cannot see that the row has moved. The write family has guarded its parents so from the start (`writes.py`, `_bump_values_stmt`). A claim is three binds a row in place of two; INFERRED: 10,000 claims are still one statement on Postgres, whose budget is 32,700 parameters.

### 2. `bump_parents` is the one function that bumps parents for a topology verb, and it proves each one

`bump` and `bump_many` are removed. In their place, in `serialized.py`:

```python
class ParentBump(NamedTuple):
    entry_id: str
    path: str
    times: int = 1

async def bump_parents(session, entry, profile, parameter_budget, membership_budget, bumps, *, stamped=frozenset()) -> ResultError | None: ...
```

- It adds `times` to the version of each parent where its id and path hold and it is live. Any shortfall raises `StaleSnapshot`. Its evidence ladder is that of `claim_rows`, so an engine that cannot prove a count is refused `unsupported`.
- The rows are sorted by path. One id is given once, with its `times` summed by the caller.
- `stamped` names the parents this same call has deleted. They are bumped with the deleted side as their guard. EXECUTED: a delete of `/a/x` and then `/a` with `cascade=False` bumps the deleted `/a` today, from 1 to 3 ([what_a_later_target_sees_today](probes/part-8/what_a_later_target_sees_today.py), [output](probes/part-8/what_a_later_target_sees_today_output.md)). That stays so.
- A delete and a restore call it once with `times` 1 for each distinct parent, as `bump_many` does today. A move and a copy keep today's counts: one for the old parent and one for the new, two where they are the same directory.

Decided 2026-12-25: a guarded bump, because it closes the second case of the table without any lock. A row landed under a parent that a rival deleted or moved is found by the bump that must follow it.

### 3. A copy proves its source row and every body it asked for

- Where the subtree read of a copy does not hold the source row with the id that was judged, the call raises `StaleSnapshot`. Today a `next(...)` with no default would escape as an unclassified error.
- `_copy_bodies` counts the rows that came back against the ids it asked for. A missing one raises `StaleSnapshot`. Today it is passed over in silence, which is the fourth case of the table.

Decided 2026-12-25: guards and no lock on the source, for the reason in decision 7.

### 4. A purge proves that it removed what it reports

`_purge` gains `reported: Collection[str]`, the ids its caller will answer with. When its rounds end, every id of `reported` must have been collected; a missing one raises `StaleSnapshot`. `destroy_rows` passes the ids of `plan.members`. `destroy_expired_roots` passes its roots. `purge_slice` passes the ids of each chunk. It is a set comparison in memory and sends no statement.

Decided 2026-12-25: this proof beside the guard on the deleted side, because the probe shows that guard alone lets a wrong answer through. The redriven call reads the set again and reports what is so.

### 5. A topology verb locks its anchors, then its roots, where it took the mount lock

```python
async def lock_anchors(session, tables, profile, membership_budget, paths: Iterable[str]) -> frozenset[str]: ...
async def lock_roots(session, tables, profile, membership_budget, paths: Iterable[str], *, side: Literal["live", "deleted"] = "live") -> frozenset[str]: ...
async def hold_subtrees(session, tables, profile, membership_budget, *, anchors: Iterable[str] = (), roots: Iterable[str] = (), gone: Iterable[str] = ()) -> frozenset[str]: ...
```

- `lock_anchors` selects the live rows at *paths*, ordered by path, `FOR KEY SHARE`. `lock_roots` does the same `FOR UPDATE`. Each sends one statement for each chunk of `membership_budget` sorted paths, none for no paths, and answers the paths it locked.
- With `side="deleted"`, `lock_roots` locks the newest deleted row at each path and no other. The statement is the driven seek of `newest_deleted` with the locking clause inside the lateral select. EXECUTED: it plans as one backward scan of `ix_vfs_entries_trashed_path` a path, and locks one row of the three that lay there ([what_the_locking_reads_cost_and_hold](probes/part-8/what_the_locking_reads_cost_and_hold.py), [output](probes/part-8/what_the_locking_reads_cost_and_hold_output.md)). One name can hold 1,000 deleted rows for each day of the retention, so all of them are never locked.
- `hold_subtrees` is what the verbs call. It drops `/` from the roots, drops every root from the anchors, calls `lock_anchors`, then `lock_roots` for `roots`, then for `gone`, and answers every live path held. It fires the seam `topology:before-locks` first and `topology:after-locks` last, for the tests.
- It stands where `serialize()` stands: the first statement of the body, before the gate and before every read.

Decided 2026-12-25: anchors before roots, because probe 02 of [the source](../2026-11-21-the-topology-lock-is-held-for-a-commit/spec.md) ran a delete of `/a` beside a move of `/a/x` in both orders. Roots first deadlocks, and anchors first makes the move wait. A path that is both is a root alone, because a share lock raised to an update lock is itself a way to deadlock. `/` is no root, because a refused delete of `/` must not hold up the mount.

Decided 2026-12-25: ascending path in `"C"` order, because it is the order of the live path index and of Python's sort of the same strings, so chunks and rows follow one order. EXECUTED: the plan puts the row locks above the sort, at 10,000 paths.

### 6. The held paths are proved against what the verb then reads

`prove_held(held, paths, *, landed=frozenset())` in `serialized.py` raises `StaleSnapshot` where one of *paths* is not held. A path that is, or lies beneath, a path of *landed* passes.

- A delete proves the path and every ancestor of each live target its snapshot holds.
- A move proves the same for each source, and every ancestor of each destination once `dest_parent_id` has answered. A copy proves the destination's ancestors. *landed* is the destinations that earlier pairs of the call have filled.
- A restore proves every live ancestor of each destination in its plan.
- It works in memory and sends no statement. It runs only for rows the verb is about to act on, never before a refusal.

Decided 2026-12-25: this check, because the lock and the read are two statements, and a directory can arrive at a path between them. The call would then not hold that directory. A rival move of it could rewrite, by id alone, a row the call has just deleted. That is the fifth case of the table. With the check, a call that changes a row holds everything above it.

### 7. Each verb locks these paths

| Verb | Anchors | Roots |
|---|---|---|
| delete, `delete_by_life` | every directory above a target | the targets |
| move | every directory above a source or a destination | the sources; with `replace=True` the destinations too |
| copy | every directory above a destination | none |
| restore | every directory above each path a row comes back at | the newest deleted row at each stored path |
| destroy of a named path, `purge_slice` | none | the newest deleted row at the stored path, or at the folder's path |

- `restore_rows` gains `targets` and `to`, which `backend.py`'s `restore` already has, since the locks come before the judgement. A trash path is turned to its stored path by `address_of`, as the ladder does.
- `delete_by_life` takes the locks, reads the life under them, and then calls `delete_rows`, which takes the same locks again. They are granted at once.
- **A copy does not lock its source.** The subtree is one statement and so one moment; each body is guarded on the version and hash of that moment, and decision 3 makes a lost one a redrive. Decided 2026-12-25: no lock, because the source of this part makes the copied root an anchor, and that anchor would make a delete or a move above a large tree wait for the length of a copy that changes nothing there.
- **A copy does not lock a file it replaces.** The claim on that file is guarded on id, version, path and side.
- **A destroy has no anchors.** It changes deleted rows alone. No live directory bears on them, and a move carries no deleted row. The plan's sentence that `purge_slice` "takes them for the folder it names as a `destroy` does" holds: it takes what a destroy takes, which is a root.
- **A deleted row that a caller reaches as its owner may not be the newest at its path**, and is then not locked. Its claim is guarded, so nothing is lost but a wait.
- **The members of a delete set are not in this table.** They are known only after the first read, and decision 13 locks and counts them there.

### 8. The parents' row locks are taken in path order, and a plain write's too

- Where `bump_parents` has more than one parent it first sends, for each chunk, a select of those ids ordered by path, `FOR NO KEY UPDATE`, and then the update. For one parent it sends the update alone.
- `_bump_by_values` in `writes.py` does the same through one shared helper, `lock_parents`, in `serialized.py`. `_bump_by_rowcount` does not: it serves engines whose statement is one row at a time, already in path order.
- The select belongs to the form that joins `VALUES`, which Postgres alone runs. SQLite sends its updates one row at a time under its writer lock, and sends no select.
- **A move or a copy collects its bumps and sends them once**, before `final_rows`. They are sent sooner when a later pair's source, or its destination, is a waiting parent or lies above one, because that pair must see the version and the path the bump leaves. The waiting parents and their ancestors are kept as a set, so the question costs one lookup a pair. EXECUTED: today a move of `/d` that follows a move into `/d` is refused with the vid `/d` had before the call, and answers `/e` at version 3 without one. Both stay so. Part 9 cuts its runs at the same places, so it inherits one bump for each run.

Decided 2026-12-25: one order for every bump, because a topology verb and a write lock the same parents. EXECUTED: the update joined to `VALUES` changed 1,000 parents in the order of a table scan and not of its list, so sorting the list alone gives no order. No deadlock between two writes was seen, in this part or in [the plan's probe](probes/part-1/part_1_what_postgres_answers_today_output.md); the source ran the cycle between two crossing moves. The share level leaves that cycle open, and the order closes it.

### 9. An edge and the two repairs hold their rows `FOR KEY SHARE`, and an edit of a file `FOR NO KEY UPDATE`

- **`lock_rows` in `dialects.py` takes a keyword `level`**: `"update"` by default, `"no_key_update"` or `"key_share"`, and spells it. EXECUTED, by compiling each: Postgres gives `FOR UPDATE`, `FOR NO KEY UPDATE` and `FOR KEY SHARE`, SQLite nothing, and the generic dialect `FOR UPDATE` for all three.
- **`locked_lookup` gains a keyword `level`**, `"no_key_update"` by default or `"key_share"`, and an `ORDER BY` on its key. `_endpoint_rows` in `edges.py`, `repair_edge_drift` and `repair_segment_drift` ask for `"key_share"`.
- **An edit, an append and a `chmod` take the default**, and `_lock_entry` in `acceptance.py` asks `lock_rows` for `"no_key_update"`. That level conflicts with itself, with every update and with a delete's stamp. It does not conflict with `FOR KEY SHARE`, and none of the four changes a key column. Decision 14 needs this.
- A caller that wants another order clears the one given: `.order_by(None)` and then its own. The slice of an index pass in [part 5](part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md), decision 15, looks up by id and locks in path order, so it does this. Whichever of the two parts lands second writes that line. The slice changes no key column either, so it takes the default level.

Decided 2026-12-25: the lock of an anchor, because an `mkedge` out of a directory must not wait for a batch beneath it. EXECUTED: over the prototype, an `mkedge` from `/bulk` returned beside the held delete, and one to a target waited and was then refused `not_found`. The source names `FOR SHARE`. EXECUTED: `FOR SHARE` makes a bump and a relabel wait and `FOR KEY SHARE` does not, while both stop a delete's stamp and a move's rewrite. What these three callers rely on is that a row stays live, at its path and under its parent, and every change of those takes `FOR UPDATE`.

### 10. The retention slices keep the mount lock, and an engine with no profile keeps it too

- `destroy_expired_roots`, `reclaim_orphans` and `reclaim_history` call `serialize` as today. The topology verbs no longer do. So the slices of two passes still queue behind one another, and no slice waits for a verb.
- What makes each safe beside a verb: `destroy_expired_roots` by the deleted side, the count of rows removed, and decision 4; `reclaim_orphans` by its proof that no entry has the id, inside the delete, and its count (READ, `retention.py:124`), with the next point for its versions phase; `reclaim_history` because history rows are only ever added, and a new one is younger than the cutoff.
- **In the versions phase of `reclaim_orphans`, a key that the count statement no longer finds is dropped before the delete**: `aged` holds the keys that are in `counts` and not young. A destroy that removed the rows in between is then neither counted nor warned of. EXECUTED ([what_the_versions_slice_reports_beside_a_destroy](probes/part-8/after-review/what_the_versions_slice_reports_beside_a_destroy.py), [output](probes/part-8/after-review/what_the_versions_slice_reports_beside_a_destroy_output.md)): today's body, once a destroy takes no mount lock, reports one row reclaimed and warns of an orphan that never was. With this line it reports none. The content phase finds its count short there and runs again, which is right as it is; the blobs phase is the same code.
- `DialectProfile` gains `subtree_locks: bool = False`, set on `SQLITE` and `POSTGRESQL`. Where it is false, `lock_anchors` and `lock_roots` each call `serialize` before a plain read.

Decided 2026-12-25: the generic floor keeps the mount lock, because no test leg runs such an engine, and the argument above rests on what Postgres locks when a key column changes.

Decided 2026-12-25: SQLite runs the same reads, which lock nothing there, because one body then serves both engines and the default suite covers it.

### 11. Two calls that each work beneath the other's root may be run again once

A delete of `/a` and `/b/c` beside a delete of `/b` and `/a/c` can each hold an anchor the other wants as a root. Postgres then stops one with `40P01`, which `with_retry` already runs again. Nothing is added for it.

Decided 2026-12-25: leave it, because no order of locks known before the call's first read avoids it. A call takes shared locks and update locks in two passes, and one pass in path order would lock a root before an anchor beneath it, which deadlocks more often.

### 12. A first make reads the posture before it asks for the lock on rights

**The cause.** EXECUTED ([why_a_first_make_loses](probes/part-8/why_a_first_make_loses.py), [output](probes/part-8/why_a_first_make_loses_output.md)), 30 trials of eight calls on Postgres 16, with a short random pause after each mint reads its labels:

| The seal | Calls that used all four attempts | Postures written in a trial | Attempts lost to the lock on rights | Attempts lost to a posture change |
|---|---|---|---|---|
| as it is | 177 of 240 | 3 to 5 | 762 | 208 |
| reads the posture once it holds the lock | 107 of 240 | 1 | 549 | 36 |
| reads the posture before it asks for the lock | none; two at most | 1 | 150 | 59 |

Nothing was refused in these runs, but three calls in four stood on their last attempt. So it is not timing alone. Every caller that finds `/tmp` unsealed writes the same posture. Each such write takes the one row of the lock on rights at `REPEATABLE READ`, where all who waited for it lose with `40001`, so eight callers need up to eight turns and have four. Each write also marks a posture change, which redrives every mint in flight. The failure that CI saw was such a mint.

**The remedy.** `_seal_tmp` and `_seal_home` become one method, `_seal(head)`. It makes the directory, then runs the posture write with a first look: `_grant_write` gains a keyword `already`, a read that runs before the seam `grants:before-lock` and before `bump_revision`. Where everyone's posture row already stands at the head, the transaction ends there with success and an answer that holds no grant, writes nothing, and no relabel is run. `_seal` calls `_grant_write` itself, with `already`, and then `_settled` where it wrote, which is where the answer holds a grant. The public `set_posture` keeps its arguments and always writes. A loser of the race redrives, reads the row the winner stored, and goes on.

Decided 2026-12-25: a read before the lock and not more attempts, because the number of attempts would then have to grow with the number of callers. The row read is the one `folder_state` reads, `path_prefix` the head and `principal_id` everyone (`session_folders.py:88`). So a posture that a host has set there by hand is left alone. `/home` is included because its seal is the same six lines with the same fault.

### 13. A restore proves every row it brings back beneath a root

- **A restore to another path.** `_restore_moved_entry` gains `membership_budget`. Before its claim it reads the ids of its planned descendants `FOR UPDATE`, on the deleted side, sorted by the path they lie at, in chunks of `membership_budget`. Fewer rows than planned raises `StaleSnapshot`.
- **The notes of a restore in place.** `_set_members` and `_subtree_members` read under the same lock, in path order, so a note names only rows the call then clears. In the lateral form of `subtree_members_statement`, which Postgres runs, the order and the lock stand inside the lateral select, before its `OFFSET 0`; EXECUTED on Postgres 16.16, two member directories of three rows each: six rows came back and six were locked. The two other forms of that statement stay as they are, since SQLite locks nothing and the floor keeps the mount lock. A call that keeps no notes sends neither read, as today: the clearing is then one statement for a chunk, and takes what it finds.
- **A parent the call brings back itself.** After `_claim_restores` and before `_rewire_restored`, `_apply_restore` calls a new `_prove_parents(call, live, judged)`. It reads by id, in chunks of `membership_budget`, the parent of each claim whose parent path was not live before the call and was not minted by it. Each must be live, at the parent path of the destination. One that is not raises `StaleSnapshot`. Where there is no such claim it sends nothing.
- The redriven call reads the set again and answers what is so. EXECUTED, over a prototype of these three guards: the four pairs of the table leave no damage. The first is then refused `not_found`, as a call made after its rival is. The second and the third succeed on their second run. In the fourth the rival waits, and is refused `not_found`.

Decided 2026-12-25: guards and no lock on the root of the set, because a purge of a folder does not name that root, and because the set is known only after the first read. A purge takes its rows deepest first and a restore takes them from the top, so the two can close a cycle; Postgres then stops one, and it is run again, as in decision 11.

### 14. A relabel step waits for its rows before it takes the lock on rights

**The fault.** A posture change commits its row and then rewrites the labels beneath it, a chunk for each transaction. Each step first takes the lock on rights, the one row of `vfs_meta` that every grant, revoke and change of membership takes, and then updates the rows (READ, `labels.py`, `Relabeller.step`). Decision 5 holds the files of a batch from its first statement. EXECUTED ([what_a_grant_waits_for_beside_a_held_delete](probes/part-8/after-review/what_a_grant_waits_for_beside_a_held_delete.py), [output](probes/part-8/after-review/what_a_grant_waits_for_beside_a_held_delete_output.md)), with a delete of 200 files under `/bulk/a` held, and then a posture change over `/bulk`:

| | Today | The locks alone | The locks and this decision |
|---|---|---|---|
| the posture itself, while the delete is held | in force | in force | in force |
| the relabelling step at `/bulk` | returned | waits | waits |
| a grant at `/other` | returned | **waits** | returned |
| a write to a file beside the batch's, under `/bulk/b` | returned | returned | returned |
| attempts the delete took | 1 | **2** | 1 |

The second attempt of the delete is a deadlock (INFERRED): the step had updated the parent directory and waited for a file, and the delete then bumped that directory.

**The remedy.** `Relabeller.step` runs in this order, on every engine:

1. Plain reads: the revision, the first mark, the plan where none is kept, and the boundary of the chunk. No mark: it answers `None` and takes no lock.
2. `lock_relabel_rows(session, tables, profile, membership_budget, rank, spans)`, new in `labels.py`: the rows the chunk will rewrite, `FOR KEY SHARE`, in path order. It has the predicate of `relabel_spans`, `everyone_level` other than the rank included, and its chunks: one statement for each chunk of points and one for each chunk of ranges. The locking select is a subquery under a `count(*)`, so 50,000 rows are locked and one number comes back. It is sent where the profile has both `subtree_locks` and a `range_source`. On SQLite it locks nothing.
3. `hold_revision`, the lock on rights.
4. The revision and the first mark are read again. A revision, a path or a cursor other than those of the plan raises `StaleSnapshot`.
5. The update, and the cursor or the end of the mark, as today.

**A step runs at `READ COMMITTED`.** `_settled` sends each chunk through `_execute_leased`, which has the level of the topology verbs, in place of `_execute_maintenance`. At `REPEATABLE READ` the first plain read fixes the snapshot, and the wait comes after it. Each batch the step waits for has then changed a row since that snapshot, so Postgres answers `40001` and one of the four attempts is gone. EXECUTED ([what_a_relabel_step_costs_its_neighbours_and_itself](probes/part-8/after-review/what_a_relabel_step_costs_its_neighbours_and_itself.py), [output](probes/part-8/after-review/what_a_relabel_step_costs_its_neighbours_and_itself_output.md)), with five deletes under `/bulk/a`, each holding its rows before the one before it commits:

| | Batches it waited for | The answer of `set_posture` | Marks left |
|---|---|---|---|
| today's step, over claims with no mount lock | none | ok | 0 |
| rows first, at `REPEATABLE READ` | 4 | `conflict`, after four attempts | 1 |
| rows first, at `READ COMMITTED` | 5 | ok, on two steps in all | 0 |

The lower level is safe for four reasons. The lock on rights keeps every other rights change and every other step out until this one commits. The revision and the mark are read again under that lock. A row that arrives in the region meanwhile was labelled by a mint or a move that proved its posture at its commit, so it carries the rank already and neither the locking read nor the update takes it. And the update tests its predicate again on a row that changed while it waited. A rights change that commits while a step waits still costs the step an attempt, by point 4. Rights change a few times a day, so four of them inside four waits of one step is not designed for; the answer is then the retryable conflict of today, and the mark stays for the next `set_posture`.

**A step that is lost forgets its plan.** `step` sets the kept plan to `None` when it begins, and keeps the new one only as its last act. EXECUTED ([what_a_redriven_relabel_step_skips](probes/part-8/after-review/what_a_redriven_relabel_step_skips.py), [output](probes/part-8/after-review/what_a_redriven_relabel_step_skips_output.md)), on SQLite as the tree stands: a second step that loses its transaction once is run again without its chunk, because the chunk was taken off a list that the kept plan shares. A posture of `none` over 20 files then answered success, cleared its mark and left 6 rows at their old, open level. Such a row is served to everyone. A redriven step is what this decision makes more of, so the repair is here.

Decided 2026-12-25: rows first, because a wait under the lock on rights makes every rights change on the mount wait for a batch, which "Per lock" forbids. `FOR KEY SHARE`, because it waits for exactly the lock a topology verb holds early, and because what the step holds while it waits stops no edit, no write and no bump, since an edit, an append, a `chmod` and an `accept_body` lock their row `FOR NO KEY UPDATE` (decision 9). EXECUTED (the probe of the table above), with a delete under `/bulk/a` held and a posture change over `/bulk` waiting: with those four at `FOR UPDATE`, each call of theirs on a file under `/bulk/0` waited for the batch. At `FOR NO KEY UPDATE` each returned, as each does today. No cycle is added with the lock on rights: no transaction that holds it asks for an entry row `FOR UPDATE`, and no verb that holds entry rows asks for it (READ, `rights.py`, and the test `test_an_admin_lock_never_deadlocks_a_lease_held_commit`). Between the rows themselves a cycle can still close, where a directory's delete stamps rows that a step has taken; one of the two is run again.

## Cost

| Rides on | What is added | At the reference deployment |
|---|---|---|
| a topology verb | two locking reads for each 32,668 paths, in place of one lock statement. A destroy: one for one | 5,000 deletes a day: 5,000 point statements more |
| a move or copy batch | its bumps become one read and one update for a run, where they were one or two updates a pair | fewer statements for every batch of more than one pair |
| a plain write | one locking read for each chunk of parents where a call bumps more than one; none for one parent | 100 batches a night: about 100 statements. 50,000 single writes: none |
| `mkedge`, `chmod` | an `ORDER BY` | nothing |
| a first make | one small read, once in a store's life for each head | nothing |
| a restore | one locking read a chunk of the rows it brings to another path, and one read a chunk of the parents it brings back itself; neither for a single file restored in place | nothing |
| a posture change | for each relabel chunk of at most 50,000 rows: one counted locking read for each statement of the update, over the same rows, and one read of the mark | a few a day. A posture at `/` over 10,000,000 rows is 200 chunks: about 200 locking reads and 200 point reads more, and each row is visited once more |

- **A lock is a write on Postgres.** Each anchor and root is marked in its row's header. A root is rewritten by the call anyway. `/` and the top directories are anchors of every topology verb, so at a few verbs a minute they are marked a few times a minute. Two holders at once make Postgres store the pair apart, a multixact, as every shared row lock does.
- **What waits longer.** A write to a file the batch names, or straight into a directory it names, waits from the start of the delete where it waited from the claim. Such a write was going to be refused, or to make the batch run again. The relabelling step of a posture change over those rows waits as long, and so does the caller of that `set_posture`. So does the caller of any other `set_posture`, since each finishes the relabels that are pending. Where batches over the region follow one another without a gap, the step waits until it holds every row of its chunk, and no such wait costs it an attempt. The posture itself is in force before that step. The step holds nothing meanwhile that a grant, a revoke, a change of membership, a write, an edit, an append or a `chmod` needs (decisions 9 and 14). It does hold rows it has reached `FOR KEY SHARE`, so a delete or a move of one of those waits with it.
- **A verb on a directory may wait behind a stream of calls beneath it.** A move or a delete of a directory waits until no call beneath it is open, and a call that arrives later does not queue behind it. EXECUTED: a third call took its anchor while a second waited `FOR UPDATE` on the same row ([output](probes/part-8/what_the_locking_reads_cost_and_hold_output.md)). Calls beneath that overlap without a gap hold it off for as long as they do. At a few topology verbs a minute a gap comes at once; beneath a directory that a load deletes from without a break, the move is made after the load.
- **What no longer waits**: everything else. EXECUTED: every call of the second table that touched no target returned, and the backends that waited were each behind the delete, at a row it names or a directory above one.
- **A refused caller holds less.** Today a call that will be refused holds the whole mount until its refusal. After, it holds rows it named.

## Left as it is

- The descendants of a moved directory are rewritten by id, with no guard of their own. Decisions 5 and 6 are what make that safe; part 9 writes the set form.
- `left_nothing_live` and `admit_beneath` run where they run now. A create still takes no topology lock.
- The isolation levels: `READ COMMITTED` for a topology verb and `REPEATABLE READ` for a rights change. A relabel step alone moves to `READ COMMITTED` (decision 14).
- The table `vfs_lock`, its one row and the stored format. No table changes.
- The four attempts, and their waits.
- A relabel step that meets a row an open edit or file write has updated still waits for it under the lock on rights, as today. This part does not lengthen that wait. A lock that also met those would hold up the edits themselves.

## Tests

Counted, never timed. "Postgres" marks a node on the engine legs (`ENGINE_LEGS`); the rest run on SQLite and need no server. A new file, `tests/storage/database/test_topology_locks.py`, holds the locks. A rival that must wait is started as a task and awaited through `until_a_call_waits_on_a_lock` (`tests/support/lock_waits.py`).

**The guards, first commit.** Each is seen failing first. `serialize` is patched to a no-op in `trash` and `topology`; the locks commit changes the patch to one of `hold_subtrees` that answers every path held.

1. `test_topology_locks.py::test_a_rival_inside_the_window_leaves_no_row_out_of_its_tree[<case>]`, Postgres. The first four cases of the table under The problem. Each ends with every count of the damage at zero and one redrive.
2. `::test_a_copy_whose_source_row_left_is_redriven`, on SQLite, with the source moved on the call's own session.
3. `::test_a_bump_of_a_parent_that_moved_or_was_deleted_is_redriven`, and `::test_a_parent_the_same_call_deleted_keeps_its_bump`, which pins the versions 1 to 3 of decision 2.
4. `::test_a_destroy_reports_no_row_a_restore_saved` and `::test_an_expired_root_restored_beside_the_slice_is_not_reported`, Postgres: the two cases of the purge probe.
5. `test_trash.py::TestClaimRows` gains a claim whose path no longer holds, on the `VALUES` form and on the rowcount form.

**The locks, second commit.**

6. `test_topology_locks.py::test_a_verb_locks_its_anchors_then_its_roots_and_never_the_mount_row[<verb>]`: the first statements of each verb, as decision 7 lists them, in sorted path order. The three slices still read `vfs_lock` first.
7. `::test_the_locking_reads_name_their_strength[<profile>]`: the compiled statements on Postgres, on SQLite, and on the generic floor, where `vfs_lock` comes first.
8. `::test_calls_apart_from_a_held_delete_return[<call>]`, Postgres: each row of the prototype's second table that returned, with no backend waiting on a lock at the end. The delete then succeeds with one attempt.
9. `::test_calls_on_the_same_subtree_wait_for_a_held_delete[<call>]`, Postgres: a move of a directory above, a move of a target, an edit of a target, an `mkedge` to one, and a posture change over one. Each returns after the release with today's answer, the posture row stands before it, and the delete succeeds with one attempt. A grant elsewhere, made while the posture change waits, returns before the release. While the posture change waits, an edit, an append, a `chmod` and an `accept_body` of files of its region that sort before the batch's files return before the release too.
10. `::test_a_directory_that_arrives_between_the_lock_and_the_read_is_redriven[<verb>]`, Postgres, for a delete, a move, a copy and a restore: a rival commits at `topology:after-locks`.
11. `::test_two_moves_that_cross_both_succeed_at_once`, Postgres: `/p1/x` to `/d/x` beside `/d/y` to `/p1/y`, held after their locks. No redrive.
12. `::test_two_deletes_beneath_each_others_roots_are_redriven_once_at_most`, Postgres.
13. `::test_a_later_pair_sees_the_bumps_before_it`: the three batches of the versions probe answer as they do today, the refused vid among them.
14. `::test_a_batch_bumps_each_parent_once_and_reads_the_locks_in_path_order`, Postgres: a write and a delete over 1,000 parents each send one ordered read before the update, and a call with one parent sends none. The `VALUES` form is also run through the session double of `test_trash.py`, so the default suite covers it.
15. `::test_a_retention_slice_beside_a_verb[<slice>]`, Postgres: each of the three slices held open while a restore, a destroy and a copy run. The verbs return, and the store passes the integrity audit. For the versions slice, a destroy of a named path commits between the window and the presence read, and the slice reports no row and no warning. That case goes in with the first commit, under the same patch as tests 1 to 5, and moves to no patch in the second.
16. `::test_a_ten_thousand_target_delete_sends_two_locking_reads`, `slow`, on both engines.
17. `::test_a_path_that_is_not_held_is_refused_as_stale`, on SQLite: `prove_held` for a held path, a path beneath a landed one, and a path that is neither. `test_membership.py::TestLockedLookup` gains the `key_share` spelling, and `test_dialects.py` the three levels of `lock_rows` on each dialect. `tests/lint/test_code_shape.py` names the new statements that say their side, through `tests/lint/allowlist.py`.

**The first makes, last commit.**

18. `test_session_folder_purge.py::test_a_first_make_that_lost_the_seal_writes_no_second_posture`, Postgres: eight calls are held, by a seam, until each has found no posture. One posture is stamped, no transaction uses more than two attempts for the lock on rights, and all answer. `::test_a_seal_leaves_a_posture_that_stands` runs on SQLite, for `/tmp` and `/home`.

**Added after the review.** Tests 19 and 20 go in with the first commit, and 21 to 24 with the second.

19. `test_topology_locks.py::test_two_restores_out_of_one_delete_set_leave_no_row_out_of_its_tree[<case>]`, Postgres: a whole set in place with an entry deleted earlier beneath a member, beside a restore of that member elsewhere; a whole set to another path, beside a restore of a member elsewhere; and a restore of a member directory to another path, beside a `purge_slice` of its folder. Each ends with every live row under a live parent, the postings of every live row equal to its path's, no posting without an entry, and one redrive.
20. `::test_a_restores_notes_name_the_rows_it_brought_back[<form>]`, Postgres, for a set's root and for a member directory restored with `parents=True`: a rival restore of a member is started between the notes and the clearing, and waits. Every noted path is live when the call ends.
21. `test_labels.py::test_a_relabel_step_takes_its_rows_before_the_lock_on_rights`, on both engines: the locking reads come before the write to `vfs_meta`, and that before the update. With no mark pending, the step sends no locking read and no write.
22. `test_labels.py::test_a_relabel_step_that_lost_its_transaction_rewrites_the_same_chunk[<step>]`, on SQLite, for the first step and a later one: the answer's rows are the region's, every label is right and no mark is left. It is the leak test of decision 14: with the posture `none`, a caller who holds nothing else reads none of the files. The later step fails on the tree as it stands.
23. `test_labels.py::test_a_step_whose_mark_moved_is_redriven`, on SQLite: a second mark is written between the plan and the lock, on the step's own session, and the step raises `StaleSnapshot`.
24. `test_topology_locks.py::test_a_posture_change_outlasts_batches_that_follow_one_another`, Postgres: five deletes under one directory, each holding its rows before the one before it commits, and a posture change over the directory. The posture change succeeds, its labels are right and no mark is left.

### Existing tests that change

- `test_topology.py::TestSerializationPoint` keeps its first node, which now speaks for the retention slices and the floor.
- `test_trash.py::TestClaimRows` builds `Claim` with a path, in three places.
- `test_trash.py` `test_the_trash_cycle_issues_a_pinned_statement_count`: INFERRED, each delete 12 for 11 and the restore 13 for 12. The move stays 19: one more read, one update fewer.
- `test_session_changes.py::test_the_point_and_the_confirm_come_before_the_body_and_the_rows_before_the_kept_answer_and_the_fence` looks for the `vfs_lock` read, and looks for the first locking read instead.
- `test_membership.py::TestLockedLookup` compares SQL. It gains the `ORDER BY` and the two levels, and its default is spelled `FOR NO KEY UPDATE` on Postgres. The spy in `test_segments.py::test_repair_locks_entry_rows_in_sorted_order` takes the new keyword.
- `test_writes.py::TestWriteMechanics::test_an_edit_of_many_targets_takes_no_lock_first` looks for `FOR UPDATE` in the compiled reads. It looks for `FOR NO KEY UPDATE` in the edit of one target, and for no `UPDATE` in the edit of two.
- `_is_lock` in `tests/support/mode_contract.py` finds the lock of a `chmod` by the words `FOR UPDATE` or by the column `executable`. The column still finds it, so its test passes as it is; the words and the docstring become `FOR NO KEY UPDATE`.
- `test_coherence.py::test_bump_values_arm_is_a_guarded_join_and_verifies_the_count` reads the second statement, since the first is now the locking read.
- `test_session_folder_purge.py::test_a_make_that_finds_no_posture_after_the_seal_answers_unavailable` and the home contract in `tests/support/grants_contract.py` (`test_a_seal_that_cannot_be_made_refuses_the_write_and_writes_nothing`) replace `_seal` in place of `_seal_tmp` and `_seal_home`, with a stand-in that takes the head. The home contract makes its seal fail by replacing `_grant_write` in place of `set_posture`.
- `test_races.py::test_an_admin_lock_never_deadlocks_a_lease_held_commit` acts out a relabel step by hand, and its comment says that the step takes the lock on rights first. The step it acts out takes the row `FOR KEY SHARE` before it, and the comment says so.

**Some race tests would wait for themselves.** They commit a rival inside a verb's window and await it there. Once the verb holds the row that the rival wants, neither ends. EXECUTED: the nodes of `test_races.py` with such a window were run on Postgres over the prototype, with a lock timeout ([which_race_tests_wait_for_themselves](probes/part-8/which_race_tests_wait_for_themselves.py), [plugin](probes/part-8/two_locking_reads_plugin.py), [output](probes/part-8/which_race_tests_wait_for_themselves_output.md)). These change, and the other nodes that were run pass as they are, but for one that the prototype itself breaks:

- `TestReverseOrdering::test_delete_recollects_a_child_committed_post_collect` and `::test_move_recollects_a_child_committed_post_collect`: the rival write is started as a task and waits. The verb succeeds with one attempt, and the write is then refused `not_found`. The depth-two twin keeps the collection of a late child.
- `TestTransferCollision::test_replacing_move_and_copy_redrive_on_rival_occupant_write` and `::test_replacing_transfer_destination_if_vids_redrive_on_rival_commit`: the rival of the move half commits at `topology:before-locks`, and that half no longer counts a redrive. The copy half stays.
- `TestRequiredVidRivals::test_a_rival_inside_the_window_refuses_a_required_delete_or_move` and `::test_a_rival_inside_the_window_refuses_a_required_covered_target`: the rival commits at `topology:before-locks`. The refusal and its vid are the same.
- `TestRightsAtCommit::test_a_row_landed_beneath_a_topology_root_is_never_acted_on_unjudged`, its nodes `delete-1` and `move-1`: the rival commits at `topology:before-locks`.
- `TestRightsAtCommit::test_a_posture_tightening_committed_inside_the_window_is_seen`, its nodes `delete` and `move`: the posture change is started as a task and awaited until it waits on a lock. Its row is then in force, the fence makes the verb run again, and the locks are let go.

## Scope

In, by path:

- `serialized.py`: `lock_anchors`, `lock_roots`, `hold_subtrees`, `prove_held`, `lock_parents`, `ParentBump`, `bump_parents`; `Claim.path`. `bump` and `bump_many` go.
- `topology.py`, `trash.py`: the calls, the guards, the collected bumps, `_purge(reported=)`, `_prove_parents` and the locked reads of decision 13. `transfer_rows` keeps its name and arguments. `restore_rows` gains `targets` and `to`.
- `labels.py`: `lock_relabel_rows` and the order of `Relabeller.step`. `retention.py`: the one line of `reclaim_orphans`.
- `dialects.py`: the level of `lock_rows`, and a keyword `of` that names the locked table for a select with a table function beside it, and `DialectProfile.subtree_locks`. Part 3 edits this file too, at the lists of codes, and neither touches the other's lines.
- `membership.py`, `edges.py`, `segments.py`, and `_lock_entry` in `acceptance.py`: decision 9. `writes.py`: `_bump_by_values` alone. An edit, an append and a `chmod` take the new default, so their calls do not change.
- `backend.py`: `restore`, `_settled`, `_grant_write`, `_seal` for `_seal_tmp` and `_seal_home`.
- The docstrings named below, `tests/storage/database/`, `tests/lint/allowlist.py`.

Out:

- The number of statements of a move or copy batch, and the pins of every verb: part 9.
- The lease and the slices of an index pass: part 5.
- More work for the retention pass, such as a lock for each root. It names no path.
- A lock for a create. `left_nothing_live` serves that.

## What the docs must say

- No page under `documentation/` speaks of the mount lock (READ, by search), so none is corrected.
- Part 9's page `run-vfs-on-postgres.md` says in one sentence: "A delete, move, copy, restore or destroy waits only for another one on the same files or on a directory above them, and a read never waits." Its page `run-vfs-on-sqlite.md` says that every writer waits for every other.
- These docstrings and comments say today that one lock serves the mount, and are rewritten with the code: the heads of `serialized.py`, `topology.py`, `trash.py` and `writes.py`; the verbs of `trash.py`; `serialize`, now for the slices and the floor; `retention.py`'s head, whose slices no longer hold up the verbs; `labels.py`'s head, where a waiting create makes "every other topology verb" wait, and now makes wait only those that bump the same parent or name what it holds; the docstring of `Relabeller`, whose step takes the lock on rights after its rows; `_execute_leased`, which speaks of a lease alone, and `_execute_maintenance`, which says that the relabel chunks commit there; `_execute_locked_write`, which says `FOR UPDATE`; the head of `membership.py`, for the same words; `locked_lookup`; `lock_rows`; `topology_execution_options`; `_endpoint_rows`; `make_session_folder`; the comment of the table `vfs_lock` in `src/vfs/models/rows.py`.

## Earlier decisions this reverses

- **One lock for each mount serializes the topology verbs.** It ends for the five verbs on Postgres. The retention slices and an engine with no profile keep it.
- **The topology source, its decision 6**: `FOR SHARE` for an edge and the repairs. It is `FOR KEY SHARE`.
- **The topology source, its terms**: a copy's source and a destroy's ancestors are anchors. They are not.
- **The parents source** gives the deadlock between two writes as its reason. The order stands for the reason in decision 8.
- **`make_session_folder`'s seal always writes.** It writes where no posture stands.
- **A relabel step takes the lock on rights first, and runs at `REPEATABLE READ`.** It takes it after its rows, and runs at `READ COMMITTED`.
- **An edit, an append, a `chmod` and an `accept_body` lock their row `FOR UPDATE`.** It is `FOR NO KEY UPDATE`.

## Not checked

- The probes ran on Postgres 16.16. The row locks and their conflicts are documented alike for 15 to 19; the legs run them in the build.
- The locking reads at 10,000,000 rows. At 21,000 rows the planner scanned the table for 10,000 paths, as it may at that size. The predicate is that of the snapshot read beside them, which has the same plan to fear.
- The prototype locks a restore's anchors after its judgement and takes no lock for a destroy. It has no path guard and no proof of what is held, and it makes `serialize` a no-op for one retention slice too. So it shows who waits, and not that the whole is sound.
- Whether a posture change over a subtree deadlocks more often with a delete of a directory there, whose descendants are stamped late. A batch of named files does not, with decision 14. Both sides are redriven. The test `test_mints_posture_writes_relabel_chunks_and_a_retention_pass_finish_without_a_deadlock` covers a neighbouring case and was not run over the prototype.
- The race tests of other files over the prototype. Those with a window in `test_coherence.py`, `test_topology.py`, `test_trash.py` and most of `test_authorized.py` land their rival on the call's own session or on SQLite (READ), where no such wait can arise.
- The guards of decision 13 and the order of decision 14 were run as prototypes that wrap the product's functions, on small trees. The prototype of the relabel step reads the revision again and not the mark. No rights change was made to commit while a step at `READ COMMITTED` waited.
- The plan of the counted locking read over a chunk of 50,000 rows. Its ranges are those of the update that follows it.
- The failure CI saw was not produced again. The probe shows how near every call stood to it.

## Choices to confirm

1. **A write to a file that a running batch names waits for the batch.** Taken: yes, by locking the roots at the start. The other side is to lock them at the claim, as today: such a write then passes, and the batch runs again whole or is refused, as the probe shows. The roots must also be held early for decision 6.
2. **A copy locks nothing at its source.** Taken: nothing. The other side is an anchor on the source and above it: a copy is then never redriven by a delete there, and every delete or move above a large tree waits for the copy.
3. **`FOR KEY SHARE` for an edge and the repairs.** Taken over `FOR SHARE`, which also makes every create in an endpoint directory wait for the `mkedge`.
4. **An engine with no profile keeps the mount lock.** Taken. The other side is one body for all, on engines no leg tests.
5. **The locking read before a plain write's bump.** Taken, as the plan decides. The other side is to leave the write as it is and let a deadlock redrive; it saves about 100 statements a night.
6. **The seal of `/home` is mended with that of `/tmp`.** Taken, since they become one method. The other side leaves a known fault beside its repair.
7. **A relabel step takes its rows before the lock on rights.** Taken, so that no grant waits for a batch. The other side leaves `labels.py` as it is: every rights change on the mount then waits for the batch whose files a posture change covers, and the batch may run twice.

## One line

A topology verb locks the directories above its work and the rows it names, in path order, and proves both; so it waits for a call on the same subtree and for no other.
