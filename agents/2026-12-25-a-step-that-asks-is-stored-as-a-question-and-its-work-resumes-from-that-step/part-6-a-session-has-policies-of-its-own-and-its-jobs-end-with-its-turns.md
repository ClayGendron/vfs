# A session has policies of its own, and its jobs end with its turns

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It is not reviewed, and nothing is built. It is part 6 of [the plan](plan.md) for spec 3 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A step can be stopped, asked about and resumed". It serves domain B, story H3, "the policy hook", and story H4, "the durable run", of [the roadmap](../../context/standards/roadmap.md). It is converted from [the session-policy source](../2026-12-06-a-sessions-own-policies-are-asked-after-the-file-systems-and-can-only-add/spec.md), decisions 7, 32 to 36 and 41 of [the job source](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), decision 10 of [the rewind source](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/part-7-a-rewind-removes-the-named-turn-and-every-later-one-with-what-they-were-shown-puts-the-shell-where-the-last-kept-turn-left-it-and-changes-no-file.md), and decision 14 of [the fork source](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/part-8-a-fork-copies-the-turns-before-the-cut-shares-every-file-and-carries-what-was-shown-and-the-shells-state-only-to-people-who-were-all-in-the-session.md). It rests on [part 3](part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md), [part 4](part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md) and [part 5](part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md), which are not built.

EXECUTED names one of three probes: [held](probes/part-6/what_a_call_through_a_session_holds_when_it_stops.py) ([output](probes/part-6/what_a_call_through_a_session_holds_when_it_stops_output.md)), on SQLite; [asked](probes/part-6/which_calls_a_sessions_policy_is_asked_about.py) ([output](probes/part-6/which_calls_a_sessions_policy_is_asked_about_output.md)), on SQLite; and [ends](probes/part-6/what_ends_the_jobs_of_a_removed_session.py) ([output](probes/part-6/what_ends_the_jobs_of_a_removed_session_output.md)), on SQLite and Postgres 16. READ was read at the place named. INFERRED follows from the others.

## The outcome wanted

One application runs a careful agent beside a free one, on one file system.

```python
careful = await fs.session("conv_124", authority=scout_for_ada, policies=[policies.review(paths=["/"])])
await careful.start_turn("msg_4")
stopped = await careful.write(path="/plan.md", content="v2")
stopped.interrupted                                    # True: the session's own policy asked

done = await careful.resume(True, authority=ada)       # the one job that waits in this session
done.success                                           # True, and the change is filed under msg_4
```

Three things hold afterwards.

- A session can ask for more review than its file system does, and never for less.
- A job made through a session is carried on as that session, in the turn it stopped in. A later rewind of the turn finds its changes.
- When the turn is removed, or the session is removed or expires, the jobs that wait there are cancelled in the same commit.

## Builds on

| What | Its state | What is relied on |
|---|---|---|
| Part 3 | specified, not built | 2: the session's six columns. 5: `JobSession`, `JobStop.session`, `StoredJob`. 6: the join digest takes a session. 7: the word `no_turn`. 8: a stop holds the session's row, then reads the turn. 9: the table of states. 11: `stop_again` adds policy names and may answer `no_turn`. 13: `cancel_job` and `cancel_session_jobs`. 17: `list_jobs` by a life. |
| Part 4 | specified, not built | 4: `judge` with `recall`. 7 and 8: `stop_call`, `StopKernel` and `store_stop`. 11: the refusal of a call made through a session. 18: a rewind that meets a policy that asks fails as a denial. |
| Part 5 | specified, not built | 1: `resume` and `jobs` are management methods. 3: `may_answer`. 4: `interrupt=`. 5: the flow, and `ResumeKernel.make`. 6: `Run.door`. 8 and 9: how a run ends. 11: in doubt. 12: a run that stops again. 13: `Cancel`. 17: the page's rules. |
| Sessions | built | The guard (READ, `src/vfs/session_guard.py`), the filing of changes (READ, `src/vfs/base.py:6892`), the rewind (READ, `src/vfs/rewind.py`, `src/vfs/kernel_store/rewinds.py`), the removal and the expiry (READ, `src/vfs/kernel_store/sessions.py:500`, `:832`). |

**Order.** This part follows part 5. It may land before or after parts 7, 8 and 9. Decision 17 says what each side does.

## Terms

