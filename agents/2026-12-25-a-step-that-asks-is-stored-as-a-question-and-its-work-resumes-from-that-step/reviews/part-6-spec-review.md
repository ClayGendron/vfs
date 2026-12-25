# Spec review: A session has policies of its own, and its jobs end with its turns

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. Read whole: [the spec](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md), an uncommitted draft over `0b0dbfda`, SHA-256 beginning `c1e78f6a5b41`; [the plan](../plan.md); and parts [3](../part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md), [4](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md) and [5](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md). Read in part: decisions 13 to 16 of [part 2](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md), the three sources, and the tree at the lines cited. The spec's three probes were run again and showed what their saved outputs show; on Postgres, 16 of 24 stops were left waiting with the cancel in the close, and none with it in the free. `src/`, `tests/` and `documentation/` are the same at `0b0dbfda` and at the head the probes ran on, `e7c28eb9`. Two throwaway probes of the live tree were run on SQLite. The first showed that a `SessionLabel` of six fields makes a session's call raise `ValueError`, that a policy typed for a write is not among those of an `exec`, and that a call back to a first file system finds no label. The second showed that a replayed delete, stamped as decision 8 says, lets a session write over text it was never shown. The time box was 45 minutes, and all thirteen steps were reached. The database plans of the cancel, and `send` on Postgres, were not looked at. EXECUTED means a command ran for this review; READ means the file cited was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Does `send` leave the same stamps as each verb's own method, and is the table complete?** On a first claim, yes, keyed or not. On a replayed answer, no.
   - The table holds every method of `SessionGuard` that leaves a stamp (READ, `src/vfs/session_guard.py`). `destroy`, `mkdir`, `mkedge`, `rmedge` and the grant verbs leave none today, and fall in its last row.
   - An unkeyed call has no request id, and the job's own key never reaches a stamp. That is right, since no caller sends that key.
   - A second claim that finds a kept answer leaves the stamps of an old change over newer ones. For a delete that is a null stamp, and the write guard is then off for the path (M2).
2. **Can a path free a session's name without the hook, or run it before a stop's hold is gone?** No path that matters.
   - A free sets `id`, which is in the unique key `uq_vfs_sessions_owner_id`, so on Postgres it waits for the row lock a stop holds. The close sets `removed_at` and does not (EXECUTED, ends). SQLite has one writer.
   - The hook runs after the update in one transaction, so it sees every stop that held the row before it. A retry of the commit runs both again.
   - Two updates free a name outside `_free`: `free_fork` and `free_fork_by_life` (READ, `src/vfs/kernel_store/forks.py:161`, `:182`). They touch rows of a fork that was never opened, so no job can name such a life. The spec does not mention them (L1).
3. **Does the order of checks in a resume leak, or leave a job nobody can end?** The order inside part 5's flow leaks nothing. `may_answer` comes before the life, the names and the saved part. A late member is refused by its last row. Every job can be ended: by a `Cancel` from either method, by the check of the life, or by its lapse. The step before that flow does tell something: `session.resume` with no `job` gives ids and a count to an authority nobody has judged (M3).
4. **Is there a call beneath a handle's call that escapes the session's policies or meets the wrong handle's?** Within one process, no. A tool of a first file system that calls a session of a second, which calls back, meets the first session's policies. But it finds no label (EXECUTED), so a stop there would store a job with no session (L2). Across a stop and a resume, yes: an approved script can run with none of its session's policies (H1).
5. **Do parts 4 and 5 fit a door that reads the store and may refuse first?** Yes. `_session_exec` is a logged public call with no parent, so `Run.call_id` marks it (READ, `src/vfs/base.py:3983`). `_refusal` reads the store and is no call of the log. A store that is away gives a retryable failure, and part 5's row for a failure that may pass comes before its row for the gate. A removed turn gives no claim and `looked` false, which is in doubt on a second claim, as decision 9 says.
6. **Is the format change needed for a lone approved `exec`?** Yes. The script's calls go through the guard after the admission, and `fs.resume` has no handle to ask for the setting. Exactness needs the column. Part 3 could carry it instead, but nothing is released, so a second step of the format costs nothing.

