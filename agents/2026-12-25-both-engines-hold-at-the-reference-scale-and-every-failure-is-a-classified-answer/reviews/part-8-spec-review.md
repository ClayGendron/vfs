# Spec review: a topology verb waits only for a verb on the same subtree

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. Read: [part 8](../part-8-a-topology-verb-waits-only-for-a-verb-on-the-same-subtree.md), whole, as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `44b30c485b42`); [the plan](../plan.md), whole; its sources, [the topology lock](../../2026-11-21-the-topology-lock-is-held-for-a-commit/spec.md) at its terms, problem and measurement, and the draft on eight first makes on `origin/claude/kind-keller-2rolsb`; the saved outputs under [probes/part-8](../probes/part-8/); and the tree, whose `src/` and `tests/` are those of `0b0dbfda`. Six questions came with it, and no answer, summary or expected verdict. The box was 45 minutes and every step was reached. Two saved probes were run again and gave the saved answers: [what breaks when the mount lock goes](../probes/part-8/what_breaks_when_the_mount_lock_goes.py) and [what a purge reports](../probes/part-8/what_a_purge_reports_when_a_row_leaves_its_set.py). One throwaway probe of three cases was run on Postgres 16.16. It put the locks of decisions 5 and 7 in the place of `serialize`, and ran the restores and the grant again under today's lock. It showed that two restores out of one delete set pass one another and leave damage (H1), that the versions slice reports a row it did not reclaim (M1), and that a grant elsewhere waits for a held delete (M2). Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning. A bare file name is under `src/vfs/storage/backends/database/`.

## Questions put to the review, answered first

1. **Do anchors, roots, path guards and `prove_held` close every overlapping pair?** For live rows, yes. For deleted rows, no. INFERRED from the code: every change of a live row's path or side needs `FOR UPDATE` on the row, and every verb that works beneath a directory holds that directory `FOR KEY SHARE`, so a rewrite by id finds what it read. A copy needs no lock at its source, because its rows come from one statement and its bodies are guarded. But the members of a delete set lie beneath a directory that is not live, so no anchor stands above them. EXECUTED: two restores out of one set take locks that do not meet, and leave a live file with no live parent, or a live file listed under a directory it is not in (H1).
2. **Can a directory arrive or leave unseen by `prove_held`?** No, for the live rows it is asked about. INFERRED: a held row cannot leave its path, so a held path names one row to the end. A directory that arrives later is not held and is refused as stale. The exemption for *landed* is sound: what lies beneath a landed destination is a row this call inserted or rewrote, and a rival sees none of it. A rival that wants the vacated or the landed path waits on the unique key. The check never looks at a parent that the same call brings back from a delete set, which is H1.
3. **Are the four guarded answers complete?** No. Three more can be wrong: the rows a restore at another path brings back beneath its root (H1), the `restored_with` notes of a restore in place (H1), and the count and warnings of the versions slice (M1). The replacing copy is already guarded, on both of its body reads (READ, `topology.py`, `_read_guarded_body`).
4. **Is `FOR KEY SHARE` strong enough?** Yes. READ: both unique keys are plain constraints over deleted rows too (`src/vfs/models/rows.py:572`, `:573`). A delete and a restore change `name_generation`, a move changes `path` or `parent_id`, `_repoint_roots` changes `parent_id`, and a purge deletes the row; each takes `FOR UPDATE`. `mkedge` also judges `everyone_level`, which a relabel changes without that lock. That is no loss: the mark and the fence decide a posture change, not the row lock.
5. **Does the early send of the bumps keep every version, vid and note?** Yes. READ: the pair ladder reads a directory's version at a source, at a self-transfer, and at an occupied destination, and the rule sends the bumps before each. A version captured for a landed directory is a fallback, used only where the path was moved away, and that move is itself a send. A missing source whose destination is an occupied directory is refused by the gate before any pair runs. EXECUTED on SQLite: its record carries the version from before the call, as it will.
6. **Is the first look bounded beside another rights change, and is a hand-set posture rightly left?** Bounded, but not by two. INFERRED: a caller spends one attempt on the winner's seal, and one more for each other rights change that commits while it waits. So it stands two other changes and not three. Beyond that it answers a retryable conflict. A store makes `/tmp` once and rights change a few times a day, so that is enough. Leaving a posture set by hand is right, and is what a call that arrives later does today (READ, `session_folders.py:88`).

## Decisions, one line each

