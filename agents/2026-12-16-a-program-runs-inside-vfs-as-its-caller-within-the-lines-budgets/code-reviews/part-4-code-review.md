# Code review of "A program writes the caller's files, and a write is refused if the file changed since the program read it"

2026-12-22, round 1. A fresh review of the write half in one commit, `da58bd41`, against [part 4](../part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md) with its `## Built` section, whose [spec review](../reviews/part-4-spec-review.md) stands at "Fit to build". The tree was a detached worktree, clean at the commit before and after; every mutation was made in a copy of it. The method is five lenses in order, each finding tried against its own refutation, then the Security lens. The box was 40 minutes and was not used up. EXECUTED means it was run; READ means the cited file was read; INFERRED means reasoning alone.

EXECUTED at the commit: `tests/programs/test_caller_files.py`, `tests/programs/test_caller_files_writes.py`, `tests/programs/test_caller_files_write_runs.py`, `tests/base/test_session_guard.py` and `tests/test_params.py`, 590 passed on three workers with a full program store; the 9 runs of real programs were among them and none was deselected. `tests/lint/test_code_shape.py`, 38 passed. `ruff check` and `ruff format --check` are at zero over `src/vfs/programs`, `src/vfs/session_guard.py`, `tests/programs`, `tests/support` and `tests/base/test_session_guard.py`; `ty check` is at zero over the two source paths. The whole suite, the engine legs, `scripts/ci.sh` and `scripts/docs.sh check` were not run.

## Scope

- `da58bd41` Let a program write its caller's files, each save guarded by the version it read.
- Reviewed: the write half of `src/vfs/programs/caller_files.py`, `src/vfs/session_guard.py`, and their tests. The diff from `42ad08e2` also holds two small commits, `23ca6acf` and `5bec88e5`, on the program store and its guards; they were not reviewed here.
- Not reviewed here: the three fixes to the read half in the same commit (the trash of a mount, `_is_the_opened`, and the test of a file put back as it was).

## Acceptance criteria against evidence

- Decisions 1 to 5, one `write` a save, nothing at an open, nothing without `commit`, a plain `close`, each change on its own: met. `test_writes_reach_the_store_once_at_the_close`, `test_a_close_without_commit_writes_nothing_and_is_plain`, `test_a_close_that_commits_lets_go_when_the_commit_raises`, `test_a_stopped_run_keeps_what_it_closed`, EXECUTED. 1,500 new files in one folder were 1,501 `stat` and 1,500 `write`, one charge each, with no handle, body or counted byte left. EXECUTED.
- Decision 6, one body for every writing handle of a path: met, EXECUTED. That a body's close leaves another body at its path alone has no test (M2). That a detached body is not checked has none (L2).
- Decision 7, windows until the first change: met. `test_a_writing_handle_that_only_reads_fetches_windows`, `test_sqlite3_reads_a_database_larger_than_it_may_hold`, EXECUTED.
- Decision 8, `hold_bytes` and the refused write: met for what reaches the store, EXECUTED. Not met for the evidence of a body begun again after an append in doubt (L1).
- Decisions 9 to 11, what an open refuses: met. `test_an_open_to_write_refuses_what_the_stat_can_tell`, `test_a_create_asks_for_its_folder_once`, `test_dev_null_takes_any_write`, EXECUTED.
- Decisions 12 to 14, the record and the guard: met. EXECUTED by the tests and by 1,800 attempts to read a file and write it back beside another caller, described under Adversarial.
- Decision 15, an append: met. EXECUTED by the tests and by 300 random runs, described under Adversarial. That a landed append ends a doubt has no test (L2).
- Decisions 16 and 17, a refused commit and `mkdir`: met. `test_a_refused_sync_refuses_the_close`, `test_mkdir_is_one_mkdir`, EXECUTED.
- Decision 18, `remove` and `rmdir`: not met for a new file whose save was in doubt and then refused (M1). Otherwise met, EXECUTED, with one condition unpinned (L2).
- Decision 19, `rename`: met. `test_rename_makes_the_calls_of_its_table`, `test_a_save_by_rename_keeps_the_files_entry`, `test_other_answers_of_a_rename`, EXECUTED.
- Decisions 20 to 24, times, links, the errno table, the evidence, text and bytes: met. `test_every_error_kind_is_in_the_errno_table`, `test_a_refused_save_is_named_after_a_hundred_refused_reads`, `test_text_and_bytes`, EXECUTED.
- Decisions 25 to 27, the router, the guard and a rewind: met. `test_a_given_vid_is_sent_and_a_differing_stamp_refuses`, `test_through_a_session_the_record_and_the_stamp_both_hold`, `test_a_rewind_puts_back_what_a_program_changed`, EXECUTED.