## Decisions, one line each

- 1: holds. The check is before any statement, and the fork's side can be widened later.
- 2: holds for the policies. Its sentence "The label and the policies never name two sessions" is true within one file system only (L2).
- 3: holds. A name shared by two policies is refused before either is asked, and the refusal is of the closed kind.
- 4: holds; `_denied` is the one place that asks (READ, `src/vfs/rewind.py:960`).
- 5: does not hold as to `of_session` for an `exec` (H1). The rest holds against part 3's decisions 5 to 8.
- 6: holds, on the answer to question 6. Its claim that calls that name four fields stand is false for one that unpacks four (M1).
- 7: does not hold for `own` empty from `fs.resume` (H1). The rest of the door can be built from the row.
- 8: holds on a first claim, and not on a replayed answer (M2).
- 9: holds. The check before and the check at the filing cover a session made again under its name.
- 10: does not hold for a script (H1). For a lone change the names stored are the right ones.
- 11: does not hold as to the ids (M3).
- 12: holds. The cut by people is judged on the row, and a short page is said to be short.
- 13: holds; one commit, under the lock the rewind has today.
- 14: holds, with the sentence of L1.
- 15: holds.
- 16: holds (INFERRED). The order agrees with the locks of part 3 and of `src/vfs/kernel_store/sessions.py`.
- 17: holds, and agrees with the plan's paragraph on the crossing.
- Choices 1 to 9: each names its other side.

## Acceptance criteria, countable as written

The part has no list of criteria, as its siblings have none. Its tests stand for them.

- `tests/test_decisions.py`, `tests/test_judging.py`: countable.
- `tests/base/test_session_policies.py`: countable; calls of a policy, statements and rows.
- `tests/base/test_session_jobs.py`: countable. No test has a script that the file system's policy asked about and a session's policy must judge inside (H1). The test of stamps has no second claim (M2). The test of several jobs has no stranger (M3).
- `tests/kernel_store/test_jobs.py`: countable; 24 rivals, two statements. The rivals' test fails on Postgres with the cancel in the close, as its probe did.
- `tests/base/test_session_guard.py`: countable; one call for each op.
- Every one fails before its code, since no name in it exists. None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) asks for none, so this is a note.
- The scope: one pull request, large, green at its end. `src/vfs/call_log.py` is missing from it (M1), and `src/vfs/tool_context.py` need not change.
- Dependencies: parts 3, 4 and 5, named as not built. What is quoted of them is there.

## Scale and the production posture

- Stops ride on 1,500 a day, 37,500 at the ceiling. Three statements each is 112,500, which is right.
- The cancel at a free is chunked by lives. 256 lives and 768 jobs were two statements on both engines (EXECUTED, ends).
- A rewind and a removal are a person's acts. The rows they change are one session's waiting jobs, found by an index.
- A 10,000-file batch through a session adds one read of its life when it stops, and nothing for each file.
- The free holds rows of closed sessions and their jobs for a commit. No read verb waits for either.

## Constitution and AGENTS.md checks

- Primitives: none is added. A policy and a job are records of the kernel beside the namespace.
- Access is never widened: a session's policies only add. H1 is the one place where they are lost.
- No number of the sizes is a cap on the corpus. No clock is in a test. No import is put in a function: the hook avoids the cycle.
- No `assert` refuses anything.

## Premortem

1. A person approves a harmless script, and it writes what the careful session would have been asked about. This is H1.
2. A process dies after a delete, the job is answered again, and the session's next write goes over somebody's work. This is M2.
3. The first logged call of every session raises after the label grows. This is M1.

## Findings, most severe first