- 1, the path in every claim: holds, for each row that is claimed. The rows a moved restore rewrites beneath its root are not claimed at all (H1).
- 2, one guarded bump: holds. The parent of a restored row is bumped only where it was live before the call (READ, `trash.py:1205`), so the guard misses a parent the same call brings back (H1).
- 3, the copy's proofs: holds.
- 4, the purge's report: holds for the two purges and `purge_slice`.
- 5, anchors, then roots: holds, and its reasons are evidenced by the source's probe and the plans in the saved output.
- 6, `prove_held`: holds for live rows.
- 7, the table: holds, but for two restores that share a set (H1).
- 8, path order and the collected bumps: holds.
- 9, `FOR KEY SHARE`: holds.
- 10, the slices keep the mount lock: the reason given for `reclaim_orphans` is false for its versions phase (M1).
- 11, a redrive for crossed roots: holds.
- 12, the first look: holds; how the look reaches the write is left to the build, and two tests turn on it (L1).

## Acceptance criteria, countable as written

- Tests 1 to 5, the guards: countable, and each would fail before its code. None stages two restores out of one set (H1).
- Tests 6, 7, 14 and 16: countable; they read statements and their order.
- Tests 8 to 12: countable; a wait is read from the server and not from a clock. Test 8 has no rights change among its calls (M2).
- Test 13: countable, against the saved versions probe.
- Test 15: countable, but a destroy beside the versions slice must commit between the slice's first two reads to show the fault (M1).
- Tests 17 and 18: countable.
- The list of existing tests that change is not whole (L1).

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request of three commits, each green on its own. It agrees with the plan's row for part 8 and with what the plan rules.
- Dependencies: none unbuilt. Part 9 follows and inherits one bump for each run; part 3 shares `dialects.py` at other lines.

## Scale and the production posture

- **Locking reads.** They grow with the paths of the call, and are cut by `membership_budget`. A 10,000-target delete sends two. On SQLite they lock nothing.
- **Claims.** Three binds a row, cut by `statement_budget`, so the bound holds whatever the assignments add.
- **Memory.** The held paths, the waiting parents and the reported ids grow with the call, as its rows do.
- **Locks.** The roots are held for the whole body. The part says who waits on them, but for one group: every rights change on the mount, behind a relabel that waits on a root (M2).
- **Reads.** None waits.

## Constitution and AGENTS.md checks

- Primitives: Entry and Namespace are worked on. No sixth is added.
- No numpy, no scale cap, no clock in a test, no spec named in a comment.
- "Per lock": a lock others need is held for a commit. The mount lock now meets that for the verbs. The lock on rights does not, in the case of M2.

## Premortem

1. Two people restore out of the same deleted project at once, one the whole and one a folder to another place. Both are told `ok`, and a file is left that no listing of its directory shows. This is H1.
2. A posture is tightened in the night over a tree a load is moving. Every grant and revoke on the mount hangs until the batch ends. This is M2.
3. A team moves a busy top directory, and the move never gets its lock, because deletes beneath it overlap without a gap. This is L2.

## Findings, most severe first

