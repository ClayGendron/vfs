# A policy may ask its caller, and a call that names no person fails instead

A short spec, written on 2026-12-06 against `dev` at `57c61c88`, and not reviewed. It holds the part of `agents/2026-11-22-a-policy-judges-each-step/spec.md` (the policy spec) that only a stored job reads: that spec's decisions 16, 20 and 21, the stop outcome of its decision 13, and the swallowed stop of its decision 15, as its decision 22 cut them out (numbers of the policy spec before its cut of 2026-12-06; there they are now its decision 17's table, its decision 12 and its decision 14, and its table "Old numbers" maps the rest). It rests on the policy spec being built, and it is built in one pull request with the third landing of `agents/2026-11-22-a-job-is-interrupted-and-resumed/spec.md` (the job spec, decision 39, "Interrupting and resuming a step"), because its code reads the job spec's signals `Interrupted` and `AnswerRefused` and sets its asking context. The text of each part was written in the policy spec's draft of 2026-11-22, which git holds at `2a3aacfa` under the same path; it is rewritten here to the rulings of 2026-12-05.

## The outcome wanted

A policy that needs an answer before it decides awaits `interrupt` or `require_approval`. The step stops, the job spec stores a job, and the caller is handed the question. When the caller resumes with an answer, every policy is asked again, and the step runs only when every policy allows and the policy that asked has read the answer. A call whose authority names no person cannot be stopped: its step fails, and no job is stored.

## Builds on

- The policy spec: `Step`, `Decision`, `judge`, `Refusal`, `Verdict`, `decisions.py`, `judging.py`, the kind `vfs.permission_denied.policy`, and failing closed.
- The job spec: `interrupt`, `require_approval`, `Run`, the asking context, `Interrupted`, `AnswerRefused`, `store_job`, `resume`, and its decision 30.
- Ruling 7 of `agents/2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md`: a call whose authority names no person is never interrupted; its step fails, and no job is stored.
- Ruling 34 of the same table: vfs is a kernel; a step that needs approval asks its caller, the caller's answer is taken, vfs serves no approval page and does not establish that a person answered.
- Rulings 62 and 69: a policy stays `async` and awaits the free function `interrupt`.

## Decisions

### 1. `judge` gains a stop outcome, and the strictest answer is deny, then stop, then allow

`judge(step, policies, *, run=None)` gains `run`, the job spec's `Run`, passed through unread. `Verdict` gains `stopped: tuple[str, BaseException] | None = None`, the first policy stopped and its `Interrupted`, and `unfit: BaseException | None = None`, an `AnswerRefused`. `Refusal` gains `answered: str | None = None`, the id of the interrupt whose answer denied. `Decision` gains `answered`, the id `require_approval` records. Each is a field with a default, so no caller of the policy spec changes.

Around each policy `judge` enters the job spec's `asking(run, step, policy.name)`. After the last policy: if any denied or failed, the step is refused, every signal is dropped and no job is stored; else, on a resume, if nobody asked for the answer the resume carried, the step is not run (decision 3); else, if any was stopped, the verdict's `stopped` is the first in order; else the verb runs. An `AnswerRefused` ends the asking at once, and the job spec answers `vfs.invalid` and leaves the job as it was.

Reason: the policy spec's decision 12 fixed the order and the rule that every policy is asked in every pass; this adds the one outcome it could not have without the job spec.

### 2. A policy that catches its stop and goes on fails closed

A policy that catches `Interrupted` and returns anything fails, with `data["failed"]` of `"swallowed"`, one `WARNING` on `vfs.decisions`, and the detail `the policy <name> went on after it asked its caller, so the step was refused`. The asking context records that a stop was raised inside it, which is how the swallow is found.

### 3. A resumed step is a new pass, and an answer nobody asks for again never runs the step

The rule of the draft's decision 16 stands as written there: every policy is asked again; `interrupt` returns the answer on record; a policy that now denies, or another that now denies, denies; a policy that now asks for the first time interrupts again; and when the policy that asked no longer asks, or is no longer among those asked, the step is not run, and the job spec's decision 20 ends the job with `vfs.conflict`. The caller's rights are not proven again before the policies of a resume; the storage judges them at the dispatch (the job spec's choice 15).

### 4. A call whose authority names no person is never stopped, and its step fails (ruling 7)

"Names no person" means the authority holds no subject of kind `user` (`src/vfs/authority.py`, `PrincipalKind`). The system authority is never shown to a policy (the policy spec, decision 15). The other such callers are the anonymous caller, a service acting for itself, and a call on behalf of subjects none of which is a user.

