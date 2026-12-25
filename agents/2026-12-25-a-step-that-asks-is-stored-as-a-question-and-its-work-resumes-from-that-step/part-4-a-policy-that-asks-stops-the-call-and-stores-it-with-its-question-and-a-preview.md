# A policy that asks stops the call and stores it with its question and a preview

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was [reviewed](reviews/part-4-spec-review.md) twice on 2026-12-25; every finding is answered in the text. Nothing is built. It is part 4 of [the plan](plan.md) for spec 3 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A step can be stopped, asked about and resumed". It serves domain B and story H3, "the policy hook", of [the roadmap](../../context/standards/roadmap.md). It is converted from decisions 1, 2, 4 and 5 of [the ask source](../2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md), and from decisions 8, 9, 11, 13, 14, 25, 26 and 30 of [the job source](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md). It rests on [part 2](part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md) and [part 3](part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md), which are not built.

EXECUTED names one of eight probes: [stops](probes/part-4/how_a_stop_leaves_a_policy.py) ([output](probes/part-4/how_a_stop_leaves_a_policy_output.md)); [beneath](probes/part-4/what_runs_beneath_an_exec.py) ([output](probes/part-4/what_runs_beneath_an_exec_output.md)); [reads](probes/part-4/what_a_preview_reads.py) ([output](probes/part-4/what_a_preview_reads_output.md)), on SQLite and on Postgres 16; [batches](probes/part-4/what_a_batch_and_its_refusal_answer.py) ([output](probes/part-4/what_a_batch_and_its_refusal_answer_output.md)); [held](probes/part-4/what_a_stopped_thing_holds_back.py) ([output](probes/part-4/what_a_stopped_thing_holds_back_output.md)); [facts](probes/part-4/what_a_change_that_cannot_be_made_answers.py) ([output](probes/part-4/what_a_change_that_cannot_be_made_answers_output.md)), on SQLite and on Postgres 16; [told](probes/part-4/what_a_policys_own_call_and_an_input_question_reach.py) ([output](probes/part-4/what_a_policys_own_call_and_an_input_question_reach_output.md)); and [cancels](probes/part-4/which_wins_a_stop_or_a_cancel.py) ([output](probes/part-4/which_wins_a_stop_or_a_cancel_output.md)), on Python 3.11, 3.12 and 3.13. READ was read at the place named. INFERRED follows from the others.

## The outcome wanted

A policy may ask. The call then stops before it changes anything. It returns at once, with a stored job that holds the question, the whole call and a preview.

- **A host** gets an answer whose `interrupted` is true. `result.job.interrupt` holds the message, the schema and the preview. The person approves a change they can read, not the name of a verb.
- **An agent** that is handed that answer reads "Not approved", as part 2 words it.
- **A caller that sends the same call again** while its job waits gets the same job.
- **A pipeline that names no person** fails at once, with words that say why. No question is left that nobody can answer.
- **A call that asks nothing** behaves and costs as it does today.

```python
@policy
async def contracts_need_a_person(step: Mutation) -> Decision:
    if step.touches("/contracts"):
        return await require_approval("A change to a contract needs a person.")
    return Decision.allow()

result = await fs.edit("/contracts/acme.md", old="30 days", new="90 days", authority=scout_for_ada)
result.interrupted               # True, and the file is as it was
print(result.job.interrupt.preview)
```

```text
edit would change: 1 file

  /contracts/acme.md
  - Payment is due in 30 days.
  + Payment is due in 90 days.
```

Nothing answers a job until part 5. So `interrupt`, `require_approval` and `policies.review` are not exported from `vfs` in this part. Tests import them from their modules.

## Builds on

**On `dev`.** The policies and their registry (`src/vfs/decisions.py`), the judging (`src/vfs/judging.py`), the one road of admission (`_admit`, `src/vfs/base.py:4675-4767`), the steps (`src/vfs/steps.py`), the kernel's store, the call log with its column `job_id`, and `digest` of `src/vfs/storage/request_keys.py:88`.

**Part 2**, specified and not built:

- Decisions 2, 3 and 6: the fields of `Job`, `Interrupt`, `StepPreview` and `PreviewedEntry`. A line of a preview is stored as it is to be printed. "The bounds on entries, lines and characters are the builder's, in part 4."
- Decision 4: `AnswerSchema.of(schema)`, its `json_schema` and `read(stored)`, and the constants. "The checks of a message and of details are part 4's, by these constants."
- Decision 7: text shown to a person is escaped when it is printed, so fields hold it unchanged.
- Decisions 10 and 11: `with_job(answer, job)` and `awaiting_answer(job)`. `merge` drops a job, so it is set after the merge.
- Decision 15: "No fact of any kind carries a job's id in its `data` or its words."
- Decisions 16, 17 and 19: `SavedCall.of(op, call)` with `UnsavableCallError`, `encode_call`, `call_digest` for the join, and `step_digest`, which leaves out the request key, for a recorded answer. "Part 4 makes `SavedCall.of(op, ...)` a second time over the narrowed call where `narrow` gave one, for this digest alone. What is stored is the whole call."
- Decision 20: these are synchronous, and a call with bodies goes to the offload pool.

**Part 3**, specified and not built:

- Decision 5: `JobStop`, `JobWork`, `StoredJob.job` and `new_job_id()`.
- Decision 6: `join_digest(authority, session, kind, work)`.
- Decision 7: `store_job(store, stop, *, join, lifetime)`, whose words are `stored`, `joined`, `running` and `no_turn`.
- Decisions 19 and 21: `UnreadableJobError`, and `KernelStoreUnavailable` with `vfs.unsupported` for a root that names no place.
- Decision 20: `fs._job_lifetime`.

**Order.** Parts 2 and 3 land first. Part 5 follows this one before any release. Parts 6, 8 and 9 and spec 6's part 14 each lift one refusal of decision 11.

## Terms

- **To ask**: to await `interrupt`, directly or by `require_approval`.
- **A stop**: the signal `interrupt` raises, and what becomes of it.
- **A running thing**: a line, a tool or a program that is running and makes calls. The plan's seam is `Running`.
- **A stand-in**: what this part puts in the place of a running thing that a later part will make able to stop.
- **The shown call**: the call the policies were shown. It is the public call cut down to the parts no mount refused.
- **A seen vid**: the vid of a file as the preview showed it, or `absent` where nothing was there.

## What the code does today