1. **H1. Two restores out of one delete set pass one another and leave damage** (decisions 1, 2, 6 and 7). A restore of `/a` locks the deleted row at `/a`. A restore of its member `/a/d` to another path locks the deleted row at `/a/d`. The locks do not meet, and no guard sees the other call.
   - EXECUTED, over the locks of decision 7: `restore(paths=["/a", "/a/d/z"])`, with `/a/d/z` deleted before `/a`, and a restore of `/a/d` to `/m/d` inside its window. Both answered `ok`. `/a/d/z` was left live with no live parent: `/a/d` is not there. READ: its parent id is that of the member the ladder expected back (`trash.py`, `_RestoreLadder.parent_of`), and `_restore_sets` skips a member that has gone.
   - EXECUTED: a restore of `/a` to `/k0/n`, and one of `/a/d/f` to `/m/f` inside its window. Both answered `ok`. `f` lies at `/m/f`, and its postings are `k0`, `m` and `n`. READ: the update of the descendants in `_restore_moved_entry` counts nothing, and `move_postings` then runs for every planned row.
   - EXECUTED: under today's mount lock the second restore waits in both cases, and is then refused `not_found`, with no damage.
   - READ: `purge_slice` can take a planned descendant away in the same window, since it removes the deepest rows first. The notes `restored_with` are read before the rows are cleared, so they can name a row that a rival brought back elsewhere.

   Consequence if built: live rows that no listing of their directory shows, and an index that disagrees with the tree. What the design should be: guards, as for the other pairs, since the shared set is known only after the read. Fix text, a new decision after 3, in the first commit: "**A restore proves every row it brings back beneath a root.** `_restore_moved_entry` first reads the ids of its planned descendants `FOR UPDATE`, on the deleted side, sorted by path, in chunks of `membership_budget`; fewer rows than planned raises `StaleSnapshot`. `_set_members` and `_subtree_members` read under the same lock, so a note names only rows the call then clears. After the sets are cleared, `_apply_restore` reads by id, in the same chunks, the parent of each claim whose parent path was not live before the call and was not minted by it. Each must be live, at the parent path of the destination; one that is not raises `StaleSnapshot`. The redriven call reads the set again and answers what is so. Decided 2026-12-25: guards and no lock on the set's root, because a purge of a folder does not name that root." Test text: "`::test_two_restores_out_of_one_delete_set_leave_no_row_out_of_its_tree[<case>]`, Postgres: a whole set in place with an entry deleted earlier beneath a member, beside a restore of that member elsewhere; a whole set to another path, beside a restore of a member elsewhere; and a restore of a member directory to another path beside a `purge_slice` of its folder. Each ends with every live row under a live parent, the postings of every live row equal to its path's, and one redrive." The Cost table gains: "a restore | one locking read a chunk of the rows it brings to another path, and one read a chunk of the parents it brings back itself; neither for a single file restored in place | nothing". The sentence of decision 7 that a guarded claim loses "nothing but a wait" then holds for members too.
2. **M1. The versions slice reports a row it did not reclaim** (decision 10). The part says that `reclaim_orphans` is safe by its proof of absence and its count. That is false for the versions phase. EXECUTED: a destroy that no longer takes the mount lock commits between the slice's window and its presence read. The slice then answers one row reclaimed, with the warning "destroy reclaimed an orphaned vfs_versions row". The destroy had removed it, and nothing was an orphan. READ: a key with no version row left counts as zero expected rows (`retention.py`, `counts.get(key, 0)`), so the count agrees. The content phase raises `StaleSnapshot` there and is safe (EXECUTED). Consequence if built: an operator is told of damage that never was. Closes with this sentence in decision 10, in the first commit: "In the versions phase of `reclaim_orphans`, a key that the count statement no longer finds is dropped before the delete: `aged` holds the keys that are in `counts` and not young. A destroy that removed the rows in between is then neither counted nor warned of." And with this in test 15: "For the versions slice, a destroy of a named path commits between the window and the presence read, and the slice reports no row and no warning."
3. **M2. A posture change over a named row now makes every rights change on the mount wait for the batch** (Cost, "What waits longer"). The part says that the relabelling step waits and that "no caller waits for work that is not on its own path". READ: each relabel step first takes the lock on rights (`labels.py`, `Relabeller.step`, `hold_revision`), and holds it while it waits for the rows. EXECUTED: a delete of `/bulk/a` held at `delete:post-collect`, a posture change over `/bulk`, then a grant at `/other`. Over the locks of decision 7 both waited until the delete ended. Today both returned. Today the same wait begins only at the claim. The part's reason, that each such call was going to be refused or to make the batch run again, is also untrue of a relabel, which moves no version. Consequence if built: grants and revokes on the whole mount wait for a batch body, which "Per lock" forbids, and the design does not say so. Until part 9 lands, a move of 10,000 files holds its sources for about 120,000 statements. Closes with these sentences in place of the last three of "What waits longer": "The relabelling step of a posture change over those rows waits too, and it holds the lock on rights while it waits. So a grant, a revoke, a change of membership and another posture change anywhere on the mount wait until the batch commits. Today that wait starts at the claim and not at the first statement. The posture itself is in force before that step. It is taken because the roots must be held early for decision 6, because it needs a posture change over the very rows a batch names, and because rights change a few times a day. Part 9 shortens it for a move and a copy." Choice 1 gains: "A rights change that meets such a relabel waits with it." Test 9 gains the call: "a posture change over a target, and a grant elsewhere behind it; both return after the release."
4. **L1. Three existing tests break and are not named, and one of them turns on how the first look is wired** (Existing tests that change; decision 12). READ: `test_session_folder_purge.py:216` replaces `_seal_tmp`; `tests/support/grants_contract.py:3400` replaces `_seal_home`, and a few lines above it replaces the storage's `set_posture` to make the seal fail; `test_coherence.py:530` reads the first statement of `_bump_by_values` for two parents, which will be the locking read. Fix text: "`test_session_folder_purge.py::test_a_make_that_finds_no_posture_after_the_seal_answers_unavailable` and the home contract in `tests/support/grants_contract.py` replace `_seal` in place of `_seal_tmp` and `_seal_home`. `test_coherence.py::test_bump_values_arm_is_a_guarded_join_and_verifies_the_count` reads the second statement." And in decision 12: "`_seal` calls `_grant_write` itself, with `already`, and then `_settled` where it wrote; the public `set_posture` keeps its arguments and always writes. The home contract therefore makes its seal fail by replacing `_grant_write`."
5. **L2. A verb on a directory may wait behind a stream of calls beneath it** (Cost). READ, in the saved output of [the locking reads](../probes/part-8/what_the_locking_reads_cost_and_hold_output.md): a third call takes its anchor while a second waits `FOR UPDATE` on the same row. The mount lock served waiters in turn. Fix text, under "What waits longer": "A move or a delete of a directory waits until no call beneath it is open, and a call that arrives later does not queue behind it. Calls beneath that overlap without a gap hold it off for as long as they do. At a few topology verbs a minute a gap comes at once; beneath a directory that a load deletes from without a break, the move is made after the load."