- **Handle**: what `fs.session(...)` returns. It holds an authority, the session's name, a turn and settings of its own.
- **Guard**: `SessionGuard`, made for one call through a handle. It remembers what a read showed, and holds a change to that.
- **Stamp**: the session's record of the version of a file it was shown.
- **Vid**: the id of one version of one entry.
- **Life**: the id of one stored session. A session removed and made again under its name has another life.
- **Label**: `SessionLabel`, the session and the turn that a call in progress belongs to.
- **Close** and **free**: the two commits that remove a session. The close marks the row, so that no call finds the session. The free gives up its name.
- **Door**: the object that a resumed job's call is made on.

## What the code does today

- **A session takes no policies.** `fs.session` has `write_guard` and no `policies=` (READ, `src/vfs/base.py:1217`). `_matching_policies` reads the file system's set alone (READ, `:4668`).
- **A label is bound around every call of a handle** by one wrapper (READ, `src/vfs/session.py:57-68`). A nested script, and a tool that calls the same file system, run beneath it.
- **The guard fills vids before `_admit` sees the call.** After a read, `_admit` held an `if_vid` or `if_vids` for a write, an edit, a delete and a move that gave none (EXECUTED, held). So a call that part 4 writes down has them already.
- **The guard cannot take such a call back.** Its `write`, `edit`, `delete`, `move` and `restore` raise `TypeError` for arguments that `_admit` holds, and it has no `tree` and no `exec` (EXECUTED, held). Part 5's `getattr(door, saved.op)(**saved.arguments)` would fail on it for 9 of the 11 calls tried.
- **A change is filed under whatever session has the name.** A handle kept past a removal, with the session made again, filed its change under the new life (EXECUTED, held).
- **A rewind with files asks the file system's policies** about each batch, from the set it is handed (READ, `src/vfs/rewind.py:970`, `src/vfs/base.py:1392`).
- **A rewind holds the session's row `FOR UPDATE`** and then removes stamps and turns in one commit (READ, `src/vfs/kernel_store/rewinds.py:84-120`).
- **A removal is several commits**: the close, the free, the reclaim and the delete (READ, `src/vfs/kernel_store/sessions.py:500`). The pass of `destroy` does the same for 256 expired sessions a round (READ, `:832`).

## The problem

Until this part lands, a call through a session that a policy asks about is refused, so asking does not work where agents work. The simple repairs each break something.

- **The door cannot be the guard's own verbs.** They refuse the stored arguments. Leaving the filled vids out is worse. The guard would fill today's stamps, and a session that read the file again would approve text nobody was shown.
- **A session's policies must reach further than the handle's own call.** A script run through the handle makes its calls in the kernel. With the policies bound around the call, the script's write was denied. With the binding left out, the file was made (EXECUTED, asked).
- **A cancel in the close of a removal misses jobs.** On Postgres, stops were left waiting under a session that was gone, 12 of 24 in the stored run. With the cancel in the free, none of 24 was, on either engine (EXECUTED, ends).

## Decisions

### Policies of a session

### 1. `fs.session` takes `policies=`, and the handle keeps them

`session(..., write_guard: bool = True, policies: Iterable[Policy] = ())`, on both file systems. The iterable is read once into a `PolicySet`.

- An item that is no `Policy` raises `TypeError`, with the words `add_policy` uses.
- Two different policies of one name raise `ValueError`, with the words `add_policy` uses. So does one that shares a name with a different policy of the file system at that moment. An equal policy is taken once. Two are equal when the function, the name and the timeout are (READ, `src/vfs/decisions.py:84-95`). So two values of `policies.review(...)` made apart over the same paths are two policies of one name, and an application keeps one and passes it in both places.
- The check comes before any statement is sent. Nothing about a policy is stored with the session.

`session.policies` is a property: the tuple, in the order given. A handle has no `add_policy` and no `remove_policy`. `AsyncSession` gains the slot `_policies` and the keyword `policies: PolicySet = PolicySet()`, and `Session._of` passes it on.

**A fork's handle takes its parent handle's policies**, as it takes `write_guard` today (READ, `src/vfs/base.py:1434`). Decided 2026-12-25: `fork` gets no `policies=` of its own, because an agent's fork that dropped them would be free of its review.

### 2. A handle's policies are bound with its label, for each call

`decisions.with_policies(fs, policies: PolicySet)` is a context manager. `CallContext` gains `of_sessions: Mapping[object, PolicySet]`, empty by default. `with_policies` sets the entry of *fs* and keeps those of other file systems. `session_policies(fs) -> PolicySet` reads it, and answers an empty set where there is none.

