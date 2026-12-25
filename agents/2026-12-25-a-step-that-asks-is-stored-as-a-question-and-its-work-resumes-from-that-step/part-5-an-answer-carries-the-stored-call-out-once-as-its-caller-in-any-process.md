# An answer carries the stored call out once, as its caller, in any process

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was [reviewed](reviews/part-5-spec-review.md) twice on 2026-12-25; every finding is answered in the text, and nothing is built. It is part 5 of [the plan](plan.md) for spec 3 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A step can be stopped, asked about and resumed". It serves domain B, story H4, "the durable run", and story H3 of [the roadmap](../../context/standards/roadmap.md). It is converted from decisions 16, 17, 19, 20, 22 to 24, 27, 29 and 31 of [the job source](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), decision 3 of [the ask source](../2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md), and [the approved-exec source](../2026-12-17-an-approved-exec-judges-each-call-its-script-makes/spec.md). It rests on [part 2](part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md), [part 3](part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md) and [part 4](part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md), which are not built.

EXECUTED names one of seven probes: [vids](probes/part-5/what_a_vid_held_from_the_stop_meets.py) ([output](probes/part-5/what_a_vid_held_from_the_stop_meets_output.md)), on SQLite and Postgres 16; [keys](probes/part-5/a_call_sent_again_under_a_jobs_key.py) ([output](probes/part-5/a_call_sent_again_under_a_jobs_key_output.md)); [answers](probes/part-5/an_answer_of_every_verb_as_a_payload.py) ([output](probes/part-5/an_answer_of_every_verb_as_a_payload_output.md)); [rivals](probes/part-5/rivals_that_resume_one_job.py) ([output](probes/part-5/rivals_that_resume_one_job_output.md)), on both engines; [about](probes/part-5/which_calls_a_resume_is_about.py) ([output](probes/part-5/which_calls_a_resume_is_about_output.md)); [proof](probes/part-5/a_proof_that_fails_on_one_mount.py) ([output](probes/part-5/a_proof_that_fails_on_one_mount_output.md)); and [at work](probes/part-5/a_first_run_still_at_work.py) ([output](probes/part-5/a_first_run_still_at_work_output.md)), on Postgres 16. READ was read at the place named. INFERRED follows from the others.

## The outcome wanted

A stopped call is carried out by one answer, from any process that opens the same root database.

```python
job = result.job
done = await fs.resume(job.id, True, interrupt=job.interrupt.id, authority=ada)
done.success                    # True, and the file is as the preview showed
done.job.state                  # "finished"

page = await fs.jobs(state="interrupted", authority=ada)
```

- **A person who says yes** gets the answer the first call would have given. The change is made as the caller that asked for it, and only to the files the preview showed.
- **A person who says no** ends the call, and the agent reads who denied it and why.
- **A host** may answer in another program, or the next morning. Two answers at once carry the call out once.
- **A process that dies** in the middle of a resume leaves a job that can be answered again. The change is then not made twice. Where that cannot be known, the answer says so and nothing is run.
- **An answer to a question that is no longer the one asked** is not taken for an answer to the new one.
- **A host's own graph** runs the published LangGraph recipe as it is printed.

`interrupt`, `require_approval` and `policies` are exported from `vfs` here, since a question can now be answered.

## Builds on

| What | Its state | What is relied on |
|---|---|---|
| Part 2 | specified, not built | 4 and 5: `AnswerSchema.check` gives bytes or a `ValueError`, `read` gives the value back, `Cancel(reason)`. 8: `JobPage`. 10: `with_job` puts the fact of a waiting job first. 13: `denied_by`, `cancelled_by`, `Answerer`, `answerer_of`. 16 to 20: `SavedCall`, `decode_call`, `SavedCallError`, `step_digest`, sent to the offload pool. |
| Part 3 | specified, not built | 5: `StoredJob` with `held` and `claimed_again`, `RecordedAnswer`, `JobStop`, `JobWork`. 9: the table of states, which has no step from `interrupted` to `finished`. 10: `claim_job`, a lease of 300 seconds. 11: `stop_again`. 12: `finish_job` never raises for the store. 13: `cancel_job`. 14: `read_pages` answers `None` when the job moved. 15: `find_job`. 17: `list_jobs`. 19: `UnreadableJobError`. 20: `_job_lifetime`. |
| Part 4 | specified, not built | 1 and 2: `recall` and `Recalled`. 3: `Refusal.answered`. 4: `Verdict`. 6: the order in `_admit`. 7 and 8: `stop_call` and `store_stop`. 9: `decode_saved` gives the seen vids, the place they belong to, and the body. 10: `people_of`. 12: `things`. 13: `Run`, `in_run`, `current_run`, `KINDS`. 14: which verbs have seen vids. |
| The keyed calls | built | `replay_lookup` (READ, `src/vfs/mounts.py:452`), `replay_refusal` (`:732`), `request_id_of` and `keeps_answers` (`src/vfs/storage/request_keys.py`). |
| The filing of a session's change | built | The shape of a keyword a storage takes only where it declares a trait (READ, `src/vfs/storage/session_changes.py:234`, `src/vfs/base.py:6898-6911`). |

**Order.** Parts 2, 3 and 4 land first. Part 4 and this one land before any release. Parts 6, 8, 9 and 10 follow this one. Until they land, a call made through a session, or inside a line, a tool or a program, is refused at the stop. So every job that stands in a database in this part is of the kind `call`.

## Terms

- **The given answer**: what one call of `resume` was handed.
- **The recorded answers**: those the job's row holds, each checked and with who gave it.
- **The lone call**: the call a job of the kind `call` saved, as `resume` makes it again.
- **A step the run is about**: decision 8 says which. No other step meets anything of the run.
- **The job's own step**: the step the run is about that stands at the place the job waits at, and whose step digest is the one stored.
- **A first claim, a second claim**: part 3's `claimed_again` tells them apart. A second claim follows a lease that ended with no result.

## What the code does today

- **No policy, no admission.** `_admit` returns at once when no policy matches (READ, `src/vfs/base.py:4705-4707`). A resumed call whose policy was removed would run past every check a claim needs.
- **A batch dispatches the slots `_admit` kept. Three routes do not**: `_route_single`, `_route_restore_to` and `_route_grant` dispatch their own `kwargs` (READ, `src/vfs/base.py:4930`, `:2764`, `:5150`).
- **A vid added to a call its caller had keyed breaks the caller's own resend**: `request_key was sent before with other arguments, and a key names one call` (EXECUTED, keys).
- **Eleven verbs take a key.** `accept_body`, `add_member`, `chmod`, `destroy`, `remove_member`, `set_posture` and `exec` take none. A copy across mounts and a mount that keeps no answers refuse one (EXECUTED, keys).
- **A refused call keeps no answer**, so the same call under the same key runs again (EXECUTED, keys).
- **More than the lone call passes `_admit`.** While one edit was made, the policy's own `read` and `write` as the system, and a `stat` made inside `decisions.within`, each passed it (EXECUTED, about).
- **A lookup that failed is taken for an answer.** `replay_lookup` gives a refused outcome for it, and `None` only for a miss (READ, `src/vfs/mounts.py:466-472`). With one mount of a batch kept and the other's transport down, `_admit` answered the whole call. With one mount's database away, the other mount's part was still shown to the policy and written (EXECUTED, about).
- **Not every failure that may pass says so.** A database that is away is `retryable`. A transport that failed is `vfs.unavailable.backend` with `retryable` false, and its retry class is `transient` (EXECUTED, about).
- **A mount that is away changes the step.** Where the proof of rights fails on one mount of a batch, in passing or for good, the policy is shown the other mount's part alone. When the mount answers again, it is shown the first step again, over files that may have changed meanwhile (EXECUTED, proof).