## Checked and found clean

- The four rows of The problem's table and its fifth, and both purge cases: run again, with the saved answers.
- The unique keys, the claims without a path, the unordered bumps, and `locked_lookup` without an order: as stated (READ).
- `hold_postures` and `hold_rights` stay the last statements of a call, so the new row locks add no order against them.
- A replacing move whose occupant arrives after the locks: its claim is guarded, and it needs no place in `prove_held`.
- `reclaim_history`, and the content and blobs phases of `reclaim_orphans`: safe as argued (READ; the content phase EXECUTED).
- Note: a `chmod` or an edit that names a directory by mistake takes `FOR UPDATE` on it before it is refused, so it waits for a batch beneath it. Its answer does not change.
- Note: the floor for an engine with no profile keeps today's order, since each locking read there begins with `serialize`.

## Disposition

2026-12-25, after round 1. Every finding was right, and each was taken. New probes are under [after-review](../probes/part-8/after-review/).

- **H1**: taken in a new decision 13, in The problem, decision 7, Cost, Scope and tests 19 and 20. The three guards of the fix text are the decision. [A probe](../probes/part-8/after-review/what_two_restores_out_of_one_set_leave_output.md) shows four damaged pairs over the locks alone, the purge and the notes among them, and none with the guards. Departures: the decision stands at the end of the list, since numbers are not moved; the lateral form of the members' read alone gains the lock, since the other two run where it locks nothing or where the mount lock stays; the test counts postings without an entry too, which is the damage of the purge case; and test 20, for the notes, is added.
- **M1**: taken in decision 10 and test 15, with the sentences given. [A probe](../probes/part-8/after-review/what_the_versions_slice_reports_beside_a_destroy_output.md) shows the wrong report with today's body and none with the changed line.
- **M2**: taken by a change of design and not by the sentences given, which would have named the wait and kept it. A new decision 14 makes a relabel step wait for its rows, `FOR KEY SHARE`, before it takes the lock on rights. [A probe](../probes/part-8/after-review/what_a_grant_waits_for_beside_a_held_delete_output.md) shows the grant waiting over the locks alone, and the held delete run twice; with the new order the grant returns and the delete runs once. "What waits longer" is rewritten for that, test 9 gains the posture change and a grant that returns before the release, tests 21 to 23 are added, and choice 7 lists the side not taken, in place of the sentence for choice 1. The same reading found a fault that is on `dev` today: a relabel step that loses its transaction is run again without its chunk, and leaves rows at their old level ([probe](../probes/part-8/after-review/what_a_redriven_relabel_step_skips_output.md)). Decision 14 repairs it.
- **L1**: taken in Existing tests that change and in decision 12, with the text given. Added: `already` runs before the seam `grants:before-lock`, and an answer that holds no grant is how `_seal` knows that nothing was written.
- **L2**: taken in Cost, with the text given and the probe it rests on.

## Round 2