- It is kept by file system, as `consulting` is. A tool of one file system that calls a session of another, which calls back, still meets the first one's policies.
- `_wrap_session_method` enters it beside `session_scope`, for every call and with an empty set too. So a call through a second handle, made while a first handle's call runs, is judged by the second handle's policies and filed under the second session. The label and the policies never name two sessions.
- `in_line`, `within` and `consulting` build a `CallContext` field by field (READ, `src/vfs/decisions.py:256-289`). Each now uses `dataclasses.replace`, so none drops the new field.

The session-policy source enters nothing for a handle with no policies. That would leave the outer handle's policies on a call filed under the inner session.

### 3. The policies of a step are the file system's, then the session's, and never fewer

`decisions.matching(registered: PolicySet, own: PolicySet, op: Op) -> Matching` gives a frozen value:

| Field | What it holds |
|---|---|
| `policies` | the file system's for *op*, in order; then the session's for *op* that equal none of those |
| `of_session` | the names of those that came from the session alone |
| `clash` | a name that two different policies of `policies` share, or `None` |

`_matching_policies` returns it, or an empty one where it returns `()` today. The two `has_exec_policy` lambdas and `_admit` test `.policies`, since the value itself is always true.

`judging.judge_all(step, matching, *, recall=None) -> Verdict` is the one function `_admit` and the rewind call. With no clash it calls `judge` and adds the names: `Verdict` gains `of_session: tuple[str, ...] = ()`, the names among `asked` that are in `matching.of_session`.

**A clash refuses the step before any policy is asked.** `add_policy` may add a second policy of the same name after a handle was made. `judge_all` then answers one `Refusal` whose `failed` is `duplicate`, a fifth value of `PolicyFailure`, after part 4's `swallowed`. Its words are `two policies are named {name}, so the step was refused`, and one failure is logged. Reason: an interrupt's id and a stored job both name a policy by its name, so two of one name could take each other's answer.

A step of the system authority is shown to no policy, a session's among them, as today.

### 4. A rewind with files asks the handle's policies too

`session.rewind(files=True)` passes the handle's set to `_rewind`, and `RewindKernel` gains `own: PolicySet`. `_denied` takes `matching(kernel.policies, kernel.own, verb)` and calls `judge_all`.

Reason: a rewind changes files as the handle's caller. A handle that asks for more review of each write and none of a rewind would let an agent undo what was reviewed. By part 4's decision 18, a policy that asks fails the rewind.

### The stop

### 5. A call through a session is stopped like any other, and its job belongs to the session

The row `it was made through a session` leaves the table of part 4's decision 11. `stop_call` then does this.

1. It reads the label by `current_session(fs)`. With none, everything is as part 4 has it.
2. It takes the life the label holds, or else reads it by `life_of`, one statement. `None` is `vfs.not_found` with `SESSION_NOT_STORED`, and nothing is stored.
3. It fills a `JobSession`: the owner id, id, turn number and turn id of the label, the life, `verdict.of_session`, and decision 6's `write_guard`. `JobStop.session` holds it, and so does `PendingStop`, for a thing that stores its stop later.
4. `join_digest` takes the owner id, the id and the life.

`store_job` proves the turn itself, in its own transaction. Its word `no_turn` is `vfs.not_found`: with `TURN_REMOVED` where the label has a turn, and with `SESSION_NOT_STORED` where the turn is 0. No job is stored then.

**Inside a `Run`** the label holds the life (decision 7), so it is not read. For a step the run is about, by part 5's decision 8, `stop_again` is handed the job's own session, with the names of this verdict.

**What a join means for the turn.** The same call sent again in a later turn joins the job of the earlier one. The job keeps the turn it first stopped in, and its change is filed there. A rewind to the later turn leaves it waiting. A session that has since read another version of the file sends another vid, so its call is another job.

### 6. The job stores the handle's `write_guard`

`vfs_jobs` gains `session_write_guard`, a `Boolean` that is null for a job with no session, and `JobSession` gains `write_guard: bool`. `SessionLabel` gains `write_guard: bool = True` and `life: str | None = None`, both with defaults, so the calls that name four fields stand.

`KERNEL_FORMAT_VERSION` becomes one more than `dev` holds when the part is built. Where `KERNEL_FORMAT_DIGEST` exists, it is set in the same change to what its test prints.

Reason: an approved script makes calls after its admission, through the guard. With the guard on, a script of a handle that had turned it off would be refused for a stale stamp, though the same script had run before.

`stop_again` never changes the column, as it never changes the life.

### The resume

### 7. The door of a session's job is a guard in the turn it stopped in

For a job with a session, the resume builds the door from the row alone, so any process can:

- a `SessionRef` of the stored owner id and id, `audience_key_of` the owner id, the ids of the stored authority's subjects, sorted, and its actor's id;
- `fs._guarded(ref, write_guard=..., turn_number=...)`, both from the row.

The call runs inside `session_scope(label, kernel=fs)` and `with_policies(fs, own)`. The label has the stored turn, `write_guard` and life. `own` is the set of the handle that resumes, or an empty one from `fs.resume`. So the row of the call log, every filed change and every stamp name the session and the turn the job stopped in, whatever turn the handle is in now.

Part 5's `make(door, saved, authority)` becomes: `door.send(saved.op, saved.arguments, authority=authority)` for a guard, and part 5's line for a file system.

### 8. The guard sends a stored call exactly as it was stored

`SessionGuard.send(op: Op, arguments: Mapping[str, object], *, authority: Authority) -> Outcome` is new, and is for a resume alone. In order:

1. For an op of `WRITE_GATED_OPS`, `_refusal()`: the turn still has a row, or the change is refused with `TURN_REMOVED` and nothing is dispatched.
2. The call. `exec` is `fs._session_exec(self, **arguments, authority=authority)`. Every other op is the file system's verb of that name. **No stamp is looked up and no vid is added.** The arguments hold the vids the guard filled at the stop.
3. The stamps, exactly as the verb's own method leaves them.

| Op | What is left |
|---|---|
| `read` with no `version` | `remember(result)` |
| `write`, `edit`, `delete` | `_left`, with the vids of `if_vid` and `if_vids` as `filled`; `appended` for an append |
| `move` | `_left`, with the pairs, the destinations' vids as `filled` and the sources' as `sources` |
| `copy` | `_left`, with the destinations' vids as `filled` |
| `chmod`, `restore`, `accept_body` | `_left` with no vid |
| any other | nothing, as today |

`absent` is no vid and is left out of `filled`, as `_held` leaves it out. The request id is `_request(request_key, authority)`, so the caller's own keyed call sent later is filled as its first send was and finds the kept answer.

A conflict at a path that had a vid is worded by `_worded`, as today: `vfs.conflict.changed`, which tells the agent to read the file again.

The verbs' methods and `send` share the last step: each method's call of `_worded` and `_left` moves into one private function by op, `_settled(op, arguments, result, held)`. Reason: two copies of the table above would part.

`GuardedVerbs` gains `tree` and `_session_exec`.

**Why the stamps are not read.** A session may read the file again between the stop and the answer. The guard then holds the new vid, and today's guard refuses a call that names the old one before `_admit`, so no policy is asked (EXECUTED, held). `send` sends the old vid, and the storage refuses it in the transaction of the change. Both refuse. Only the second also works where nothing changed and the stamp was trimmed.

### 9. A resumed call is held to the life it stopped in

After part 5's checks of the state and the kind, and before it reads the saved part, the resume of a session's job reads `life_of` once. A failure of the store is that store's own fact, and nothing has changed.

When the life is gone or is another, the session was removed. The job is ended by part 5's decision 13, as a `Cancel` is, with the system's `Answerer` and `SESSION_CANCEL_REASON`. For a job whose lease ended, that decision adds the fact that whether it changed anything is not known.

`_filing` refuses with `SESSION_NOT_STORED` when `label.life` is set and the life it reads is another. This closes the time between the check and the change, for a session removed and made again under its name. The storage's own `stands` covers the rest, as today. A label with no life is judged as today.

The turn needs no such check: `send` proves it for a change, and a rewind has cancelled what waited. A refusal by `send` comes before `_admit`, so at a second claim part 5's decision 9 ends the job in doubt, which is right: the first run may have made the change before the rewind.

### 10. A job that a session's policy judged is resumed only through a handle that carries it

`session_policies` of the row holds the names. When it is not empty, `fs.resume` answers `vfs.invalid`, and the job waits on:

```text
policies of its session judged this call; resume it with session.resume, on a handle that carries them
```

`session.resume` answers `vfs.invalid` when its handle lacks a stored name:

```text
the handle lacks the policies review(/) that judged this call; ask for the session again with them
```

- Each comes after `may_answer`, so a stranger learns no policy's name, and after decision 9, so the job of a removed session is cancelled and not sent to a handle nobody can have. Each comes only where the call would run. A finished or cancelled job answers its result from either method.
- **A `Cancel` is taken from either.** It runs nothing, so no policy is passed by.
- **More policies are taken.** They are asked, and may deny or ask again. The job source wanted the same names exactly. A handle that asks for more review is no reason to refuse an answer.
- The names are compared and not the code, since a policy is code of the application and is not stored. A policy whose code changed asks its question or does not, and part 5's rules for a changed question hold.