## The problem

Part 4 stores a question. Nothing answers it. Four things make the answer hard.

1. **It may arrive twice, at once, or after a process has died.** An append sent by a second claim with no key was made twice on both engines (EXECUTED, rivals).
2. **The files may have moved.** An approval is for what the preview showed.
3. **The policy, the rights or the question may have changed** while the job waited. An answer given to one question must not pass for another.
4. **The one who answers may be nobody the call was made for**, or the very agent that waits.

## Decisions

### Who answers, and what

### 1. `resume` and `jobs` are methods of both file systems and of nothing else

```python
async def resume(self, job_id: str, answer: object, *, authority: Authority, interrupt: str | None = None) -> Outcome
async def jobs(self, state: JobState | None = None, *, authority: Authority | None = None,
               after: str | None = None, limit: int | None = None) -> JobPage
```

Both join `MANAGEMENT_METHODS` in `src/vfs/ops.py`, and their blocking twins go through `_await`, as `sessions` does (READ, `src/vfs/sync.py:350`, `:1112`). They are no op, so they are in no capability set, are no shell word and no served tool, and leave no row in the call log.

Decided 2026-12-25: not `FRONT_METHODS`, where the job source put `resume`, because that set is what the log records, what a session must carry and what `ANSWERS` must name (READ, `src/vfs/call_log.py:118`, `src/vfs/session.py:54`, `tests/results/test_answers.py:64`). The plan rules that `resume` leaves no row.

`resume` answers every refusal by an `Outcome` and raises none. A fault of a storage's code is raised, as a verb raises it. The blocking twin raises on a closed file system and from the loop's thread, as every management method does.

### 2. `authority` is required and is never a default

A `None`, or a value that is no `Authority`, is `vfs.invalid`: `resume needs authority=, the principal that answers`. So is a `job_id` that is not 32 lower-case hexadecimal characters, and an `interrupt` that is no `str`. The `default_authority` is not read. Reason: a default would record an answer under a name nobody gave.

### 3. Any one person the call was made for answers, and the job's own actor does not

`may_answer(job, authority) -> ResultError | None`, in `src/vfs/jobs/resuming.py`, is judged on the row alone, before the saved part is read and before any policy runs. The first row that holds answers:

| Who asks | The answer |
|---|---|
| The system authority | It may. It is recorded as the system. |
| An authority whose actor is the job's actor, when that actor is no person of the job, and which names no person or only people of the job | `vfs.permission_denied`: `the caller that made this call does not answer for the person it was made for` |
| An authority whose actor is a `user` and no person of the job | The last row |
| An authority whose people are one or more, every one of them a person of the job | It may. A service that acts for the person passes the person's answer on, and is named in the record. |
| An authority that names no person, with a subject of the job among its own, or with the job's actor as its subject | `vfs.permission_denied`, the same words |
| Anyone else | `vfs.not_found`: `no job has that id, or it has lapsed` |

An authority that names a person who is none of the job's falls to the last row, whoever stands beside that person. Reason: what is answered is shown to everyone the authority names. So a shared assistant asked by Bob is not told that Ann's job exists.

The people are `people_of` of each authority. Two actors are the same when their `sub` and `kind` are.

No right on the files is asked for (ruling 6). The call's own rights are judged when it is made. The last row's words are those of an id that never was, so a stranger learns nothing from an id.

The honest limit: vfs cannot tell an approval desk from another agent. Any service that acts for Ada, other than the one that made the call, may pass her answer on. Ruling 34 says so: vfs takes the caller's word for whom it acts.

### 4. `interrupt=` names the question the answer is for, and an answer to another is not used

When `interrupt` is given and the job waits on a question with another id, `resume` answers `vfs.conflict`: `the job waits on another question now; read it before answering`. Nothing is written, and the answer holds the job with its present question.

Without it, the answer is for whatever the job waits on. Consequence: two people see one question. The first answers it, and a second policy then asks another. The second person's yes, sent a moment later, would approve what that person never saw. Every page and recipe therefore passes it.

**An id must then name one question about one step.** Part 4 makes it from the job, the place, the raiser and its count. A step that changed while it waited is asked about again under the same id. So the id is now over `["vfs.interrupt.1", job_id, place, raised_by, n, question_digest, step_digest]`. Whether an answer may be used is still judged on the place and the two digests, as the plan rules.

The honest limit: the id does not name the vids. A step may become another and then the first one again, over a file that changed meanwhile (decision 12). Its question then has its first id again. A yes sent with that id for the first asking, and arriving only then, is taken for the second. The id cannot hold the vids as it is made, since a recorded answer is looked up by its id before any preview is read (part 4, decision 13). See choice 9.

The parameter is optional because the ruled form of `resume` is two values and an authority. See choice 1.

### The flow

### 5. A resume reads the row, judges who answers, then makes the saved call again inside a `Run`

`src/vfs/jobs/resuming.py` holds it, handed a frozen `ResumeKernel` of `fs`, `store`, `lifetime` and `make`, as part 4 hands `stop_call` a `StopKernel`. `make(door, saved, authority)` is `getattr(door, saved.op)(**saved.arguments, authority=authority)`, in `base.py`. Its rung in `LAYERS` is a new one just beneath `vfs.base`. Where the door is a session's guard, part 6 makes it `door.send(saved.op, saved.arguments, authority=authority)`.

In order:

1. A closed file system answers `closed_error()`. A `resume` made while a call of this file system is in progress in the same context is `vfs.invalid`: `resume is called by the application, and never from inside a call`. `current_call()` says so. Reason: a policy, a tool's body or a re-ranker would answer its own question, and the resumed call would run beneath theirs, with their things and their line around it.
2. Decision 2's checks, `find_job`, and decision 3's table. A row `find_job` cannot read answers `vfs.internal`, `the stored job cannot be read`, to the system authority, and the last row of decision 3's table to everyone else, since nobody can be judged against it.
3. The state decides:

| State | What `resume` does |
|---|---|
| `finished` | Answers the stored result again. It writes nothing and reads no answer. |
| `cancelled` | Answers the stored result where there is one, and otherwise the fact `cancelled_by(path, who, reason)` made from the row. |
| `running`, inside its lease | `vfs.unavailable`, retryable: `another resume is carrying this job on` |
| `running`, its lease over | The second claim of decision 11 |
| `interrupted` | Decision 4's check, then a `Cancel` by decision 13, or the run below |

4. The kind. `call` is made here. Any other is looked up in `KINDS`. A name it does not hold is `vfs.unsupported`: `this version of vfs cannot carry on a job of the kind {kind}`. A refusal the mapping answers is returned. Neither claims or records anything.
5. `read_pages(saved)`, then `decode_saved` and `decode_call` on the offload pool. `None` from `read_pages` begins again at 2, three times at most, and then answers the `vfs.unavailable` of the table. A `SavedCallError`, or an `UnreadableJobError` of `read_pages`, is `vfs.internal`: `the stored job cannot be read`. The job is left as it was.
6. The call is made on `run.door`, with the job's stored authority, inside `in_run(fs, run)`.
7. What the call answered is settled by decision 9.

A failure of the store before the claim is that store's own fact, and nothing has changed.

Steps 1 and 2 are one private function that gives the row or the refusal, so that part 10's look at a job, which holds no answer, makes the same checks.

