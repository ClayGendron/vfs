# A session has policies of its own, and its jobs end with its turns

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was [reviewed](reviews/part-6-spec-review.md) twice on 2026-12-25; every finding is answered in the text. Nothing is built. It is part 6 of [the plan](plan.md) for spec 3 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A step can be stopped, asked about and resumed". It serves domain B, story H3, "the policy hook", and story H4, "the durable run", of [the roadmap](../../context/standards/roadmap.md). It is converted from [the session-policy source](../2026-12-06-a-sessions-own-policies-are-asked-after-the-file-systems-and-can-only-add/spec.md), decisions 7, 32 to 36 and 41 of [the job source](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), decision 10 of [the rewind source](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/part-7-a-rewind-removes-the-named-turn-and-every-later-one-with-what-they-were-shown-puts-the-shell-where-the-last-kept-turn-left-it-and-changes-no-file.md), and decision 14 of [the fork source](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/part-8-a-fork-copies-the-turns-before-the-cut-shares-every-file-and-carries-what-was-shown-and-the-shells-state-only-to-people-who-were-all-in-the-session.md). It rests on [part 3](part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md), [part 4](part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md) and [part 5](part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md), which are not built.

EXECUTED names one of six probes: [held](probes/part-6/what_a_call_through_a_session_holds_when_it_stops.py) ([output](probes/part-6/what_a_call_through_a_session_holds_when_it_stops_output.md)), on SQLite; [asked](probes/part-6/which_calls_a_sessions_policy_is_asked_about.py) ([output](probes/part-6/which_calls_a_sessions_policy_is_asked_about_output.md)), on SQLite; [ends](probes/part-6/what_ends_the_jobs_of_a_removed_session.py) ([output](probes/part-6/what_ends_the_jobs_of_a_removed_session_output.md)), on SQLite and Postgres 16; [names](probes/part-6/what_a_job_must_name_of_its_sessions_policies.py) ([output](probes/part-6/what_a_job_must_name_of_its_sessions_policies_output.md)), on SQLite; [replayed](probes/part-6/what_a_replayed_change_leaves_a_session_held_to.py) ([output](probes/part-6/what_a_replayed_change_leaves_a_session_held_to_output.md)), on SQLite; and [created](probes/part-6/what_a_replayed_create_leaves_a_session_held_to.py) ([output](probes/part-6/what_a_replayed_create_leaves_a_session_held_to_output.md)), on SQLite. READ was read at the place named. INFERRED follows from the others.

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
- **`call_log.py` takes a label apart into four names** (READ, `src/vfs/call_log.py:588`). Under a label of six fields a plain write through a handle raised `ValueError` (EXECUTED, names).
- **A change is filed under whatever session has the name.** A handle kept past a removal, with the session made again, filed its change under the new life (EXECUTED, held).
- **A rewind with files asks the file system's policies** about each batch, from the set it is handed (READ, `src/vfs/rewind.py:970`, `src/vfs/base.py:1392`).
- **A rewind holds the session's row `FOR UPDATE`** and then removes stamps and turns in one commit (READ, `src/vfs/kernel_store/rewinds.py:84-120`).
- **A removal is several commits**: the close, the free, the reclaim and the delete (READ, `src/vfs/kernel_store/sessions.py:500`). The pass of `destroy` does the same for 256 expired sessions a round (READ, `:832`).

## The problem

Until this part lands, a call through a session that a policy asks about is refused, so asking does not work where agents work. The simple repairs each break something.

- **The door cannot be the guard's own verbs.** They refuse the stored arguments. Leaving the filled vids out is worse. The guard would fill today's stamps, and a session that read the file again would approve text nobody was shown.
- **A session's policies must reach further than the handle's own call.** A script run through the handle makes its calls in the kernel. With the policies bound around the call, the script's write was denied. With the binding left out, the file was made (EXECUTED, asked).
- **A job cannot name only the policies that were asked.** A policy typed for a write is asked about no `exec` and no `search` (EXECUTED, names). So the job of an `exec` that the file system's policy stopped would name none, and the script would run with no policy of its session.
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
- `_wrap_session_method` enters it beside `session_scope`, for every call and with an empty set too. So a call through a second handle, made while a first handle's call runs, is judged by the second handle's policies and filed under the second session. Within one file system the label and the policies never name two sessions.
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