Reason: the plan's choice 11. An answer that was given to a policy must meet that policy again. Otherwise the change is made with the guard gone.

A job of a session that only the file system's policies judged may be resumed by `fs.resume`. It still runs through the session's guard.

### 11. `session.resume` resumes the one job that waits, or the one it is given

```python
async def resume(self, answer: object, *, job: str | None = None, authority: Authority, interrupt: str | None = None) -> Outcome
```

It is part 5's flow with two steps before it.

1. **With no `job`**, it takes the jobs of decision 12's list that are `interrupted`, reading pages until it holds 11 or the list ends. One is the job. None is `vfs.not_found`: `no job of this session waits for an answer`. Several are `vfs.invalid`: `{n} jobs of this session wait for an answer; pass job=`, with up to ten ids under `data["jobs"]`, and `more than 10` for 11.
2. **With a `job`**, one whose stored life is not the life of the handle's session is answered as an unknown id: `no job has that id, or it has lapsed`. The other session's name is not told. Where the handle's session is not stored, both forms answer `vfs.not_found` with `SESSION_NOT_STORED`; a job it had is then answered by `fs.resume`.

`authority` is the principal who answers, and is required. The handle's own authority is not read for it: a handle often has the agent as its actor, and the agent does not answer. The call itself is made as the job's stored authority.

`resume` and `jobs` are not in `_SESSION_METHODS`. So the wrapper binds no label, and the call log gets no row of them. Part 5's rule refuses a `resume` made while a call is in progress. A tool is handed a label and never a handle (READ, `src/vfs/tool_context.py`), so the job source's decision 41 is met with nothing built.

### 12. `session.jobs` lists the session's jobs to people who were in each

```python
async def jobs(self, state: JobState | None = None, *, after: str | None = None, limit: int | None = None) -> JobPage
```

It reads the life, then `list_jobs(life=..., people=...)`. A session that is not stored has an empty page. The limits and the errors raised are those of `fs.jobs`.

**A job is shown when every person of the handle's authority is among the people it was made for.** A member may be added to an audience after a job stopped. The job's preview shows text of files as its first people may read them, and the new member may have no right there. The how-to says a new member can read what the audience's sessions hold. That is said of turns and stamps, and a preview is a file's own text. So the narrow side is taken.

- The people are part 4's `people_of`. A handle that names no person is shown an empty page. A handle of the system is shown every job.
- `list_jobs` gains `people: frozenset[str] | None = None`, lawful only with `life`. It is judged on each row's stored authority, after the row is read. So a page may hold fewer rows than `limit`, or none, while `next_after` is set.

### The end of a turn and of a session

### 13. A rewind cancels the jobs of the turns it removes, in its own commit

`REWIND_CANCEL_REASON: Final = "the session was rewound to before the turn this job was made in"` is in `src/vfs/turns.py`.

`rewind_turns` takes `job_lifetime`, reads the life with the key it already holds `FOR UPDATE`, and calls `cancel_session_jobs` with `from_turn` the cut. The call stands after the cut is found and before the stamps go. `who` is `answerer_of(Authority.system())`.

`Rewind` gains `jobs: int = 0`, how many jobs were cancelled. A preview answers 0, as it does for `turns` and `stamps`.

- **A job made outside every turn has the turn 0**, so no rewind reaches it.
- **A job that is being carried on is left to finish.** Its next change is refused, since its turn has no row. When it stops again, `stop_again` answers `no_turn` and the caller ends the job by `cancel_job`, as the system. The reason is chosen by one read of `life_of`: the same life is `REWIND_CANCEL_REASON`, and any other is `SESSION_CANCEL_REASON`. The resume answers the cancelled job.
- **A rewind with files is not one act with a job that runs beside it.** The job's change either lands before the rewind's plan is read and is put back, or it meets the rewind as any other call through the session does today.

### 14. A removal and an expiry cancel in the commit that frees the name

`SESSION_CANCEL_REASON: Final = "the session this job was made in was removed"` is in `src/vfs/session_records.py`. It serves the removal and the expiry alike.

`SessionEndings` gains `freed: Sequence[EndingInFree] = ()`, each `Callable[[Transaction, Sequence[str]], Awaitable[None]]`. It is handed the lives whose names the transaction has just freed, once every chunk of the free has run. `base.py` registers one, which calls `cancel_session_jobs` with the store, the lifetime and the system's answerer.