The log's row of the call holds the job's id: the wrapper of the log sets `Call.job_id` from `current_run` when it begins a call that has no parent. At the first such call of a run it also sets `Run.call_id` to the call's id. A call has an id where the log is off too (READ, `src/vfs/call_log.py:565-570`). It is set there and not in `_admit`, since a call the gate refuses never reaches `_admit`.

### 6. `Run` gains the given answer, the claim, the door and the thing

Part 4's `Run` becomes a mutable class in `src/vfs/jobs/running.py`. It imports nothing of the store: what it needs is handed to it.

| Member | What it is |
|---|---|
| `job_id`, `place`, `question`, `step_digest` | Of the row; `question` is the id of the interrupt the job waits on |
| `seen`, `seen_place` | Of the saved part: the seen vids, and the place of the step they belong to |
| `call_id` | The id of the first call begun inside the run with no parent, which is the one `resume` made. `None` until then. |
| `answers` | Part 4's mapping of the recorded answers |
| `given` | `None`, or the question the job waits on with the raw answer: an `Offered` of `interrupt_id`, `place`, `question_digest`, `step_digest` and `answer` |
| `used` | The bytes of the given answer, once a policy has taken it |
| `door` | The object every call of the resume is made on. The file system, until part 6. |
| `thing` | What `KINDS` made, or `None` |
| `journal` | Added by part 8: the pages of the job's journal, which `resume` reads beside the saved part for a job whose row names one |
| `key` | Decision 10's |
| `second`, `claimed_at` | Whether this follows a lease that ended, and when the answer was first claimed. `given` is then `None`. |
| `looked` | Whether `_admit` came to the kept answers for the lone call. It tells a refusal of the gate from one of `_admit`. |
| `recalled` | The interrupts whose recorded answer was given back to a policy, for a step the run is about: a mapping from each id to its place |
| `held`, `lost`, `unfit`, `closed` | Whether the claim is held; what a lost one answered; the refusal of an answer that did not fit; whether the resume has ended |

`async def claim() -> Outcome | None` takes the claim once. It holds an `asyncio.Lock`, answers `None` at once when the claim is held, and answers `lost` at once when it was lost. Otherwise it awaits `take`, a function `resuming.py` hands it. That calls `claim_job` with the used answer as a `RecordedAnswer`, with `answerer_of(authority)` and the store's time, or with `None` where none was used or this is a second claim. It passes the file system's `_job_lifetime` as `lifetime`: a claim keeps the job until its lease's end and one lifetime more, so a second resume after a lost process finds it. A loss sets `lost`, and sets `stopped` on the outermost running thing. When the store itself fails, `claim()` answers the store's own fact and sets neither `held` nor `lost`, so a later call of it tries again, and the fourth and fifth rows of decision 9 hold. `current_run` answers `None` for a closed run, so a task the call left behind is outside it.

### 7. The given answer is checked inside the policy that asked, and one that does not fit ends the asking

Only `interrupt` holds the schema's type. So `recall` may answer `Offered` where it answered `Recalled`. `interrupt` then calls `schema.check(answer)`:

- **It fits.** `run.used` becomes the bytes, and `interrupt` returns `schema.read` of them, as it would for a recorded answer. So a policy never sees a value the row could not give back.
- **It does not.** The words of the `ValueError` go to the context, and `interrupt` raises `AnswerRefused`, a private `BaseException` in `src/vfs/decisions.py`.

`Verdict` gains `unfit: str | None`. `judge` reads it from the context when the policy ends, so a policy that swallows the signal does not hide it. No later policy is asked. `_admit` answers `vfs.invalid` with those words.

**Nothing is claimed or recorded for it.** A run that already holds the claim, because a thing took another way than before, sets `stopped` on the outermost thing with the refusal. When the run has ended, `resume` puts the job back by `stop_again` with the stored question, no work and `answers=None`. Reason: the plan's rule. Inside a lone call the claim cannot be held then, so only parts 8 and 9 meet it. A put-back that is lost sets `lost`, and the second row of decision 9 then holds.

### 8. What `_admit` does in a `Run`

**Which steps the run is about.** `_admit` works it out once, at its head, and hands the run or `None` on to the `recall`, to `stop_call` and to `store_stop`. None of them reads `current_run` again. Inside a `Run`, a step is one the run is about when either holds:

- it is the step of the call whose id is `Run.call_id`, by `current_call()`;
- a running thing of this file system stands around it, and the outermost one was started by the call whose id is `Run.call_id`; a thing that a re-ranker or another call beneath the lone call started is none of the run's.

A call made while a policy is asked (`fs in ctx.consulting`), or inside `within` (`fs in ctx.inner`), is never one, whatever stands around it. Nor is a call that something else makes beneath the lone call, such as a re-ranker's.

A step the run is not about is admitted as it is outside a `Run`. It gets no key, no recall and no seen vids, it takes no claim, and a stop of it is a job of its own. A thing that has stopped still answers it, as part 4 rules.

Reason: the policies are asked again at a resume, and a policy may read or write the file system as the system authority. The preview of a second question is read through the public verbs. Neither is what the person approved. Taken for the lone call, a policy's read would spend the approval, and its write would use up the job's key. The mark singled out the one edit among the four calls that passed `_admit`, with the log on and off (EXECUTED, about).

**A step inside a stand-in has no place.** Where a `CannotStop` stands among the things, no answer is given or recalled for the step and it is not the job's own. A policy that asks about it is refused as part 4 rules. Neither `place()` nor `answer_holds` is asked of any thing around it. So a script that runs itself with the same arguments is not let through by the answer given for the first run.

Outside a `Run` nothing changes but one context variable read. For a step the run is about, in this order:

1. A thing that has stopped, and a call made while a policy is asked: as part 4 rules.
2. **The key** of decision 10 is given to each slot.
3. **The kept answers.** `looked` is set for the lone call. The lookup runs for a caller's key as today, and for the job's key only on a second claim, since no earlier run can have kept an answer before a first one (decision 12). It runs whether or not a policy matches. A call with no slot, such as an `exec`, goes on to step 4. For the lone call with one slot or more, the first that holds:
   - A lookup gave a failure that may pass (decision 9). `_admit` answers those failures, with no claim. No policy is asked and nothing is dispatched. Beneath a running thing a failed lookup is treated as today.
   - A lookup gave any other refusal, such as `sent before with other arguments`. `claim()`, then that refusal. On a second claim it is in doubt (decision 11).
   - Every slot is answered. `claim()`, then the merged answer.
   - On a second claim, some slots are answered and some are not: decision 11's rule for a part of a batch.
   - On a first claim, the slots that are left go on, as today.
4. **A second claim** of a change or an `exec` that may not run again ends in doubt (decision 11).
5. **The proof of rights** as today, and also where no policy matches. A refusal of every part is returned with no claim. For the lone call, the proof of a part, or of a pair of a copy across mounts, may give a failure that may pass (decision 9). Then `_admit` answers those failures and no others, with no claim, also where every part was refused. No policy is asked and nothing is dispatched. A part refused for another reason is cut away as today.
   - One case goes on: a first claim where the step that is left has the step digest stored with the job. The mount was away at the stop too, so the answer was given for exactly what is left. The failure is then one of the facts of the answer, as at the stop. A call with a key of its caller's is held back by step 3 before this, since a part whose kept answer cannot be read may have been made already.
   - Reason: a mount that is away for a moment is no change of the step. Without this rule the policy was shown one path of two (EXECUTED, proof). A policy that asks about every change would ask again about half of the call, and one that asks only about the mount that is away would ask nothing, so step 10 would end the job.