Dated 2026-12-25, the last round. The amended text was read whole from the working tree (SHA-256 beginning `8fa69628f86a`) against round 1, its Disposition and the saved outputs under [after-review](../probes/part-8/after-review/). `src/` and `tests/` are still those of `0b0dbfda`. Three of the four new probes were run again and gave the saved answers: [two restores out of one set](../probes/part-8/after-review/what_two_restores_out_of_one_set_leave.py), [the redriven step](../probes/part-8/after-review/what_a_redriven_relabel_step_skips.py) and [the versions slice](../probes/part-8/after-review/what_the_versions_slice_reports_beside_a_destroy.py). The fourth, [the grant beside a held delete](../probes/part-8/after-review/what_a_grant_waits_for_beside_a_held_delete.py), was run with more calls beside the batch, and once more with batches that follow one another without a gap. Every step was reached. The labels are those of the first paragraph.

- **H1: closed.** Decision 13 holds the three guards. EXECUTED: the four pairs leave damage over the locks alone and none with the guards. READ: once `_claim_restores` is done the call holds each row it cleared, so a parent that `_prove_parents` finds live stays so to the commit. No row can join a delete set after its delete, so the locked read of the members is the whole set.
- **M1: closed.** Decision 10 and test 15 hold the text. EXECUTED: the mended body reports no row and no warning.
- **M2: closed**, for the wait it named. A grant elsewhere returns beside the held delete (EXECUTED). The remedy brings two new faults, M3 and M4.
- **L1, L2: closed.** The text is in place.

**The questions, against the amended text.**

1. Anchors, roots, the path guards and `prove_held` close the pairs of live rows, as round 1 found, and decision 13 closes the pairs of deleted rows. No open pair was found.
2. No directory arrives or leaves unseen. A later pair beneath a landed destination works under rows this call inserted or rewrote, and a path the call vacated cannot be taken by a rival before the commit, since the name key still guards it.
3. The guarded answers are complete with decisions 10 and 13.
4. `FOR KEY SHARE` is strong enough for `mkedge` and the repairs. It is not weak enough beside `FOR UPDATE`, which an edit, an append and a `chmod` keep: that is M3.
5. Yes, as round 1 found. Nothing in the amendment touches it.
6. Yes, as round 1 found. The text now says how the look reaches the write, and a hand-set posture is rightly left.

**The departures, judged.**

- The place of decision 13, the lock in the lateral form alone, the count of postings without an entry, and test 20: sound.
- **A relabel step that takes its rows first, in place of a sentence that names the wait: the right side.** The order is sound: a rival rights change is found by the lock on rights or by the second read.
- **A step forgets its plan when it is lost: right, and a real repair.** EXECUTED: 6 rows of 20 keep their old level today, and none with the change. A plan kept by a step whose commit was then lost is remade, because its cursor is not the one the mark holds (READ).

### New findings, both made by decision 14

6. **M3 (Medium). An edit, an append or a `chmod` of a file the batch does not name waits for the whole batch, behind the relabel step** (decision 9, decision 14, Cost, "What waits longer"). Decision 14 says that what the step holds while it waits "stops no edit, no write and no bump". It stops an edit. READ: a single-target edit, an append and a `chmod` read their rows through `locked_lookup` (`writes.py:496`, `modes.py:141`), and decision 9 keeps that read `FOR UPDATE`, the one level that conflicts with the step's `FOR KEY SHARE`. EXECUTED, over the prototype of decision 14, with a delete under `/bulk/a` held and a posture change over `/bulk`:

   | Beside the held delete | Today | The part as written | With the fix below |
   |---|---|---|---|
   | an edit of `/bulk/0/1.txt` | returned | **waits** | returned |
   | a `chmod` of `/bulk/0/3.txt` | returned | **waits** | returned |
   | an overwrite of `/bulk/0/2.txt` | returned | returned | returned |
   | a grant at `/other` | returned | returned | returned |

   The saved probe could not see it. It writes and does not edit, and its file `/bulk/b/1.txt` sorts after the batch's files, so the step had not reached it. Consequence if built: a step holds up to 50,000 rows while it waits, and each edit of one of them waits for a batch that never named it, which "Per lock" forbids. None of the three verbs changes a key column, so none needs `FOR UPDATE`. Closes with four texts.
   - In decision 9, in place of its first three sentences: "`locked_lookup` gains a keyword `level`, `"no_key_update"` by default or `"key_share"`, and an `ORDER BY` on its key. `_endpoint_rows` in `edges.py`, `repair_edge_drift` and `repair_segment_drift` ask for `"key_share"`. An edit, an append and a `chmod` take the default, `FOR NO KEY UPDATE`: it conflicts with itself, with every update and with a delete's stamp, and not with `FOR KEY SHARE`, and none of the three changes a key column. `lock_rows` takes the level and spells it, `FOR UPDATE` where none is given."
   - In decision 14, after "stops no edit, no write and no bump": ", since an edit, an append and a `chmod` lock their row `FOR NO KEY UPDATE` (decision 9)".
   - In test 9, after its last sentence: "While the posture change waits, an edit, an append and a `chmod` of files of its region that sort before the batch's files return before the release too."
   - In Existing tests that change, for `TestLockedLookup`: "it gains the `ORDER BY` and the two levels, and its default is spelled `FOR NO KEY UPDATE` on Postgres." Part 5's slice of the index pass uses the default level, and so waits for no relabel step either.