- `_free` takes the endings, returns each row's life beside its key, and calls the hooks when a row was freed. `_expire`, `_reclaim` and `remove_session` all free through it. `remove_session` has its own update today, which goes.
- **`cancel_session_jobs` takes `lives: Sequence[str]`** in place of one life, cut by `store.key_chunks`. `from_turn` is lawful with one life. 768 waiting jobs of 256 sessions were cancelled by two statements, on both engines (EXECUTED, ends). One life at a time would be 512 in one round. The second statement is left out where the first changed no row.
- **Why the free and not the close.** A stop holds the session's row in a mode the close does not wait for. The free waits for it. A stop that begins after the close finds no live session. See the problem above for the counts.
- **Why a hook and not an import.** `jobs.py` imports `locking` from `sessions.py`, so an import the other way is a cycle.

Between the close and the free a job still reads as waiting. A resume then finds no live session and ends the job itself, by decision 9. When the process dies between the two, the pass of `destroy` frees the row and cancels.

### 15. A fork takes no job

A job names its session's life, and a fork has a life of its own. Nothing is built. The parent's jobs go on waiting under the parent. A test holds it.

### 16. Locks are taken in one order

Every transaction here takes the session's row, then rows of `vfs_jobs`, then rows of `vfs_job_subjects`. A free takes all its sessions before any job. A claim takes no session. So no two wait on each other in a ring (INFERRED). A read takes no lock that a cancel holds: listing, finding and every verb go on beside it.

### 17. What each later part finds here

- **Parts 8 and 9.** The refusal of a session is gone for every kind, so what is left is that kind's own `CannotStop`. `carry_on` makes its calls on `run.door`: through the guard's own verbs for the calls that follow, and by `send` for none, since a line or a tool makes its calls anew. A resumed line keeps its shell's state by `keep_line_state` at the job's turn. When 8 or 9 landed first, this part adds the crossing test: a line, or a tool, stopped and resumed through a session, with its changes filed under the turn it stopped in. Otherwise the later part adds it.
- **Part 7.** `decisions.guarded(fs)` is true also where `session_policies(fs)` holds a policy that could be asked. Whichever part lands second joins the two and adds the test.

## Cost

| Where | What is added | At the reference deployment |
|---|---|---|
| A call outside a session | one context variable read, as part of the one `_matching_policies` does | none that counts |
| A call through a session | one more context manager; no statement | 150,000 a day at most |
| A stop through a session | one read of the life, and part 3's two statements | 1,500 a day, 37,500 at the ceiling: at most 112,500 statements of one row |
| A resume of a session's job | one read of the life; one of the turn for a change; the two reads each filed change makes today | the same counts |
| `session.resume` with no `job` | the life and a page of one session's jobs | a person's act |
| A rewind | one or two updates over one session's jobs, by an index | a person's act |
| A removal or a round of expiry | one or two updates for each chunk of lives, in the commit of the free | at most 256 lives a round, which is one chunk on both engines |
| An index pass, a file write, the nightly batch | nothing | none |

**Per lock.** The free holds up to 256 rows of sessions that are already closed, and the rows of their waiting jobs, for the length of a commit. No read waits on either. A stop in one of those sessions waits for the commit, and is then refused.

**Statements that grow.** The cancel binds lives and is chunked. Rows are never bound.

## Left as it is

- A handle holds no life. A kept handle whose session was removed and made again changes files under the new session, as today. Only a resumed call is held to a life.
- A job of the system authority is never stopped, so a system session has none.
- A `rewind` with files writes no job of its own, and cannot be stopped.
- `remember`, the stamps' trims and the write-behind are unchanged. A stamp left by a second claim may be older than one the session has since, and the session then reads the file again.
- The approval of a person says nothing of later calls. There is no "always allow".

## Tests

Each new behaviour's test is written first and seen failing. All assert states, words and counts. None reads a clock.

**`tests/test_decisions.py`**

- `test_a_sessions_policies_are_asked_after_the_file_systems_and_an_equal_one_once`: order, `of_session`, `clash`.
- `test_with_policies_is_kept_by_file_system_and_survives_a_line_within_and_consulting`: each of the three other context managers keeps the field.

**`tests/test_judging.py`**: `test_two_policies_of_one_name_refuse_the_step_and_neither_is_asked`.

**`tests/base/test_session_policies.py`**, new:

- `test_policies_are_checked_before_any_statement`: the two exceptions, and 0 statements.
- `test_a_sessions_policy_judges_its_calls_and_no_call_beside_it`: the handle, a second handle of the session with none, and the file system.
- `test_a_sessions_policy_judges_what_a_script_and_a_tool_of_its_call_do`.
- `test_a_call_through_a_second_handle_is_judged_by_that_handles_policies`.
- `test_a_fork_carries_its_parents_policies`, and the sync twin in `tests/test_sync.py`.
- `test_a_rewind_with_files_is_shown_to_the_sessions_policies`: a denial changes nothing.
- `test_a_handle_with_policies_adds_no_statement_to_a_read`.

**`tests/base/test_session_jobs.py`**, new, on SQLite and on the Postgres leg:

- `test_a_call_through_a_session_stops_and_its_job_names_the_session_and_the_turn`: outside a turn too.
- `test_a_stop_under_a_removed_turn_or_session_stores_no_job`: both words, and 0 rows.
- `test_a_resumed_change_is_filed_under_the_turn_it_stopped_in`: the handle has started a later turn; a rewind of the first turn with files puts the change back.
- `test_a_resumed_call_is_logged_under_its_session_and_turn`.
- `test_a_resumed_change_leaves_the_stamps_its_first_send_would_have`: one case for each row of decision 8's table, and the session's next change passes.
- `test_a_file_the_session_read_again_after_the_stop_refuses_the_answer`: `vfs.conflict.changed`, and the bytes are unchanged.
- `test_an_approved_script_runs_under_the_stored_write_guard`: both values.
- `test_a_job_a_sessions_policy_judged_is_refused_by_fs_resume_and_waits`: the words; a handle that lacks the name; one with more; a `Cancel` from either.
- `test_session_resume_takes_the_one_job_and_names_several`: none, one, two, eleven.
- `test_session_resume_answers_another_sessions_job_as_an_unknown_id`: equal to the answer of an id that never was.
- `test_session_jobs_shows_a_late_member_no_earlier_job`: **the leak test**. Ada and Bo's job stops with a preview of a file Cy may not read; Cy joins; the page of a handle of all three holds no row, `resume` with no job finds none, and no word of the file is in any answer.
- `test_a_rewind_cancels_the_waiting_jobs_of_the_turns_it_removes`: earlier turns, turn 0 and another session's jobs wait on; `Rewind.jobs`; a preview is 0.
- `test_a_rewind_that_fails_cancels_no_job`: one commit.
- `test_a_job_that_stops_again_under_a_removed_turn_is_cancelled`: each reason.
- `test_a_removal_and_an_expiry_cancel_the_jobs_of_the_session`.
- `test_a_session_removed_and_made_again_does_not_take_the_old_job`: removed before the resume, and between its check and its change, by a seam.
- `test_a_fork_takes_no_job`.

**`tests/kernel_store/test_jobs.py`**, on both engines:

- `test_a_stop_against_a_removal_leaves_no_job_waiting`: 24 rivals. It fails with the cancel moved to the close, on Postgres.
- `test_a_cancel_of_256_lives_is_two_statements`, and one where nothing waits.
- `test_a_sessions_list_is_cut_to_the_people_it_is_given`.

**`tests/base/test_session_guard.py`**: `test_send_takes_every_op_as_admit_holds_it`: the arguments `_admit` held for each of `ALL_OPS`, sent back; none raises `TypeError`.

**Tests that change.**

- `tests/base/test_session_handle.py:200`: the slots of `AsyncSession` gain `_policies`.
- `tests/kernel_store/test_rewind.py:98` and `:426`: a rewind of a session with no job is five statements, one more than four. The hold also reads the life, and the cancel binds more than two values, so the first test's count of binds is held for the other four.
- `tests/models/test_kernel_rows.py:60` and `:74`, `tests/kernel_store/test_store.py:680`, `:1594` and `:1611`: the format number.
- Part 4's test that a call through a session is refused becomes the first test of `test_session_jobs.py`.
- Tests that build `SessionEndings` or call `rewind_turns` pass the new argument.

## Scope

**In.** One pull request, green at its end.

- Changed: `src/vfs/session.py`, `sync_session.py`, `sync.py`, `base.py`, `decisions.py`, `judging.py`, `call_ids.py`, `session_guard.py`, `session_records.py`, `turns.py`, `rewind.py`; `src/vfs/kernel_store/sessions.py`, `rewinds.py`, `jobs.py`; `src/vfs/models/kernel_rows.py`; `src/vfs/jobs/records.py`, `running.py`, `stopping.py`, `resuming.py`.
- New: `tests/base/test_session_policies.py` and `tests/base/test_session_jobs.py`.
- The pages below.