6. **The policies**, with the recall. No matching policy is an allowance.
7. **An unfit answer**: decision 7.
8. **A denial**: `claim()`, then the refusal.
9. **A stop**: decision 12.
10. **An answer nobody asked for.** `given` is set and `used` is not, or this is a second claim and `question` is not in `recalled`; and the step is the lone call's, or inside a thing the job's own. `claim()`, then `vfs.conflict`: `no policy asks the question that was answered, so the call was not made; make it again`. The step does not run. Part 8 puts `"unasked": True` in the fact's `data`, by which a line's command prints its words.
11. **An allowance.** `claim()` when `used` is set, or when the verb is in `WRITE_GATED_OPS`. An `exec` alone is no reason, since the thing it starts claims for itself.
12. The kept slots gain the seen vids, when decision 14 says that they belong to the step.
13. The second look and `let_through` of part 4's decision 6, with no await after them. The claim is taken before them.

A kept answer is told from a refusal by its success: a call that was refused keeps nothing (EXECUTED, keys).

What `claim()` answers when it is not `None`, a loss or the fact of a store that failed, is the answer of the step, in every place above, and nothing is dispatched.

Both runtimes' `has_exec_policy` answers true inside a `Run`, so that the `exec` of a tool whose policy was removed while its job waited still reaches `_admit`.

The three routes that dispatch their own `kwargs` dispatch the arguments of the slot `_admit` kept instead. So a key and a vid that `_admit` adds reach every storage call by one way.

Reason for 10: a policy that was removed or changed while the job waited no longer says what the yes was for. The job source's decision 19 rules it, and the planned page lists it.

Why the claim stands there: what a run does before is reads, so two runs may both do it. Twelve resumes from two file systems, with the claim after `_admit` and before the dispatch, made one change and lost eleven times, on both engines (EXECUTED, rivals).

### 9. How a resumed call ends

`resume` reads the run when the call has returned. The first row that holds is the end.

| The run | What is written | What `resume` answers |
|---|---|---|
| The answer did not fit | nothing, or decision 7's put-back | the `vfs.invalid`, with the waiting job |
| The claim was lost | nothing | The row is read again. A finished or cancelled job answers as decision 5's table. Any other is the `vfs.unavailable` there. |
| The call stopped again, and waits | decision 12's `stop_again` | the waiting answer, with the job and its new question |
| No claim, one failure or more, and every one may pass | nothing | the failure, with the job as it stands |
| A second claim of a change, one failure or more, and any one may pass, with the claim held or not | nothing | the same |
| No claim, on a second claim of a change or an `exec`, and `looked` is false: the gate refused it | `claim_job`, then `finish_job` | in doubt (decision 11) |
| No claim, for any other reason, such as a right that was lost or a read made again by a second claim | `claim_job`, then `finish_job` | the answer of the call |
| The claim is held | `finish_job` | the answer of the call |

Part 9 adds a first row: `Run.other`, a member it adds, is set and the claim is not held; nothing is written; `resume` answers that failure, with the job as it stands.

**A failure that may pass keeps the approval.** A storage that is away while the rights are proved, for the whole call or for one part of it (decision 8, step 5), has decided nothing, and a person should not be asked twice for it. `may_pass(error)` in `resuming.py` is true of an error whose `retryable` is true or whose `retry_class` is `RetryClass.transient`. Both are read, because a transport that failed leaves the first false (EXECUTED, about). A failure is an entry of the severity `error`: the mark `vfs.replayed` is none.

**The claim made at the end** passes the given answer where it was used, and `None` where it was not. Part 3 needs a claim before a finish. When it is lost, the second row holds.

**Every answer that follows decision 3's table carries the job**, by `with_job`. One whose job still waits is `interrupted`, with the fact `vfs.interrupted` first and the reason after it. So a host's loop of `while result.interrupted` asks again after an answer that did not fit. An answer before that table, and one that refuses the asker, holds no job.

**The honest limit**: a finished job answers what was read when it was carried out, and a preview shows what was read at the stop. Neither is judged again, so a right taken away meanwhile hides neither until the job lapses.

**The job on a finished answer** is the row the claim held, with the state `finished`, or `running` where the finish was not stored.

**The result** is kept by `src/vfs/jobs/results.py` as `{"format": 1, "op": ..., "answer": ...}`, the answer being `to_payload(include_bytes=True)` with the job left out. It is read by `ANSWERS[op].from_payload(..., strict=True)`. The verb is in the record because a line's row names the step that asked and not `cli`. Over all 29 routed verbs and `cli`, 36 answers and refusals came back equal (EXECUTED, answers). A result that cannot be written is replaced by its verb's empty answer with the same errors and one `vfs.internal` warning, `the result was too unusual to keep`. The codec runs on the offload pool. The replay codec is not used: it belongs to the database adapter, and reads back only a success (READ, `src/vfs/storage/backends/database/replays.py:695`).

`finish_job` gives a warning when the store failed. It is added to the answer, and the answer is still the call's own. The job then reads `running` until its lease ends, and decision 11 finds the change.

A call that is cancelled, or that raises, after the claim writes no result. The lease ends it, and decision 11 follows. Before the claim it leaves the job waiting.

### Once, and on what was shown

### 10. A resumed change is sent under a key made from the job's id

The key is `digest(["vfs.resume.1", job_id])`, 64 characters, which the rule of a request key admits (EXECUTED, keys). `_admit` gives it to the slots and not to the public call, so no argument, no step and no digest shows it. It is given when all of these hold:

- the step is the lone call's, and nothing runs around it;
- the verb is in `KEYED_OPS` and its caller sent no key;
- every slot's mount keeps answers, by `keeps_answers`, and no part of the call crosses mounts.

A caller's own key stays as it was, so the caller's own resend later finds the answer. Another authority that sent the same text would name another answer, since the request id is over the caller (EXECUTED, keys).

The key is one for the whole life of the job. A call that stops again was not made, so nothing is kept under it. A second claim of a change never stops again (decision 12), so a run that may have made a change is always followed by a second claim, which looks.

Reason for `_admit` and not the public argument: a public key is refused outright where one mount keeps no answers, and the mounts are known only there.

### 11. A second claim runs a call again only where a kept answer decides

The answer passed to it is not used: the job holds one already, or ended with its question never asked. A `Cancel` still ends the job.

- **A kind that is not `call`.** `resume` claims, finishes the job as in doubt, and runs nothing.
- **A read** is made again. It changes nothing.
- **A change or an `exec`** is made again only when it carries a key, its caller's or the job's, that decides. Every slot's mount keeps answers, takes the seen vids apart where the call has any (decision 14), and has the answer or cannot have lost it.

"Cannot have lost it" is `now - claimed_at < replay_hours - 1 hour`, for the mount with the shortest time. Past that, `_admit` still looks. An answer it finds is returned. A slot with none ends the job in doubt.

In doubt is: `claim()`, no dispatch, and `classified(ErrorKind.in_doubt, path, retryable=False)` with `the resume that carried this call on did not end, so whether it changed anything is not known`. It is the job's stored result.

| The process died | With a key | With none |
|---|---|---|
| before the claim | the job waits as before | the same |
| after the claim, before the commit | the second claim makes the change, once | in doubt |
| after the commit, before the finish | the second claim answers the kept answer, with `vfs.replayed` | in doubt |
| after the finish | the stored result | the same |

The two middle rows ran on both engines with twelve second claims each: one line was in the file each time. With no key there were two (EXECUTED, rivals). A second claim that the gate refuses, before `_admit` could look for the kept answer, is in doubt too, since the first run may have made the change.

