# Spec review: An answer carries the stored call out once, as its caller, in any process

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. Read: [part 5](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md), whole, as an uncommitted draft over `0b0dbfda` whose SHA-256 begins `ce718ac1c44f`; [the plan](../plan.md) and [part 4](../part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md), whole; decisions 5 to 15 and 19 of [part 3](../part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md); the places of [part 2](../part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md) that it names; and the tree. Part 4 was amended while this reading went on, and its decisions 6, 12 and 13 were read again as amended (SHA-256 beginning `151d423b577d`). The earlier job, ask and approved-exec sources were not read again: only what the plan and the part say of them. Six questions came with it, and no answer and no expected verdict. The box was 45 minutes, and every step was reached. The four saved outputs of the part's probes were read, and the probe of the keys was run again with the same output. Four throwaway probes were run. *Admissions*: a policy's own `read` and `write` as the system reach `_admit`, so does a read made inside `decisions.within`, and a lookup that fails is returned by `_admit` as a whole answer. *Shapes*: five deletes and five moves with the vids of their sources held, on SQLite and Postgres 16. *In flight*: a keyed append sent again while the first is still in its transaction, on Postgres 16. *Down*: what a dead database answers and whether it says it is retryable. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## Questions put to the review, answered first

1. **The order inside `_admit`.** It holds for a lone call on one mount that is answered once, with a policy and with none. It fails in three places. The steps bind every call made in the context of the `Run`, a policy's own reads and the preview's among them (H1). A batch that is partly kept is asked about again, and the resume after that does not look its kept part up (H2). A lookup that failed counts as a slot that is answered (H3). The proof of rights where no policy matches is sound: it repeats what the storage would judge, before the claim. The three routes are the right three (READ, `src/vfs/base.py:2761-2776`, `:4912-4933`, `:5147-5150`). The two admissions of an `exec` have no slot, and `_route_fanout` hands no plan (READ, `:4200`, `:4432`, `:5204`).
2. **What a second claim may miss.** Four cases were asked about. A gate refusal is in doubt, as it must be, though nothing in `Run` tells that `_admit` was not reached (L3). A caller's own key is as good as the job's: the lookup, the time and the fingerprint are the same. A batch with one mount landed goes wrong after its next stop (H2). A first run still at work is not covered: the second is refused, the refusal is stored as the job's result, and the change then lands (M1). A lookup that fails is a fifth case (H3).
3. **State read after the call.** Right in principle: a policy, a line or a tool may drop what it is handed, and the run may not. `unfit` and `lost` cannot both be set by one lone call, since an unfit answer never claims. For parts 8 and 9 the table of decision 9 puts unfit first, and its put-back can itself be lost; `stop_again` then says so and the second row must hold, which L3 adds. The one state that does not fit a running thing is that of a stand-in, which has no place (M3).
4. **The rules for `seen_vids`.** They cover every shape that was tried. A file and its folder, a folder and its file, a folder and its subfolder, two files of one folder, and one path twice were all deleted with every vid held (EXECUTED, shapes, both engines). Of the five moves, only a file moved into a folder that then moves was refused, and the rule releases that folder. A folder moved and then a file moved into it, and a file moved to the path a folder left, need no release and lose no guard. `absent` held for an edit or a delete refuses when a file has appeared, as `vfs.conflict`. A directory in a write and an append to an absent path are named and right (READ, `src/vfs/storage/backends/database/writes.py:398`, `judgements.py:122`). What is not covered is the step that is not the job's own (H2).
5. **Who may answer.** The waiting agent is refused as actor alone and on behalf of its person, and in a room of two. An agent that goes through another service is not, and the honest limit says so. Two holes: a person outside the call may stand beside the one who answers (M2), and the agent on behalf of somebody else is told that the job exists (L5). A stranger's answer is that of an unknown id in every state, finished and cancelled among them, since the table is read before the state; a row that cannot be read is the exception (L4).
6. **The vids at a second question.** Enough where there are vids. An answer that was used or recalled is held to an equal step digest, so both previews name the same paths, and any other vid ends the job. A step with no vids (`copy`, `mkdir`, `restore`, `grant`, `exec`) showed names and arguments, which the digest holds, so no unseen text is covered. A storage that issues no vid is guarded at neither question, which the part says. The comparison needs to know that an answer was recalled, and `Run` does not hold it (L3).