## Findings, most severe first

- **M1 (Contract: breach). `remove` answers success and leaves the file in the store, where a new file's save was answered `in_doubt` and a later save of it was refused.** `src/vfs/programs/caller_files.py:1129`. `_saved_whole` sets `doubted` afresh from each refusal, so the second refusal clears the doubt the first one left. `remove` (`:666`) then takes the body for one that never reached the store, forgets it and calls no verb. Decision 18 allows that only where "no commit of it was sent, or each was refused for certain".
  - EXECUTED: a new file written and synced, the write landed and was answered `in_doubt`, `EIO`; a second `sync`, `ESTALE`; `remove`, `None`, with no `delete` sent; the store still held `mine`. With one `sync` in place of two, the `delete` was sent and the file was gone. The same happens to a new file opened to append, synced in doubt, cut to 0 and synced again.
  - It is Medium because it takes a lost answer and then a retry, and because no byte is lost or written twice: the program is told that a file is gone which is not.
  - **The fix**, EXECUTED on a copy, where the write tests and `tests/programs/test_caller_files.py` passed: line 1129 becomes `body.doubted = body.doubted or kind_family(fact.kind) is ErrorKind.in_doubt`. A save that lands clears it already.
  - **The test**, seen failing at the commit in both forms and passing with the fix: `test_a_new_file_in_doubt_and_then_refused_is_still_removed_from_the_store`, over "a second sync" (mode `w`) and "a cut append" (mode `a`, with `set_size(handle, 0)` after the first `sync`). The provider has `alter=answering("write", ErrorKind.in_doubt)`; the first `sync` is `EIO`, the second `ESTALE`, `remove` is `None`, one `delete` was sent and `body_of(fs, FREE)` is `None`.
- **M2 (Tests: survived mutant). No test holds that the close of a removed file leaves the new file of the same name alone, and without the condition that holds it the new file is lost in silence.** `src/vfs/programs/caller_files.py:1091`. The code is right. EXECUTED: with `self._at_its_path(body)` changed to `body.path in self._bodies`, all 130 tests of the write file pass, while a program that writes a file, removes it, writes another at its name and closes both saves nothing of the second and is told `None` by both closes.
  - **What closes it**, passing at the commit and failing under the mutation: `test_the_close_of_a_removed_file_leaves_the_one_that_took_its_name`. Open `FREE` with `w`, write `old`, `remove` it; open `FREE` with `w` again, write `new`; close the first and then the second, each `None`; `body_of(fs, FREE)` is `new`.
- **L1 (Contract: breach, and Tests: survived mutant). `told` hides the second reason a file was not saved, and is otherwise not needed.** `src/vfs/programs/caller_files.py:300`, `:1111-1113`, `:1186`. It is set once and never cleared, though a cut clears the failure it belongs to. EXECUTED: an append to a new file in doubt, then a cut to 0, then a write past `hold_bytes`; the close answered `EFBIG`, and `evidence` held the `in_doubt` alone, so nothing says that the last body was not saved. The mutation that ignores `told` survives because `RefusalLog.keep` (`src/vfs/shell/host_components.py:108`) keeps one fact once already. **The fix**, EXECUTED on a copy with the tests of M1: remove the field `told`, its clause in the docstring of `PendingBody`, `and not body.told` at `:1111`, line `:1113`, and at `:1186` write `body.failed = FailedWrite(errno, fact)`. In the spec, `told` leaves the list of decision 6, and decision 8 says "the fact joins `evidence`, each distinct fact once" in place of "once a body". **The test**, seen failing at the commit: `test_a_body_begun_again_and_refused_again_is_named_again`, the case above with `hold_bytes=20`, where `kept(made.files)` is `[(in_doubt, FREE), (budget_exhausted, FREE)]`.
- **L2 (Tests: survived mutants). Four conditions of the write half can be removed with every test of the write file green.** Each test below passes at the commit and fails under its mutation, EXECUTED.
  - `src/vfs/programs/caller_files.py:666`, `not body.mixed`: without it, a new file appended to beside one another caller made is "removed" with no verb. The test: open `FREE` with `a`, `put` another body there, append, `sync` is `None`, `remove` is `None`, and one `delete` was sent and the path is empty.
  - `:1172`, `body.doubted = False` after a landed append: without it, an append is refused `ESTALE` beside a later change, though the doubt is over. The test: a first append refused `in_doubt` that did not land, a second `sync` that lands, another caller's append, one append more; the close is `None` and the four lines stand in order.
  - `:1013`, `and self._at_its_path(body)`: without it, a cut to 2 of a removed file that was made by an append is `ESTALE`. The test: append to `FREE`, `sync`, `remove`, `set_size(handle, 2)` is `None`, and the handle reads back 2 bytes.
  - `:514` and `:542`, `- len(body.tail or b"")`: without it, added bytes are counted twice when a body is made whole, and a change that fits is `EFBIG`. The test, for a write and for a `set_size`: a file of 5 bytes opened `a` with `access="rw"` and `hold_bytes=20`, 5 bytes appended, the 10 read back, then 8 bytes written at 8, or a `set_size` to 16; it is taken, and the close is `None`.