**A part of a batch.** A second claim that finds a kept answer for some slots and none for others ends the job there. `claim()`, no policy is asked and nothing is dispatched. The answer is the kept parts, merged with the in-doubt fact above at the first path of each part that has none.

Reason: the answer was recorded for the whole of the batch. As built, the policy is shown only the part that is left (EXECUTED, about), whose digest is another, so the person's yes would be dropped and the part asked about again. That stop would lose the time at which the kept part was made, and the part would go out with no seen vid. The fact is in doubt and not "not made", because the first run sends the parts side by side and may still hold the other one open.

**A first run may still be at work.** A lease ends after 300 seconds, and the first run's transaction need not. No lookup can tell a run that died from one whose transaction is open. With the first append held open after its claim of the key, a second send answered a `vfs.conflict` that says it is retryable, `another send of this request_key is still running`. A second send that a policy denied was answered the denial. The first then landed, and a third send was answered the kept answer (EXECUTED, at work). So on a second claim of a change:

- **A failure that may pass**, that conflict among them, writes no result, before the claim or after it. The job stays as it is until its lease ends, and the next resume looks again.
- **Any other refusal** is stored with one warning more, `classified(ErrorKind.in_doubt, path, severity=Severity.warning, retryable=False)`, with `an earlier resume of this call may still be at work, so whether it changes anything is not known`. `resume` adds it when it settles the run. An answer that is in doubt already does not get it.

**The trait `replay_hours`** says how long a storage keeps an answer: a whole number of hours, as text. The database storage declares it where it declares `replay`. A storage that keeps answers and declares none is taken to keep them for 0 hours here. `TRAIT_VALUES` holds a set of words for each key, and this one is a number, so `src/vfs/storage/protocol.py` gains `TRAIT_NUMBERS`, the keys whose value is a number, and the drift tests hold the two together to be `TRAIT_KEYS`.

### 12. A run that stops again puts its own job back

`store_stop` of part 4, handed a run by `_admit` or by the outermost running thing, calls `stop_again` on the run's job in place of `store_job`. `stop_call` and `store_stop` each gain the keyword `run: Run | None = None` for it. The interrupt's id is made over the same job id. For a lone call the work is the new seen vids and the same body. A job of another kind that stops at the empty place passes `work=None`, as part 3's decision 11 has it.

- **The answers.** `answers` is the whole list to keep: the old one, without those that the last rule of this decision drops, and with the used answer where `used` is set, with `answerer_of` whoever gave it and the time. When that is the old list as it stood, `answers` is `None`. A given answer that was not used is dropped.
- **An answer that was dropped** because the step or the question is another adds one warning to the answer: `vfs.conflict`, `what was asked about has changed, so the answer was not used`.
- **A second claim of a change never waits again.** Where a policy stops it, because the policies or the step are not what they were, `_admit` takes `claim()` and answers decision 11's in doubt. Reason: `stop_again` clears the time of the first claim (part 3, decision 11). The next resume would then be a first claim, which looks for nothing, although the run before the lost one may have made the change. An `exec` has ended in doubt before a policy is asked.
- **A second claim of a read** may stop again. It takes its claim first, since a job that runs may be put back only by its holder.
- **`lost`** makes the run lost, by `claim()`'s rule, and `resume` answers as decision 9.

**An earlier approval does not pass to a file that has changed since.** Two policies ask in turn. The first is answered, and the second then stops the call, with a new preview. When an answer at the place of this stop was used or given back in this run, by `used` or `recalled`, the seen vids of the new preview are compared with those the job held. This is done only where the new stop stands at `seen_place`, the place the held vids belong to. A thing that went on and stops at a later place has made the earlier step, and its own change is no reason to refuse. Where a path has another, the call is not stopped: `claim()`, then `vfs.conflict` at that path, `the file changed after its change was approved; make the call again`. Reason: without it the new vids would replace the old, and the first person's yes would cover text that person never saw.

**An answer lives only as long as the vids it was given on.** Where the new vids replace the old and no comparison was made, the recorded answers at the place of this stop are dropped. For a lone call the list is then empty, so every answer its job holds was given on the vids it holds. The people are asked again. A stop that passes `work=None` replaces no vids and drops nothing.

Reason: a step can become another and then the first one again. Two policies ask about a write over two mounts, and the first is answered. The right to the second mount is then taken away, so the job stops about the first mount alone, over a file that has changed. When the right is given back, the step has its first digest again (EXECUTED, proof, for what the policy is shown and for the vids). Had the old answer stood, it would have been given back, and the vids compared would have been those of the stop between. The first person's yes would then cover text that person never saw.

### 13. A `Cancel` ends the whole job without making the call

It is taken before any policy runs, by `cancel_job` with `answerer_of(authority)` and the reason. It answers `cancelled_by(path, who, reason)`, at the job's first path. A lost one begins again at step 2 of decision 5.

On a job whose lease ended it also ends the job. The stored result then holds a second fact, decision 11's in doubt, because the call may have been made.

On a job of another kind it does the same in this part. Part 8 adds what a line had printed, by the `result` that `cancel_job` takes. For that `Running` gains `printed(fs, journal)`: for a job that is not a `call`, a `Cancel` then reads the saved part and the journal, makes the thing, awaits `printed`, and hands its answer to `cancel_job` as `result`.

### 14. The seen vids go to a storage as `seen_vids`, judged as preconditions and left out of the fingerprint

The saved part holds a vid, or `absent`, for each path the preview showed. `_admit` routes them to the kept slots of one step, as `routed_vids` routes a caller's, in each mount's own paths. That step stands at `seen_place`, and its step digest is the one stored with the job's question or with a recorded answer at that place. For a job of the kind `call` it is always the job's own step. A job of another kind that stopped again at the empty place waits there, while its vids still belong to the earlier step (part 4, decision 9).

`write`, `edit`, `delete` and `move` of a storage gain the keyword `seen_vids: Mapping[Path, VidOrAbsent] | None = None`, behind the trait `seen_vids` with the one value `judged`. `judges_seen_vids(storage)` in `src/vfs/storage/protocol.py` reads it, as `records_changes` reads a session's.

**The database storage** judges a path by the caller's own `if_vids` where that names it, and by `seen_vids` otherwise. Four rules:

- **They are no part of the fingerprint.** They are not in `WriteCall` and its three fellows. So a caller's resend of a keyed call finds the answer.
- **They play no part in the rights a change needs.** `write_needs` reads `if_vids` alone (READ, `src/vfs/storage/backends/database/judgements.py:91-103`). Reason: `absent` from a caller lowers the rung of a write, and what was judged at the stop must be judged again.
- **An `append` that saw nothing** holds that nothing is there. `write_prelude` refuses a caller's `absent` with an append (READ, `:122`), and does not look at `seen_vids`. `append_rows` already creates or refuses by `expected` (READ, `src/vfs/storage/backends/database/writes.py:398`, `:448`).
- **A key for a directory** of a `write` is not judged, as today no directory's is.

**The kernel leaves out** what its own call will change. In a move of several pairs, a source is not held when it is a path that an earlier pair named, or lies above or beneath one. A move of a file into a folder, and then of the folder, was refused as a conflict when the folder's vid was held, and done when it was not (EXECUTED, vids).

**A storage without the trait** that issues vids is sent them as `if_vids`, the caller's own winning, without the directories and without the `absent` of an append. A storage that issues none is sent nothing. On the first, a second claim of a call with seen vids is in doubt, since its fingerprint would differ.

