# A step that asks is stored as a question, and its work resumes from that step: the plan

A plan, written on 2026-12-25 against `dev` at `0b0dbfda`, and [reviewed](reviews/part-1-spec-review.md) once on 2026-12-25 and amended. It is not a spec, and nothing it plans is built. It writes out the part of spec 3 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A step can be stopped, asked about and resumed", that is not on `dev`, as nine parts after this page. Its first part, the policy that allows or denies, landed in pull request 130. Each of parts 2 to 10 is a spec in this folder, written to [the spec template](../templates/spec.md), and each reads this page first.

It is converted from these sources, which stay as they are. Where a part and its source differ, the part wins. Where a part decided otherwise than this page first said, this page was corrected on 2026-12-25 to what the part decides; a sentence in a part that names such a departure speaks of the earlier text.

- [The job](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), called "the job source" below.
- [The line that replays](../2026-11-22-an-interrupted-line-replays-its-replies/spec.md), "the line source".
- [The policy that asks](../2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md), "the ask source".
- [The approval over MCP](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/spec.md), "the MCP source".
- [A session's own policies](../2026-12-06-a-sessions-own-policies-are-asked-after-the-file-systems-and-can-only-add/spec.md), "the session-policy source".
- [An approved `exec`](../2026-12-17-an-approved-exec-judges-each-call-its-script-makes/spec.md), "the approved-exec source".

Every claim about the tree is labelled. EXECUTED was run by a probe beside this page: [what reaches admission](probes/part_4_what_reaches_admission.py) ([output](probes/part_4_what_reaches_admission_output.md)) unless another is named. READ was read at the place named, at `0b0dbfda`. INFERRED follows from the others.

## The outcome wanted

An application says which steps need a person. A call that takes such a step returns at once with a question. The question is stored, so it can be answered tomorrow, from another process. When it is answered, the work goes on from the step that asked, and nothing done before it is done again.

- **An agent over MCP** makes one call and gets one answer. Where its client can ask its user, the question is shown and the same call then finishes. Where it cannot, the agent reads that the change was not approved and was not made.
- **A host developer** writes one `async` function, a policy, and handles one field of a result, `result.job`. No other call of the application changes.
- **A pipeline** that runs as the system authority is never stopped. One that names no person fails at once with words that say why. It never leaves a question nobody can answer.
- **A person who approves** reads the change itself, not only the name of a verb, and what was shown is what is carried out. If the file moved on since, the change is refused.

```python
@policy
async def ask_about_contracts(step: Write | Edit) -> Decision:
    if step.touches("/contracts"):
        return await require_approval("Change the contract?")
    return Decision.allow()

fs = VirtualFileSystem(storage=storage, policies=[ask_about_contracts])
agent = Authority.on_behalf_of({Principal("ann")}, actor=Principal("assistant", kind="service"))

result = fs.edit("/contracts/acme.md", "30 days", "45 days", authority=agent)
result.interrupted          # True, and the file is as it was
str(result.job.interrupt.preview)
# edit would change: 1 file
#
#   /contracts/acme.md
#   - Payment is due in 30 days.
#   + Payment is due in 45 days.

# another process, the next day
fs.resume(result.job.id, Approval(approved=True), authority=Authority.of(Principal("ann")))
# Edited /contracts/acme.md
```

## Terms

- **Step**: one verb call as a policy is shown it, one class per verb.
- **Ask, stop**: a policy or a tool asks by awaiting `interrupt`. The call it was judging stops.
- **Job**: the stored record of one stopped piece of work: the question, the preview, the answers so far, and what is needed to carry on. It is a record of the kernel. It is no sixth primitive, and no file shows it.
- **Interrupt**: the one question a job waits on.
- **Resume**: to hand a job an answer and carry its work on.
- **Running thing**: work that makes many calls and can be stopped at one of them: a line of the shell, a host tool, a program. A single verb call is not one.
- **Place**: where in its work a running thing asked, as text.
- **Journal**: the replies a line was given, in order.
- **Replay**: to run a line again from its first command with the journal's replies in place of new calls.
- **Seen vids**: the content identity of each file the preview showed.
- **Claim**: the one conditional update by which a resume takes a job, so that no other carries it on. It is a lease of 300 seconds.
- **The waiting place**: the place whose question the job waits on.

## The one idea

**A stopped call is a saved call.** Nothing of a run's memory is kept. A resume makes the same public call again, as the same caller, from its stored arguments, with the recorded answers standing where the questions were asked.

This is possible because of where the question is asked. Every verb passes one function, `_admit`, before a storage is reached, and that function holds every argument of the public call. That was checked for 18 verbs of 28 (EXECUTED). So the resumed call goes through the same gate, the same rights proof and the same policies, and then the same dispatch. There is no second way to carry out a change.

- For one verb, the saved call is the whole job.
- For a line, it is the line's inputs and its journal. The line is made again and is handed its old replies until it reaches the place it stopped.
- For a tool or a program, it is the `exec` call. The body starts again from its top, and each question it already asked returns its answer. It may therefore not ask after it has changed a file.

Said again: vfs never holds a call open and never wakes one up. It stores what was asked for, and asks for it again with the answer in hand.

## Rulings in force

Each is in [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md) under the number given, unless another place is named. A part restates those it rests on, with their reasons.

- From [the map of 2026-11-22](../2026-11-22-the-specs-for-jobs-and-sessions/overview.md): vfs stops, saves and returns, and never asks a person or waits. No memory snapshot. Policies are `async` only. One waiting interrupt a job. Every interrupt has a schema, with `Approval` and `Choice` ready-made. `resume` is the only call that answers. The system authority is never interrupted. The kinds are `vfs.interrupted`, `vfs.interrupt.denied` and `vfs.interrupt.cancelled`. Text an agent reads never invites it to resume.
- 3: a session has `write_guard` only, and a call outside a session carries no guard. The line source's decision 28 falls away.
- 4: a waiting job lapses after 7 days. This is apart from the later ruling that files, calls and sessions are kept a year.
- 6: any one subject of kind `user` of the call's authority answers, as itself or through a service. The actor does not, unless it is one of them. Nobody outside answers. No right on the paths is asked for. This replaces the job source's decisions 7, 17, 18 and 31 where they speak of a rung.
- 7: a call whose authority names no person is never interrupted. Its step fails and no job is stored.
- 8: other approvers wait until after 0.1.0. 9: the system authority may answer any job, recorded as its own.
- 12: a cancelled line returns the output it printed before its stop, with status 130. A walk that cannot replay does not stop the cancel.
- 13: the call log is not the ledger. Nothing resumes from it.
- 34, 35, 36: vfs is a kernel and takes the caller's answer as given; over MCP every call is on behalf of someone; an answer through MCP's own exchange is recorded as the subject's own, and no tool answers a job.
- 42, 45: a call over MCP uses no session. A draft that would change this, [a session for a served request](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md), is not ruled and not relied on.
- 61, 62, 63, 64, 66, 69: a tool is handed a context; a plain tool runs on a thread; a waiting tool call is the same call while its name, its manual and its `version=` are the same; `approval=True` holds a tool back; a tool of either kind asks by `ctx.interrupt`; the free `interrupt` is a policy's.
- From [spec 2's plan](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/plan.md): the job's builder fills the call log's `job_id`.
- From [spec 4's part 7](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/part-7-a-rewind-removes-the-named-turn-and-every-later-one-with-what-they-were-shown-puts-the-shell-where-the-last-kept-turn-left-it-and-changes-no-file.md), decision 10, and [part 8](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/part-8-a-fork-copies-the-turns-before-the-cut-shares-every-file-and-carries-what-was-shown-and-the-shells-state-only-to-people-who-were-all-in-the-session.md), decision 14: a rewind cancels the waiting jobs of the turns it removes, inside its own transaction; a fork takes no job.

## What the tree holds on `dev`

**Built, and given no part.**

- Policies that allow or deny, at every verb: `Decision`, `policy`, `PolicySet`, `within`, `consulting` (READ, `src/vfs/decisions.py`), `judge` (READ, `src/vfs/judging.py`), and one call site, `_admit` (READ, `src/vfs/base.py:4675-4767`).
- One step class a verb, and the parameter table built from them (READ, `src/vfs/steps.py`). The source [each verb has one step class](../2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/spec.md) is built.
- One rights judgement for each changing verb, asked before a policy (READ, `src/vfs/mounts.py`, `admits_refusal`). The source [each changing verb's judgement is one function](../2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/spec.md) is built.
- A keyed call sent again gets its stored answer before any policy is asked (EXECUTED: the resend succeeded under a policy that then denied, and no policy was asked). The source [the order of a keyed resend](../2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found/spec.md) is built.
- A rewind with files shows each batch to the policies as its own verb's step (READ, `src/vfs/rewind.py:960-982`). The source [a step that is no verb](../2026-12-06-a-step-that-is-no-verb-is-judged-once-and-a-rights-proof-can-be-asked-alone/spec.md) was superseded by it, and nothing of it is left to build.
- The kernel store: a `commit`, chunked inserts, and a registry of destroyers whose own example is a table of jobs (READ, `src/vfs/kernel_store/store.py:369`, `:435`, `:621`; `destroy.py`). The prefix `vfs_job` is reserved, and the format number is 8 (READ, `src/vfs/models/kernel_rows.py:46-49`).
- `Call.job_id` and the column `vfs_calls.job_id`, which nothing fills (READ, `src/vfs/call_ids.py:93`; `src/vfs/models/kernel_rows.py:163`).

**Not built.** No name of the job, the interrupt, the preview, the resume, the journal or the approval exchange is in `src/vfs`. A policy that raises a `BaseException` of its own ends the caller's call with it, and the file is not made (EXECUTED). `fs.session` takes no `policies=` (READ, `src/vfs/base.py:1217`). `@tool` takes `name`, `deadline` and `stdin` and neither `approval` nor `version` (READ, `src/vfs/tools.py:165`). A connected server's question is answered 126, "the tool asked a question, and no answer can be carried yet" (READ, `src/vfs/mcp_servers/owner.py:1016-1023`). The shell's boundary has no `denied` reply and no fingerprint of its build.

**Written ahead of the code.** [The how-to](../../documentation/how-to/interrupt-a-job-and-ask-a-person.md) and [the planned reference](../../documentation/reference/planned-api/jobs-and-interrupts.md) already describe this work, and each part makes a named section of them true.

- Of the how-to, part 4 makes steps 1 to 4 true, and part 5, which exports the names, drops their "not built" marks; part 5 makes steps 5 and 6, with the cancel, the other answers, the list, who may resume and the LangGraph section; part 8 makes step 7, and part 9 steps 8 and 9. The sections on combining policies and on the system authority are part 4's. Step 3 makes its calls through a session, so it is true as printed, and loses its mark, only when part 6 has landed; until then it holds for the same calls made on the file system, and so does step 4, which reads its result. Steps 8 and 9 go through a session and a line, so they lose the mark of what is not built with the last of parts 6, 8 and 9.
- Of the planned reference, part 5 moves the page out of `planned-api`, and parts 6, 8 and 9 add their own rows. Part 10 writes the page on approval over MCP.
- The kind of one verb is `call`, where the job source and the planned page say `step`, because what is stored is the call. The kind of a program is `program`, where spec 6's part 14 says `run`.
- [Part 7 of spec 10](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-7-every-page-and-example-runs-or-says-why-not-and-the-older-docs-tree-is-gone.md) moves the section "Resume a Job Through Its Session" from the session guide to the end of the how-to, whose text is this work's from then on. Its test refuses an unbuilt step inside a built page. So where it has landed and part 5 drops the guide's unbuilt line, step 7, steps 8 and 9 and that section move to a page under `documentation/reference/planned-api/`, with a row of names not yet built in its index, and parts 8, 9 and 6 each move their section back when it lands.
- Where that part has landed, a part that lands a name listed in the table "Every New Name" of `documentation/reference/planned-api/index.md` takes it out of the table and moves what the page says of it, in the same commit. The part that moves the last page out of `planned-api/` deletes the index and `test_no_name_of_the_planned_index_is_built`.

## What moved in the tree since the sources were checked

- **`_admit` holds the whole call.** The job source rebuilds a step, asks the policies in a run of its own, and dispatches inside `decisions.within(fs)`. With one call site that holds every argument, the call can simply be made again. This replaces the job source's decision 22 and the seven-way run of its decision 20, and it removes the fault the approved-exec source describes: nothing is dispatched inside `within`, so every call beneath an approved `exec` is judged.
- **`exec` runs stored scripts, host tools, shipped words, programs and connected tools.** The line source knew one machine. A line can now start a second line, and any `exec` can hold many calls. The seam `Running` below answers for all of them.
- **A step of the host may hold several waits at once** (READ, `src/vfs/shell/host.py`, `_answered`). Every other request is still answered in order, so a journal by position still holds.
- **The keyed store keeps a fingerprint of the arguments, preconditions included** (READ, `src/vfs/storage/backends/database/replays.py:189`). A resumed call that added the seen vids to a call its caller had keyed would make the caller's own resend read "sent before with other arguments". Part 5 owns the cure, stated below.
- **A session's guard exists** and is made for a call by `fs._guarded` (READ, `src/vfs/session_guard.py:19`). A resumed call goes through it.
- **`read_versions` exists on a storage that keeps session changes** (READ, `src/vfs/storage/protocol.py:993`), and `read(version=)` is a public argument. The line source's read of an old body has a seam.
- **The MCP SDK is 2.3.0.** It has the revision of 2026-07-28, `InputRequiredResult`, and a middleware that seals the state, binds it to the caller and the arguments, and expires it (READ, `mcp/server/request_state.py:327-440`). vfs writes no cipher.
- **The kernel's tables share the root database.** On SQLite they share its one writer (READ, `src/vfs/storage/backends/sqlite.py:59`).
- **A principal's display name** is [work of its own](../2026-12-12-a-principal-has-an-id-and-an-optional-display-name-that-a-reply-prints/spec.md) and is not built: `Principal` has no `name` (READ, `src/vfs/authority.py:188`). It is spec 10's. Parts here print a principal through the one function that prints one today.

## The parts

| Part | What is true when it is done | Converted from | Size |
|---|---|---|---|
| 1 | This plan. | | |
| [2](part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md) | A question, an answer and a job are values every face prints, and a public call is written as bytes and read back as an equal call. No call is stopped yet. | job source 10, 12, 15, 27; ask source 6 | core |
| [3](part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md) | A job is stored, joined, claimed by one caller at a time, finished, cancelled and destroyed when it lapses, on both engines. | job source 1 to 7, 21, 23, 24, 26, 36 | core |
| [4](part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md) | A policy that asks stops the call, which returns with a stored job and a preview. A call that names no person fails instead. | ask source 1, 2, 4, 5; job source 8, 9, 11, 13, 14, 25, 26, 30 | core |
| [5](part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md) | `fs.resume` hands a job its answer from any process, and the call is carried out once, as its caller, on the files its preview showed. `fs.jobs` lists what waits. The how-to for a host's own graph runs. | job source 16, 17, 19, 20, 22 to 24, 27, 29, 31; ask source 3; approved-exec source | core |
| [6](part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md) | A session adds policies of its own, resumes its own jobs in the turn they stopped in, and cancels them when the turn or the session is removed. | session-policy source; job source 7, 32 to 35; spec 4's parts 7 and 8 | core |
| [7](part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md) | A line run again on its recorded replies makes the same requests and prints the same bytes, and a line that would not is found out at the first difference. Nothing public changes. | line source 3, 5 to 8, 10 to 15, 18; ask source 7 | core |
| [8](part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md) | A line, or a script `exec` runs, stops at the command that asks and goes on from it. A cancel returns what it had printed. | line source 1, 4, 9, 13, 16, 17, 19 to 25, 27, 29; job source 37 | core |
| [9](part-9-a-tool-and-a-connected-server-ask-from-inside-a-run.md) | A host tool asks by `ctx.interrupt`, `approval=True` holds a tool back, and a connected server's question waits as a job. | job source 38, 41; rulings 61 to 69 | full |
| [10](part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md) | Over MCP the question goes to the client, and the same call made again with the answer finishes the job. | MCP source 1 to 4 | core |

Each part is one pull request, green at its end.

**Where a decision is listed twice, or not at all.** Where a decision is listed under part 3 and a later part, part 3 has the statement and the later part has when it is called. Of the job source's decision 7, the columns are part 3's and filling them for a session is part 6's. Its decision 18 is dropped with the rung, and its decision 39, with the line source's 26, is replaced by the order below. The line source's decision 2 is met by Terms. Its decision 13 is part 7's for the fingerprint and part 8's for the refusal. The ask source's decision 7 is `decisions.guarded(fs)`, which is not in the tree: part 7 makes it and part 6 extends it to a session's policies. Its `fs._chosen` is met by `_matching_policies`.

## The order, and what waits on what

1. **Part 2**, then **part 3**. Both add names nothing calls yet.
2. **Part 4**, then **part 5**. Both land before a release: part 4 alone would store questions nobody can answer. Until part 5 lands, part 4's `interrupt`, `require_approval` and `policies.review` are not exported from `vfs` and are on no documentation page as built. Part 5 exports the three.
3. **Part 7** depends on no other part and may be built beside 2 to 5.
4. **Parts 6, 8, 9 and 10** follow part 5 and may be built side by side, but part 8 also follows 7. Whichever of parts 8 and 10 lands second adds the test of a line stopped and finished over MCP, and whichever of parts 9 and 10 lands second the test of a tool that asks over MCP; both are in `tests/mcp/test_asking.py`.

**The crossing of a session with a line or a tool** belongs to whichever part lands second. `Run` holds `door`, the object every call of a resume is made on: the file system, or the session's guard in the turn the job stopped in. Part 5 makes the field with the file system in it. Part 6 fills it for a session. Every `carry_on` makes its calls through it, and never on the file system by name. Part 6 lifts the refusal for each kind whose part has landed. The part that lands second of 6 and 8, and of 6 and 9, lifts what is left and adds the test of that crossing: a line, or a tool, stopped and resumed through a session, with its changes filed under the turn it stopped in. A run that stops again under a turn a rewind has removed ends its job as cancelled, with `REWIND_CANCEL_REASON`.

What falls short between landings is refused and never lost. Until part 6 lands, a call through a session that a policy asks about is refused. Until part 8 lands, so is a call inside a line, and until part 9 a call inside a tool. Each is the refusal "this call cannot be stopped", made by the session check or by the stand-ins that part 4 sets, whose `refusal()` always answers it.

Outside this work:

- [Spec 6's part 14](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-14-a-program-that-needs-an-approval-is-stopped-asked-about-and-continues.md), a program that asks, waits on part 5, and on part 8 for a program typed in a line. The seam `Running` gives it what it asked for. It is not a part here.
  - What part 14 holds when it is revised before its build, since this plan does not edit it: the job of a stopped program is of the kind `program`; its running thing is a `Running` with an entry in `KINDS` of `src/vfs/jobs/kinds.py`; it makes its calls on `run.door`; it answers `inputs_digest()` with the `call_digest` of its `exec` call, and `answer_holds(place)` from its record of what it read; a second claim ends the job as `vfs.unavailable.in_doubt`; and `decisions.outside` is not needed, since nothing is dispatched inside `within`. Three more were found while the parts were written. Its `refusal()` also counts a tool the program has run to its end and a call of a connected server that was sent, and not only a change of a file (part 9). The `exec` that starts the program is admitted under the things that ran before it, the program is set as the running thing before its arguments are read, and part 4's stand-in `CannotStop` is replaced at that same place (parts 4, 8 and 9). And it has `let_through(op, call)`, in which a program notes a change as a tool does, where a line does nothing because its replies are replayed (parts 4 and 8).
- [The verbs' arguments stated once](../2026-12-12-a-verbs-arguments-are-stated-once/spec.md) awaits a ruling. Nothing here waits on it. Part 2's codec reads the parameter table that exists.
- Part 4 of [the second half of spec 9](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md) pins the kernel store's format number to its tables by `KERNEL_FORMAT_DIGEST`. Where that part has landed, part 3 here takes a new kernel format number and a new digest in the pull request that adds its three tables; where it has not, part 3 takes the next number alone, as a change of the kernel's tables does today.
- Part 3 of [spec 10](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md) owns `vfs.authority.printed_name`, the one function that chooses a name or an id for a sentence. The parts here print the id. Whichever of those parts and that part lands second makes the call in the sentences that name a principal.

## What each part owns

A name is made by one part and read by the others.

| Part | Names it makes | What it changes that exists |
|---|---|---|
| 2 | `Approval`, `Choice`, `Cancel`, `Interrupt`, `Job`, `JobPage`, `StepPreview`, `PreviewedEntry`, `JobState` and `JobKind`, the `interrupted` and `job` of an outcome, the three kinds, all exported from `vfs`; `SavedCall`, `encode_call`, `decode_call`, `call_digest` and `step_digest` in `src/vfs/jobs/saved_call.py`; `AnswerSchema` in `src/vfs/jobs/schemas.py`; `with_job` in `vfs.results`; `awaiting_answer`, `denied_by` and `cancelled_by` in `src/vfs/result_errors.py`; `answerer_of` in `src/vfs/authority.py` | the kind table, the renderer, and the payload a program is handed; the MCP reply's structured form is not changed |
| 3 | `src/vfs/kernel_store/jobs.py`: `store_job`, `stop_again`, `find_job`, `claim_job`, `finish_job`, `cancel_job`, `cancel_session_jobs`, `list_jobs`, `write_pages`, `read_pages`; the three tables; the constants `JOB_INLINE_BYTES`, `JOB_PAGE_BYTES`, `JOB_LEASE_SECONDS`; the argument `job_lifetime=` of both file systems | the kernel's format number, from 8 to one more than `dev` holds |
| 4 | `interrupt` and `require_approval` in `src/vfs/decisions.py`; `review` in a new module `src/vfs/policies.py`, used as `policies.review`; `Interrupted`; the run context, `Run`, and the protocol `Running` in `src/vfs/jobs/running.py`; the mapping `KINDS`, empty, in `src/vfs/jobs/kinds.py`; the preview builder | `Verdict` gains `stopped`; `_admit` gains the stop; `rewind.py` refuses an ask; `Call.job_id` is filled; `run_line`, and the arms of `_exec_core` for a stored script, a tool, a connected tool and a program, each set a stand-in `Running` whose `refusal()` always answers "this call cannot be stopped". The `write` that saves a cut reply and the `mkdir` of `add_mount` are made beneath a stand-in too, and `Router` gains the private property `_kernel`. Parts 8 and 9 and spec 6's part 14 each replace their own |
| 5 | `resume` and `jobs` on both file systems; `AnswerRefused`; `Run.claim()` with its uses in `_admit` and at a running thing's end; `Run.door` and `Run.thing`; the seen-vid keyword of a storage; the trait `replay_hours` | the exports of `vfs`, which gain `interrupt`, `require_approval` and `policies`; the storage protocol, by two optional traits; the replay fingerprint, which leaves the seen-vid keyword out |
| 6 | `policies=` of `fs.session`, `session.policies`, `session.resume`, `session.jobs`, `decisions.with_policies`, `decisions.matching`, `judging.judge_all`, `Verdict.of_session`, `SessionGuard.send`, `SessionLabel.write_guard` and `.life`, `SessionEndings.freed`, `REWIND_CANCEL_REASON`, `SESSION_CANCEL_REASON`, `Rewind.jobs`; the column `session_write_guard` | `rewind_turns`, `remove_session` and the expiry of sessions, which each call `cancel_session_jobs`; the kernel's format number, one more than `dev` holds |
| 7 | `src/vfs/shell/journal.py`; `decisions.guarded(fs)`; the reply `denied`; the extension's `SHELL_FINGERPRINT` | the shell crate's boundary, and the host's one place that answers a request |
| 8 | the kind `line`: `RunningLine` in `src/vfs/shell/line_job.py`, with its entry in `KINDS` | `run_line` and the arm of `_exec_core` that runs a stored script |
| 9 | `ctx.interrupt` on both contexts; `approval=` and `version=` of `@tool`; the kind `tool`: `RunningTool`, with its entry in `KINDS`; the uses of `Run.claim()` in `ctx.interrupt`, in the check of `approval=True` and before a connected call is sent | the arm of `_exec_core` that runs a tool; the round that sends a connected call |
| 10 | `state_keys=` of `serve` and of both transport values, the exchange in `src/vfs/mcp/asking.py`, `LineCall` in `src/vfs/mcp/line_tool.py`, and the private `look_at_job` and `carry_on_job` in `src/vfs/jobs/resuming.py` with `AsyncVirtualFileSystem._look_at_job` and `._carry_on_job` | `on_call_tool`, which may now answer that input is required |

**The tables, settled here so that parts 3, 6 and 8 can be written apart.**

- `vfs_jobs`, one row a job. The key is `job_id`, 32 hexadecimal characters. Its columns:
  - *Whose it is*: the owner key; the caller's authority in full; the session's owner id, id, life and turn number, and the turn's id, which `Job.turn` prints; the names of the session's policies that judged at any stop, or that what was stopped may meet, which `stop_again` adds to and never takes from.
  - *What it is*: the kind (`call`, `line`, `tool` or `program`), the verb, the first path with the count of paths, the join digest, and the fingerprint of the build where the kind has one.
  - *Where it stands*: the state, a revision, the lease's end, `claims`, `claims_at_stop`, when the present answer was first claimed, who ended the job and the reason given, and the times it was first stored, which `Job.created_at` prints, it last stopped and it lapses.
  - *What it carries*: the question, the preview, the recorded answers, the saved part and the result where each fits in 64 KiB, and the write ids of the pages of each part that does not.
- **A second claim** is known by the counts: a claim is a second one of the same answer when `claims` exceeds `claims_at_stop` by more than one. Every stop sets the second to the first.
- **A recorded answer** holds the interrupt's id, its place, the digest of its question, the digest of the step as it was shown, the value, who answered and when. It is found by the interrupt's id, which is made as part 5's decision 4 says, and is used only where all three of place, question and step are equal. For a policy's question the digest of the step is part 2's `step_digest`, over the call the policies were shown and without its request key, since a resumed call may be given a key of its own. For a question a tool or a connected server asks it is that of part 9's decision 4.
- **The seen vids** have no column. They stand in front of the saved part of every kind, with the place of the step they were shown for, in the frame `encode_saved` and `decode_saved` of part 4 write and read, and a function of `KINDS` is given the body behind it.
- **Indexes**: the join's; one on the session's columns with the state and the turn; one on the time the job lapses. The system authority's list is paged by `job_id`.
- `vfs_job_pages`, keyed by the job, the part (`saved`, `journal` or `result`), the write id and the page number, 1 MiB a page. A page also holds the time it was written, with an index on it. A write id is 32 random hexadecimal characters made for each write of a part, so two resumes that stop at the same moment never write the same key. A journal is the pages of one write id for each stop, in order. It replaces the line source's `vfs_job_replies`: one table of pages, one destroyer.
- `vfs_job_subjects`, one row for each `user` subject that may answer, indexed by the subject and the time the job lapses, so that a person's list is a seek past what has lapsed.

**The join.** The join digest is SHA-256 over a format tag, the owner key, the session's owner id, id, life and the sorted names of the session's policies the job may meet, or three empty strings and an empty list, the kind of join, and the digest of the work.

- For a call, the work is `call_digest` of the whole public call, before any part was refused, and the kind of join is its verb.
- For a running thing, the work is the outermost thing's `inputs_digest()`. A typed line's is over its text, directory, environment, name, words, limits and the digest of its standard input, and its kind of join is `cli`. That of a program or a script run by `exec` is `call_digest` of the `exec` call, and its kind of join is `exec`. For an `exec` of a tool or of a connected server's tool, the work is `digest(["vfs.tool.join.1", call_digest, fingerprint])`, whether the job is of the kind `call` or `tool`, so the call made again after the tool changed is a job of its own (part 9, decision 9). So it is the digest that `exec` has when it is itself asked about.
- No answer, place, starts count or journal is in it.

A partial unique index on the digest where the state is `interrupted` or `running` makes the join one insert that does nothing. The call then reads the row that won. An `interrupted` one is joined. A `running` one refuses the call with `vfs.unavailable`, retryable, and the refusal holds no job id in its words or its data, since an MCP reply and a program's payload send a fact whole. A lapsed row that still holds the digest is removed in the same transaction and the insert is made once more. The index is read before any page is written, so a call that joins writes no page, but for a call that loses a race at the insert, whose pages are then orphans. An index over `interrupted` alone was tried and does not hold: it let a second job in while the first was carried on, and the first could then not stop again. The wider one held on SQLite and on Postgres 16 (EXECUTED, [the join probe](probes/part_3_a_join_that_covers_a_job_being_carried_on.py), [output](probes/part_3_a_join_that_covers_a_job_being_carried_on_output.md)).

**The order of a stop.** Large pages are written first, in commits of at most 16 MiB, under a write id no row names yet. The row is inserted last, and that commit makes the job exist. So a stopped batch of large files never holds SQLite's one writer for the whole of its bodies. The destroyer removes a page with no job row, or of a write id its job's row does not name, once the page is a day old. So the pages of a stop still being written are never taken for orphans.

**The seam `Running`, settled here so that parts 4, 8 and 9 and spec 6's part 14 agree.** It is what a running thing puts in one context variable, and `_admit` is the one that reads it. Running things nest: a tool inside a line inside a script.

- `kind` and `place()`: a job's place is the place of each running thing, outermost first, joined. A step's place in a line is a chain of request, verb call and step numbers, one group for each running line, because a position in the journal is given out again once a nested script is folded into one entry.
- `refusal()`: a fact when this thing may not be stopped now, or `None`. All of them are asked, and any fact makes the asking step fail with it. A tool answers one once a change of its own has been let through, which it is told by `let_through(op, call)`; a change the storage then refuses stays counted, and a change made by a policy while it is asked is not told. It answers one too once it has run another tool or called a connected server (part 9, decision 5). A program answers one too, or at its eighth start.
- `let_through(op, call)`: told by `_admit` of each step it lets through, and just before a call of a connected server is sent, with no await before the dispatch. A thing whose `refusal()` speaks of changes counts one from then.
- `saved()` and `fingerprint()`: what the outermost thing stores, and what must be equal at a resume. The kind stored is the outermost thing's.
- `inputs_digest()`: what the join is over.
- `answer_holds(place)`: whether what the thing had read before that place is as it was at the stop. Where it is not, the answer is not used and the question is asked again. A line answers `True`, since its reads are replayed. A tool answers `True` too, since what it had read is in the step digest of its own question.
- `stopped`: an outcome, set once, by a stop or by a resume that loses the claim. From then on every call beneath it is answered with that outcome and reaches no policy and no storage. `_admit` looks at it first and again as its last act, and every route that reaches a storage or starts a body before `_admit` looks at it too. A context's verb raises it out of the body.
- `waiting`: the pending stop, set together with `stopped`. When its run has ended, the outermost thing stores it by `store_stop` of `src/vfs/jobs/stopping.py`, with its own kind, `saved()`, `inputs_digest()` and `fingerprint()`.
- `make_ready()` and `printed(fs, journal)`: added by part 8. The first is awaited on every running thing once the preview is made and before the last look at `stopped`; the second gives what the thing had printed, for a cancel. A stand-in and a tool do nothing in the first, and a tool answers `None` to the second.
- `carry_on(run)`: how `resume` runs it again, with every call made on `run.door`. An answer that denies, and an answer nobody asked for again, are handed to the thing and do not end the job.

**From a stored kind back to a running thing.** `KINDS` maps a kind's name to a function that makes the running thing from the stored job, `(fs, job, saved) -> Running`. It may answer a refusal, on which nothing is claimed or recorded. Part 4 makes the mapping, and parts 8 and 9 and spec 6's part 14 each add one entry. It is in a module of its own, `src/vfs/jobs/kinds.py`, because it imports the module of every kind, and each of those imports the protocol from `running.py`. `resume` looks the kind up there. A name it does not hold is refused as `vfs.unsupported` and the job is left waiting. The kind `call` has no entry: `resume` makes the saved call itself. `Run.thing` holds what the mapping made, and the arm of `_exec_core`, or `run_line`, that would make the outermost running thing takes that one in place of a new one.

**One piece of work is one job.** When a run made by `resume` stops again, the job it was made from is stopped again and no other is stored.

- `stop_again` writes the kind, the saved part and the fingerprint of the outermost running thing. So a job of the kind `call` whose `exec` was approved becomes a `line`, a `tool` or a `program`, and it never turns back.
- An `exec` that starts the outermost running thing is admitted before that thing is set. Its place is therefore the empty place, at the first run and at every later one. Its recorded answer is found there, and it is asked about once in a job.
- Where a policy asks something new about that `exec` at a later resume, the job stops at the empty place and keeps the kind, the saved part and the journal it had.
- The saved part of a kind that `exec` starts holds that `exec` call as part 2's `SavedCall`, and `carry_on` makes it again.

With no running thing, `_admit` stores the job itself, of the kind `call`. With one, the outermost thing stores it when its run has ended. This meets the first four amendments spec 6's part 14 asks. The fifth is met by making the call again: the approved step is met at its place by `_admit`, which holds the answer and the seen vids. The sixth, for a program in a line, is part 8's rule on nested work, below.

## What each part rules that its source left

Part 2:

- `Interrupt` prints its principal by id. A display name is added where names are printed, when that work lands.
- `Step` gains no JSON form. What is stored is the call, by `SavedCall`, since a step leaves out arguments that a call carries, such as the columns of a read. The ask source's decision 6 becomes that codec, and `call_digest` is its canonical form. `call_digest` is for the join; `step_digest`, the same digest with the request key left out, is what part 4 stores of the call the policies were shown and part 5 compares before it uses an answer. `decode_call` gives exact types. So [the fault of an argument whose class lies](../2026-12-12-a-policy-is-shown-the-objects-the-storage-is-handed/spec.md) cannot part what was approved from what a resume carries out.

Part 3:

- A second claim after a lease ended is allowed. What it may do is part 5's rule.
- A root whose storage names no place for the kernel's records cannot store a job, and an asked call there fails with `vfs.unsupported`.

Part 4:

- **Order at a call.** Consulting refusal, then the keyed lookup, then the rights proof, then the policies. A step a policy denies is denied even where another asks. One question is stored at a time, the first in the order the policies were added.
- **A batch of which one mount refused.** The whole call is saved. The interrupted outcome also carries the refused parts, and the preview shows only the parts that are left.
- **What a rewind that meets an asking policy does.** It fails as a denial does, with nothing put back and words that say a rewind cannot wait for an answer. Decided 2026-12-25: refused, because a rewind is one act over many batches, holds a report and not a call, and a person can approve it before it is asked for.
- **The call log.** The stopped call's row and the row of the call that carries it out both hold the job's id. `resume` and `jobs` are no verbs and leave no row.

Part 5:

- **Where they stand.** `resume` and `jobs` join `MANAGEMENT_METHODS` and not `FRONT_METHODS`, and `resume` takes an optional `interrupt=`, the id of the question the answer is for.
- **The flow of a resume.** Read the row; judge who answers; decode; make the saved call again inside a `Run` that holds the answers. `Run.claim()` takes the claim once in a run and answers at once when it is already held. After the work the result is stored.
- **When the claim is taken.** At the first of these moments:
  - in `_admit`, after the policies allow and before anything is dispatched, where the given answer was used in this run or the step is a change. The `exec` that starts a running thing is not counted as a change, since the thing claims for itself;
  - in `_admit`, before a denial, or the refusal for an answer nobody asked for, is handed to a running thing;
  - in `_admit`, before a kept answer found by the job's key is returned;
  - in `ctx.interrupt`, before the given answer is returned to the body, and in the check of `approval=True`, before that answer starts the body;
  - before a connected server is sent a call or an answer;
  - before a running thing that ended without reaching its question stores its result.
- **Why there.** What a run does before the waiting place is reads and replay, so two runs may both do it. Nothing past that place, and no change, is made by a run that does not hold the claim.
- **An answer that does not fit its schema** is refused where it is checked, before the claim, and the job is left as it was. A run that already holds the claim, because it took another way than before, puts the job back to wait on the same question by `stop_again`, records nothing, and answers the same refusal.
- **A resume that loses the claim** runs nothing more. It sets `stopped` on the outermost running thing, so that no `cmd || fallback` runs, and its output is dropped. `resume` answers `vfs.unavailable`, or the stored result where the winner has finished. A run that stops again with no claim loses in the same way when the job's revision has moved.
- **What ends a run early.** A resumed call that fails before the claim with only failures that may pass leaves the job waiting. A second question whose preview shows another vid than the one an earlier answer was given for ends the call in `vfs.conflict`.
- **A second claim, after a lease ended.** Only a job of the kind `call` may be carried out again, under the key rule below, on the answer the job already holds. The answer passed is not used, but a `Cancel` still ends the job. For a job of any other kind `resume` takes the claim itself, ends the job as `vfs.unavailable.in_doubt` and runs nothing of it, since its first run may have gone past the waiting place. A second claim of a change that a policy stops, or that finds a kept answer for only some mounts of its batch, ends the job as `vfs.unavailable.in_doubt` and is not asked about again, because a stop would lose the time of the first claim. One that fails for a reason that may pass writes no result, since the first run may still be at work.
- **A step that is not the one shown.** If the step `_admit` builds has another digest than the one stored, because rights or mounts changed, no recorded answer is used and the question is asked again with a new preview. On a second claim of a change the job ends in doubt instead.
- **The seen vids** go to the storage as a keyword of their own, `seen_vids`, behind an optional trait, as `filing` does for a session. A storage judges them as `if_vids` and leaves them out of the replay fingerprint. A storage without the trait is sent them as `if_vids`.
- **The key of a resumed call.** A call its caller keyed keeps its key, so the caller's own resend later finds the answer. A verb that takes a key and was sent none is sent one made from the job's id, where every mount it reaches keeps answers. So a second claim after a lost process gets the first one's answer and changes nothing twice. Where no key can be sent, a second claim of a change, or of an `exec`, ends the job as `vfs.unavailable.in_doubt` and runs nothing.
- **A kept answer that may have expired.** The same holds when the key can be sent and the answer was first claimed longer ago than the shortest time any mount it reaches keeps an answer, less one hour: the kept answer is looked for, and where any mount has none the job ends in doubt and runs nothing. The time is counted from the first claim of the answer and not from the last lease, since a kept answer is not renewed. A storage says how long by a trait, `replay_hours`, a whole number as text. One that does not say is taken to keep none for a second claim. Answers are kept 24 hours by default and a job 7 days (READ, `src/vfs/storage/backends/database/backend.py:285`). A `copy` with `replace=True` sent again with no kept answer wrote over what was written between (EXECUTED, [the copy probe](probes/part_5_a_copy_sent_twice.py), [output](probes/part_5_a_copy_sent_twice_output.md)).
- **Who answered** is kept on the job, for the job's life. See choice 6.
- **The how-to for a host's own graph**: the LangGraph section of the guide is made true and is run as a test with a stand-in for the graph's `interrupt`, so that no dependency is added.

Part 6:

- A job that a session's own policy judged, or that a script, a search or a running thing of it may meet, is resumed only through a handle that carries policies of the same names, and may carry more. `fs.resume` refuses it and leaves it waiting, but takes a `Cancel` for it.
- A resumed call runs through the session's guard, in the turn it stopped in. The insert of a session's job resolves the session and the turn in the same transaction.
- `Rewind.jobs` counts the jobs cancelled. A job being carried on when its turn is removed is left to finish.

Part 7:

- **Nested lines share one journal.** `bash f.sh` and a stored script inside a line put their entries in the outermost line's journal, in the order made. When the inner work ends, its entries are replaced by the one reply it gave. So a finished script, tool, program or connected call is one entry, and is never run again.
- **Tool and program calls are not journaled one by one.** The one in progress at the stop starts again from its top on a replay. This is safe because neither may be stopped after it changed a file. This is the amendment of the line source's decision 19 that spec 6's part 14 asks.
- A wait is journaled as done, so a replay does not sleep.
- A line past the journal's 16 MiB runs on, and its next asked step is refused. Decided 2026-12-25: against the source, which ended the line, because a line that never asks should not pay for the record.

Part 8:

- A stopped command has status 126, and a cancelled line 130. The stop is an outcome with one fatal entry and holds no output.
- `exec` of a stored script is a job of the kind `line`. It keeps the script's text as it was at the stop, and the `exec` step itself is judged again at the resume.
- A resume makes one walk of the line for each answer. A line claimed a second time is not walked again, by part 5's rule.
- It makes the first journal, and adds `journal_bytes` to a host's budgets, 16 MiB by default.

Part 9:

- `decisions.guarded(fs)` is also true for a file system that holds a tool or a connected server of the revision of 2026-07-28, since either may ask; without it a line that calls one has no journal and cannot be stopped. The part that lands second of 7 and 9 makes this change.
- `approval=True` asks once, before the body, with the tool's name, the caller and the bound arguments as the preview, clipped to the preview's bounds. It is asked after the policies allow.
- A connected call answers a fact from `refusal()` once its server has given its result, since a write of the blocks it returned comes after a call that cannot be taken back.
- `version=` is a string of at most 64 characters, and `None` unless given.
- A connected server is asked only by the form of 2026-07-28, in which its question ends the round. vfs declares no elicitation to a server of an older revision, since that form holds the call open. The server's own state is stored in the saved part and is never shown. Its second round is a new claim row. A question by web address stays unsupported, with today's answer.
- vfs ships no `ask_user` tool.

Part 10:

- **Who can be asked.** A client that speaks 2026-07-28, declares form elicitation, and whose request names exactly one `user` subject, for a question whose schema is flat. Every other call gets the complete refusal, and the job waits.
- The SDK's middleware seals the state, bound to the owner key of the request's authority. The state holds the job's id and lives as long as the job. `state_keys=` lets several processes share it. With none given the key is the process's own. After a restart the client's answer is refused as an invalid state, and the job still waits; the same call made with no state joins it and asks again (READ, `mcp/server/request_state.py:327-440`).
- A client's "decline" is a denial for an `Approval` and a `Cancel` for any other question. Its "cancel" records nothing, and the job waits.

## Cost at the reference deployment

The multiplier is the stop. No measurement exists for how many calls a host's policies stop. The *assumption* is one verb call in a hundred. The ceiling is every change, one call in four.

| What | Arithmetic | Figure |
|---|---|---|
| A call no policy applies to | 150,000 a day × 0 statements | nothing is added |
| A call that is judged and not stopped | one context variable read | no statement |
| Stops | 150,000 × 1% | 1,500 a day; ceiling 37,500, about 5 a second at peak |
| Statements of a stop, one file | at most 6 statements of the preview's reads on Postgres, 1 read of the join's index, then the row and the subjects in one commit | 1,500 × 9 = 13,500 a day; ceiling 337,500 |
| Statements of a resume | find 1, claim 2, finish 2 on the store, beside the call's own | 1,500 × 5 = 7,500 a day; ceiling 187,500 |
| Rows standing | 1,500 × 7 days | 10,500; ceiling 262,500 |
| A person's list | a seek on the subject, 100 rows a page | in proportion to what it returns |
| A stopped write of 10,000 files | 40 MB at the median of 4 KB, in 1 MiB pages of 16 a commit | 40 pages in 3 commits; no bound is declared |
| The same at the mean of 0.5 MB | 5 GB | about 320 commits of 16 MiB, each released at once; the call itself already holds the bodies in memory |
| A line that asks | one hash and about 180 bytes a request, only where a policy is installed | no statement until it stops, but for 2 to 6 before the line's own `rm`, `mv` or program where a file it read has no id yet |
| A line's replay | the machine's work up to the stop, and one read of old bodies for each file it had opened | bounded by the line's own budgets, once an answer |
| The nightly batch, the index passes, the rebuild | the batch runs as the system authority and is never stopped | nothing is added |

- **A read never waits.** A stop, a claim and a finish each write one job's rows and hold them for a commit. No read verb reads or writes these tables.
- **On SQLite** a stop waits behind the root file's one writer, as every change does. While a batch holds it, a stop is refused as unavailable and can be made again.
- **`cancel_session_jobs`** is two updates of fixed binds for each chunk of sessions, over their waiting jobs, which an index finds, and over the subjects of those jobs.
- **Destroying** lapsed jobs and orphaned pages is one more destroyer in the pass that runs already, in bounded slices by the index on each time. It reads pages' keys and never their bodies.
- **Tests count** statements, calls and pages, never time.

## Earlier decisions this work reverses

- The job source's decision 22, a dispatch inside `within`, and its decision 20's separate run: the call is made again.
- The job source's decisions 7, 17, 18 and 31 on a rung for the answerer: ruling 6.
- The job source's decision 6, one commit for the row and every page: pages first, the row last. With it goes the key of its decision 4's page table, which had no write id.
- The job source's decision 26 for what the digest is over: the public call, and not a step's canonical form.
- The job source's decision 23, by which any step may be carried out again under its vids alone: a kept answer decides, and in doubt is said where there is none.
- The job source's name `step` for the kind of one verb: `call`.
- The job source's decision 40 and its kind `rewind`: spec 4 took another way.
- The job source's decision 28, `Principal.name`: spec 10's work.
- The line source's `vfs_job_replies`, its decision 28, and its rule that a line past the journal's bound is ended.
- The approved-exec source's `decisions.outside`: not needed, by its own choice 1's cleaner side.
- The published guide's step 8, a tool that awaits the free `interrupt`: ruling 69.

## What is left out, and where it goes

- **`plan=` on every changing verb**, roadmap story H2. Choice 1.
- **A program that asks**: spec 6's part 14.
- **The gate that turns every argument into an exact type**: [its own spec](../2026-12-12-a-policy-is-shown-the-objects-the-storage-is-handed/spec.md) stands. It is ranked Low, changes no public name, and what is stored here is exact already.
- **Approvers outside the call**, by ruling 8, and **an approval page**, by ruling 34.
- **A directory of jobs at `/.vfs/jobs`**, from roadmap story H4: `fs.jobs` answers it, and a view is additive.
- **A question raised by a grant that is missing**, from story H3: a refusal of rights is final in 0.1.0.
- **A session over MCP**, roadmap story M3's other half: its own draft.
- **A stop that carries output, and a job a person edits before approving**: both additive.

## Choices to confirm

1. **The job's preview is the whole of the preview in 0.1.0.** The other side gives every changing verb `plan=`. Taken because a new argument can be added later, and because the preview here is bounded for a reader where a plan must be complete.
2. **A command stopped for an answer has exit status 126.** The other side reserves a status such as 75, so that a script can tell "waits" from "may not run". Taken because 126 is what bash gives a command that was found and not run, and because nothing a script does differs between the two: the line stops there.
3. **A step the rights refuse is answered with the storage's own refusal, and no policy is asked.** This is as built. The other side asks the policies first and hides which rights exist. Taken because a person should not be asked about a change that cannot be made.
4. **vfs ships no `ask_user` tool.** The other side ships one, so an agent can put a question of its own. Taken because a host writes it in four lines with `ctx.interrupt`, and a shipped word is a public name for good.
5. **A resumed call is the call made again, with a key made from the job's id where the verb takes one.** The other side dispatches the stored step directly. Taken because there is then one way to carry out a change. It writes one kept answer a resume on the mount.
6. **Who answered is kept with the job and goes with it, 7 days after it stopped.** The other side adds a column to the call log and keeps it a year. Taken because a nullable column can be added later. A deployment that must prove approvals would want the other side now.
7. **A rewind that meets a policy that asks fails.** The other side makes a rewind a job. Taken because it can be added, and a job that must hold a rewind's plan is a kind of its own.
8. **A room's request over MCP, which names several people, is not asked through the client.** The other side records the answer as all of them together. Taken because no one of them can be named as the one who answered.
9. **Clients of MCP revisions before 2026-07-28 are not asked.** The other side holds the call open and sends them a question, which the first ruling of 2026-11-22 forbids. Taken because the ruling stands and a wider set of clients can be added later.
10. **A line past 16 MiB of journal goes on and can no longer be stopped.** The other side ends it. Taken because a line that never asks should not be ended by a record kept for one that does.
11. **A job a session's own policy judged, or may judge, is resumed only through its session.** The other side lets `fs.resume` answer it without that policy. Taken because a policy the answer was given under must be asked again, and a looser rule can be added later.
12. **`approval=True` is an option of `@tool` and not of `add_mcp`.** The other side gives a connected server the same. Taken because a policy on `exec` beneath `/mcp` does it today.
13. **A line, a tool or a program whose resume died is ended in doubt, and never run again.** The other side runs it again. Taken because its first run may have changed a file or called a service, and a way to run it again can be added later.

## Not checked

- Ten verbs were not run by the probe: `accept_body`, `add_member`, `destroy`, `grants`, `mkedge`, `remove_member`, `restore`, `rmedge`, `set_posture` and `traverse`. Part 4 runs them before it relies on `_admit` for them.
- The admission and copy probes ran on SQLite in memory. Only the join's index was run on Postgres, on version 16, and with one connection: two calls racing at the insert are for part 3 to run.
- The SDK's sealing middleware was run on the server `serve` builds, over HTTP, by part 10's probe; over stdio it was not run.
- Which MCP clients answer the form of 2026-07-28 was studied on 2026-12-05 and not again.
- What `read_versions` answers for a file moved since is settled by part 7: it answers a body whose file was moved or deleted since when asked by the entry's id, and not when asked by path (EXECUTED on both engines, part 7).
- The order in which nested lines make requests was read in the host and not run.
- The share of calls that a host's policies stop is an assumption.

## One line

A policy or a tool that asks stops the call before anything is changed; vfs stores the call with its question; and an answer from the person it was made for, in any process, makes the same call again from the step that asked.