1. It reads the label by `current_session(fs)`. With none, everything is as part 4 has it, unless `session_policies(fs)` is not empty. Then the step is refused by `cannot_stop`, with `it came back from a session of another file system`, and nothing is stored. The policies are kept for each file system and the label is one value, so a call back through a second file system's session finds no label (EXECUTED, names). A job with no session could never be resumed under those policies.
2. It takes the life the label holds, or else reads it by `life_of`, one statement. `None` is `vfs.not_found` with `SESSION_NOT_STORED`, and nothing is stored.
3. It fills a `JobSession`: the owner id, id, turn number and turn id of the label, the life, the names of the session's policies this job may meet, and decision 6's `write_guard`. `JobStop.session` holds it, and so does `PendingStop`, for a thing that stores its stop later.
4. `join_digest` takes the owner id, the id, the life and the names of step 3, sorted. So a call joins only a job that will meet the same policies. The same call through a handle that carries others is a job of its own, and the person is asked again. One handle that makes one call twice gives the same names, since every policy typed for the verb is asked, also after one has refused (READ, `src/vfs/judging.py`, `judge`). The signature stands, since a `JobSession` holds the names. With no session the part is three empty strings and an empty list.

**The names are every policy that what is stopped may meet**, and not only those that were asked.

- For an `exec` or a `search`, and for any stop beneath a running thing, they are all of `session_policies(fs)` that equal no policy of the file system, whatever verbs they are typed for, in the handle's order.
- For any other op they are `verdict.of_session`.

Reason: a script, a tool and a program make calls of other verbs after the admission, and a line makes more after the step it stopped at. A `search` runs the host's re-rankers, which may call the file system: such a stage's write was denied with the session's policy bound, and made without it (EXECUTED, names). No other verb hands control to code of the host that could make a call (INFERRED). A policy that was not asked at the stop must judge those calls, or the first of the three promises above is false after any approval.

`decisions.names_of_session(registered: PolicySet, own: PolicySet) -> tuple[str, ...]` gives the whole list. `StopKernel` gains `session_names`, which `_stop_kernel()` fills with it, so it is made at each stop, in the context of the call. `stop_call` gains the keyword `judged: tuple[str, ...]`, which `_admit` fills with `verdict.of_session`. One function of `stopping.py`, `policies_to_name(kernel, op, judged)`, chooses between the two. The asker of a tool, in part 9, takes `kernel.session_names`. The verbs that start others are `STARTS_CALLS: Final = frozenset({"exec", "search"})`, in `stopping.py` too.

`store_job` proves the turn itself, in its own transaction. Its word `no_turn` is `vfs.not_found`: with `TURN_REMOVED` where the label has a turn, and with `SESSION_NOT_STORED` where the turn is 0. No job is stored then.

**Inside a `Run`** the label holds the life (decision 7), so it is not read. For a step the run is about, by part 5's decision 8, `stop_again` is handed the job's own session, with the names this stop gives by the same rule. The store adds them to those it has.

**Why the names are in the join.** Take one session, and two handles of which the second carries a policy the first has not. An application that starts to pass `policies=` while a job waits is the common way there. The first handle's `exec` waits and names nothing. Without the names in the digest, the careful handle's `exec` would be handed that job, and an answer through `fs.resume` would run the script with none of its policies (INFERRED). A lone write would be handed a job whose question the careful handle's own policy never put.

Two jobs then wait for one call, and each is approved or denied by itself. Where both are allowed, a change that is held to a version of its file is made once, and the second is refused for that version. A script, and a change that is held to no version, are carried out twice.