The storage's own words refuse a file that moved: `vfs.conflict` for an edit, a write, a delete and a move, and `vfs.exists` where a file has appeared at a path that was shown as new (EXECUTED, vids, both engines alike).

**The honest limit is a folder.** Its vid changes when something is made directly in it, and not when a file in it is written or when something is made two levels down (EXECUTED, vids). So an approved delete of a folder removes what is in it at that time. A guard over a whole tree is left to be added.

A `copy`, a `mkdir`, a `restore` and a `grant` hold no vid. Their preview shows no text.

### 15. The call is judged again as any call is, and so is everything it starts

The resumed call is the public verb. It passes the gate, the mount's masks, the proof of rights and every policy, as its stored authority. A right that was lost, a mount that became read-only and a policy that now denies each refuse it.

Nothing is dispatched inside `decisions.within`. The job source's decision 22 did that, and a script that a person had approved then ran with no policy asked about anything it did. Here an approved `exec` answers one question: may this run. Each call its script makes is judged, through the same `_admit`. Once part 8 lands it is at a place of its own, and until then it is inside a stand-in, where nothing is let through by the answer that was given (decision 8). This is the end the approved-exec source asked for, by its choice 1's cleaner side, so `decisions.outside` is not made.

### 16. The words of a denial name the person

`policy_refusal` gains `answered: Mapping[str, Answerer]`, from an interrupt's id to who answered it. A `Refusal` whose `answered` is in it becomes `denied_by(path, who, reason)`. The reason is left out when it is part 4's constant for a no without one. Every other refusal is as today. The run fills the mapping from the recorded answers and the given one.

A policy that asks by `interrupt` and denies for its own reason, such as a ticket of the wrong form, is a policy's denial and reads as one.

### The list

### 17. `jobs` shows a person what is asked of them, and the system everything

| The caller, `authority` or the kernel's default | What `list_jobs` is asked |
|---|---|
| The system | every job |
| One person, as itself or through a service | `subject` that person |
| Several people | `subject` the first in sorted order, and `owner` this authority's `owner_key`: the jobs made for exactly these people through this actor. Each of them, asking alone, sees every job of the room. |
| No person, or an actor of the kind `user` that is none of the people | nothing; an empty page |

- `state` is one of `JobState` or `None`. `limit` is an `int` from 1 to `JOBS_PAGE_MAX`, 1,000, and `JOBS_PAGE_ROWS`, 100, when not given. Both constants are in `src/vfs/jobs/listing.py`.
- An argument that is not lawful raises `ValidationError`, by `session_error`, and a store that failed raises the class of its kind. `sessions` does the same (READ, `src/vfs/session_records.py:314-327`).
- The order of a person's page is what lapses first, and the page says so.

Decided 2026-12-25: "the jobs it started and the jobs it may resume" becomes the jobs of the person. Each job has a person, and a job a caller started for that person is among them. A service that acts for Ada sees every job that waits for Ada. It holds no more than she may read.

### The host's own graph

### 18. The LangGraph recipe is run as a test, against a stand-in

The section "Use It Inside a LangGraph Application" stands, and its loop passes `interrupt=waiting.id`. `tests/documentation/test_graph_recipe.py` takes the fence's own text and runs it. `langgraph.types` is a module the test makes, whose `interrupt` raises a private exception until an answer is put in, and then returns it; the node is run again from its top, as that library does. No dependency is added.

It holds that the node's second run joins the waiting job, that the file changed once, and that an answer of the wrong shape asks again.

### 19. The exports

`vfs` exports `interrupt` and `require_approval` from `vfs.decisions`, and the module `policies`. `Offered`, `AnswerRefused`, `Run` and everything in `resuming.py` are private.

## Cost

The plan's figures: 1,500 stops a day, 37,500 at the ceiling, about 5 a second at peak. One resume a stop.

| What | Arithmetic | Figure |
|---|---|---|
| A call that no job is about | one context variable read more | no statement |
| A resume | find 1, claim 2, finish 2, on the kernel's store | 5 statements; 7,500 a day; ceiling 187,500, about 25 a second at peak |
| The kept answer of a change | the statements a keyed call has today | one row and its pages a resume, for `replay_hours` |
| A saved part of 40 MiB | 40 pages, one statement for each 16 | 3 statements, and the body in memory once |
| A result of 10,000 rows | one payload, off the loop | in the row or in 1 MiB pages |
| `seen_vids` of 10,000 files | the snapshot the write reads already | no statement |
| A list | 1 statement, 101 rows | 1,001 at most |
| A second claim | the same, and one lookup a mount | one per lost process |

No transaction is open while the call runs, and none is open while a policy runs. A claim and a finish each hold one job's row for a commit. No read verb reads these tables, so none waits on them. The nightly batch runs as the system and is never stopped.

## Left as it is

- **The retry of a refused change.** A resumed call that a storage refuses after the claim ends the job, a conflict among them. The approval was for one try. The caller makes the call again and is asked again.
- **The lease** is not renewed (part 3, decision 10). A call longer than 300 seconds may meet a second claim. For a keyed change the storage's own claim of the key lets one through, and decision 11 says what the job's record then holds. For an `exec` the second is in doubt, and the first still answers its own caller.
- **A second question** is one more job state and no more: one job waits on one question at a time.
- **The keyed store.** Its lookup, its claim and its fingerprint are not changed.

## Tests

Each is written first and seen failing. A test of the claim, the seen vids or the second claim runs on `BOTH_ENGINES`, the Postgres leg among them. Time is moved by `SteppedClock`. Two processes are two file systems over one root database.

**`tests/base/test_resuming.py`**, new:

- `test_an_answer_from_another_file_system_carries_the_call_out_as_its_caller`: the version row's author and the log's row name the stored caller; both rows hold the job's id; there is no row for `resume`; 5 statements on the store.
- `test_each_verb_that_can_be_stopped_is_carried_out_by_its_answer`: the 25 step classes; the answer equals that of the same call made with no policy, but for the job and the vids.
- `test_of_twelve_resumes_one_makes_the_change`: an append; one line; eleven answer `vfs.unavailable` or the stored result.
- `test_a_finished_and_a_cancelled_job_answer_again_and_write_nothing`.
- `test_an_answer_that_does_not_fit_changes_nothing`: the row's revision is the same, the policy that swallows it changes nothing, the next answer is taken, the reply is `interrupted`.
- `test_an_answer_for_another_question_is_not_used`: two policies ask in turn; a second yes with the first id is `vfs.conflict`, and the job still waits. It guards against a yes that nobody gave.
- `test_a_step_that_changed_is_asked_about_again_under_another_id`: a mount's part is refused for good at the resume and was not at the stop; the warning; no answer recorded; the new preview holds lines, which only a read of its own can give it.
- `test_an_answer_nobody_asks_for_does_not_run_the_step`: the policy removed, and one that now allows; `vfs.conflict`; the file as before; the job finished. Mutant: `_admit` returns early when no policy matches.
- `test_a_denial_names_who_gave_it_and_the_reason`, through a service, as the system, and one recorded at an earlier stop; a policy's own denial after an answer reads as a policy's.
- `test_a_second_policy_stops_the_same_job_and_keeps_the_first_answer`: one row; the first policy is not asked of a person again.
- `test_an_approval_does_not_pass_to_a_file_that_changed_before_the_second_question`.
- `test_an_approval_does_not_come_back_after_the_step_was_another`: a write over two mounts and two policies that ask. The first is answered. The right to one mount is taken away at a resume, with the other mount's file changed, and is then given back. The first policy asks its question again, the job holds no answer from before, and nothing is written until both are answered. Mutant: `answers=None` at every stop that used none.
- `test_a_cancel_ends_the_job_and_makes_no_call`: 0 calls of the storage; on a job whose lease ended it holds two facts.
- `test_a_failure_that_may_pass_leaves_the_job_waiting`: a storage that is away during the proof; then a yes that lands. And a batch over two mounts with one away at the proof, under a policy that asks about every change and under one that asks only about the mount that is away; and a copy of two pairs across mounts, with one destination away: the row's revision is the same, 0 policies are asked, and the next yes makes the whole change. One part refused for good beside the one that is away changes none of it. Mutant: only a refusal of every part is returned.
- `test_a_mount_that_was_away_at_the_stop_too_holds_nothing_back`: the yes for the part that was shown carries it out, the answer holds the failure of the other mount, and the job is finished.
- `test_a_transport_that_failed_leaves_the_job_waiting`: its `retryable` is false.
- `test_a_right_that_was_lost_refuses_the_call_and_ends_the_job`.
- `test_a_policy_that_calls_the_file_system_spends_no_answer`: a policy that reads, and one that appends to an audit file, as the system before it asks; at a first claim and at a second; with the log on and off. One claim, the change made once, and the policy's own append made at each asking. Mutant: every step inside the `Run` is taken for the lone call's.
- `test_a_call_made_beneath_the_lone_call_is_not_the_jobs`: a re-ranker that calls `stat` during a resumed `search`; it takes no claim and is given no answer.
- `test_a_resume_from_inside_a_call_is_refused`: from a policy, a tool's body and a re-ranker.
- `test_a_result_that_cannot_be_stored_is_still_answered`: the warning; a second claim then answers the kept answer.
- `test_a_job_of_a_kind_this_version_has_not_is_left_waiting`, by a row written with the kind `line`.
- `test_a_saved_call_that_cannot_be_read_is_internal_and_waits`; and a row that cannot be read is `vfs.internal` to the system and unknown to everyone else.

**`tests/base/test_resuming_after_a_lost_process.py`**, new:

- `test_a_change_is_made_once_wherever_the_first_resume_died`: before the claim, after it, after the commit; each keyed verb of the table; the file's version is the count.
- `test_a_change_with_no_key_ends_in_doubt_and_runs_nothing`: `chmod`, a copy across mounts, a mount with `replay_hours=0`, a storage that does not say its hours, one without the trait `seen_vids`, and an `exec` whose body counts its starts.
- `test_a_kept_answer_may_have_expired`: 22 hours, 23 hours with the answer there, 23 hours without; a third claim counts from the first.
- `test_a_read_is_made_again`, and `test_a_second_claim_the_gate_refuses_is_in_doubt`.
- `test_a_batch_that_landed_on_one_mount_ends_with_the_other_in_doubt`: 0 policies asked, 0 writes sent; the first mount's file is at the version the first run gave it and the second mount's is unchanged; the answer holds the kept rows and the fact at the second mount's first path; the job is finished.
- `test_a_lookup_that_fails_records_nothing`: at a first claim under a caller's key and at a second under the job's; a database that is away and a transport that failed; one mount, and one of two; the row's revision is the same, 0 policies are asked, and the next resume answers the kept answer or makes the change once. Mutant: any outcome of the lookup counts as answered.
- `test_a_second_claim_beside_a_first_that_is_still_at_work`, on Postgres: the first is held after its claim of the key, the second stores nothing, the first lands, and a resume after the second's lease answers the kept answer.
- `test_a_refusal_of_a_second_claim_says_that_the_first_may_be_at_work`: a policy that now denies, a right that was lost and a question no policy asks; each stored result holds the refusal and the one warning. The same refusals at a first claim hold no warning.
- `test_a_second_claim_of_a_change_never_waits_again`: a policy that now asks another question; in doubt, 0 changes, the job finished. A read stopped so waits again.
- `test_a_cancelled_caller_leaves_a_job_that_can_be_carried_on`: cancelled at the claim, in the dispatch and at the finish.

**`tests/base/test_who_may_answer.py`**, new:

- `test_each_row_of_who_may_answer`: an authority for each row of the table in decision 3, with two people, a scope that differs, and the job's actor as a person; a service that names a person of the job beside one who is not, and the job's actor on behalf of somebody else, are both answered as strangers.
- `test_a_stranger_learns_nothing_of_a_job`, the leak test: the answers for a stranger, for a person of the job beside a stranger, for a row that cannot be read, for an unknown id and for a lapsed job are equal; no part of any holds the path, the message or a name; `jobs` gives none.
- `test_a_result_holds_only_what_the_caller_may_read`: a stopped `read` of two people, answered by one.

**`tests/base/test_approved_exec.py`**, new, from the approved-exec source: `test_an_approved_script_has_each_call_judged`, with a write that is denied, an inner `exec` and a tool's call through its context, each reaching the policy; and `test_an_answer_for_a_script_is_not_one_for_what_it_runs`: under `review`, an approved script that makes the same `exec` of itself, and one that writes under a reviewed path; each inner call is refused with part 4's `why`, the inner body starts 0 times and nothing is written.

**`tests/base/test_listing_jobs.py`**, new: `test_each_caller_is_shown_its_own_page`, the four rows; `test_a_page_is_bounded_and_goes_on`; `test_an_unlawful_argument_raises_before_any_statement`.

**`tests/storage/database/test_seen_vids.py`**, new, on both engines:

- `test_a_seen_vid_is_judged_as_a_required_one`: the four verbs, one path and several, `absent`, an append, a directory's key.
- `test_a_seen_vid_is_not_in_the_fingerprint`: a keyed call with it, then the caller's own resend without it, is `vfs.replayed`.
- `test_a_seen_vid_lowers_no_right`: `absent` for a caller that may only add, at a path where another's file is.

**`tests/base/test_seen_vids_routing.py`**, new: `test_a_move_does_not_hold_what_its_own_pairs_change`; `test_the_vids_go_to_the_step_their_place_names`, with a `Run` whose `seen_place` is not its `place`, over a test's own `Running`, and with one that stops at a second place on the file its first step changed, which is stored as waiting and not refused; `test_a_storage_without_the_trait_is_sent_required_vids`, and one that issues none is sent nothing.

**`tests/jobs/test_running.py`**: `test_a_run_claims_once`: 20 callers at once, one `take`; after a loss every caller is answered the loss and the outermost thing has stopped; after a failure of the store, neither `held` nor `lost` is set and the next caller takes it. **`tests/jobs/test_results.py`**: `test_a_result_comes_back_equal`, one of each verb, and one that cannot be written. **`tests/documentation/test_graph_recipe.py`**: decision 18.

**Existing tests that change.**

- `tests/test_sync.py:413` and `:985`, `tests/test_ops.py:358`: the two management methods.
- `tests/storage/test_protocol.py:417`, `tests/storage/database/test_engine.py:194`: the numbers among the traits, and the two new keys.
- `tests/storage/test_calls.py:50`, `tests/storage/database/test_replays.py:467`, `tests/test_params.py:194`: `seen_vids` beside `filing`.
- `tests/support/base_doubles.py:163`: a double that takes `seen_vids`.
- `tests/test_package.py`: the exports. `tests/lint/test_code_shape.py`: the rungs of `vfs.jobs.resuming` and of `vfs.jobs.results`, which is that of `vfs.jobs.records`.
- Part 4's tests of an interrupt's id and of `recall`, whose call becomes the first begun inside its `in_run`.