## Decisions, one line each

- 1, two management methods: holds (READ, `src/vfs/ops.py:300-321`, `src/vfs/call_log.py:118`, `src/vfs/session.py:54`).
- 2, `authority` with no default: holds.
- 3, who may answer: holds but for M2 and L5.
- 4, `interrupt=` and the step in its id: holds; the change to part 4 is named.
- 5, the flow: holds; L4.
- 6, `Run`: a mutable value with one lock holds; three states are missing (L3).
- 7, an unfit answer: holds.
- 8, the order: does not hold for calls that are not the job's (H1), a partly kept batch (H2) and a failed lookup (H3).
- 9, how it ends: holds but for L1 and L2.
- 10, the key: holds; it contradicts decision 8's third step after a second stop (H2).
- 11, the second claim: does not hold for a batch (H2), a failed lookup (H3) and a first run still at work (M1).
- 12, a second stop: holds; the kept part is H2.
- 13, a `Cancel`: holds.
- 14, `seen_vids`: holds (EXECUTED, shapes).
- 15, judged as any call: holds; M3 for a script's inner calls.
- 16, the words of a denial: holds.
- 17, the list: holds.
- 18, the recipe as a test: holds.
- 19, the exports: holds.
- Choices 1 to 6: each names its other side and takes the additive one.

## Acceptance criteria, countable as written

- `tests/base/test_resuming.py`: countable; rows, statements, storage calls and versions. No test has a policy that calls the file system, or a stop again whose preview reads (H1).
- `tests/base/test_resuming_after_a_lost_process.py`: countable. The batch test ends at the question and not at its answer (H2). No test has a lookup that fails (H3) or a first run still at work (M1).
- `tests/base/test_who_may_answer.py`: countable; it gains a mixed authority (M2).
- `tests/base/test_approved_exec.py`: countable; its denial does not reach `recall`, so it would pass with M3 open.
- `tests/base/test_listing_jobs.py`, `tests/storage/database/test_seen_vids.py`, `tests/base/test_seen_vids_routing.py`, `tests/jobs/test_running.py`, `tests/jobs/test_results.py`, `tests/documentation/test_graph_recipe.py`: countable, and each fails before its code.
- None reads a clock; `SteppedClock` moves the time.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) asks for none, so this is a note.
- The scope: one landing, and a large one. The storage's `seen_vids` could land first alone, since nothing sends it; no cut is needed.
- Dependencies: parts 2, 3 and 4, not built and named so. What is quoted of them is there, but for `CannotStop`, which part 4 gives no place (M3).

## Scale and the production posture

- A resume rides on the stop: 1,500 a day, 37,500 at the ceiling. Five statements on the store each, about 25 a second at the ceiling's peak. The arithmetic is right.
- The vids of 10,000 files are one mapping over a snapshot the write already reads. No statement grows with it.
- The saved part and the result are held whole in memory, and read and written in bounded pages. The part says so.
- No transaction is open across a policy or the call. A claim and a finish hold one job's row for a commit, and no read verb reads that row.
- A list is one statement of at most 1,001 rows.

## Constitution and AGENTS.md checks

- Primitives: Namespace, Mount and Revision are composed. A job stays a record of the kernel, and no sixth is added.
- No numpy, no designed cap on scale, no clock in a test, and no code comment told to name a document.
- Departures from the sources and the plan are listed under their own heading.

## Premortem

1. A host's policy reads a list as the system before it asks. Every approval ends in a conflict, and the person is told that nobody asked. H1. This is the most likely cause.
2. A process dies in a batch over two mounts. The rest is approved the next day, and the log on the first mount holds the line twice. H2.
3. The database is away for a second as a resume looks for a kept answer. The job is finished as unavailable, though the change was made. H3.

## Findings, most severe first