**What a join means for the turn.** The same call sent again in a later turn, through a handle of the same policies, joins the job of the earlier one. The job keeps the turn it first stopped in, and its change is filed there. A rewind to the later turn leaves it waiting. A session that has since read another version of the file sends another vid, so its call is another job. A join adds no name, by part 3's decision 7, and needs none: a job that is joined holds at least the names this call would have given. It may hold more, where a stop made again added some, and the digest stays that of the first stop.

### 6. The job stores the handle's `write_guard`

`vfs_jobs` gains `session_write_guard`, a `Boolean` that is null for a job with no session, and `JobSession` gains `write_guard: bool`. `SessionLabel` gains `write_guard: bool = True` and `life: str | None = None`, both with defaults, so the calls that make a label of four fields stand. The wrapper of decision 2 fills `write_guard` from the handle. Only a resume fills `life`.

`call_log.py` unpacks the label into four names today. It now reads the four by name. Nothing else in `src/` takes a label apart (READ, every use of `current_session`). A tool sees the two new fields on `ctx.session`, and their docstrings say what they are.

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
3. The stamps, exactly as the verb's own method leaves them, but for an answer that was kept. **An answer that carries `vfs.replayed` leaves the stamps that hold a vid, and no null one, and it forgets nothing beneath a directory.** The change is an old one, and the session may have been shown a newer version since. A null stamp would take the hold off that version. A stamp with an older vid does no harm: the session's next change is refused as `vfs.conflict.changed`, and it reads the file again. Without it, a file that the change made would be held to nothing where the first run's stamps were lost with its process.

| Op | What is left |
|---|---|
| `read` with no `version` | `remember(result)` |
| `write`, `edit`, `delete` | `_left`, with the vids of `if_vid` and `if_vids` as `filled`; `appended` for an append |
| `move` | `_left`, with the pairs, the destinations' vids as `filled` and the sources' as `sources` |
| `copy` | `_left`, with the destinations' vids as `filled` |
| `chmod`, `restore`, `accept_body` | `_left` with no vid |
| any other | nothing, as today |

The replay was run for a delete and for the source of a move. Another caller wrote the file after the first run, the session read it, the change was sent again and answered as kept, and the other caller wrote once more. With the null stamps left, the session's next write went over text it was never shown. With none left it was refused as `vfs.conflict.changed` (EXECUTED, replayed). For a file that the change made, the stamp with its vid is what refuses that write. A create, a copy and a move were each made with their stamps lost, and answered as kept. With no stamp left, the session's next write went over another caller's text; with those that hold a vid, it was refused (EXECUTED, created). The delete was refused under the same rule (EXECUTED, created). After a delete whose stamps were lost, the next write was refused the same way, and one read cleared it (EXECUTED, replayed).

An answer merged from several mounts, of which one was kept, carries the mark too, and the same rule holds for all of it. A file that was deleted on a mount that did run then keeps the vid the session held. The next change there is refused, and one read clears it.

`absent` is no vid and is left out of `filled`, as `_held` leaves it out. The request id is `_request(request_key, authority)`, so the caller's own keyed call sent later is filled as its first send was and finds the kept answer.

A conflict at a path that had a vid is worded by `_worded`, as today: `vfs.conflict.changed`, which tells the agent to read the file again.

The verbs' methods and `send` share the last step: each method's call of `_worded` and `_left` moves into one private function by op, `_settled(op, arguments, result, held, *, kept=False)`. The rule for a kept answer is `send`'s alone. It passes `kept=True` where the answer carries `vfs.replayed`, and `_settled` hands it to `_left`, which gains the same keyword. With it, `_left` passes on to `_leave` only the rows that hold a vid, and calls no `_forget`. The answer is worded either way. The verbs' own methods leave a replay's stamps as today, since the guard fills such a resend with the vid of the later read, and the storage then refuses it as sent before with other arguments (READ, `src/vfs/session_guard.py`, `_held`). Reason: two copies of the table above would part.

`GuardedVerbs` gains `tree` and `_session_exec`.