- **L3 (Tests: survived mutant). Resetting `exclusive` after a save does nothing.** `src/vfs/programs/caller_files.py:1136`. `exclusive` is read only where a save is refused `exists`. After a save the guard is a vid, and a `write` held to a vid is refused `conflict` or `not_found`, never `exists` (READ, `src/vfs/base.py:2339`). A storage with no vid refuses the first save, so no body reaches that line without a vid. No test can tell the two apart. **The fix**: the line becomes `body.changed = body.doubted = False`. Kept as it is, it is harmless, and this is the reason it needs no test.
- **L4 (Contract: decay). Two docstrings promise more of an open handle than it does.** EXECUTED for both. `src/vfs/programs/caller_files.py:661`: a handle opened `r+` on a stored file and not yet changed answers `ESTALE` to a write once the run removes the file, since its bytes were never held. The text: "A handle that has changed the file goes on in memory, and what it writes is not saved; one that has not can read no more than the window it holds." `:703`: a handle open for reading a file of 3 MiB answers `ESTALE` past its window once the run renames the file. The text: "What is written to the file and not saved is saved first, and handles that write it follow it to its new name; one open to read keeps the window it holds and answers `ESTALE` past it." The code is as decision 6 states, and neither case loses data.

## Lenses

### Contract

The 27 decisions were read before the code and each was looked for in it, then the module was read again for what no decision states. The errno table, the order of the checks at an open, the table of the record and the table of `rename` agree with the code. The departures under `## Built` are each as described. The two spec sentences that change are given in L1.

Checked and clean: a body whose guard is `None` is never sent whole. The one way there would be a file made on a mount that issues no vid, and the kernel refuses that first save `unsupported` because it is sent `absent` (READ, `src/vfs/preconditions.py:109-121`).

### Scale

What grows is the memory of a run and its verb calls. No SQL is added. The set-up of one verb call never grows with the files a run has touched. EXECUTED: 1,500 new files, 3,001 verb calls; 300 appends to one file, 300 `stat` and 300 `write`. The commit of a 32 MiB text body held 64 MiB beside the body, which is within the spec's factor of four.

Two loops grow with a run and call no verb: the first change of a body looks at every open handle, which wasiverse caps at 1,024 by default, and the rename of a folder walks every path the run knows. Both are INFERRED to be small beside the verb calls that made the entries. A second open to write of a path that is already open draws no charge, as decision 6 states: 1,000 such opens drew none (EXECUTED), and the same cap of 1,024 bounds them.

Not reached: Postgres.

### Tests

30 mutations were run in a copy of the tree, 26 in `caller_files.py` and 4 in `session_guard.py`. Killed: the four guards of `move`, `copy` and `delete`; the record after a `copy`; `made` after a `copy` and after a removal; the bound of `hold_bytes` and the double count of an append; the right a truncating open needs; the first read of a detached body and of a doubted one; and all four of the session guard.