The `Run` the kernel makes for such a call is marked as one that may not be interrupted, as the job spec's decision 30 marks the system authority's. A policy that awaits `interrupt` in it is stopped with a refusal, not an `Interrupted`. The remaining policies are still asked. After the last: a denial or a failure refuses the step under `vfs.permission_denied.policy`, as always; otherwise the step fails with `vfs.invalid` and the detail of the job spec's decision 30, "the system authority is never interrupted; make this call with the authority of the person or agent the work is for", generalised to "a call that names no person is never interrupted; make this call with the authority of the person or agent the work is for". No job is stored.

Reason: the ruling. A nightly load made as a service would otherwise stop and wait at night for an answer nobody is there to give.

### 5. `policies.review(paths=...)` asks its caller before a change under its paths

The draft's decision 20 stands, with its words rewritten to ruling 34. It is typed `Mutation | ExecStep`. For a `Mutation` that touches one of its paths it returns `await require_approval(f"A change under {path} needs approval.")`; for a run, `await require_approval(f"A run of {step.tool} needs approval.")`. `paths` is required and has no default. Its name is `review(` then its paths joined by `, ` then `)`. No other ready-made policy ships, and no string such as `policies="review"`.

### 6. A step turns into JSON and back, and has one canonical form

The draft's decision 21 stands: `step.to_payload()`, `Step.from_payload(payload, *, authority)`, `step.canonical()` and `step.parameters()`, the payload's form by field kind, the canonical form over `verb` and `parameters` with bodies as their SHA-256 and entries by their material columns, and the round trip for every class and form. `from_payload` reads the class from `STEPS` (or `STEP_CLASSES`, once the rewind's short spec has added it).

### 7. `decisions.guarded(fs)` and `fs._chosen(cls)`

`decisions.guarded(fs) -> bool` says, with no I/O, whether any policy is on the kernel or in the call context; the line-replay spec asks it once when a line starts. `fs._chosen(cls)` returns the policies typed for a step class, the file system's and, once the session's short spec is built, the context's after them, with the names of the latter; `_admit` calls it, and the job spec's `resume` calls it for the step it rebuilt.

## Cost

Nothing on a step every policy allows or denies: the new fields are defaults, and `asking` is one context set and reset for each policy. A payload and a canonical form are made only for a step about to be stored. At the reference deployment a review over the whole tree would be about 37 questions a person a day, which is why `paths` has no default.

## Tests

In `tests/test_judging.py`: a stop is `stopped` for the first policy stopped and the later stops are dropped; a denial beats a stop; a swallowed stop is `"swallowed"`; an `AnswerRefused` ends the asking with the later policies called 0 times. In `tests/base/test_policies.py`: an anonymous caller, a service, and an on-behalf-of call with no user subject, each under a policy that awaits `require_approval`: the step fails `vfs.invalid` with the words of decision 4, 0 jobs are stored, 0 dispatches; the same with a second policy that denies: `vfs.permission_denied.policy`. In `tests/test_steps.py`: the round trip of every class and form, and the canonical form equal for the same call made directly and through a line. The resume rule's tests are the job spec's.

## Scope

One pull request with the job spec's third landing. Out: a session's policies, and the rewind's step, each a short spec of its own.

## What the docs must say

A policy that needs an answer asks its caller, and the step waits as a job. VFS takes the caller's answer, and does not say that a person gave it. A call that names no person is never stopped: its step fails. The glossary's Policy row "Ask its caller" loses "this part is not yet built".

## Not checked

- No probe was run for this spec. Its parts were probed by the draft of 2026-11-22, against an older tree.
- Whether the job spec's decision 30 is reworded to "a call that names no person" by that spec's own rewrite, or keeps the system authority alone and lets this spec's refusal stand beside it.

## Choices to confirm

1. **A call that names no person, and a policy that would stop it: are the other policies still asked?** Taken: yes, so a denial wins and the caller is told every reason; the other answer ends the pass at the first stop.
2. **The kind of that failure.** Taken: `vfs.invalid`, the job spec's decision 30. The other answer is `vfs.permission_denied.policy`, which would say a rule refused when the call's form is what is wrong.

## One line

A policy may await an answer from its caller, which stores a job and asks again at the resume, while a call that names no person cannot be stopped and fails instead; this is built with the job spec's third landing.