**Why the stamps are not read.** A session may read the file again between the stop and the answer. The guard then holds the new vid, and today's guard refuses a call that names the old one before `_admit`, so no policy is asked (EXECUTED, held). `send` sends the old vid, and the storage refuses it in the transaction of the change. Both refuse. Only the second also works where nothing changed and the stamp was trimmed.

### 9. A resumed call is held to the life it stopped in

After part 5's checks of the state and the kind, and before it reads the saved part, the resume of a session's job reads `life_of` once. A failure of the store is that store's own fact, and nothing has changed.

When the life is gone or is another, the session was removed. The job is ended by part 5's decision 13, as a `Cancel` is, with the system's `Answerer` and `SESSION_CANCEL_REASON`. For a job whose lease ended, that decision adds the fact that whether it changed anything is not known.

`_filing` refuses with `SESSION_NOT_STORED` when `label.life` is set and the life it reads is another. This closes the time between the check and the change, for a session removed and made again under its name. The storage's own `stands` covers the rest, as today. A label with no life is judged as today.

The turn needs no such check: `send` proves it for a change, and a rewind has cancelled what waited. A refusal by `send` comes before `_admit`, so at a second claim part 5's decision 9 ends the job in doubt, which is right: the first run may have made the change before the rewind.

### 10. A job that a session's policy judged, or may judge, is resumed only through a handle that carries it

`session_policies` of the row holds the names. When it is not empty, `fs.resume` answers `vfs.invalid`, and the job waits on:

```text
policies of its session may judge this call; resume it with session.resume, on a handle that carries them
```

`session.resume` answers `vfs.invalid` when its handle lacks a stored name:

```text
the handle lacks the policies review(/) that this call may meet; ask for the session again with them
```

- Each comes after `may_answer`, so a stranger learns no policy's name, and after decision 9, so the job of a removed session is cancelled and not sent to a handle nobody can have. Each comes only where the call would run. A finished or cancelled job answers its result from either method.
- **A `Cancel` is taken from either.** It runs nothing, so no policy is passed by.
- **More policies are taken.** They are bound for the whole run, so they judge what a script does too. They are asked, and may deny or ask again. The job source wanted the same names exactly. A handle that asks for more review is no reason to refuse an answer.
- The names are compared and not the code, since a policy is code of the application and is not stored. A policy whose code changed asks its question or does not, and part 5's rules for a changed question hold.

Reason: the plan's choice 11, taken one step further on its narrow side. An answer that was given to a policy must meet that policy again. A script that was approved must meet every policy of its session, also one that was not asked about the `exec`. Otherwise the change is made with the guard gone.

A job of a session whose names are empty may be resumed by `fs.resume`. It still runs through the session's guard.

### 11. `session.resume` resumes the one job that waits, or the one it is given

```python
async def resume(self, answer: object, *, job: str | None = None, authority: Authority, interrupt: str | None = None) -> Outcome
```

The checks of part 5's decisions 2 and 5 that read no row come first: a closed file system, a `resume` made inside a call, an `authority` that is none, and a `job` or an `interrupt` of a wrong form. Then comes one of two steps, and then part 5's flow from `find_job` on.

1. **With no `job`**, it takes the jobs of decision 12's list that are `interrupted` and that `may_answer` lets `authority` answer, reading pages until it holds 11 or the list ends. One is the job. None is `vfs.not_found`: `no job of this session waits for an answer from this authority`. Several are `vfs.invalid`: `{n} jobs of this session wait for an answer; pass job=, from session.jobs()`, with `more than 10` for 11. The fact holds no id, by part 2's decision 15. So a stranger who answers through the handle, and the agent itself, are answered as for none, and learn no count.
2. **With a `job`**, one whose stored life is not the life of the handle's session is answered as an unknown id: `no job has that id, or it has lapsed`. The other session's name is not told. Where the handle's session is not stored, both forms answer `vfs.not_found` with `SESSION_NOT_STORED`; a job it had is then answered by `fs.resume`.