## Scope

**In.** One pull request, green at its end.

- New: `src/vfs/jobs/resuming.py` and `src/vfs/jobs/results.py`, the tests above; `documentation/reference/python-api/jobs.md`'s new sections.
- Changed: `src/vfs/base.py` (`resume`, `jobs`, `_admit`, the three routes, `_resume_kernel`); `src/vfs/sync.py`; `src/vfs/ops.py`; `src/vfs/decisions.py`; `src/vfs/judging.py`; `src/vfs/call_log.py` (the job's id); `src/vfs/jobs/running.py`, `stopping.py`, `listing.py`; `src/vfs/storage/protocol.py`; `src/vfs/storage/backends/database/backend.py`, `drivers.py` and the four modules that judge a vid; `src/vfs/__init__.py`.

**Out.**

- `session.resume`, `session.jobs`, a session's door and its policies: part 6.
- What a line, a tool or a program does with a claim, a denial and a lost run: parts 8 and 9, and spec 6's part 14. This part gives them `Run.claim()`, `door` and `thing`, and `claim()` is tested with a test's own `Running`.
- An answer over MCP: part 10.
- A guard over a folder's whole tree, a lease that is renewed, and a list of the people who approved: none has a place yet, and each is additive.

## What the docs must say

- **[The how-to](../../documentation/how-to/interrupt-a-job-and-ask-a-person.md)**: steps 1, 2 and 4 to 6, "Cancel a Job", "Interrupt With Any Answer", "Find Jobs That Are Waiting", "Who May Resume, and for How Long" and the LangGraph section lose the mark of what is not built. Step 3 keeps it until part 6, since it calls through a session. The examples print ids and not names. A changed line of a preview is printed as its sign, a space and the text. Where [part 3 of spec 10](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-3-a-principal-has-an-optional-display-name-and-a-reply-prints-it.md) has landed and a name is written, it is `ada.lovelace`, since `Principal` refuses a space, and `Authority.system` takes no name. Where [part 7 of spec 10](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-7-every-page-and-example-runs-or-says-why-not-and-the-older-docs-tree-is-gone.md) has landed, step 7, steps 8 and 9 and the section "Resume a Job Through Its Session" move to a page under `documentation/reference/planned-api/` in the same commit, with a row of names not yet built in its index, and parts 8, 9 and 6 each move their section back. The sentence that a result over 1 MiB loses its rows goes. "Resuming does not make a new call" becomes: it makes the saved call again, once. `interrupt=job.interrupt.id` stands in each example. A folder's limit is said beside "It changes the file Ada saw".
- **[The planned page](../../documentation/reference/planned-api/jobs-and-interrupts.md)** is removed, and its text, corrected by parts 2 to 5, goes into `documentation/reference/python-api/jobs.md`, which part 2 makes. What parts 6, 8 and 9 add stays there under one heading that says it is not built. "Choices Still Open" goes. "Other Refusals" gains the answer for another question, the answer in doubt, and the warning that an earlier resume may still be at work. The page also says that a finished answer and a preview are not judged again, and that a policy's own calls to the file system are no part of a job.
- The links to that page in `documentation/reference/glossary.md:219` and `:231`, `documentation/navigation.json:88` and `documentation/maintainers/kernel-store.md:280`, and the marks beside them.
- **[The kernel's store](../../documentation/maintainers/kernel-store.md)**: what a claim is for, and the table of decision 11.
- **The docstrings** of `resume`, which says that it is never given to an agent as a tool, of `jobs`, of the four storage verbs, and of `KEYED_OPS`' neighbours in the class docstring: a resumed change writes one kept answer.

## Earlier decisions this reverses

- **Job source 16 and 20**: `resume` is a management method and not a front; it gains `interrupt=`.
- **Job source 17, 18 and 31**: no rung is asked of the answerer, and `holds_all` is not made. Ruling 6.
- **Job source 22**: no dispatch inside `within`.
- **Job source 23**: a step is not carried out again under its vids alone.
- **Job source 24**: the result is kept whole, with the verb it is read by.
- **Job source 29**: the list is a person's, not a caller's.
- **Part 4, decision 8**: what an interrupt's id is over. **Part 4, decision 13**: `Run` is not frozen, and an answer is recalled only for a step the run is about.
- **The plan, part 5**: added are a failure that may pass, which leaves the job waiting; an earlier approval held to its own preview, and dropped with it; one mount that is away, which holds the whole call back; a move's sources that its own pairs change; which steps a run is about; and, on a second claim of a change, a new question and a batch kept in part, which both end in doubt and are not asked about again.

## Not checked

- `_admit` with decision 8's order was not prototyped whole. The place of the claim, the key and the second claim were, around the real `_admit` and part 3's prototype table.
- The send beside a first run still at work was run on Postgres 16 alone, through the public verb and with no job. For SQLite the same conflict was read in the keyed store's own test (READ, `tests/storage/database/test_replays.py:1369`).
- The mark of the lone call was run with a stand-in for it. A re-ranker's call was not among those that were run.
- The probe of the answers ran on SQLite in memory. A `datetime` or a float that is not finite, placed by a storage where no type is declared, would come back as text or as nothing; no answer of the 36 held one.
- The proof of a pair of a copy across mounts that fails in passing was read and not run (READ, `src/vfs/pairs.py:295-319`). The stops of decision 12's last rule are not built: what a policy is shown, and the vids, were run without them.
- A second claim was run for one mount. For a batch over two, the lookups and what the policy is then shown were run, and the end of decision 11 was not.
- LangGraph itself was not run. That a node runs again from its top is that library's published rule.
- The rule for the sources of a move that its own pairs change was drawn from the four shapes of the probe.

## Choices to confirm

1. **`resume` takes `interrupt=`, and it may be left out.** The others are to require it, or to leave it off. Taken because the ruled form has none, and because an argument can be made required before the release at less cost than it can be missed after.
2. **A call that fails for a reason that may pass, before the claim, leaves the job waiting.** The other side ends the job with that failure. Taken because a person's yes is dear, and nothing was changed.
3. **An answer to a question no policy asks any more ends the job with a conflict.** The other side carries the call out, since no rule now stands against it. Taken because a call that is not made can be made again.
4. **A change refused after the claim ends the job**, a file that moved among them. The other side asks again with a new preview. Taken because the agent must read the new text first, and because the other can be added.
5. **A service that acts for a person sees and may answer that person's jobs, but for those it made.** The other side limits a service to what it started. Taken because ruling 34 trusts the caller's word, and an approval desk needs it.
6. **An approved delete of a folder is held to the folder's own vid, and not to what is in it.** The other side counts or reads the tree again. Taken because the cost of the other grows with the tree, and a guard can be added.
7. **A second claim of a change that a policy stops ends in doubt.** The other side asks the new question and waits. Taken because a stop loses the time that says whether a kept answer may have expired, so a change could be made twice; a column that keeps the time can be added.
8. **A second claim that finds one mount of a batch made ends the job, with the rest in doubt.** The other side carries the rest out under the first approval. Taken because the first run may still be at work on the rest, and because carrying on can be added.
9. **An interrupt's id does not name the vids that were shown.** The other side makes it over them too, so that a late yes for an earlier asking of the same question is refused. Taken because a recorded answer is looked up by its id before a preview is read, and because the case needs a step that became another and then the first again; the id can be made over more before the release.

## One line

An answer makes the saved call again, as its caller, under one claim, one key and the vids its preview showed, so that it happens once, on what was approved, or says that it cannot know.