**H1. The rules of a `Run` bind calls that are not the job's work** ([decision 8](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md#8-what-_admit-does-in-a-run)). Decision 8 applies inside a `Run`, to whatever reaches `_admit`. Two kinds of call reach it that no answer is for. A policy may call its own file system as the system authority: the published rule says so (READ, `documentation/reference/planned-api/policies-and-steps.md:108`), and such a `read` and `write` passed `_admit` while the policy was being asked (EXECUTED, admissions). And the preview of a call that stops again reads by the public `stat`, `read` and `tree` inside `within`, which also pass `_admit` (EXECUTED, admissions, for a `stat`). No running thing stands around either, so by the text each looks like the lone call. Consequence if built: a policy that reads before it asks meets step 10, since the answer is given and not yet used. Its read claims the job and answers `vfs.conflict`, and the approval is spent. A policy that appends to an audit file takes the job's key and the claim at steps 2 and 11, and the approved call is then refused under that key as "sent before with other arguments". On a second claim, a policy's keyless change is in doubt. When a step has changed, the reads of the new preview meet step 10 and the job cannot stop again. Fix text, at the head of decision 8:

> **Which calls the run is about.** The job's lone call is the one `make` sends. `resuming.py` marks it: `Run.call_id` is the id of the first record of the log begun inside the run with no parent, set by the wrapper that sets `Call.job_id`. A step belongs to the run when it is that call's own, or when a running thing of this file system stands around it. A call made while a policy is asked (`fs in ctx.consulting`) or inside `within` (`fs in ctx.inner`) never belongs to it, whatever stands around. A call that does not belong is admitted as outside a `Run`: it gets no key, no recall and no seen vids, it takes no claim, and steps 3 to 12 are not asked of it. A thing that has stopped still answers it, as part 4 rules.

Tests: `test_a_policy_that_calls_the_file_system_spends_no_answer`, with a policy that reads and one that appends as the system before it asks, at a first and at a second claim: one claim, the change made once, the policy's own append made. And `test_a_step_that_changed_is_asked_about_again_under_another_id` asserts that the new preview holds lines, which only a read can give it.