7. **M4 (Medium). A posture change beside batches that follow one another fails, where today it answers** (decision 14, "Left as it is"). A relabel step runs at `REPEATABLE READ` (READ, `backend.py:2366`, `dialects.py:551`). Its first plain read now fixes its snapshot, and then it waits. When the batch commits, the row waited for has changed since that snapshot, so Postgres answers `40001`: every wait costs one of the four attempts. EXECUTED, with deletes under `/bulk/a`, each holding its rows before the one before it commits: `set_posture` on `/bulk` met four of them and answered `conflict`, "a retryable engine conflict outlived 4 attempts", with its mark left standing. Today's step returned beside the first. With the step at `READ COMMITTED` the same call answered `ok`, on two steps in all, and no mark was left. The part says only that the caller waits as long as the batch. Consequence if built: in the night, when a batch is almost always running, a posture change over a region being deleted from or moved is told that it failed, although its posture is in force, and its labels wait for the next `set_posture`. Closes with four texts.
   - In decision 14, after the numbered steps: "**A step runs at `READ COMMITTED`**: `_settled` sends each chunk through `_execute_leased`, the level of the topology verbs. At `REPEATABLE READ` its snapshot is older than its wait, so each batch it waits for would cost it one of its four attempts. The lower level is safe, because the lock on rights keeps every other rights change and every other step out, the revision and the mark are read again under it, and a row that arrives meanwhile was labelled by a mint or a move that proved its posture at its commit."
   - In "Left as it is", in place of the line on isolation: "The isolation levels: `READ COMMITTED` for a topology verb and `REPEATABLE READ` for a rights change. A relabel step alone moves to `READ COMMITTED` (decision 14)."
   - A new test, in the second commit: "24. `test_topology_locks.py::test_a_posture_change_outlasts_batches_that_follow_one_another`, Postgres: five deletes under one directory, each holding its rows before the one before it commits, and a posture change over the directory. The posture change succeeds, its labels are right and no mark is left."
   - In Scope, the `backend.py` line gains `_settled`, and the docstring of `_execute_leased`, which speaks of a lease alone, joins the docstrings to be rewritten.

Disposition of round 2, on 2026-12-25: both findings were right, and each is taken by a change of design; M3 in decision 9, decision 14, Cost, Scope, test 9 and Existing tests that change, and M4 in decision 14, Left as it is, Cost, Scope, the docstrings and test 24, each with the text given and a saved probe, [what a relabel step costs its neighbours and itself](../probes/part-8/after-review/what_a_relabel_step_costs_its_neighbours_and_itself_output.md), that shows both faults and neither with the fixes. Departures: `accept_body`, which locks its row through `lock_rows` and waited in the same way (EXECUTED), takes `FOR NO KEY UPDATE` too; `lock_rows` has a named level for its default; `test_writes.py::TestWriteMechanics::test_an_edit_of_many_targets_takes_no_lock_first` breaks on the new spelling and is named; decision 9 says how the slice of part 5 keeps its path order beside the new `ORDER BY`; and decision 14 says that a rights change committed during a wait still costs a step one attempt. No third round is held.

## Verdict

Not yet: H1, two restores out of one delete set leave a live row with no live parent and wrong postings; and M1 and M2. On the uncommitted draft over `0b0dbfda`, SHA-256 beginning `44b30c485b42`.

2026-12-25, round 2, re-read as amended: Not yet: M3, an edit waits for a batch that never named its file, behind a relabel step; and M4, a posture change beside batches that follow one another fails after four attempts. Both come from decision 14, both have their fix text above, and both fixes were run. Every finding of round 1 is closed. On the uncommitted draft over `0b0dbfda`, SHA-256 beginning `8fa69628f86a`.