Survived, with a finding: M2, L1, the five lines of L2, and L3. Survived, with no finding: the source kept after an append, since a window of the wrong kind is asked for again; the folders dropped beneath a removed or renamed one, since they only let an open speak early and the commit decides; a missing folder taken for a changed file by `_outdated`, since the bare append is refused in the same way; and the bound on held windows, whose tests are in the read half's file, which was not run under it.

Every test the spec names exists. Not reached: a mutation of each row of `ERRNO_OF`, which one test compares whole.

### Ownership

Layer map: `vfs.programs.caller_files` on the rung of `vfs.caller_rights`, `vfs.session_guard` on its own rung above; adds `vfs.results.changed_since_read` and `vfs.vid.ABSENT` to the first and `vfs.vid` to the second, each to a lower rung; ladder unchanged.

Size: `src/vfs/programs/caller_files.py` 547 to 1,431, `src/vfs/session_guard.py` 815 to 879; allowlist unchanged.

`ProgramRouter` repeats the signatures of eight verbs because `Router` names no version, which decision 25 states. The guard's comparison of a given vid is in `_held`, beside the stamps it reads, and serves the four verbs from one place. `told` repeats what `RefusalLog` does (L1). No other duplicate was found.

### Adversarial

All by scripts outside the tree, EXECUTED.

- **A lone program against a real folder.** 300 random runs of 40 file calls each (five modes, writes, reads, sizes, syncs, closes, renames of files and folders, removals), 150 of them with windows of 4 bytes, against the same calls on a disk. Every answer, size and final body agreed, but for two runs that used a handle whose file the run had removed and whose bytes were never held (L4).
- **Appends beside another caller, with answers lost.** 300 runs of 30 calls, up to 30% of saves answered `in_doubt` before landing and as many after. No line stood twice, none that was reported saved was missing, and none of the other caller's was lost.
- **Read, change and write back, beside another caller.** 150 runs of 12 attempts by six routes (`w`, a temporary file and a rename, `r+`, `r+` with a cut, `a` with a cut, a blind append), another caller appending after any verb, answers lost at random, two runs in three through a session with its guard on or off. 1,800 attempts, 1,049 saved, 77 answered `EIO` and 674 `ESTALE`. No line of the other caller was lost, and each save reported stood once.
- **Renames.** A folder over a file, a file over a folder, a folder into itself, onto `/dev/null`: refused, and nothing changed. A temporary file replaced by another caller before the rename is `ESTALE` with both files whole; one changed between the `copy` and the `delete` stays, and `evidence` says so.
- **Text and bytes.** Bytes added to a text file, and one character split over two syncs, read back as written.
- **A folder removed under an unsaved file.** The close is `ENOENT` and the folder is not made again.

Not reached: a cancel while a commit's own statement is in flight, which the spec lists under "Not checked". Of that list, the `delete` refused after a landed `copy` was checked, through another caller's change, and so was the guard as built.

## Security

The skill at `.claude/skills/security-audit/SKILL.md` in guidance mode, with no run folder. The boundaries: a program's path and bytes to a change verb, held by the authority fixed at the start (access control); the size of what a program writes, held by `hold_bytes` (resource and file handling); and a refusal to the program, held by the errno alone (data leakage).

- `rejected`: a program writes where its caller may not. EXECUTED as a caller with `read` on one folder, `contribute` on another and nothing on a third: an overwrite, a create, an append, a removal, a `mkdir`, and a rename out of or onto the closed places were each refused, `EACCES` where the caller may read and `ENOENT` where it may see nothing, and every body stood. Every verb the provider called carried the caller's authority.
- `rejected`: a temporary file is left behind by a caller who may write. A save by rename as the same caller ended with the file changed and the temporary gone. EXECUTED.
- `rejected`: a program holds more than `hold_bytes`. The count covers `data` and `tail`, is checked before each allocation and fetch, and stands until the last handle closes, detached and joined bodies included. EXECUTED by the tests and by the count of 0 at the end of each random run.
- `rejected`: a session's stamp is passed by. A given vid is compared with the stamp before anything is sent, `absent` included, and the four mutations of it were killed. EXECUTED.
- The temporary file of an edit in place that a folder's readers can read is stated by the spec, with choice 6, and is not a finding.

## Standards checks