**H2. A batch that landed on one mount, and is asked about for the other, loses what it knew** (decisions [8](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md#8-what-_admit-does-in-a-run), [10](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md#10-a-resumed-change-is-sent-under-a-key-made-from-the-jobs-id), [11](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md#11-a-second-claim-runs-a-call-again-only-where-a-kept-answer-decides)). Mount A landed, the process died, and a second claim finds A's answer and asks again about B. `stop_again` sets `claims_at_stop` to `claims` and clears `first_claimed_at` (READ, part 3, decision 11). So the next resume is a first claim. Step 3 looks the job's key up "only on a second claim, since a first one has none". Decision 10 says the opposite: "its kept answer is found under the same key at each later resume". By step 3 the whole batch is shown to the policies, its digest is not that of the part B, and the person's yes for B is dropped. Where the lookup is made as decision 10 says, nothing bounds the time any more: a job waits 7 days and an answer is kept 24 hours, so an append to A is asked about and made again. The rule for the time of decision 11 cannot help, because the time of the first claim is gone. A second hole is beside it: the part that is left is not "the job's own step", so where the policy asks nothing about B, B is changed with no seen vid, though the preview showed B. Consequence if built: a change made twice after a lost process, and a file changed that is not as it was shown. Fix text, in place of the last paragraph but one of decision 11 ("An answer that was recorded for the whole of a batch"):

> **A second claim that finds a kept answer for a part of a batch ends the job there.** `claim()`, no policy is asked and nothing is dispatched. The answer is the kept parts merged with `vfs.conflict` at the first path of each part that has none: `the resume that carried this call on ended before this part was made; make the call again for it`. Reason: a job holds one time of a first claim and one key, and a stop would lose the time at which the kept part was made. The caller makes the rest as a call of its own, which is asked about with its own preview.

Decision 8's step 3 then reads: "Where every slot is answered, or on a second claim any slot is, `claim()`, then the merged answer." The sentence of decision 10 on one mount of a batch goes. `test_a_batch_that_landed_on_one_mount_is_asked_about_for_the_other` becomes `test_a_batch_that_landed_on_one_mount_ends_and_names_the_part_that_was_not_made`: 0 policies asked, one line on the first mount, the second mount unchanged.

**H3. A lookup that failed is taken for a kept answer** ([decision 8](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md#8-what-_admit-does-in-a-run), step 3). `replay_lookup` answers a transport that failed, and `lookup_replay` a database that is away, with a refused outcome and not with `None` (READ, `src/vfs/mounts.py:466-472`; `src/vfs/storage/backends/database/backend.py:1822-1829`). `_admit` counts any outcome as answered: a call whose lookup failed came back from `_admit` as a whole answer, `vfs.unavailable.backend`, though the change had landed (EXECUTED, admissions). By step 3 "every slot is answered, `claim()`, then the merged answer", so the failure is stored as the job's result. Consequence if built: on a second claim a change that was made is recorded for good as unavailable. On a first claim of a call its caller keyed, a yes is spent on a database that was away for a moment, against decision 9's own rule, since the claim is held and its fourth row no longer applies. Fix text, after step 3:

> A lookup that could not be made is no answer. Where a slot's lookup gives a failure that may pass (decision 9), `_admit` returns that failure with no claim, no policy is asked and nothing is dispatched, so the job stands as it was and the next resume looks again. Any other refusal of the lookup, such as `sent before with other arguments`, ends the step after `claim()`, and on a second claim it ends in doubt.

Test: `test_a_lookup_that_fails_records_nothing`, at a first claim under a caller's key and at a second claim under the job's: the row's revision is the same, and the next resume answers the kept answer or makes the change once.

**M1. A first run that is still at work can land after its job was finished as refused** ([decision 11](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md#11-a-second-claim-runs-a-call-again-only-where-a-kept-answer-decides), "Left as it is", "Not checked"). A lease ends after 300 seconds and the first run's transaction does not. "Left as it is" says that the storage's claim of the key lets one through, which is true of the change and not of the job's record. With the first append still open, the second send waited out the claim and answered a retryable `vfs.conflict`, "another send of this request_key is still running"; the first then landed (EXECUTED, in flight, Postgres 16). The second holds the claim by then, so decision 9 stores that conflict as the result, and the first's `finish_job` is lost. A second claim that is denied, or whose right was lost, stores "not made" in the same way. Consequence if built: the job says that the change was not made, and it was. Closes with this text in decision 11 and its test:

> **A first run may still be at work.** No lookup can tell a run that died from one whose transaction is open. So on a second claim of a change, a failure that may pass, before the claim or after it, a conflict that says the key's other send is still running among them, writes no result: the lease ends, and the next resume looks again. Any other refusal of a second claim is stored with one warning more, `vfs.unavailable.in_doubt`: `an earlier resume of this call may still be at work, so whether it changes anything is not known`.

Test: `test_a_second_claim_beside_a_first_that_is_still_at_work`, on Postgres: the first is held after its claim of the key, the second stores nothing, the first lands, and a third resume answers the kept answer.

**M2. A person outside the call may stand beside the one who answers, and is handed the job** ([decision 3](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md#3-any-one-person-the-call-was-made-for-answers-and-the-jobs-own-actor-does-not)). The fourth row lets in an authority "with one or more of the job's people among its own". So `on_behalf_of({ann, carol}, actor=desk)` answers a job of Ann's alone. The reply holds the preview's lines and, for a stopped `read`, the text, read with Ann's rights. A room of Ann and Carol may read only what both may (READ, part 4, "What the code does today"), and the plan's ruling 6 is that nobody outside answers. The record would also name Carol as one who answered. Decision 17 already asks for exactly these people in the list. Closes with this row and an authority of it in `test_each_row_of_who_may_answer` and in the leak test:

> | An authority whose people are one or more, every one of them a person of the job | It may. A service that acts for the person passes the person's answer on, and is named in the record. |
>
> An authority that names a person who is none of the job's falls to the last row, whoever stands beside that person. Reason: what is answered is shown to everyone the authority names.

**M3. Every asked call inside an approved `exec` meets a stand-in that has no place** (decisions [6](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md#6-run-gains-the-given-answer-the-claim-the-door-and-the-thing), 8 and [15](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md#15-the-call-is-judged-again-as-any-call-is-and-so-is-everything-it-starts)). Until parts 8 and 9 land, a script, a tool or a program runs inside a `CannotStop`, which "has no other member" than `refusal`, `stopped` and `let_through` (READ, part 4, decision 12). Part 4 says that nothing asks it for a place, and that was true of a stop. Inside a `Run`, `recall` needs each thing's `place()` and `answer_holds(place)`, and "the job's own step" needs the place, for every call the script makes. Consequence if built: an attribute error in the policy, which then reads as a policy that failed; or, where the builder takes a missing place for the empty one, a script that runs itself with the same arguments is let through by the answer given for the first run. Closes with this text in decision 8 and one test:

> Where a `CannotStop` stands among the things, a call has no place. No answer is given or recalled for it, it is not the job's own step, and a policy that asks about it is refused as part 4 rules. Neither `place()` nor `answer_holds` is asked of any thing around it.

Test, in `tests/base/test_approved_exec.py`: `test_an_answer_for_a_script_is_not_one_for_what_it_runs`: under `review`, an approved script that makes the same `exec` of itself, and one that writes under a reviewed path; each inner call is refused with part 4's `why`, and the inner body starts 0 times.

**L1. `retryable` is false on a transport that is away** (decision 9, "A failure that may pass keeps the approval"). The database's own failures carry `retryable=True` (EXECUTED, down). The fact that `admits_refusal` and `replay_lookup` make of a `TransportError` carries `False`, though its kind is transient (EXECUTED, admissions; READ, `src/vfs/mounts.py:441-443`, `src/vfs/result_errors.py:363-365`). Fix text, for the last sentence of that paragraph: "A failure may pass when its `retryable` is true or the retry class of its kind is `RetryClass.transient`: a transport that failed is `vfs.unavailable.backend` with `retryable` left false."

**L2. A read made again by a second claim fits no row, or the wrong one** (decision 9). It takes no claim and has no failure, so "every failure is retryable" is true of none, and the row after next answers "the refusal". Fix text: the fourth row begins "No claim, one failure or more, and every one may pass", and the sixth reads "No claim, for any other reason, such as a right that was lost or a read made again by a second claim | `claim_job`, then `finish_job` | the answer of the call".

**L3. Three facts the flow reads are not among the members of `Run`** (decisions 6, 9 and 12). Fix text, for the table of decision 6: "`looked`, `recalled` | Whether `_admit` came to the lookup for the lone call, which tells a gate's refusal from its own; and whether a recorded answer was given back to a policy for this step, which decision 12's comparison reads". And after decision 7: "A put-back that is lost sets `lost`, and the second row of decision 9 then holds."

**L4. A row that cannot be read answers a stranger** (decision 5). `find_job` raises `UnreadableJobError` too (READ, part 3, decision 19), before anyone was judged. Fix text, for step 2: "A row `find_job` cannot read answers `vfs.internal`, `the stored job cannot be read`, to the system authority, and the last row of decision 3's table to everyone else, since nobody can be judged against it."

**L5. The agent on behalf of somebody else is told that the job exists** (decision 3). The second row holds whomever the agent acts for, so a shared assistant asked by Bob answers `vfs.permission_denied` for Ann's job. Fix text, for the row's first cell: "An authority whose actor is the job's actor, when that actor is no person of the job, and which names no person or only people of the job". Everyone else then falls to the last row.

**L6. The second look of part 4 has no place in the order** (decision 8). Part 4's decision 6, as amended, looks at the outermost thing once more after every wait, the claim's among them, and then tells each thing by `let_through`. Fix text, as step 13: "The second look and `let_through` of part 4's decision 6, with no await after them. The claim is taken before them."

**L7. A stored answer outlives the right to read it** (decisions 5 and 9). A finished `read` is answered again for `job_lifetime`, and a preview is shown while it waits, though the person has lost the right meanwhile. Fix text, for decision 9: "The honest limit: a finished job answers what was read when it was carried out, and a preview shows what was read at the stop. Neither is judged again, so a right taken away meanwhile hides neither until the job lapses."

## Checked and found clean

- The claim after the last read and before the dispatch, one lock around it, and the loss that stops the outermost thing.
- The key made of the job's id: its form, whose it is, that a refused call keeps nothing, and the caller's own resend (EXECUTED, the part's probe run again).
- The four rules at the storage, and the release of a move's sources (EXECUTED, shapes, both engines).
- The proof with no policy, the policy that was removed, and the conflict for an answer nobody asked for.
- The states of part 3 against each write here: no finish without a claim, no answer recorded by a second claim.
- The places of the tree the part cites were read and hold. `tests/test_sync.py:985` is the banner above the test it means, at `:988`.
- The LangGraph recipe as a stand-in: no dependency, and the node's second run joins by the call's digest.
- Note: a call refused after the claim by a writer that was busy ends the job. Choice 4 and "Left as it is" say so, and the result is true.
- Could it be built from this page? Yes, but for the guesses named: which call is the lone one (H1), the place inside a stand-in (M3) and the three states (L3).

## Disposition

2026-12-25, after round 1. Two probes were added: [about](../probes/part-5/which_calls_a_resume_is_about.py) and [at work](../probes/part-5/a_first_run_still_at_work.py), the second on Postgres 16.

- **H1**: taken at the head of decision 8, in decisions 5 and 6 and in Terms: `Run.call_id` marks the lone call, and `_admit` works out once whether a step is one the run is about and hands that on to the recall and the stop. A policy's calls, those inside `within` and those made beneath the lone call are admitted as outside a `Run`. The mark was run with the log on and off (EXECUTED, about). Three tests, one more than asked, for a re-ranker.
- **H2**: taken in decisions 8, 10, 11 and 12, with two departures from the fix text. The part with no kept answer is answered as in doubt and not as a conflict that says it was not made, because by M1 the first run may still hold it open. And every second claim of a change that a policy stops now ends in doubt, because the time of the first claim is lost at any stop and not only where a batch is kept in part. The example of an append does not arise, since an append takes one file (READ, `src/vfs/params.py:328`); the fault holds for the other batches, and was run for a write over two mounts (EXECUTED, about). Choices 7 and 8 are new.
- **H3**: taken in decision 8, step 3, and its test. The probe found more: with one mount's database away, the other mount's part was still shown to the policy and written. So one lookup that fails in passing holds back the whole lone call.
- **M1**: taken in decision 11, decision 9's table, Left as it is and Not checked, with its test on Postgres (EXECUTED, at work). One departure: on a second claim one failure that may pass is enough to store nothing, though another part has another end.
- **M2**: taken in decision 3's fourth row and the text beneath it, and in both tests. The fifth row is narrowed to an authority that names no person, or it would have answered the mixed one first. Decision 17 gives an empty page to a `user` who acts for somebody else, to agree with decision 3.
- **M3**: taken in decision 8, "A step inside a stand-in has no place", in decision 15 and in `tests/base/test_approved_exec.py`.
- **L1**: taken in decision 9 as `may_pass`, with a test (EXECUTED, about).
- **L2**: taken in decision 9's table.
- **L3**: taken in decision 6 as `looked` and `recalled`, and in decision 7. `recalled` holds the ids of the questions and not a yes or no, because step 10 of decision 8 asks about one question; `question` was added beside it.
- **L4**: taken in decision 5, step 2, and in two tests.
- **L5**: taken in decision 3's second row and its test.
- **L6**: taken as step 13 of decision 8.
- **L7**: taken in decision 9 and in the docs.
- Beside the findings, a note of [part 4's review](part-4-spec-review.md) is taken in decisions 6, 8 and 14: the seen vids go to the step at the place the saved part names, which is not always the place the job waits at.

## Round 2

Dated 2026-12-25, the last round. A fresh reader that did not write the spec read the amended text whole from the working tree, on the draft whose SHA-256 begins `1ab1fe85e77e`, against round 1 and its Disposition. Also read: part 4 whole; part 3 at its decisions 5, 10 to 15 and 19; the plan at the lines on this part; and parts 6 and 10 where they name it. Nothing under `src/`, `tests/`, `crates/` or `documentation/` has changed since `0b0dbfda` (EXECUTED). The probes about, vids and at work were run again. The first two printed their saved outputs line for line, and the third the same facts. Two throwaway probes were run. *Marks*: over 27 routed verbs, a restore to another path and a copy across mounts among the calls, with the log on and off, each verb was admitted once, in the call that has no parent. The same held for an `exec` of a tool, of a tool with an `@path` and of a stored script with the log on, and what the script did was admitted beneath. *Proof*: a write over two mounts whose second mount's transport fails while the rights are proved. The box was 45 minutes, and every step was reached.

**Round 1, each finding.**

- **H1: closed.** The lone call is marked by its id, and the mark singles out one admission for every verb (EXECUTED, marks), not only for the `edit` the part ran. A policy's calls, those inside `within` and those beneath the lone call are left out in words, and three tests hold it.
- **H2: closed.** A partly kept batch ends at the second claim, and a second claim of a change never waits again. So no first claim can follow a run that may have made a change, and decisions 8, 10 and 11 now agree.
- **H3: closed** for the lookup, in decision 8, step 3. The same fault is left one step later, in the proof of rights: M5.
- **M1: closed.** A failure that may pass stores nothing at a second claim, and any other refusal carries the warning. The conflict for a stale vid is not retryable and its class is `refresh` (READ, `src/vfs/results/envelope.py:123-133`, `src/vfs/result_errors.py`), so a file that moved does end the job, and no job is retried for ever over it.
- **M2: closed.** The fourth row asks that every person be one of the job's, and the fifth is narrowed so that it does not answer the mixed one first.
- **M3: closed.** A step inside a stand-in has no place, is given no answer, and asks nothing of any thing around it.
- **L1 to L7: closed**, as the Disposition says. `vfs.unavailable.in_doubt` has the class `refresh`, so `may_pass` is false of it, as decision 9's table needs (READ, `src/vfs/result_errors.py`).

**The questions, on the amended text.**

1. *The order in `_admit`*: it holds for the three routes, for no policy, for a stand-in and for a partly kept batch. It fails where the proof of one mount fails in passing (M5).
2. *The second claim*: all four cases come to a true end. A gate refusal is told by `looked`; a caller's own key is looked up as the job's is; the batch ends in doubt; a first run still at work is waited for or warned of.
3. *State read after the call*: no two states contradict each other in a lone call. For a thing, the comparison of decision 12 is made against vids that may belong to another step (L8).
4. *`seen_vids`*: no new shape was found, and the probe of the vids gave the same output on both engines.
5. *Who may answer*: yes in each form asked about, and in every state, since the table is read before the state and again after each lost write.
6. *The vids at a second question*: not enough where the step changed between two stops (M4). For a step with no seen vids nothing unseen is covered, since the digest holds all that was shown.

**The departures, judged.**

- **The part with no kept answer is in doubt, and not "not made": sound**, and better than round 1's text, by M1.
- **Every stop of a second claim of a change ends in doubt: sound.** It is the only end that keeps the time of the first claim, and choice 7 names the other side.
- **One failure that may pass is enough at a second claim: sound.** The next resume looks again, and the time rule ends it.
- **The narrowed fifth row, and the empty page for a `user` who acts for somebody else: sound**, and they agree with each other.
- **`recalled` as ids, `question` and `seen_place`: sound.** Part 4's decision 9 needs the last.

**New findings.**

**M4. An answer recorded for one step outlives the vids it was given on** ([decision 12](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md#12-a-run-that-stops-again-puts-its-own-job-back)). The comparison runs only "when `used` is set or `recalled` holds any". When neither does, because the step has another digest, the held vids are replaced and `answers=None` leaves the old list standing. The trace, INFERRED from the text: a batch over mounts A and B, and two policies that ask. The first is answered on A at its first vid, and the second waits. Mount B becomes read-only, so the shown call is A alone, no answer matches, and the job stops with A at a second vid. Mount B is writable again, so the step is the first one again. The first policy's old answer is recalled, the second asks, and the comparison finds A equal to what the job now holds. One more yes carries the change out. The first person's yes covered text that person never saw, which is what the paragraph exists to prevent. Round 1 answered question 6 by the equal digest alone and missed that a stop of another digest may stand between. Closes with this text, after the bullet "The answers", and its test:

> **An answer lives only as long as the vids it was given on.** When `used` is not set and `recalled` is empty, no comparison was made, and the new vids replace the old. The recorded answers at the place of this stop are then dropped: `answers` is the old list without them, which for a lone call is the empty list. So every answer a lone call's job holds was given on the vids it holds. The people are asked again.

The bullet "The answers" then reads: "When it is not, and `recalled` holds any, `answers` is `None`, and the given answer is dropped."

Test, in `tests/base/test_resuming.py`: `test_an_approval_does_not_come_back_after_the_step_was_another`: two mounts and two policies that ask; the first answered, then one mount read-only at a resume with the other's file changed, then writable again; the first policy asks its question again. Mutant: `answers=None` at every stop that used none.

**M5. A proof that fails in passing on one mount of a batch spends the approval** ([decision 8](../part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md#8-what-_admit-does-in-a-run), step 5). The amendment made one failed lookup hold back the whole lone call, and left the proof as it is today: only "a refusal of every part is returned with no claim". `admits_refusal` turns a transport that failed into a refusal of that part. With the second mount away at the proof, the policy was shown `/a.md` alone, and both paths again when the mount was back (EXECUTED, proof). Consequence if built: a yes given for both files meets a step of another digest. A policy that asks about any change asks again about half of the call, and the yes is dropped. A policy that asks only about the mount that is away asks nothing, so step 10 claims the job and ends it with "no policy asks the question that was answered". Decision 9 says of this very case that the approval is kept, and its test has one mount only. Closes with this text, at the end of step 5:

> For the lone call, where the proof of any part, or of any pair of a copy across mounts, gives a failure that may pass (decision 9), `_admit` answers those failures, with no claim. No policy is asked and nothing is dispatched. A part refused for another reason is cut away as today. Reason: a mount that is away for a moment is no change of the step, and the answer was given for the whole of it.

Where some part was refused for good beside it, `_admit` answers only the failures that may pass, so the fourth row of decision 9 holds.

Test: `test_a_failure_that_may_pass_leaves_the_job_waiting` gains a batch over two mounts with one away at the proof, under a policy that asks about every change and under one that asks only about the mount that is away: the row's revision is the same, 0 policies are asked, and the next yes changes both files.

**L8. The comparison of decision 12 does not say which stop it is for.** `store_stop` is also called by the outermost running thing. A line whose first `edit` was approved and made, and whose second `edit` of the same file then asks, has a new vid for that path by its own act. As written the second stop is a conflict. No job of this part meets it, but parts 8 and 9 build on the sentence. Fix text, after "the seen vids of the new preview are compared with those the job held":

> This is done only where the new stop stands at `seen_place`, the place the held vids belong to. A thing that went on and stops at a later place has made the earlier step, and its own change is no reason to refuse.

`test_the_vids_go_to_the_step_their_place_names` gains the case: a test's own `Running` that stops at a second place on the file its first step changed is stored as waiting.

**Checked in this round and found clean.** The state table of part 3 against each write, a stop at a second claim of a read among them. Parts 6 and 10 where they rest on decisions 8, 9 and 11: a refusal by a session's guard before `_admit` is in doubt at a second claim, as `looked` gives it, and a resume with `None` once a lease is over is a second claim, which uses no answer. The five statements of a resume still stand, since the amendment adds none. Every new test counts rows, versions, policies or statements, and none reads a clock.

Note, not counted: decision 6 does not say what `claim()` answers when the store itself fails. The reading that agrees with decision 5 is that it answers the store's own fact and sets neither `held` nor `lost`, and the fourth and fifth rows of decision 9 then hold. One sentence in decision 6 would save the builder the guess.

Disposition of round 2, on 2026-12-25: every finding is taken, and one probe was added, [proof](../probes/part-5/a_proof_that_fails_on_one_mount.py). **M4**: taken in decision 12, as a last rule with its reason, in the bullet "The answers" and in its test; the trace was run for what the policy is shown and for the vids, with a right taken away in place of a read-only mount (EXECUTED, proof); the rule is stated by whether the held vids are replaced with no comparison, so that a thing's stop at the empty place, which replaces none, drops nothing. **M5**: taken in decision 8, step 5, in decision 9 and in the test, which gains a copy across mounts (EXECUTED, proof); one departure: on a first claim the call goes on where what is left has the stored step digest, because a mount that was away at the stop too was never part of what was asked, and a test of its own holds it. **L8**: taken in decision 12 and its test; `recalled` holds the place of each answer, so that an answer given back at the vids' place is told from one at another. **The note**: taken in decision 6 and in `test_a_run_claims_once`. Beside the findings, decision 4 states that a question asked again after its step was another has its first id again, and choice 9 is new. No third round is held.

## Verdict

Not yet: H1, H2 and H3, with M1, M2 and M3. The shape is sound, one saved call made again under one claim, one key and the vids that were shown; what must be settled is which calls that shape is about, and what a second claim may say when it does not know. On the draft whose SHA-256 begins `ce718ac1c44f`.

2026-12-25, round 2: Not yet: M4 and M5. The three Highs and three Mediums of round 1 are closed, and no High stands. M4 and M5 are each closed by the text given in full above with its test, and L8 by its fix text. On the draft whose SHA-256 begins `1ab1fe85e77e`.