`may_answer` reads nothing of the job but its stored authority. Its table moves into `may_answer_for(made_for: Authority, authority: Authority) -> ResultError | None`, beside it in `resuming.py`, which `may_answer(job, authority)` calls. The list hands it each row's authority, by the argument of decision 12.

`authority` is the principal who answers, and is required. The handle's own authority is not read for it: a handle often has the agent as its actor, and the agent does not answer. The call itself is made as the job's stored authority.

`resume` and `jobs` are not in `_SESSION_METHODS`. So the wrapper binds no label, and the call log gets no row of them. Part 5's rule refuses a `resume` made while a call is in progress. A tool is handed a label and never a handle (READ, `src/vfs/tool_context.py`), so the job source's decision 41 is met with nothing built.

### 12. `session.jobs` lists the session's jobs to people who were in each

```python
async def jobs(self, state: JobState | None = None, *, after: str | None = None, limit: int | None = None) -> JobPage
```

It reads the life, then `list_jobs(life=..., shown=...)`. A session that is not stored has an empty page. The limits and the errors raised are those of `fs.jobs`.

**A job is shown when every person of the handle's authority is among the people it was made for.** A member may be added to an audience after a job stopped. The job's preview shows text of files as its first people may read them, and the new member may have no right there. The how-to says a new member can read what the audience's sessions hold. That is said of turns and stamps, and a preview is a file's own text. So the narrow side is taken.

- The people are part 4's `people_of`. A handle that names no person is shown an empty page. A handle of the system is shown every job.
- `list_jobs` gains `shown: Callable[[Authority], bool] | None = None`, lawful only with `life`, and a `ValueError` without it. It is asked about each row's stored authority, after the row is read. `session.jobs` passes the rule above. `session.resume` with no `job` passes that rule and `may_answer_for` together. It is a function and not a set of ids, because the store's module stands below `resuming.py` and may not import its table. So a page may hold fewer rows than `limit`, or none, while `next_after` is set.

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

- `_free` takes the endings, returns each row's life beside its key, and calls the hooks when a row was freed. `_expire`, `_reclaim` and `remove_session` all free through it. `remove_session` has its own update today, which goes. `free_fork` and `free_fork_by_life` keep their own updates and call no hook: the row they free was never opened, so no job names its life (READ, `src/vfs/kernel_store/forks.py:150-183`).
- **`cancel_session_jobs` takes `lives: Sequence[str]`** in place of one life, cut by `store.key_chunks`. `from_turn` is lawful with one life. 768 waiting jobs of 256 sessions were cancelled by two statements, on both engines (EXECUTED, ends). One life at a time would be 512 in one round. The second statement is left out where the first changed no row.
- **Why the free and not the close.** A stop holds the session's row in a mode the close does not wait for. The free waits for it. A stop that begins after the close finds no live session. See the problem above for the counts.
- **Why a hook and not an import.** `jobs.py` imports `locking` from `sessions.py`, so an import the other way is a cycle.

Between the close and the free a job still reads as waiting. A resume then finds no live session and ends the job itself, by decision 9. When the process dies between the two, the pass of `destroy` frees the row and cancels.

### 15. A fork takes no job

A job names its session's life, and a fork has a life of its own. Nothing is built. The parent's jobs go on waiting under the parent. A test holds it.

### 16. Locks are taken in one order

Every transaction here takes the session's row, then rows of `vfs_jobs`, then rows of `vfs_job_subjects`. A free takes all its sessions before any job. A claim takes no session. So no two wait on each other in a ring (INFERRED). A read takes no lock that a cancel holds: listing, finding and every verb go on beside it.

### 17. What each later part finds here