**Out.**

- A line, a tool or a program that stops: parts 8 and 9, and spec 6's part 14.
- An answer over MCP: part 10. A session for a served request: [its own draft](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md).
- Policies stored with a session. A policy is code.
- A life on every handle, which would refuse a kept handle after a removal. It changes calls that work today and is additive later.

## What the docs must say

- `documentation/reference/python-api/jobs.md`: `session.resume` and `session.jobs`; which method resumes a job of a session; that `Cancel` is taken from either; that a list of a session shows a job only to people it was made for; that a page may be short.
- `documentation/reference/python-api/sessions.md` and the docstring of `fs.session`: `policies=`, that they are passed each time, that a fork carries them, and the two exceptions.
- `documentation/reference/python-api/policies.md`: the order, the equal policy asked once, and the refusal of two of one name.
- The text part 5 moves there from `documentation/reference/planned-api/jobs-and-interrupts.md`, by its present lines, leaves the heading of what is not built. `:98`: `interrupt=` joins the signature. `:121`: "given the same policies" becomes "that carries those policies". `:129-132`: who sees a session's job. `:139`: a removal, an expiry and a rewind cancel.
- `documentation/reference/planned-api/sessions-and-turns.md:5`, `:157`, `:242` and `:344`: jobs and a session's policies are built. A `Rewind` has `jobs`.
- `documentation/reference/planned-api/policies-and-steps.md:55` and `:57`: built.
- `documentation/how-to/interrupt-a-job-and-ask-a-person.md`, step 3 and "Combine Policies", and `documentation/how-to/keep-a-session-for-each-conversation.md`, step 7: the notes that they are not built go. Each `scout.resume` in them passes `interrupt=`.
- `documentation/explanation/how-jobs-sessions-and-turns-fit-together.md`: a rewind, a removal and an expiry cancel what waits, and a fork takes no job.
- `documentation/maintainers/kernel-store.md`: the column, the order of locks, and why the cancel stands in the free.

## Earlier decisions this reverses

- Session-policy source: a handle with no policies enters nothing. It now binds an empty set (decision 2). That source says nothing of a rewind; decision 4 adds it.
- Job source, 33: the names must be the same. The handle may carry more (decision 10).
- Job source, 32: a session lists its jobs to its handle. A late member is shown none made before it came (decision 12).
- Job source, 34: the resumed call is made by the guard's verbs. They cannot take it, so `send` is new (decision 8).
- Part 3, 13: one life becomes several, and the second statement may be left out (decision 14). Part 3, 2 and 5: one more column and field (decision 6). Part 3, 17: `people` (decision 12).
- Part 5, 5: `make` for a guard is `send` (decision 7).

## Not checked

- No code of parts 3, 4 or 5 stands, so nothing here ran on it. The probes used today's file system and part 3's prototype of the tables.
- The plan Postgres picks for a cancel of many lives over a table with a million jobs. The counts of statements were seen, and not the plan.
- The hooks of the free inside the real `end_sessions`. The probe called the real `_free` and then the cancel, in one commit.
- `send` for all ops. The probe showed that today's methods fail, and not that `send` works.
- A session over a storage that is not vfs's own. A change through one is refused where the storage keeps no session changes.

## Choices to confirm

1. **A fork's handle carries its parent's policies**, and `fork` takes none. The other side drops them, or adds `policies=` to `fork`. Adding it later breaks nothing.
2. **Each call is judged by the policies of the handle it is made through**, also inside another handle's call. The other side adds the outer handle's to it, which would judge one session's call by another's rules.
3. **A rewind with files asks the session's policies.** The other side leaves a rewind to the file system's alone.
4. **A handle may carry more policies than judged the job.** The other side wants the same names.
5. **`fs.resume` takes a `Cancel` for a job that only its session may resume.** The other side refuses that too.
6. **A person who joined an audience later is not shown its earlier jobs.** The other side shows them, with their previews, as turns are shown.
7. **`write_guard` is stored with the job.** The other side runs every resumed script with the guard on.
8. **One reason serves a removal and an expiry.** The other side tells them apart.
9. **A call sent again in a later turn joins the job of the earlier turn.** The other side puts the turn in the join digest, and the person is asked twice.

## One line

A session's own policies are asked after the file system's, its jobs are resumed as that session in the turn they stopped in, and they are cancelled in the commit that removes the turn or frees the session's name.