**H1. An approved script runs without its session's policies, because the job names only those that were asked about the `exec`** (decisions [5](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#5-a-call-through-a-session-is-stopped-like-any-other-and-its-job-belongs-to-the-session), [7](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#7-the-door-of-a-sessions-job-is-a-guard-in-the-turn-it-stopped-in) and [10](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#10-a-job-that-a-sessions-policy-judged-is-resumed-only-through-a-handle-that-carries-it)). The stored names are `verdict.of_session`, the session's policies among those asked. A policy is asked only about the verbs its step type names, so one typed for a write is not asked about an `exec` (EXECUTED). Take a file system whose policy asks about every `exec`, and a session whose own policy denies or asks about writes. The `exec` stops and the job holds no name. `fs.resume` then takes the answer, since only the file system's policies judged. It binds an empty set, and the script's writes meet no policy of the session. The spec's own probe shows both ends: with the set bound the script's write is denied, and without it the file is there (EXECUTED, asked). A `session.resume` on a handle with no policies does the same, since no name is missing. Consequence if built: the first of the three promises, "A session can ask for more review than its file system does, and never for less", is false after any approval of a script, and nothing says so. A tool and a program have the same hole once parts 8 and 9 land.

The design should be that an `exec` job names every policy of the session, since what it runs may meet any of them. Fix text, for step 3 of decision 5, in place of "`verdict.of_session`":

> the names of the session's policies this job may meet. For an `exec` these are all of `session_policies(fs)` that equal no policy of the file system, whatever verbs they are typed for, in the handle's order. For any other op they are `verdict.of_session`. Reason: a script, a tool or a program makes calls of other verbs after its admission, and a policy that was not asked about the `exec` must judge them.

The same rule holds where a stop is made again by `stop_again`, and for the first stop of a line, a tool or a program. Decision 10's last paragraph becomes: "A job of a session whose names are empty may be resumed by `fs.resume`. It still runs through the session's guard." Its two messages lose the claim of the past: "that judged this call" becomes "that this call may meet", in both. Its title becomes "A job that a session's policy judged, or may judge, is resumed only through a handle that carries it". Part 3's row for `session_policies` says "that judged at any stop, or that an `exec` may meet". Test, for `tests/base/test_session_jobs.py`: `test_an_approved_script_still_meets_every_policy_of_its_session`: the file system's policy asks about the `exec`; the session's is typed for a write and denies; `fs.resume` and a handle without the policy are refused and the job waits; the handle with it runs the script and the file is not there.