- **Parts 8 and 9.** The refusal of a session is gone for every kind, so what is left is that kind's own `CannotStop`. The refusal of a call back, in decision 5, stands for every kind. Where part 9 has lifted the checks into `may_stop`, it stands there. Where part 9 has landed, a call of a connected server through a session is told that it may ask, since `may_stop` then gives no fact, and the session's row of `test_a_server_is_told_of_forms_only_where_the_call_can_be_stopped` moves with it. The names of a job of either part are `kernel.session_names`. `carry_on` makes its calls on `run.door`: through the guard's own verbs for the calls that follow, and by `send`, through the `make` of decision 7, for the saved `exec` that is made again, since a guard has no `exec`. A typed line starts by part 8's `_cli_again`, which the second of parts 6 and 8 to land gives the guard, with the guard as the line's router. A resumed line keeps its shell's state by `keep_line_state` at the job's turn. When 8 or 9 landed first, this part adds the crossing test: a line, or a tool, stopped and resumed through a session, with its changes filed under the turn it stopped in. Otherwise the later part adds it.
- **Part 7.** `decisions.guarded(fs)` is true also where `session_policies(fs)` holds a policy that could be asked. Whichever part lands second joins the two and adds the test.

## Cost

| Where | What is added | At the reference deployment |
|---|---|---|
| A call outside a session | one context variable read, as part of the one `_matching_policies` does | none that counts |
| A call through a session | one more context manager; no statement | 150,000 a day at most |
| A stop through a session | one read of the life, and part 3's two statements | 1,500 a day, 37,500 at the ceiling: at most 112,500 statements of one row |
| A resume of a session's job | one read of the life; one of the turn for a change; the two reads each filed change makes today | the same counts |
| The names of a stop | one pass over the handle's policies and one sort, a few values in memory; no statement | the same counts |
| The same call through a handle of other policies | a stop of its own, where it would have joined | within the stops counted above |
| `session.resume` with no `job` | the life, and the pages of one session's waiting jobs until 11 are found or the list ends; one check in memory for each row | a person's act |
| A rewind | one or two updates over one session's jobs, by an index | a person's act |
| A removal or a round of expiry | one or two updates for each chunk of lives, in the commit of the free | at most 256 lives a round, which is one chunk on both engines |
| An index pass, a file write, the nightly batch | nothing | none |

**Per lock.** The free holds up to 256 rows of sessions that are already closed, and the rows of their waiting jobs, for the length of a commit. No read waits on either. A stop in one of those sessions waits for the commit, and is then refused.

**Statements that grow.** The cancel binds lives and is chunked. Rows are never bound.

## Left as it is

- A handle holds no life. A kept handle whose session was removed and made again changes files under the new session, as today. Only a resumed call is held to a life.
- A job of the system authority is never stopped, so a system session has none.
- A `rewind` with files writes no job of its own, and cannot be stopped.
- `remember`, the stamps' trims and the write-behind are unchanged.
- A policy of the handle that equals one of the file system's is the file system's, and is not among the names. An application that takes it off the file system while a job waits has changed the file system's rules, and `fs.resume` goes by the new ones.
- The approval of a person says nothing of later calls. There is no "always allow".

## Tests

Each new behaviour's test is written first and seen failing. All assert states, words and counts. None reads a clock.

**`tests/test_decisions.py`**

- `test_a_sessions_policies_are_asked_after_the_file_systems_and_an_equal_one_once`: order, `of_session`, `clash`, and `names_of_session` with a policy typed for another verb.
- `test_with_policies_is_kept_by_file_system_and_survives_a_line_within_and_consulting`: each of the three other context managers keeps the field.