- Tests first: the red run of M1's and L1's tests was seen at the commit; the red runs of the commit's own tests were not reproduced.
- The constitution: every change is one existing verb called as the caller, and no primitive is added.
- The production posture: no statement grows, no engine is assumed and no scale cap is declared; `hold_bytes` is the host's own figure.
- The patterns standard: refusals are returned as values and none is raised; the protocol is structural and imports no router.
- Tooling: at zero over the files named above; one `assert` in each of two methods narrows what an earlier check settled; no spec or decision number is in a comment or docstring.

## Disposition

2026-12-22, on the working tree above `02ac3243`.

- M1: fixed. A refusal no longer ends a doubt; only a save that lands does. `test_a_new_file_in_doubt_and_then_refused_is_still_removed_from_the_store` was seen failing in both forms before the change. `## Built` says so.
- M2: closed by `test_the_close_of_a_removed_file_leaves_the_one_that_took_its_name`, which fails under the mutation.
- L1: fixed. `told` is removed, and decisions 6 and 8 are reworded. `test_a_body_begun_again_and_refused_again_is_named_again` was seen failing before the change.
- L2: closed by four tests, each failing under its mutation: `test_a_new_file_added_to_beside_another_callers_is_removed_from_the_store`, `test_an_append_that_lands_after_a_doubt_is_in_doubt_no_more`, `test_a_removed_file_that_was_added_to_may_be_cut`, and `test_the_added_bytes_of_a_body_made_whole_are_counted_once` for a write and a `set_size`.
- L3: fixed. The reset of `exclusive` is removed. A write held to a vid was also run at a path that had become a folder, and it is refused `conflict`, not `exists`.
- L4: fixed. The docstrings of `remove` and `rename` say what an open handle does.

## Verdict

Does not land yet: M1, a `remove` that reports a file gone which still stands, closed by the one-line change and its test; and M2, a condition whose loss would drop a saved file in silence, closed by its test.

## Round 2

2026-12-22, re-read on `ff4357cd`: the diff of `src/vfs/programs/caller_files.py` and `tests/programs/test_caller_files_writes.py` over `da58bd41`, the Disposition above, and decisions 6 and 8 and `## Built` of the spec. `79c53d54`, which is part 5, stands between the two commits and was not reviewed. The tree was a detached worktree, clean before and after, and the mutations were made in a copy of it.

EXECUTED: `tests/programs/test_caller_files.py`, `tests/programs/test_caller_files_writes.py`, `tests/programs/test_caller_files_write_runs.py` and `tests/base/test_session_guard.py`, 388 passed with a full program store. `ruff check` and `ruff format --check` are at zero over `src/vfs/programs` and `tests/programs`. `ty check` was not run again.

- M1 is closed. EXECUTED: round 1's script, a new file synced twice in doubt and then removed, now sends one `delete` and leaves nothing in the store. With line 1128 put back as it was, both forms of `test_a_new_file_in_doubt_and_then_refused_is_still_removed_from_the_store` fail.
- M2 is closed. EXECUTED: under round 1's mutation, `test_the_close_of_a_removed_file_leaves_the_one_that_took_its_name` fails, and it alone.
- L1 is closed. The field and its three uses are gone. EXECUTED: round 1's script now finds both facts, the save in doubt and the write past `hold_bytes`. `test_a_body_begun_again_and_refused_again_is_named_again` fails where the second fact is held back. An append in doubt that is then closed still gives one fact, by `test_an_append_beside_another_never_answered_is_not_sent_again`. Decision 6 no longer lists `told`, and decision 8 says "each distinct fact once", as the code does. READ.
- L2 is closed. EXECUTED: each of the five mutations fails its own test and no other, the two of the added bytes failing one form each.
- L3 is closed. The reset is removed, and no test changed its answer. EXECUTED.
- L4 is closed. The docstrings of `remove` and `rename` agree with what round 1 ran, and `## Built` says the same. READ.

The random runs of round 1 were made again at a smaller count, EXECUTED: 80 runs of appends beside another caller with answers lost, and 60 runs of 12 attempts to read, change and write back, on new seeds and through a session in two of three. No line was doubled or lost. Of the 720 attempts, 404 were saved, 38 answered `EIO` and 278 `ESTALE`.

No fix brought a new finding. One more mutation survives and needs no test: a doubt left standing after a whole body lands changes nothing, since the body then names a vid, and `remove` reads the doubt only where the guard is `absent`.

### Verdict of round 2

Lands: M1, M2 and L1 to L4 are closed, and the fixes brought no new finding.