**M1. A `SessionLabel` of six fields breaks every logged call through a session** ([decision 6](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#6-the-job-stores-the-handles-write_guard)). "Both with defaults, so the calls that name four fields stand" is true of the calls that make a label, and false of the one that takes it apart. `src/vfs/call_log.py:588` unpacks the label into four names (READ). With two more fields a plain write through a handle raised `ValueError: too many values to unpack (expected 4)` (EXECUTED). `call_log.py` is not in Scope. The label is also public: a tool reads it as `ctx.session`, and `documentation/reference/python-api/sessions.md:97` lists its fields (READ). Closes with these sentences. For decision 6:

> `call_log.py` unpacks the label into four names today. It now reads the four by name. A tool sees the two new fields on `ctx.session`, and their docstrings say what they are.

Scope gains `call_log.py` among the changed files, and the docs' line for `sessions.md` gains "the two fields of `SessionLabel`".

**M2. A replayed answer can switch the write guard off for a path** (decision [8](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#8-the-guard-sends-a-stored-call-exactly-as-it-was-stored) and [Left as it is](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#left-as-it-is)). The text says that a stamp left by a second claim may be older than the session's own, "and the session then reads the file again". That holds for a stamp with a vid. A delete, and the source of a move, leave a null stamp, and a null stamp holds the next change to nothing. EXECUTED: a keyed delete was made; another person wrote the file; the session read it; the delete was sent again, answered `vfs.replayed`, and was stamped as the table says; the other person wrote again. The session's next write then succeeded over text it was never shown. With no stamp left by the replay it was refused as `vfs.conflict.changed`. Today's guard does not reach this, since it refuses the resend after the new read (EXECUTED). Closes with this sentence at the end of step 3 of decision 8:

> An answer that carries `vfs.replayed` leaves no stamp. The change is an old one, and the session may have been shown a newer version since. A null stamp would take the hold off that version. Where the first run's stamps were lost with its process, the session's next change is refused as `vfs.conflict.changed`, and it reads the file again.

The sentence on a stamp left by a second claim goes from "Left as it is". Test: `test_a_replayed_delete_leaves_the_session_held_to_what_it_read_since`, the five steps above.

**M3. `session.resume` with several jobs tells their ids before anyone is judged, against part 2's rule** ([decision 11](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#11-sessionresume-resumes-the-one-job-that-waits-or-the-one-it-is-given)). The refusal holds up to ten ids under `data["jobs"]`. [Part 2's decision 15](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md#15-an-mcp-reply-and-the-answer-a-program-is-handed-say-a-step-was-not-approved-and-carry-no-job) says: "No fact of any kind carries a job's id in its `data` or its words" (READ). The spec does not name the departure. The list is cut by the handle's people and not by `authority`, so a stranger who answers through the handle learns how many jobs wait and what their ids are. Part 5 answers a stranger as if there were no job. Closes with this text for step 1:

> It takes the jobs of decision 12's list that are `interrupted` and that `may_answer` lets `authority` answer, reading pages until it holds 11 or the list ends. Several are `vfs.invalid`: `{n} jobs of this session wait for an answer; pass job=, from session.jobs()`, with `more than 10` for 11. The fact holds no id, by part 2's decision 15.

The how-to `keep-a-session-for-each-conversation.md:305` says the refusal "names them" (READ), and its line in the docs list says that this becomes "counts them, and `scout.jobs(state=\"interrupted\")` lists them". `test_session_resume_takes_the_one_job_and_names_several` becomes `..._and_counts_several`, and adds a stranger, who is answered as for none.

**L1. Two updates of a fork free a name outside `_free`** ([decision 14](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#14-a-removal-and-an-expiry-cancel-in-the-commit-that-frees-the-name)). Fix text, for its first bullet: "`free_fork` and `free_fork_by_life` keep their own updates and call no hook: the row they free was never opened, so no job names its life."

**L2. A stop can meet a session's policies and find no label** (decisions [2](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#2-a-handles-policies-are-bound-with-its-label-for-each-call) and 5). The policies are kept for each file system and the label is one value. So a call back through a second file system's session meets the first's policies, while `current_session` answers `None` (EXECUTED). Step 1 of decision 5 would store a job with no session, which `fs.resume` could then never satisfy. Until part 9 the tool's stand-in refuses the stop. Fix text, for decision 2: "Within one file system the label and the policies never name two sessions." For step 1 of decision 5: "With none, everything is as part 4 has it, unless `session_policies(fs)` is not empty. Then the step is refused by `cannot_stop`, with `it came back from a session of another file system`, and nothing is stored."

**L3. A test that holds the public names of a session is not among the tests that change** ([Tests](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#tests)). `tests/base/test_authority.py:356` compares every public name of both handles, and what each returns (READ). Fix text: "`tests/base/test_authority.py:356`: a session's public names gain `jobs`, `policies` and `resume`, with what each returns."

## Checked and found clean

- What the code does today: every line cited was read and holds, but for the claim of M1.
- The saved arguments sent past the guard: today's methods refuse them, as the spec says (EXECUTED, held). A session that read the file again is refused by the storage with the old vid.
- The clash of names, and why a job needs a name to mean one policy.
- The order of locks, the hook and its reason, and the crash between the close and the free.
- A job outside every turn, a job at work during a rewind, and a rewind that fails.
- A change filed under an earlier turn removes the path's stamps of later turns, so it becomes the current one (READ, `src/vfs/kernel_store/stamps.py`).
- Could it be built from this page? Yes, but for one guess: which policies `own` must hold when a script is resumed (H1). How `_settled` gets what is held from the stored arguments is told by the table; its paths are normalized as `_names` does.
- Against the plan: its choice 11 speaks of the policy that judged. H1 goes further on the narrow side and does not break it.
- Note: a list of a session may need many pages to find one job for a late member. The rows are one session's.

## Disposition

2026-12-25, after round 1.

- **H1**: taken in decisions 5, 10 and 17, The problem, Tests, the docs and Choices to confirm (10). A job names every policy of its session that equals none of the file system's, for an `exec` and for any stop beneath a running thing, and otherwise those that were asked. Two departures. A `search` is treated as an `exec`, because a re-ranker of the host may call the file system: its write was denied with the session's policy bound and made without it (EXECUTED, [names](../probes/part-6/what_a_job_must_name_of_its_sessions_policies.py)). The messages say "may judge this call" and "this call may meet". The test named here is in the text, with one for a search and one for a lone write.
- **M1**: taken in decision 6, What the code does today, Scope, Tests and the docs: `call_log.py` reads the four fields by name. The `ValueError` was seen again (EXECUTED, names).
- **M2**: taken in decision 8, Left as it is and Tests: an answer that carries `vfs.replayed` leaves no stamp and forgets none. The five steps were run again for a delete, and for the source of a move, with the result found here (EXECUTED, [replayed](../probes/part-6/what_a_replayed_change_leaves_a_session_held_to.py)). The text adds that an answer merged from several mounts follows the same rule, and that the verbs' own methods are not changed.
- **M3**: taken in decisions 11 and 12, Cost, Tests and the docs: the list is cut by `may_answer`, and the refusal gives a count and no id. Two departures. `list_jobs` takes a function, `shown`, in place of `people`, because the store's module may not import the table of who may answer. The words for none end "from this authority", so that an application that passed the agent by mistake can see why.
- **L1**: taken in decision 14, as written.
- **L2**: taken in decisions 2 and 5, as written, with a test. That the call back finds no label was seen again (EXECUTED, names).
- **L3**: taken in Tests, as written. `tests/test_sync.py:366`, which counts a session's coroutines, is named beside it.

## Round 2

Dated 2026-12-25, the last round. A fresh reading, by a reader that wrote neither the spec nor round 1. The amended text was read whole from the working tree, SHA-256 beginning `35d445fb5431`, against round 1 and its Disposition, with the plan, parts 4 and 5 as amended, and part 3 at the decisions quoted. The spec's five probes were run again and showed what their saved outputs show; for "ends", 16 of 24 stops were left waiting on Postgres with the cancel in the close, and none on either engine with it in the free. One throwaway probe was run on SQLite in memory: what a session's next write meets after a change was answered as kept, for a create, a copy, a move and a delete, under three rules for the stamps. The time box was 45 minutes and the reading ended inside it. `send` on Postgres and the plan of the cancel were not looked at. The labels are those of the first paragraph.

- **H1: closed.** A script's job names every policy of its session that the file system does not have, in decisions 5 and 10, with tests that would fail without it. One way round it is left, by a join (M5).
- **M1: closed.** `call_log.py:588` is the one place that takes a label apart (READ), and it is in Scope with a test.
- **M2: closed for a delete and a move's source, and the sentence that closed it opened another case** (M4). The fix text of round 1 was too wide.
- **M3: closed.** The refusal gives a count and no id, and a stranger is answered as for none.
- **L1, L2, L3: closed.** The row that `free_fork` frees was never opened (READ, `src/vfs/kernel_store/forks.py:150-183`). The counts named for `tests/test_sync.py:366` and `tests/kernel_store/test_rewind.py:98` agree with the tree.

**The departures, judged.**

- **A `search` is treated as an `exec`: sound.** The re-ranker's write was made without the policy and denied with it (EXECUTED, names).
- **`shown`, a function, in place of `people`: sound.** It keeps the table of who may answer out of the store's module, and `ValueError` without a life keeps it from the longer lists.
- **"from this authority" in the words for none: sound.** It says nothing of whether a job waits.
- **The words "may judge" and "may meet": sound.** They come after `may_answer`.

**The questions, after the amendment.**

1. The table is complete, and a first claim leaves what each verb's own method leaves, keyed or not (READ, `src/vfs/session_guard.py`). A replayed answer now leaves too little (M4).
2. No path frees a name of an opened session without the hook, once `remove_session` goes through `_free`. The hook runs after the update, which waited for every hold.
3. Nothing leaks: `may_answer` stands before the life and the names. Every job can be ended, by a `Cancel` from either method. That holds also where no handle can be made with a missing policy, because the file system has another of its name.
4. Within one process, none escapes. A call that joins another handle's job does (M5).
5. Yes. A refusal by `send` leaves `looked` false. At a second claim of a change that is in doubt, and a store that is away leaves the job as it stands, by part 5's rows.
6. Yes, as round 1 says.

**M4 (new, Medium, made by the amendment). A replayed answer that leaves no stamp takes the hold off a file the change made** ([decision 8](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#8-the-guard-sends-a-stored-call-exactly-as-it-was-stored)). The text says that where the first run's stamps were lost, "the session's next change is refused as `vfs.conflict.changed`". That is true only of a path the session holds a vid of. A new file has none, and neither has the target of a copy or a move. EXECUTED: a keyed create was made and its stamps were lost with the process; the same call was sent again and answered `vfs.replayed`; another caller wrote the file; the session's next write then succeeded over text it was never shown. The same was seen where the session had been shown that nothing was there, and for the target of a copy and of a move. With the stamps left as the verb's own method leaves them, each was refused as `vfs.conflict.changed`. An approved create is a common job, so the case is no rarer than M2's. "That is the safe side", of an answer merged from several mounts, is false for the same reason.

The harm of M2 was in the null stamps alone. A stamp that holds a vid can only refuse a change and never let one through. Leaving those, and no null one, refused the session's write in all seven cases that were run, M2's delete among them (EXECUTED). It needs no read. Fix text, for step 3 of decision 8, from its bold sentence to its end:

> **An answer that carries `vfs.replayed` leaves the stamps that hold a vid, and no null one, and it forgets nothing beneath a directory.** The change is an old one, and the session may have been shown a newer version since. A null stamp would take the hold off that version. A stamp with an older vid does no harm: the session's next change is refused as `vfs.conflict.changed`, and it reads the file again. Without it, a file that the change made would be held to nothing where the first run's stamps were lost with its process.

The paragraph that begins "The replay was run" ends its third and fourth sentences with "With the null stamps left, the session's next write went over text it was never shown. With none left it was refused as `vfs.conflict.changed` (EXECUTED, replayed)." It gains: "For a file that the change made, the stamp with its vid is what refuses that write (EXECUTED, replayed)." The probe gains that case, a create whose first stamps were lost, with its output saved again. The paragraph on several mounts becomes:

> An answer merged from several mounts, of which one was kept, carries the mark too, and the same rule holds for all of it. A file that was deleted on a mount that did run then keeps the vid the session held. The next change there is refused, and one read clears it.

In the paragraph on `_settled`, "it words the answer and does not leave stamps" becomes "it words the answer, and passes on to `_leave` only the rows that hold a vid". Test, for `tests/base/test_session_jobs.py`:

> `test_a_replayed_create_holds_the_session_to_what_it_made`: a write of a new file is carried out, and its stamps and its finish are lost; the second claim answers `vfs.replayed`; another caller writes the file; the session's next write is `vfs.conflict.changed` and the bytes are the other caller's. The same for the target of a copy and of a move. Mutant: a replayed answer leaves no stamp.

**M5 (new, Medium, made by the amendment). A call that joins a job of another handle loses the policies of its own** ([decision 5](../part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md#5-a-call-through-a-session-is-stopped-like-any-other-and-its-job-belongs-to-the-session), "What a join means for the turn"). The amendment says that a join adds no name, and that the job stays "under the policies of the handle that made it". The digest of a join is over the session and the call and not over the names (READ, part 3, decision 6). So take one session and two handles, of which the second carries a policy the first has not. An application that starts to pass `policies=` while a job waits is the common way there. The first handle's `exec` waits, with no name. The careful handle makes the same `exec` and is handed that job. `fs.resume` takes the answer, and the script runs with none of the careful handle's policies (INFERRED). For a lone write it is plainer still: the careful handle's own policy asked, and its question is never put to anyone. This is H1's end by another road, and it is not among the choices to confirm. Fix text, for step 4 of decision 5:

> 4. `join_digest` takes the owner id, the id, the life and the names of step 3, sorted. So a call joins only a job that will meet the same policies. The same call through a handle that carries others is a job of its own, and the person is asked again. The names are the same each time one handle makes one call, since every policy typed for the verb is asked.

The last sentence of "What a join means for the turn", from "A join adds no name", becomes: "A join adds no name, and needs none: a job that is joined holds the names this call would have given." "Earlier decisions this reverses" gains: "Part 3, 6: the session's part of the join digest is the owner id, the id, the life and the sorted names, and three empty strings and an empty list for no session." Choices to confirm gains:

> 11. **A call joins only a job with the same names of policies.** The other side joins whatever job the session has for the call, and the answer then meets the policies of the handle that stopped first. Taken because it asks a person once too often and never once too few.

Test, for `tests/base/test_session_jobs.py`:

> `test_a_call_through_a_more_careful_handle_joins_no_job_of_a_freer_one`: the file system's policy asks about an `exec`; a handle with no policy stops, and one with a policy typed for a write makes the same call: two rows, and the second names the policy. The same call again through each handle joins its own. A lone write that the second handle's policy asks about is a job of its own too.

**A note, not ranked.** Decision 17 says that `carry_on` makes its calls by `send` "for none". Part 8's decision 9 and part 9 make the saved `exec` again on `run.door`, part 9 as `run.door.exec(...)` (READ), and a guard has no `exec` (EXECUTED, held). The words were there before the amendment and the test of the crossing would find it, so no finding is made. The sentence that agrees with all three is: "through the guard's own verbs for the calls that follow, and by `send` for the saved `exec` that is made again, since a guard has no `exec`."

Disposition of round 2, on 2026-12-25: **M4** is taken in decision 8 and Tests, as written: a kept answer leaves the stamps that hold a vid, no null one, and forgets nothing; the create, the copy, the move and the delete were run under the three rules with the result found here (EXECUTED, [created](../probes/part-6/what_a_replayed_create_leaves_a_session_held_to.py)), in a probe of its own beside the earlier one and not inside it, and `_left` is given the keyword `kept` that carries the rule; **M5** is taken in decision 5, Cost, Tests, the docs, Earlier decisions this reverses and Choices to confirm (11), as written, with three additions: a joined job may hold more names than the call gives, a script, or a change held to no version, that is approved in two jobs is carried out twice, and part 3's test of the digest gains the names; **the note** is taken in decision 17, which also says how a typed line starts on a guard; no third round is held.

## Verdict

2026-12-25, round 1, on the draft over `0b0dbfda`: Not yet: H1, and M1, M2 and M3.

2026-12-25, round 2, on the draft whose SHA-256 begins `35d445fb5431`: Not yet: M4 and M5. The High, the three Mediums and the three Lows of round 1 are closed, and no High stands. M4 and M5 are each closed by the text given in full above, with its test.