**`tests/test_call_log.py`**: `test_a_call_under_a_label_with_a_life_is_logged_with_its_four_facts`. Every test of a call through a session holds the unpacking too.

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
- `test_a_replayed_delete_leaves_the_session_held_to_what_it_read_since`: a delete is carried out and its finish is lost; another caller writes the file; the session reads it; the second claim answers `vfs.replayed`; the other caller writes again; the session's next write is `vfs.conflict.changed` and the bytes are the other caller's. A second case moves the file.
- `test_a_replayed_create_holds_the_session_to_what_it_made`: a write of a new file is carried out, and its stamps and its finish are lost; the second claim answers `vfs.replayed`; another caller writes the file; the session's next write is `vfs.conflict.changed` and the bytes are the other caller's. The same for the target of a copy and of a move. Mutant: a replayed answer leaves no stamp.
- `test_an_approved_script_runs_under_the_stored_write_guard`: both values.
- `test_an_approved_script_still_meets_every_policy_of_its_session`: the file system's policy asks about the `exec`; the session's is typed for a write and denies. `fs.resume` and a handle without the policy are refused with decision 10's words, and the job waits. The handle with it runs the script, and the file is not there.
- `test_an_approved_search_still_meets_every_policy_of_its_session`: the same with a re-ranker that writes.
- `test_a_stop_of_a_lone_write_names_only_the_policies_that_were_asked`: a policy of the session typed for a delete is not among the names, and `fs.resume` takes the answer.
- `test_a_call_through_a_more_careful_handle_joins_no_job_of_a_freer_one`: the file system's policy asks about an `exec`; a handle with no policy stops, and one with a policy typed for a write makes the same call: two rows, and the second names the policy. The same call again through each handle joins its own. A lone write that the second handle's policy asks about is a job of its own too. Mutant: the names are left out of the digest.
- `test_a_call_back_from_another_file_systems_session_cannot_be_stopped`: the words of decision 5, and 0 rows. The policies of the first session are bound and no label is.
- `test_a_job_a_sessions_policy_judged_is_refused_by_fs_resume_and_waits`: the words; a handle that lacks the name; one with more; a `Cancel` from either.
- `test_session_resume_takes_the_one_job_and_counts_several`: none, one, two, eleven; no id is in any answer of several. A stranger, and the agent itself, are answered as for none where two wait.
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
- `test_a_sessions_list_is_cut_by_the_function_it_is_given`: and a `ValueError` without a life.

**`tests/base/test_session_guard.py`**: `test_send_takes_every_op_as_admit_holds_it`: the arguments `_admit` held for each of `ALL_OPS`, sent back; none raises `TypeError`.

**Tests that change.**

- `tests/base/test_authority.py:356`: a session's public names gain `jobs`, `policies` and `resume`, with what each returns.
- `tests/test_sync.py:366`: a session has two coroutines more that are no op, `jobs` and `resume`, so the count is seven more than the verbs and not five.
- `tests/base/test_session_handle.py:200`: the slots of `AsyncSession` gain `_policies`.
- `tests/kernel_store/test_rewind.py:98` and `:426`: a rewind of a session with no job is five statements, one more than four. The hold also reads the life, and the cancel binds more than two values, so the first test's count of binds is held for the other four.
- `tests/models/test_kernel_rows.py:60` and `:74`, `tests/kernel_store/test_store.py:680`, `:1594` and `:1611`: the format number.
- `tests/jobs/test_records.py`, part 3's `test_a_join_digest_moves_with_each_thing_it_is_over`: with the names too, and not with their order.
- Part 4's test that a call through a session is refused becomes the first test of `test_session_jobs.py`.
- Tests that build `SessionEndings` or call `rewind_turns` pass the new argument.

## Scope

**In.** One pull request, green at its end.

- Changed: `src/vfs/session.py`, `sync_session.py`, `sync.py`, `base.py`, `decisions.py`, `judging.py`, `call_ids.py`, `call_log.py`, `session_guard.py`, `session_records.py`, `turns.py`, `rewind.py`; `src/vfs/kernel_store/sessions.py`, `rewinds.py`, `jobs.py`; `src/vfs/models/kernel_rows.py`; `src/vfs/jobs/records.py`, `running.py`, `stopping.py`, `resuming.py`.
- New: `tests/base/test_session_policies.py` and `tests/base/test_session_jobs.py`.
- The pages below.

**Out.**

- A line, a tool or a program that stops: parts 8 and 9, and spec 6's part 14.
- An answer over MCP: part 10. A session for a served request: [its own draft](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md).
- Policies stored with a session. A policy is code.
- A life on every handle, which would refuse a kept handle after a removal. It changes calls that work today and is additive later.