- **A policy allows or denies.** `judge` asks every policy in order and collects each refusal. An `Exception`, a wrong return and a timeout fail closed (READ, `src/vfs/judging.py:43-97`). Any other `BaseException` goes through to the caller of the verb, and the file is not made (EXECUTED, [the plan's probe](probes/part_4_what_reaches_admission.py)).
- **`_admit` runs in a fixed order**: the refusal of a call a policy makes as a named caller, the lookup of a kept answer, the proof of rights, then the policies (READ, `src/vfs/base.py:4697-4766`). A keyed call sent again asks no policy (EXECUTED, the plan's probe).
- **All verbs come there.** Of the ten the plan had not run, `mkedge`, `rmedge`, `traverse`, `grants`, `set_posture`, `restore` and `destroy` were denied by a policy. `add_member` and `remove_member` reach `_admit` and are shown to no policy: only the system may make them, and the proof of rights refuses every other caller first. `accept_body` is refused to every caller but the system before `_admit` (EXECUTED, beneath; READ, `src/vfs/base.py:2843-2855`). So the three can never be stopped, and 25 of the 28 step classes can.
- **A rewind judges by itself**, in `_denied` (READ, `src/vfs/rewind.py:960-982`). It is the only other caller of `judge`.
- **Calls run beneath an `exec` on both sides of its own admission.** A tool with an argument `@/w/a.txt` makes a `stat` and a `read` as the caller, and only then is its `exec` admitted. A stored script is admitted first and read after. A script whose first line names a program is admitted twice, once for the script and once for the program (EXECUTED, beneath).
- **Two verbs are called inside the kernel as the caller.** `add_mount` calls `mkdir` (`src/vfs/base.py:884`), and a cut reply is saved by a `write` (`:3811`).
- **Rights are held by every subject.** An authority of several people may do only what each of them may (READ, `src/vfs/storage/backends/database/rights.py:568-572`).

## The problem

A policy that wants a person's judgement has one road today: to deny. The agent then reads that a rule refused it, and the person never hears of it. A host can build its own queue around the call, but it must then save the call, work out what it would change, and make it again safely. Each host would do that anew, and most would show the person a verb and a path.

The hard half is what may not go wrong. A stop that a policy's own `except` swallows must not let the change through. A question must not be stored for a caller that has nobody to answer. A call in the middle of a line or a tool must not be stored as if it stood alone, since carrying it out later would leave the rest undone. And a preview must show what will be carried out.

At the reference scale there are 150,000 verb calls a day, and only a call that a policy asks about pays. The plan's assumption is 1% of them, 1,500 stops a day, with 37,500 as its ceiling.

## Decisions

### How a policy asks

### 1. `interrupt` stops its policy by a private `BaseException`, or returns the recorded answer

```python
async def interrupt(message, schema, *, details=None)
```

It is in `src/vfs/decisions.py`, with three overloads: `type[T]` gives `T`, a `Choice` gives `str`, and any other form pydantic checks gives `Any`. In order:

1. It reads the asking context (decision 2). With none, or with one that is closed, it raises `RuntimeError`: `interrupt was awaited outside a policy that is being asked`.
2. It checks its arguments. `message` is a `str` that is not blank, of at most `MESSAGE_CHARS`. `schema` goes through `AnswerSchema.of`. `details` is `None` or a mapping with string keys whose JSON, with no NaN and no infinity, is at most `DETAILS_BYTES` of UTF-8. It is kept as that JSON read back, so what is shown is what is stored. A wrong type is a `TypeError` and a broken bound a `ValueError`. Either fails the policy closed as `raised`, as any error of its own does.
3. It takes the context's count as `n`, and adds one.
4. It asks the context's `recall` for a recorded answer. When there is one, it returns `schema.read(value)`.
5. It notes the stop in the context and raises `Interrupted(raised_by, n, message, schema, details)`.

`Interrupted` is a `BaseException` in the same module, and is not exported. Reason: `except Exception` in a policy's body does not catch it, and it came out unchanged through `asyncio.gather`, `asyncio.wait_for` and `asyncio.timeout` (EXECUTED, stops). A stop that is an `Exception` is swallowed by the commonest handler there is, as the job source found of another library.

Step 4 is reached only by tests until part 5 enters a `Run`.

### 2. One context a policy is entered around it, and it is closed when the policy ends

`_Asking` is a private mutable dataclass of `raised_by`, `recall`, `count`, `stops` (the list of what was raised) and `closed`. `judge` sets it in a context variable around each policy and closes it after, whatever the policy did.

A task that a policy starts copies the context and shares the object, so a question asked inside `gather` counts in the same row. A task the policy leaves behind finds it closed, and gets the `RuntimeError` in its own task (EXECUTED, stops).

`recall` is `Callable[[str, int, str, dict[str, Any]], Recalled | None] | None`. It is given the raiser, `n`, the message and the schema's JSON. `Recalled` is a `NamedTuple` of `interrupt_id` and `value`, the bytes of the answer. It is how the context reaches a job's answers without `decisions.py` importing them, since that module sits below the store's records. In part 5 `recall` may also answer an `Offered` raw answer, and `Verdict` gains `unfit`.

### 3. `require_approval` is `interrupt` with `Approval`, turned into a decision

```python
async def require_approval(message, *, details=None) -> Decision
```

A yes gives `Decision.allow()`. A no gives a denial with the person's reason, or `not approved` when none was given. The denial also holds the id of the interrupt it came from, in a field `_answered` of `Decision`: `init=False`, `compare=False`, `repr=False`, `None` by default, set by `object.__setattr__` as `Policy._held_loop` is filled. `Refusal` gains `answered: str | None = None`, which carries it on.

The id is that of the `Recalled` answer. `interrupt` and `require_approval` share one private function that gives the answer and the id.

The words `Denied by ann` are made from `answered` in part 5, which knows who answered. Until then such a denial reads as a policy's.

### 4. Deny is stronger than stop, and stop is stronger than allow

`judge(step, policies, *, recall=None)`. `Verdict` gains `stopped: Stopped | None = None`, a frozen value of the policy's name and its `Interrupted`. `PolicyFailure` gains `swallowed`.

Every policy is still asked, in order. After the last:

- a denial or a failure refuses the step as today, and every stop is dropped;
- else the first stop, in the order the policies were added, is `stopped`;
- else the step may run.

A policy that asks twice at once, by `gather`, is stopped on the question with the lowest `n`.

Reason: the plan's order. A person is not asked about a step that a rule refuses anyway.

| What the policy did | The verdict |
|---|---|
| a stop came out of it | stopped |
| a stop came out inside a `BaseExceptionGroup` whose every leaf is one, as a `TaskGroup` gives | stopped |
| such a group with an ordinary exception beside it | failed, `raised` |
| it returned, after a stop was raised in it | failed, `swallowed` |
| it raised another `Exception`, after a stop | failed, `raised` |
| it passed its timeout or held the loop past it, whatever came out | failed, `timeout` |
| a stop came out, alone or in a group, and its caller was cancelled while the policy ran | `CancelledError`, and nothing is stored |
| any other `BaseException`, or a cancelled caller | goes through, as today |

A `TaskGroup` turns the stop into a `BaseExceptionGroup`, which no `except Exception` catches (EXECUTED, stops). Without the second row it would leave the verb as a raw exception. `judge` reads a group with `split(Interrupted)`.

**The caller's cancellation wins over a stop.** `judge` reads `task.cancelling()` before each policy. When a stop comes out, alone or in a group, and the count has grown, `judge` raises `CancelledError`, before it looks at the timeout. No later policy is asked and nothing is stored. Without this, a policy that asks in a `finally` while its caller is cancelled used the cancellation up, and the job would be stored for a caller that has left (EXECUTED, cancels, on the three versions). The count is compared with the one before the policy, and not with 0: a call made while a task cleans up after an earlier cancel is an ordinary call, and was stopped as one (EXECUTED, cancels). The timeout's own cancel is taken back before the count is read. `src/vfs/mcp_servers/pool.py:632` compares the count in the same way.

A bare `except`, a `finally` that returns, and `gather(..., return_exceptions=True)` each swallow the stop (EXECUTED, stops). The list of the context finds all three. The failure is one `WARNING` on `vfs.decisions`, `policy %s went on after it asked its caller, on %s`, and its detail is `the policy <name> went on after it asked its caller, so the step was refused`.

### 5. A policy is written to reach the same question when it is asked again

The docstrings of `interrupt` and `require_approval` say three things. The policy runs again from its first line when the job is carried on, so whatever it writes for itself is written again. So what it asks must depend on the step alone, and a message with the time in it is a new question each time. Anything that bears on the answer belongs in the message, since `details` is not compared.

### What `_admit` does with a stop

### 6. The order in `_admit` is as built, with the stop last

1. **A thing that has stopped.** When the outermost running thing of this file system has its `stopped` set, the call is answered with that outcome's failures as the verb's own answer type. It reaches no policy and no storage, whoever its caller is.
2. The refusal of a call made while a policy is asked, the lookup of a kept answer, the proof of rights and the policies, unchanged.
3. **A denial**, unchanged.
4. **A stop** goes to `stop_call` (decision 7). Its facts are made an answer of the verb and merged with the parts already refused or already answered. When a job was stored or joined, it is set on the merged answer by `with_job`.
5. **A step that may run** is looked at once more. When the outermost running thing has its `stopped` set by then, the call is answered as in 1. Otherwise every running thing is told of the step, by `let_through` (decision 12), and `_admit` returns. A call made while a policy of this file system is asked is not told, which `_admit` knows by `self in ctx.consulting`. It is the policy's own act and not the thing's, and a policy runs again from its first line at every resume, whatever it judges. Without this rule, a policy that wrote a line to a log as the system and then asked had its `write` told before the stop, so the thing would have changed a file and could never be stopped. With it nothing was told, and the `edit` was still told when the policy allowed it (EXECUTED, told).

**The second look is the last thing `_admit` does**, after its last wait and after any wait a later part adds there, such as part 5's claim. No await stands between the look, the telling and the return. So a change that was waiting for its kept answer, its proof or a policy when the thing stopped is not made. With the first look alone, a write that waited in its policy landed after the stop. With both it did not (EXECUTED, held). A call that waits for nothing, since no policy matches, needs the first look only.

A denial, or a whole answer that was kept, found after the thing stopped is returned as it is, since it changes nothing.

**What reaches a storage before `_admit` looks first too.** `AsyncVirtualFileSystem._held_back()` answers the failures of the outermost thing's `stopped`, or nothing. It is synchronous and reads one context variable. Beside `_admit`, six places ask it before their first read:

| The place | What it does before any admission | What it answers |
|---|---|---|
| `_exec_core`, after the gate of its parameters | reads the entry of a tool, and with no policy typed for `exec` never calls `_admit` | `run_of(refused("exec", ...))` |
| `_run_cli_call` and `_session_cli`, beside their refusal of a call made inside a policy | read the words the caller holds; a line of builtins makes no call at all | `refused_line(...)` with the first failure |
| `_walk` | reads the caller's rung at a seed that is a connected server's tool | `refused("traverse", ...)` |
| `_route_edge_batch` | reads the rung at such an end, and for `mkedge` writes its anchor | `refused(op, ...)` |
| `_route_pairs` | a `stat`, for a copy on a mount that cannot make a folder | `refused(op, ...)` |
| `exec_takes_input`, before it resolves the path | reads the entry of a tool, or a server's | `False`, so that nothing is gathered; the `exec` that follows is answered the stop |

With the look in `_admit` alone, `cli("echo hi")` and an `exec` of a connected tool succeeded beneath a stopped thing, and five more calls sent statements. With the looks of the table, 37 calls of 37 were answered the stop with 0 statements (EXECUTED, held; the row of `_route_pairs` is READ, `src/vfs/base.py:5798-5819`). The shell's host asks `exec_takes_input` before an `exec` with piped input (READ, `src/vfs/shell/host_components.py:473`). At a tool it sent 3 statements and reached no `_admit` (EXECUTED, told), and at a server that acts as its caller it may open a connection (READ, `src/vfs/mcp_servers/call.py:138-140`).

What the kernel does for itself is not held back: the entries of tools added since the last call are stored by the next call that can see `/bin`, beneath a stopped thing or not. A list of `/bin` after `add_tool` sent 14 statements before `_admit`, and none the next time (EXECUTED, told). It is done once, and it is no caller's work.

**A body looks just before it starts.** `ToolExecRuntime.closed_run` is asked at that moment today, since a close may land while a call waits (READ, `src/vfs/catalogue.py:283`, `:556`, `:586`). It becomes `may_not_start`, which answers the refusal of a closed file system, or else the stopped outcome, or `None`. `_run_word` asks it before a word's line or a program is started. `McpExecRuntime` gains the same member, asked just before `owner.call_tool`. When that answers `None`, the things outside the call are told `let_through("exec", call)`, since a call of a server cannot be taken back. A call a policy makes while it is asked is not told here either. Without this look, a tool whose entry was being read when the thing stopped ran its body, and with it did not, as an `async` tool and as a plain one (EXECUTED, held). A plain function is asked in the tool's own thread, so the look and a stop may cross. Its body may then start, and each call it makes is answered as in 1.

A step let through before the thing stopped goes on to its end. Nothing recalls it, and the stop has counted it (decision 12).

### 7. `stop_call` in `src/vfs/jobs/stopping.py` does the rest, handed what it uses

`base.py` is 7,315 lines, and the rewind already shows the shape: a frozen `StopKernel` of `fs`, `store`, `lifetime`, `mount_of`, `stat`, `read` and `tree`, as `RewindKernel` is (READ, `src/vfs/rewind.py:138-152`). `AsyncVirtualFileSystem._stop_kernel()` makes one.

`async def stop_call(kernel, op, call, shown, step, stopped, who) -> CallStopped`, a value of `errors` and `job`. Each line below may answer with a fact, and then nothing is stored:

1. The caller names no person (decision 10).
2. The call may not be stopped now (decision 11).
3. The call is written down: `SavedCall.of(op, call)`, its `call_digest`, and the `step_digest` of the shown call. The two are one `SavedCall` where nothing was refused.
4. The preview is made (decisions 14 to 17).
5. With a running thing, the stop is handed to the outermost one (decision 12) and no job is stored here.
6. With none, the job is stored.

Steps 3 and 6 send their bodies to the pool by `call_offloaded(offload_pool(), ...)`.

### 8. The job that is stored

`store_stop(kernel, pending, *, kind, body, join_kind, work, fingerprint=None, journal=None) -> CallStopped` is in the same module. A lone call and, later, a running thing store through it, so a stop is stored in one place. It builds part 3's `JobStop` and `JobWork`, calls `store_job` with `join_digest(who, None, join_kind, work)` and `kernel.lifetime`, and reads the word:

| Word | The answer |
|---|---|
| `stored`, `joined` | The row's `Job`, and `awaiting_answer(job)`. The current call's `job_id` is set to its id. |
| `running` | `vfs.unavailable`, retryable: `the same call is being carried on; send it again shortly`. It holds no id, by part 2's decision 15. |
| `KernelStoreUnavailable` | its own `error` |
| `UnreadableJobError` | `vfs.internal`: `the job that waits for this call cannot be read` |

`no_turn` cannot come back, since no session is passed. Part 6 adds it with the session.

For a lone call the kind is `call`, the body is `encode_call(saved)`, the kind of join is the verb, and the work is `call_digest`. Part 9 gives `stop_call`, and `_admit` which hands it on, the keyword `fingerprint: str | None = None`, stored with a job of the kind `call` whose call is an `exec` of a tool or of a connected server's tool, and joined over with its `call_digest`.

A call that joins gets the waiting job as it was stored, with that job's preview. The one just made is dropped. Its cost is the two reads.

**The names and digests**, by `digest` of `request_keys.py`:

- the job's id is `new_job_id()`;
- the interrupt's id is the first 32 characters of `digest(["vfs.interrupt.1", job_id, place, raised_by, n])`;
- the question's digest is `digest(["vfs.question.1", message, json_schema])`.

Reason: the job source's decision 9, with its NUL-joined text replaced by the one canonical form the tree has. `details` is in neither digest. Part 5 makes the interrupt's id over the question's digest and the step's digest too, `["vfs.interrupt.1", job_id, place, raised_by, n, question_digest, step_digest]`, so that an id names one question about one step.

`Interrupt.expires_at` is the store's `now()` and the lifetime. The row's own time is the one a reader is given.

### 9. The seen vids stand in front of the saved part

`encode_saved(place, seen, body) -> bytes` and `decode_saved(data) -> SavedPart` are in `src/vfs/jobs/stopping.py`. The layout is that of part 2's decision 17: the tag `vfs.saved.1` and a newline, eight bytes of length, the ASCII JSON of `{"place": ..., "seen": {...}}` with sorted keys, then the body. `SavedPart` is a `NamedTuple` of `place`, `seen` and `body`. A record of another form raises `SavedCallError`.

A key of `seen` is the path in the caller's namespace. A value is a vid or `absent`, the word of `ABSENT`.

Reason: neither the plan nor part 3 gives the seen vids a column, and every kind of job needs them. In front of the body they need no column and no change of part 3. They live and are replaced with the saved part, and a resume reads that part anyway.

**The place is that of the step the preview showed.** A resume hands the vids to the step at that place and to no other. A job of the kind `call` writes its saved part anew at every stop, so its vids are always those of the preview it shows. A job of another kind that stops again at the empty place keeps its saved part, by the plan's rule, and with it the place and the vids of the earlier question, whose recorded answer is still to be used. The `exec` asked about there has no seen vids, so none is lost. Without the place, the next resume would hand an edit's vids to the `exec`, or make the approved edit with no guard on the version that was shown.

The step's digest does not hold them. It is part 2's `step_digest` and nothing more.

### 10. A call that names no person is never stopped

A person is a subject of the kind `user`. `people_of(authority) -> tuple[str, ...]` in `src/vfs/authority.py` gives their distinct ids, sorted: one person may stand in an authority twice, with different scopes. It is also what `asked_for` is made from, which by part 3's decision 5 holds each id once.

A call with none is an anonymous one, a service acting for itself, or one on behalf of subjects that are all services. Its policies are asked as always. When a denial stands, that is the answer. Otherwise the step fails with `vfs.invalid`, the step's one path, `data` of `{"policy": <name>}`, and the detail: `a call that names no person is never interrupted; make this call with the authority of the person or agent the work is for`.

The system authority is shown to no policy, so it never comes here (READ, `src/vfs/base.py:4668-4673`).

Reason: ruling 7, and the ask source's decision 4. A nightly load made as a service would otherwise wait for an answer nobody is there to give.

### 11. A call that cannot be stopped fails as a policy's denial, and says why

`cannot_stop(why)` in `src/vfs/jobs/running.py` is `classified(ErrorKind.policy_denied, detail=f"this call cannot be stopped to wait for an answer: {why}")`. `stop_call` adds the step's one path, the name of the policy in brackets at the end of the message, and `data` of `{"policy": <name>, "asked": True}`, with `paths` for a step of several, as `policy_refusal` does.

```text
ERROR /contracts/acme.md: Refused by a policy: this call cannot be stopped to wait for an answer: it was made inside a shell line (policy contracts_need_a_person) — A rule of this file system refused this step, so nothing was changed. Do not retry it or make the change another way. (retry: never)
```

The first that holds answers, in this order:

| The case | `why` | Lifted by |
|---|---|---|
| `current_session(fs)` is set | `it was made through a session` | part 6 |
| a running thing refuses, outermost first | the thing's own (decision 12) | parts 8 and 9, spec 6's part 14 |
| `UnsavableCallError` | `its arguments cannot be written down` | nothing |

Reason for the kind: the step was not run because a policy did not allow it. An agent reads the hint it needs, not to go round it. A shell command prints `Permission denied`, as for a denial. `vfs.unsupported` would tell it to try another mount, and `vfs.invalid` to fix a parameter.

### Things that are running

### 12. `src/vfs/jobs/running.py` holds the seam, and a stand-in that always refuses

The module holds `Run`, `Running`, `CannotStop`, `PendingStop`, `cannot_stop` and the two context variables. It is on the rung of `vfs.steps`, and imports `vfs.results`, `vfs.authority`, `vfs.jobs.values` and `vfs.storage.request_keys`.

**`Running`** is the plan's protocol: `kind`, `place()`, `refusal()`, `saved()`, `fingerprint()`, `inputs_digest()`, `answer_holds(place)`, `stopped` and `carry_on(run)`. It gains one attribute, `waiting: PendingStop | None`, and one method, `let_through(op: Op, call: Mapping[str, object]) -> None`. `refusal()` answers a `ResultError` made by `cannot_stop`, or `None`. `saved()` answers the kind's own bytes, to which `store_stop` adds the frame of decision 9.

**`let_through` is how a thing learns of a change in time.** `_admit` calls it on every running thing, outermost first, for each step it lets through, but for those a policy makes while it is asked, with the public call. It is synchronous, may be called twice for one call of a connected server, and does no more than note what it is told. A thing whose `refusal()` speaks of changes counts one from that moment, and not from the moment it lands. So a change that is still on its way refuses the stop. Which steps count is each kind's own, by the verb and, for an `exec`, by its path. A change that the storage then refuses stays counted, so a tool whose `edit` failed cannot be stopped later in that run, although no file changed: an `edit` whose text is not there was let through and then answered `vfs.invalid` (EXECUTED, told). This is the safe side: a failure may be in doubt, and nothing in the seam says that a call has ended. A way to take a count back can be added.

**Part 8 adds two more methods.** `stop_call` awaits `make_ready()` on every running thing, outermost first, after the preview and before the second look at `stopped` described below; `printed(fs, journal)` gives what a thing had printed, for a `Cancel`. A stand-in does nothing in the first.

**`PendingStop`** is a frozen value of `authority`, `interrupt`, `place`, `question_digest`, `step_digest`, `verb`, `path`, `paths_count` and `seen`. It is what a stop holds before it is known what is stored with it. Part 6 adds `session: JobSession | None = None`, for a thing that stores its stop at its end.

**The context.** `run_thing(fs, thing)` is a context manager that adds a thing beneath those that run. `things(fs)` gives those of one file system, outermost first. They are kept by file system, as `CallContext.consulting` is, so a tool that calls another file system makes that one's own calls. A plain tool's thread copies the context, and so sees them.

**A stop beneath a thing.** The place is each thing's `place()`, joined by `/`, outermost first; it is empty when nothing runs. Once the preview is made, `stop_call` looks at the outermost thing again. When it has stopped meanwhile, that outcome is the answer. Otherwise it asks every running thing's `refusal()` a second time, since a change made beside this one may have been let through while the preview was read. Any fact fails the step as before. Then `waiting` and `stopped` are set. No await stands between the second asking and the setting. With one asking, a write made while the preview was read landed and the thing still stopped; with two, the step was refused and the thing did not stop (EXECUTED, held). `stopped` is a refused outcome with the fact `awaiting_answer(job)`, whose job is made from the pending stop and is of the thing's kind. It is not yet stored.

**The outermost thing stores it.** When its run has ended, it calls `store_stop` with `waiting`, its own kind, `saved()`, `inputs_digest()`, `fingerprint()` and the kind of join, `cli` or `exec`. Parts 8 and 9 and spec 6's part 14 do so. In this part only a test's own `Running` does.

**`CannotStop(why)`** is a frozen value whose `refusal()` is `cannot_stop(why)`, whose `stopped` is always `None` and whose `let_through` does nothing. It may stand among the things and has no other member. Once the refusals have been read none is left, so nothing asks it for a place.

| Set where | Around | `why` |
|---|---|---|
| `_line_run`, `src/vfs/shell/host.py:637`, with `in_line` | the machine's whole run, so `run_line`, `cli`, a script and a word that is a line | `it was made inside a shell line` |
| `_exec_core`, the arm of a tool or a program | `answer_bin_exec` | `it was made inside a tool` or `it was made inside a program` |
| `_exec_core`, the arm of a connected tool | `answer_mcp_exec` | `it was made inside a call of a connected server` |
| `_exec_script_streams` | everything after its own admission: the read of the script and `_exec_first_line` | `it was made inside a stored script` |
| `_with_saved_output` | its `write` | `it saves the output of a run` |
| `add_mount` | its `mkdir` | `it makes the folder of a mount` |

The last two are not in the plan. Without them a policy that asks about `/tmp` or about a mount's folder would store a job for half of a call: a saved output no reply names, or a folder at which nothing is ever mounted.

`_line_run` holds a `Router`, which may be a session's guard. `Router` gains a read-only property `_kernel: object`, private as its `_shell_words_held` is: a file system answers itself, and the guard answers the file system it holds.

**An `exec` that starts a thing is admitted before that thing is set.** `_admit_exec` admits under the things as they were when `_exec_core` began. So the place of a tool's own `exec` is empty although its `@path` arguments were read before it, inside the stand-in (EXECUTED for the order, beneath). The second admission of a script whose first line names a program is beneath the script's stand-in. Otherwise the two would share the empty place, and one answer would be found for both.

### 13. `KINDS` is an empty mapping in `src/vfs/jobs/kinds.py`

`KINDS: Final[Mapping[JobKind, Callable[[object, StoredJob, bytes], Running | ResultError]]] = MappingProxyType({})`. Its docstring says that each kind adds itself there, and that `call` has no entry. Its rung is that of `vfs.tool_edges`, above the shell, the catalogue and the connected servers, and beneath `vfs.base`.

`Run` is a frozen value of `job_id` and `answers`, a mapping from an interrupt's id to a `GivenAnswer` of `place`, `question_digest`, `step_digest` and `value`. `in_run(fs, run)` sets it and `current_run(fs)` reads it. Where one is set, `_admit` hands `judge` a `recall` that finds the answer by the interrupt's id, uses it where its place, question's digest and step's digest are all equal, and only when every running thing's `answer_holds(place)` is true. Where a `Run` holds an answer at this place, `_admit` works out the step's digest before it calls `judge`, by `call_offloaded(offload_pool(), ...)`, and the `recall` closes over it. Reason: `recall` is synchronous and runs on the loop, and the digest hashes every body of a batch. A call with no `Run`, and one at a place no answer is for, never works it out. Part 5 adds the given answer, the claim, the door and the thing, and what a stop inside a `Run` does. It makes `Run` a mutable class, and nothing in this part relies on it being frozen.

### The preview

### 14. The preview is made for every verb, once, as the caller, and holds the shown call

`async def preview_of(kernel, step, who) -> Previewed | list[ResultError]` in `src/vfs/jobs/preview.py`. `Previewed` is a `StepPreview` and the seen vids.

Its reads are the public `stat`, `read` and `tree` as the caller, so every rule of rights holds. They run inside `decisions.within(fs)`, so no policy is asked about them, and inside `no_reply_ceilings()`, so a ceiling of an MCP reply does not cut them. They are calls of the log beneath the stopped one, since they are made. They pass no session, so they give no file a stamp.

| The step | Reads | Entries and lines | Seen vids |
|---|---|---|---|
| `write` of one file | a `stat`; a `read` when the file is text of at most `PREVIEW_BODY_BYTES` and the new body is too | the changed lines, or the note `new` and the first lines | the file, or `absent` |
| `edit` of one file | the same | the changed lines | the file |
| `write`, `edit` or `delete` of several | one `stat` of all of them | one entry each, with the note `new` for a write where nothing is, and `not there` for an edit or a delete | each path |
| `delete` of one | a `stat`; for a folder with `cascade`, a `tree` of `PREVIEW_BENEATH` rows | the note `a folder with 12 entries beneath it`, or `at least 1,000` | the path |
| `move` | a `stat` of every source | one entry for each pair, with `to` | each source |
| `copy`, `mkdir`, `restore` | none | the paths, with `to` where there is one | none |
| any other | none | each path of `reach`, and beneath the first the arguments | none |

- **The arguments** are every parameter of the step but its paths, `authority` and `request_key`, that is neither `None` nor its default, by `rows_of(type(step))`. Each is `name: value`. Text prints as it is, bytes as their count, and all else as JSON. A mapping, as the `arguments` of an `exec`, gives one line for each key, with the value as JSON: `arguments.to: "bob"`. An `edit`, a `write` or a `delete` of several has these lines beneath its first entry, `edits` as `old: ` and `new: ` lines, since no changed lines say what will be done.
- **An `append`** is shown as the lines it adds, by `appended` over the text read.
- **`replace=True`** of a move or a copy gives the note `may replace what is there`.
- **Changed lines** are those of `compute_diff` (`src/vfs/models/versioning.py:97`) that begin with `+` or `-`, without the two headers. The sign is followed by a space. Its mark for a missing last newline is kept, since a change may be of that alone.
- **A bytes body, or a text over the bound,** gives the note `2 bytes to 14 bytes`. An `edit` of such a file gives its `old` and `new` lines.
- **The vid** is that of the row whose text was shown, so of the `read` where there was one. A `read` gives the text and the vid in one row (EXECUTED, reads). A storage that gives no vid leaves none. The `stat` names no columns: the default ones hold the `kind`, the `version`, the `vid`, the size and the `content_hash` that decision 16 reads (EXECUTED, facts).
- **A lone surrogate** in what a preview shows is written as its escape, such as `\ud800`. Pydantic validates a text that holds one and then fails to write it as JSON (EXECUTED, [part 3's rows probe](probes/part-3/what_a_row_must_carry_output.md)), so an answer that carried such a job could not be dumped.
- **`compute_diff` always runs on the offload pool.** It is Python's `difflib`, whose worst case grows with the square of the lines.

A step that reads nothing, such as `grant`, is shown by its arguments. The job source had `None` there. Reason: a person asked about a `grant` must see the level, and one asked about an `exec` must see the words. Part 2 rules this in its decision 3.

Reason for the caller: the call runs as the caller, so the caller's view is the true one.

### 15. Every part of a preview is bounded, and says what it leaves out

| Constant of `src/vfs/jobs/preview.py` | Value | What is said past it |
|---|---|---|
| `PREVIEW_CHANGES` | 20 entries | `... and {n} more`, by `count` |
| `PREVIEW_LINES` | 40 lines of one entry | `... and {n} more lines`, by `more_lines` |
| `PREVIEW_LINE_CHARS` | 160 characters | the line is cut and ends ` … and {n} more characters` |
| `PREVIEW_BODY_BYTES` | 65,536 | the size alone |
| `PREVIEW_BENEATH` | 1,000 | `at least 1,000` |
| `PREVIEW_BYTES` | 65,536 of UTF-8, over paths, notes and lines | lines are left out from the last entry up, and counted in its `more_lines` |

None is a limit on what may be stopped. A cut line says so because a person who approves the start of a line must know that there is more.

`count` is the paths of the whole shown call, and the pairs of a move or a copy.

### 16. A change of one path that its own reads show cannot be made is refused, and nobody is asked

While the preview is made, a call of one path is refused where its own reads show that the storage would refuse it. The fact is the storage's own. The first row that holds answers:

| The case | The fact |
|---|---|
| a `write` with `if_absent`, or with an `if_vid` of `absent`, where anything stands | `classified(ErrorKind.exists, path, data=...)`, the data being the `kind`, `version` and `vid` of the row seen, and its `content_hash` where it has one |
| an `edit`, `delete` or `move` of a path that holds nothing, or a `write` whose `if_vid` is a vid there | the `not_found` the `stat` gave |
| an `if_vid` that is not the vid seen, `absent` among them for an `edit`, a `delete` or a `move` | `stale_vid(path, version, vid)` |
| an `edit` of a text file whose text is not there, or is there twice | the fact of `applied_text` (`src/vfs/storage/editing.py:31`) over the text read |

**Each fact made here is given its `source`**, the path of the mount that holds the path, by `model_copy(update={"source": mount_of(path)})`. The `not_found` of the `stat` has it already. A storage's answer gains it on its way out, by `with_mount`.

28 cases of these rows were equal to the storage's own answer in every field, at the root and on a mount, on SQLite and on Postgres 16 (EXECUTED, facts). A directory is among them: `if_absent` over one is `vfs.exists` with no hash, and a stale vid at one is the conflict and not the wrong kind. The order is the storage's: a stale vid is answered before a text that is not there.

**What these rows do not hold is asked about, and the storage refuses it when it is carried out**: a target of the wrong kind, which is an edit of a folder or of a bytes file and a write over a folder; a missing parent; a full folder deleted without `cascade`; a target that stands where a move or a copy does not replace; an `edit` of a text over `PREVIEW_BODY_BYTES` whose text is not there; and every call whose preview reads nothing, such as a `chmod` or a `copy` of a path that holds nothing. The last two fail at the storage today (EXECUTED, told). Each may be added later without a change of any record. Where a move's source is missing and its target stands, the storage's fact also names the target, and the one given here does not (EXECUTED, facts).

A batch is not refused so. A mount refuses a batch whole when one path of it is missing (EXECUTED, batches), but a batch over two mounts may land on one of them. Its entry says `not there`.

**A read of the preview that fails for any other reason** fails the call with that reason, and no job is stored. A database that is down is not a question for a person.

Reason: an agent that mistypes `old` learns it at once and mends it. Otherwise a person is asked to approve an edit that can never land. These are the mistakes an agent makes most, and the reads of the preview show them at no further cost.

### 17. The preview shows no more than each person who may answer may read

It holds lines of the files the call names and of no other. It is made as the caller, and an authority of several people reads only what each of them may (READ, `rights.py:568-572`). So whoever may answer by ruling 6 could read every line when it was made. The words of a policy, and the `details`, are the host's and are shown as they are.

### The rest

### 18. A rewind that meets a policy that asks fails as a denial does

In `_denied`, a verdict with `stopped` and no refusal gives the fact of decision 11 with the `why` `a rewind cannot wait for one`. The rewind then raises as it does for a denial, with nothing put back. The first batch that is denied or asked about ends the walk, as the first denial does today.

Reason: the plan's rule. A rewind is one act over many batches, and holds a report and not a call.

### 19. The call log's row holds the job's id, and nothing else of the log changes

`store_stop` sets `job_id` on `current_call()` when that call belongs to the file system (READ, `src/vfs/call_ids.py:85-99`; `src/vfs/call_log.py:686` writes it). The row's status is a failure and its kind `vfs.interrupted`, as part 2's fact gives it. A call that joins holds the id of the job it joined.

### 20. `policies.review(paths=...)` asks before a change beneath its paths, and before any `exec`

`src/vfs/policies.py` holds `review(paths: Sequence[str]) -> Policy` and lists it in `__all__`. Its rung is that of `vfs.judging`.

- It is typed `Mutation | ExecStep`. It is never asked about a read.
- For a change that touches one of its paths: `return await require_approval(f"A change under {path} needs approval.")`, with the first such path in the order given. Any other change is allowed.
- For an `exec`, whatever its path: `return await require_approval(f"A run of {step.tool} needs approval.")`. Reason: a tool may change what no path of its step names. Both published pages say "every run of a tool". A stored script whose first line names a program is asked about twice, the second time beneath the script's stand-in, so until part 8 replaces that stand-in `review` refuses it.
- `paths` is required. A `str`, or an item that is no `str`, is a `TypeError`. An empty one, a path that is not absolute, and one `resolve_path` refuses are a `ValueError`. The paths are kept in their canonical form, once each.
- Its name is `review(` and the paths joined by `, ` and `)`. Its timeout is the default.

No other ready-made policy ships.

## Cost

| What | Rides on | Statements and work |
|---|---|---|
| A call no policy is typed for | 150,000 calls a day | none: one read of a context variable, before the policies are looked up |
| A policy that does not ask | the same | none: one small object for each policy asked, one read of `task.cancelling()`, and one more read of the context variable |
| A stop of one file | 1,500 a day; 37,500 at the ceiling | a `stat` and a `read`: 4 statements on SQLite and 6 on Postgres (EXECUTED, reads). Then part 3's 3: one read, and two in one commit |
| A call that joins | a caller's resend | the same reads, and 1 statement |
| A stop of a batch | a stopped batch | one `stat` of its paths: 2 statements for 2,000 paths on SQLite and 3 on Postgres (EXECUTED, reads), chunked by the storage's `membership_budget`; then part 3's pages |

So stops add about 13,500 statements a day on Postgres, and 337,500 at the ceiling, beside about a million for the day's writes. The plan's table has five statements a stop. Nine is the count of the probes, six of them the reads on Postgres.

**Memory.** A stopped batch holds the call, its canonical form for the digest, one row for each path, and its encoding: 43,946,767 bytes for 10,000 files of 4 KiB (part 2, decision 17). It is let go when the job is stored. No cap is set. The direction is an encoding that is cut into pages as it is made.

**Locks.** None but part 3's commit. The policies, the preview and the encoding all run before it, with no transaction open. No read waits on a stop.

**Beneath a stopped thing** a call costs one read of a context variable, and no statement but those of the kernel's own work that decision 6 names, once for each time tools were added.

**The policies' timeouts** do not cover the preview or the store, which run after the last policy.

## Left as it is

- `Decision` has two public shapes. No third value is added.
- The order of the lookup, the proof and the policies, and what each costs.
- `Step`, which gains no field and no JSON form.
- `system` and membership calls, which no policy is shown.
- The anchor of a connected server's tool, a row of the kernel's own, is written before `mkedge` is admitted. So it stands after a denial today, and after a stop too (EXECUTED, held). The edge is not made, and a later edge at that tool uses the anchor.
- The help of a tool, `tool --help`, is an `exec` that a policy is shown, as today, so `review` asks about it.

## Tests

Each is written first and seen failing. A store is in memory unless it says otherwise.

**`tests/test_decisions.py`**

- `test_interrupt_outside_a_policy_raises`, and from a task its policy left behind.
- `test_a_wrong_message_schema_or_details_raises`: a blank message, 2,001 characters, a `Cancel`, details of 65,537 bytes, details with a NaN, a key that is no string.
- `test_a_recorded_answer_is_returned_as_the_schemas_type`: `Approval`, a `Choice`, a model.
- `test_require_approval_turns_an_answer_into_a_decision`: yes; no with a reason; no without; the interrupt's id is on the denial and in neither its equality nor its repr.

**`tests/test_judging.py`**

- `test_deny_beats_stop_and_stop_beats_allow`: the three policies in all six orders; each is asked once.
- `test_the_first_policy_that_asks_is_the_one_that_stops`.
- `test_a_stop_reaches_the_verdict_through_every_ordinary_shape`: plain, `except Exception`, `gather`, `wait_for`, `timeout`, `TaskGroup`.
- `test_a_swallowed_stop_refuses`: a bare `except`, a `finally` that returns, `return_exceptions=True`; one record on `vfs.decisions` each. It guards against a `judge` that trusts the return.
- `test_a_group_with_a_fault_beside_the_stop_has_raised`, and a `KeyboardInterrupt` still goes through.
- `test_a_stop_past_the_timeout_is_a_timeout`.
- `test_a_cancelled_caller_is_not_stopped`: a policy that asks in a `finally`, and one that asks in a `TaskGroup`, each cancelled while it waits; and a call made in the cleanup of a cancelled task, which is stopped as any other.

**`tests/base/test_stopping.py`**, new:

- `test_a_policy_that_asks_stops_the_call_and_stores_it`: the file's vid and text are as before; one row of `vfs_jobs`; the saved part decodes to the empty place, the seen vids and an equal call; `interrupted` is true. Also on the Postgres leg.
- `test_each_verb_a_policy_is_shown_can_be_stopped`: one call for each of the 25 step classes a policy can meet; each saved call reads back equal, each preview prints, and nothing changed.
- `test_an_exec_that_is_asked_about_does_not_start_its_tool`: the body ran 0 times, and the saved `arguments` are those bound.
- `test_the_same_call_joins_its_job`: one row, one id; two request keys are two jobs; another caller has its own.
- `test_a_call_whose_job_is_carried_on_is_told_to_wait`: the state set through part 3's `claim_job`; `vfs.unavailable`, retryable; the id is in no part of the fact.
- `test_a_batch_one_mount_refused_is_saved_whole_and_shown_in_part`: the errors hold the refusal and the waiting fact, the job is on the merged answer, the preview names one mount's paths, and the step's digest is that of the shown call.
- `test_a_keyed_call_answered_before_asks_nobody`.
- `test_a_caller_that_names_no_person_fails_and_stores_nothing`: anonymous, a service, a service on behalf of a service; 0 rows; a second policy that denies wins.
- `test_a_call_that_cannot_be_stopped_fails_and_stores_nothing`: through a session, a line, a script, a script whose first line names a program, a tool's body, a tool's `@path` argument, a connected tool's argument, a program's door. Each asserts 0 rows, the `why`, and that the file is unchanged.
- `test_a_saved_output_and_a_mounts_folder_store_no_job`.
- `test_a_root_that_names_no_place_answers_unsupported`, and a store that fails gives its own fact.
- `test_a_thing_that_stopped_answers_every_call_beneath_it`: a test's own `Running`; every later call reaches 0 policies and makes 0 storage calls, with `exec` of a tool, of a script and of a connected tool, `cli` of a line of builtins, `cli` through a session, a `traverse` from a connected tool, an `mkedge` at one and `exec_takes_input` at a tool among them, the last answering `False`; no tool was added since the last call; no anchor is written; the outermost thing then stores the stop by `store_stop`.
- `test_a_copy_beneath_a_stopped_thing_asks_no_mount`: a mount that declares no `mkdir`; 0 storage calls.
- `test_a_change_waiting_in_its_policy_when_the_thing_stops_is_not_made`: a test's own `Running`, two changes gathered, the second held in its policy until the first has stopped; the second reaches 0 storage writes and answers the stopped outcome. The same for one held in its proof of rights.
- `test_a_body_does_not_start_beneath_a_thing_that_stopped`: no policy is typed for `exec`, and the thing stops while the entry is read; an `async` tool, a plain tool, a program and a connected tool each run 0 times.
- `test_a_refusal_that_appears_while_the_preview_is_read_fails_the_step`: `refusal()` answers `None` and then a fact; `stopped` is not set and 0 rows are stored.
- `test_a_thing_is_told_of_each_step_let_through`: before the storage is reached; with a policy and with none; a denied, a kept and a stopped step are not told; a call of a connected server is told with no policy typed for `exec`; an `edit` the storage refuses stays told; a policy that writes a file as the system and then asks: its `write` is not told, and the thing stops. The same for a policy that calls a connected server as the system.
- `test_the_saved_part_names_the_place_its_vids_belong_to`: a stop beneath a test's own thing, and one of a lone call, each decoded; a record cut short or of another tag raises `SavedCallError`.
- `test_of_two_stops_at_once_beneath_a_thing_the_first_stands`.
- `test_an_exec_is_admitted_at_the_place_outside_its_own_thing`: the pending stop's place, for a tool and for a tool inside another thing.
- `test_the_rows_of_a_stopped_and_a_joining_call_hold_the_jobs_id`.
- `test_a_recorded_answer_is_used_only_for_its_question_step_and_place`: inside `in_run`, each of the three changed in turn asks again, and so does a thing whose `answer_holds` is false. The digest is worked out on the offload pool, once, and 0 times with no `Run`.
- `test_a_call_with_no_policy_sends_the_statements_it_did`: equal counts with and without a policy that never asks, for a read and a write.

**`tests/base/test_stopping_previews.py`**, new:

- `test_the_preview_of_each_step`: the printed text for each row of the table of decision 14.
- `test_a_preview_says_what_it_leaves_out`: 21 entries, 41 lines, 161 characters, a body of 65,537 bytes, 1,001 entries beneath a folder.
- `test_the_seen_vid_is_that_of_the_text_shown`: the file is written between the `stat` and the `read`; the vid and the lines are the second's. It guards against taking the vid from the `stat`.
- `test_a_change_that_cannot_be_made_answers_as_it_does_with_no_policy`: each row of the table of decision 16, over a file, a bytes file and a folder where the row speaks of each, at the root and on a mount; the errors equal those of the same call with the policy removed, in every field; 0 rows. Also on the Postgres leg.
- `test_a_change_the_reads_do_not_judge_is_asked_about`: an edit of a folder, a write with no parent, a delete of a full folder without `cascade`, a move onto a file, an edit of 65,537 bytes whose text is not there, a `chmod` of a path that holds nothing; each stores one job.
- `test_a_preview_shows_only_what_the_caller_may_read`, the leak test: no preview of any verb, and no fact, holds a byte of a file hidden from the caller or of one of two people; the caller's `delete` of a folder counts no hidden entry.
- `test_a_preview_is_not_cut_by_the_ceilings_of_a_reply`.
- `test_the_preview_of_ten_thousand_files_sends_a_bounded_number_of_statements`, `slow`: the counts at 10 and at 10,000 differ by the storage's chunks alone. Also on the Postgres leg.

**Others.** `tests/base/test_session_rewind_files.py::test_a_rewind_that_meets_a_policy_that_asks_puts_nothing_back`; `tests/test_policies_review.py`, for decision 20; `tests/test_authority.py::test_people_of_an_authority`, with a person named twice under different scopes; `tests/shell/test_host.py::test_a_line_names_the_kernel_it_runs_on`, for a file system and a guard.

**Existing tests that change.** `tests/lint/test_code_shape.py`, whose `LAYERS` gains `vfs.jobs.running` beside `vfs.steps`, `vfs.policies` beside `vfs.judging`, `vfs.jobs.preview` beside `vfs.session_ids`, `vfs.jobs.stopping` beside `vfs.mounts`, and `vfs.jobs.kinds` beside `vfs.tool_edges`. No test of a denial changes.

## Scope

**In**

- `src/vfs/decisions.py`, `src/vfs/judging.py`, `src/vfs/authority.py` (`people_of`, where part 3 has not added it)
- `src/vfs/jobs/running.py`, `src/vfs/jobs/kinds.py`, `src/vfs/jobs/stopping.py`, `src/vfs/jobs/preview.py`, `src/vfs/policies.py`, all new
- `src/vfs/base.py`: `_admit`, `_exec_core`, `_exec_script_streams`, `_run_cli_call`, `_session_cli`, `_walk`, `_route_edge_batch`, `_route_pairs`, `exec_takes_input`, `_with_saved_output`, `add_mount`, `_held_back`, `_stop_kernel`, `_kernel`
- `src/vfs/catalogue.py` and `src/vfs/mcp_servers/call.py`: the member `may_not_start` of the two runtimes
- `src/vfs/rewind.py`, `src/vfs/shell/host.py`, `src/vfs/shell/invocation.py`, `src/vfs/session_guard.py`
- the tests above, and the documentation below

**Out**

- `resume`, `jobs`, the claim, the words of a person's denial, the seen vids at the storage, a stop inside a `Run`, and the exports: part 5.
- A session's policies, its jobs, and `no_turn`: part 6.
- A line that stops: part 8. A tool that asks and `ctx.interrupt`: part 9. A program: spec 6's part 14.
- The question over MCP: part 10. Until then a served call that is asked about answers part 2's text.

## What the docs must say

- **The docstrings** of `interrupt` and `require_approval` (decision 5), of `Policy` ("allows, denies, or asks its caller"), and of `review`. That of `job_lifetime` in both file systems loses the clause that no call stores a job yet.
- **[The kernel's store](../../documentation/maintainers/kernel-store.md)**: "Not built yet" says that a call can be stopped and stored, and that no public call answers one. "What a job keeps" says what stands in front of the saved part.
- **[The how-to](../../documentation/how-to/interrupt-a-job-and-ask-a-person.md)**, which keeps its mark until part 5. Step 1 says that a rewind meeting a policy that asks fails and puts nothing back. Step 4's table says that a preview is made for every verb. "Combine Policies" stands as written. "The System Authority Is Never Interrupted" adds that a call naming no person fails in the same way. Step 3 makes its calls through a session, and becomes true with part 6.
- **[Policies and Steps](../../documentation/reference/planned-api/policies-and-steps.md)**: the table of refusals gains the swallowed stop, the call that cannot be stopped, and the call that names no person.
- **[Jobs and Interrupts](../../documentation/reference/planned-api/jobs-and-interrupts.md)**: the section `StepPreview` says every verb, and the bounds of decision 15.

## Earlier decisions this reverses

- **Job source 8**: the asking context is in `vfs.decisions` and not in `src/vfs/jobs/asking.py`, and a run is not passed through `judge`: a `recall` is. A call that may not be interrupted raises the same stop as any other, and `_admit` decides. Reason: the policy need not know, and the remaining policies are asked either way.
- **Job source 9**: the ids are digests of the tree's canonical form and not of NUL-joined text.
- **Job source 13**: a preview is made for every verb. An edit whose text is not there, and a file that is not there, are refused and not asked about.
- **Job source 14**: an answerer is a person of the call by ruling 6, and not whoever holds `read_write`. Decision 17 gives the reason that then holds.
- **Ask source 1**: `Verdict` gains no `unfit`. An answer that does not fit is part 5's.
- **The plan's row for this part**: the stand-ins for a saved output and a mount's folder, of the table of decision 12, the attribute `waiting` and the method `let_through` of `Running`, the place in front of the saved part, and the property `_kernel`. `Interrupted` is in `vfs.decisions`, beside the function that raises it, since that module sits above `vfs.jobs.running` and needs nothing of it.
- **Planned page**: `interrupt` over a message that is only blank is refused.

## Not checked

- The whole path of a stop was not prototyped. Its pieces were run apart: the signal, the admissions beneath an `exec`, the reads and, in part 3, the store.
- The draft of the policy spec whose decision 20 worded `review` is not readable in this clone, whose history lacks the commit. Its words are the ask source's and the two published pages'.
- The size of a preview's `difflib` run at 64 KiB of equal lines was not measured. It runs off the loop.
- For a connected server's tool, the look at the start of `exec` was run. The look just before its call is sent, and the `let_through` made there, were read and not run. The look in `exec_takes_input` was not run either: what it holds back was.
- The probe of what a stopped thing holds back patches stand-ins over the tree. It shows where the looks must stand, and not the code that will make them.
- That a batch over two mounts lands on one and is refused on the other is read from the routes and was not run here.

## Choices to confirm

1. **A change of one path that cannot be made is refused, and nobody is asked.** The other side is the job source's: ask, and refuse at the resume. Only what the preview's own reads show is judged. Taken because an agent mends its mistake at once, and because rows can be added or dropped without a change of any record.
2. **A call that cannot be stopped is `vfs.permission_denied.policy`.** The others are `vfs.unsupported` and a kind of its own. Taken because the hint is the right one, and a narrower kind beneath it can be added later.
3. **`review` asks about every `exec`, wherever it is.** The other side asks only for one beneath its paths. Taken because both pages say so.
4. **A move or a copy with `replace=True` says that it may replace what is there, and does not guard it.** The other side reads and guards the target. Taken because the plan's seen vids are those of the sources, and a guard can be added.
5. **The reads of a preview are rows of the call log.** The other side hides them. Taken because they are calls made as the caller, and the log says what was read.

## One line

A policy that asks stops the whole call before it changes anything, and the caller gets back one stored job with the question and a preview of exactly what would be carried out.