## What the docs must say

- `documentation/reference/python-api/jobs.md`: `session.resume` and `session.jobs`; which method resumes a job of a session; that a script or a search of a session with policies is resumed only through a handle that carries them all; that `Cancel` is taken from either; that `session.resume` counts several jobs and names none; that a list of a session shows a job only to people it was made for; that the same call through a handle of other policies is a job of its own; that a page may be short.
- `documentation/reference/python-api/sessions.md` and the docstring of `fs.session`: `policies=`, that they are passed each time, that a fork carries them, the two exceptions, and the two fields of `SessionLabel` (`:97`).
- `documentation/reference/python-api/policies.md`: the order, the equal policy asked once, and the refusal of two of one name.
- The text part 5 moves there from `documentation/reference/planned-api/jobs-and-interrupts.md`, by its present lines, leaves the heading of what is not built. `:98`: `interrupt=` joins the signature. `:121`: "given the same policies" becomes "that carries those policies", and "judged" becomes "judged, or may judge". `:129-132`: who sees a session's job. `:139`: a removal, an expiry and a rewind cancel.
- `documentation/reference/planned-api/sessions-and-turns.md:5`, `:157`, `:242` and `:344`: jobs and a session's policies are built. A `Rewind` has `jobs`.
- `documentation/reference/planned-api/policies-and-steps.md:55` and `:57`: built.
- `documentation/how-to/interrupt-a-job-and-ask-a-person.md`, step 3 and "Combine Policies", and `documentation/how-to/keep-a-session-for-each-conversation.md`, step 7: the notes that they are not built go. In the second, `:305` says that the refusal "names them". This becomes "counts them, and `scout.jobs(state="interrupted")` lists them". In the first, `:495` says "judged", and becomes "judged, or may judge". Each `scout.resume` in them passes `interrupt=`.
- `documentation/explanation/how-jobs-sessions-and-turns-fit-together.md`: a rewind, a removal and an expiry cancel what waits, and a fork takes no job.
- `documentation/maintainers/kernel-store.md`: the column, the order of locks, and why the cancel stands in the free.

## Earlier decisions this reverses

- Session-policy source: a handle with no policies enters nothing. It now binds an empty set (decision 2). That source says nothing of a rewind; decision 4 adds it.
- Job source, 33: the names must be the same. The handle may carry more (decision 10).
- Job source, 32: a session lists its jobs to its handle. A late member is shown none made before it came (decision 12).
- Job source, 34: the resumed call is made by the guard's verbs. They cannot take it, so `send` is new (decision 8).
- The plan's part 6, and part 3's row for `session_policies`: the names are those of the policies that judged. They are also those that a script, a search or a running thing may meet (decision 5).
- The plan's paragraph on the join, and part 3, 6: the session's part of the join digest is the owner id, the id, the life and the sorted names, and three empty strings and an empty list for no session (decision 5).
- Part 3, 13: one life becomes several, and the second statement may be left out (decision 14). Part 3, 2 and 5: one more column and field (decision 6). Part 3, 17: `shown` (decision 12).
- Part 4, 7: `StopKernel.session_names` and `judged` (decision 5). Part 4, 11: the row of a session goes, and `it came back from a session of another file system` takes its place. Part 5, 3: the table is `may_answer_for` (decision 11).
- The how-to on sessions, `:305`: the refusal of several jobs names them. It counts them (decision 11).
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
10. **A script's or a search's job names every policy of its session, whether it was asked or not.** The other side names only those that were asked, and an approval through `fs.resume` then runs the script without the rest.
11. **A call joins only a job with the same names of policies.** The other side joins whatever job the session has for the call, and the answer then meets the policies of the handle that stopped first. Taken because it asks a person once too often and never once too few. Its price is that a script, or a change held to no version, that is approved in both jobs is carried out twice.

## One line

A session's own policies are asked after the file system's, its jobs are resumed as that session in the turn they stopped in, and they are cancelled in the commit that removes the turn or frees the session's name.
