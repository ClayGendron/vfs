# A tool and a connected server ask from inside a run

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It is not reviewed, and nothing is built. It is part 9 of [the plan](plan.md) for spec 3 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A step can be stopped, asked about and resumed". It serves domain B and story H5, "Interrupts for every tool kind", of [the roadmap](../../context/standards/roadmap.md). It is converted from decisions 38 and 41 of [the job source](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), and from rulings 61 to 69 of [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md). It rests on [part 2](part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md), [part 3](part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md), [part 4](part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md) and [part 5](part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md), which are not built.

EXECUTED names one of four probes: [bodies](probes/part-9/how_a_question_leaves_a_body.py) ([output](probes/part-9/how_a_question_leaves_a_body_output.md)); [reads](probes/part-9/what_a_tool_had_read.py) ([output](probes/part-9/what_a_tool_had_read_output.md)), on SQLite and on Postgres 16; [rounds](probes/part-9/what_a_server_is_told_and_sent.py) ([output](probes/part-9/what_a_server_is_told_and_sent_output.md)), against servers of the MCP SDK 2.3.0; and [forms](probes/part-9/what_a_servers_form_holds.py) ([output](probes/part-9/what_a_servers_form_holds_output.md)). READ was read at the place named. INFERRED follows from the others.

## The outcome wanted

A tool may ask a person. So may a server that is connected as tools. The call then stops, a job is stored, and an answer carries the call on.

- **A tool author** writes `answer = await ctx.interrupt("Which language?", Choice([...]))` in an `async` tool, or the same without `await` in a plain one. There is nothing else to save or restore.
- **A host** marks a tool `approval=True`, and nobody runs it until a person has said yes. The person reads the tool's name and its arguments.
- **A connected server** that asks for input gets it from the person the call was made for. Today its question ends the call as unsupported.
- **An agent** reads that the step needs an answer, as it does for a change a policy asks about.
- **An answer** is used only for the same tool, with the same arguments, when what the tool had read is as it was.
- **A tool that asks nothing** answers as it does today.

```python
@tool
async def translate(path: str, *, files: AsyncToolContext) -> str:
    """Translate a report into another language."""
    text = (await files.read(path)).one().content
    language = await files.interrupt(f"Translate {path} into which language?", Choice(["french", "german"]))
    target = path.replace(".md", f".{language}.md")
    await files.write(path=target, content=await translate_text(text, language))
    return target

result = await fs.exec("/bin/translate", ["/reports/q3.md"], authority=scout_for_ada)
result.interrupted                       # True, and no file was written
result = await fs.resume(result.job.id, "french", authority=ada)
result.stdout                            # /reports/q3.french.md
```

## Builds on

**On `dev`.** The decorator and the compiled tool (`src/vfs/tools.py`); the two contexts and their one road for each verb, `_run_async` and `_run_sync` (`src/vfs/tool_context.py:2162`, `:2184`); the arm that runs a tool, `answer_bin_exec` (`src/vfs/catalogue.py:380`); the arm that calls a server, `answer_mcp_exec` (`src/vfs/mcp_servers/call.py:163`), and the send (`src/vfs/mcp_servers/owner.py:985-1070`); the claims of sent calls (`src/vfs/kernel_store/claims.py`).

| Part | Relied on, by decision |
|---|---|
| 2, not built | 2: the kind `tool`. 4: `AnswerSchema.of`, `check`, `read`, and the constants. 11: a question from a body reads "before it can go on", and ends "so it was not finished, and no file was changed". 13: `denied_by`. 16 to 19: `SavedCall`, `encode_call`, `call_digest`, `step_digest`. |
| 3, not built | 2: the column `fingerprint`, 64 characters. 11: `stop_again` writes the kind, the saved part and the fingerprint again when it is given work. |
| 4, not built | 1: the checks of `interrupt`. 6: the look before a body starts, `may_not_start`; "every running thing is told of the step, by `let_through`". 7 and 8: `stop_call`, `store_stop`. 9: the frame of the saved part. 10: `people_of`. 11: `cannot_stop`. 12: `Running`, `run_thing`, `things`, `PendingStop`, and "the outermost thing stores it". 13: `KINDS`. 14: a preview of an `exec` shows its path and its arguments. |
| 5, not built | 4: an interrupt's id is over the job, the place, the raiser, its count, the question and the step. 5: the kind is looked up in `KINDS`, and the call is made on `run.door`. 6: `Run`, `Offered`, `claim()`. 7: an answer that does not fit. 8: which steps a run is about, and "an `exec` alone is no reason, since the thing it starts claims for itself". 9: how a resumed call ends. 11: "A kind that is not `call`. `resume` claims, finishes the job as in doubt, and runs nothing." 12: a run that stops again puts its own job back. |
| [The plan](plan.md) | The seam `Running`; what part 9 owns; its choices 4, 12 and 13. |

**Order.** This part follows part 5. It may be built beside parts 6, 8 and 10. Until part 6 lands, a tool run through a session cannot be stopped, and until part 8 lands, a tool in a line cannot. Each fails with part 4's words. The part that lands second of 6 and 9 lifts what is left, and adds the test of the crossing. So does the one of 8 and 9.

## Terms

- **The body**: a tool's own function while it runs.
- **A context call**: one verb a body makes through its context.
- **The bound call**: the `exec` of a tool with its path, its arguments by name as they were checked, and no words and no standard input. It is what a policy is shown today (READ, `src/vfs/catalogue.py:510-522`).
- **A round**: one `tools/call` sent to a server and its reply. A server of the protocol's revision of 2026-07-28 may reply with questions in place of a result. The client then sends the same call again with the answers.
- **The server's state**: text a server gives with its questions and wants back unread.

## What the code does today

- **Any signal a body raises is a failure of the tool.** Both arms catch `BaseException` and answer `tool failed`, status 1 (READ, `src/vfs/catalogue.py:846-856`, `:890-907`). A body that swallows the signal goes on, and its answer is a success (EXECUTED, bodies).
- **Every context call passes two functions**, one for each kind of context. Each knows the verb and the answer (READ, `src/vfs/tool_context.py:2162-2259`).
- **`exec` reaches `_admit` only where a policy is typed for it** (READ, `src/vfs/catalogue.py:510`, `src/vfs/mcp_servers/call.py:285`).
- **The bound call can be made again.** A tool of seven typed arguments was run by words, and then twice with the arguments a policy was shown. The body got equal values each time and the policy equal arguments. A default left out stayed out (EXECUTED, reads).
- **vfs declares no questions to any server.** A server that asks all the same is answered 126, `the tool asked a question, and no answer can be carried yet` (READ, `src/vfs/mcp_servers/owner.py:1016-1023`). The SDK's own callback would declare them on every revision, web addresses included (EXECUTED, rounds).

## The problem

Three kinds of tool can need a person, and none can ask one.

- A tool of the host learns only from its data what must be asked. A policy sees its arguments and not its data. So the tool's author must build a queue, or guess.
- A tool that sends mail or spends money should wait for a yes. A policy can do that, but each host must write it and remember it for each tool.
- A server that asks for a missing detail is told that nothing can answer.

The hard part is what a body is. It is a Python function part-way through, and it cannot be saved. It must start again. So whatever it did before its question is done twice, unless it did nothing that counts. And the answer was given to one tool with one set of facts. The tool may be another by the time the answer comes, and the facts may have moved.

At the reference scale `exec` is a part of 150,000 verb calls a day. A tool that asks nothing must not pay for this with a statement.

## Decisions

### A tool that asks

### 1. `interrupt` is a method of both contexts, with the arguments and the checks of the policies' `interrupt`

```python
async def interrupt(self, message, schema, *, details=None)    # AsyncToolContext
def interrupt(self, message, schema, *, details=None)          # ToolContext
```

Each has the three overloads of part 4's decision 1: `type[T]` gives `T`, a `Choice` gives `str`, any other form gives `Any`. The checks of `message`, `schema` and `details` are the same. They move into one function of `src/vfs/decisions.py`, `checked_question(message, schema, details)`, which both call. A wrong type is a `TypeError` and a broken bound a `ValueError`. They are raised in the body, so the tool fails as it does for any error of its own.

`schema=Approval` is allowed and gives an `Approval`. `require_approval` has no counterpart here, because it returns a `Decision`, which is a policy's.

`interrupt` is no verb. It is in no table of verbs, leaves no row in the call log, and is not on `ctx.session`. A context still has neither `resume` nor `jobs`. Reason: rulings 65, 66 and 69, and the job source's decision 41.

The free `interrupt` awaited in a tool's body raises the `RuntimeError` of part 4's decision 1. Its words gain a second sentence: `a tool asks by its context: await ctx.interrupt(...)`.

### 2. A question returns its answer, or ends the tool

`ask(fs, thing, question, *, who)` is in a new module, `src/vfs/jobs/tool_job.py`. All of this part's askers use it: `ctx.interrupt`, `approval=True` and a server's question. In order:

1. When the tool has ended or the outermost thing has stopped, the signal of decision 3 is raised.
2. **A recorded answer.** Inside a `Run`, the answer is looked for by the interrupt's id, the place, the question's digest and the step's digest, as `_admit` looks for a policy's.
   - One recorded at an earlier stop is returned as `schema.read(value)`.
   - The given answer is checked by `schema.check`. When it fits, `run.used` is set, `run.claim()` is awaited, and the value is returned. A lost claim has set `stopped`, so the signal is raised.
   - One that was used earlier in this run is returned again, which decision 15 needs.
   - A given answer that does not fit sets `run.unfit` and the `stopped` of the outermost thing to part 5's `vfs.invalid`. The signal is raised.
3. **May this be stopped now.** The first fact ends the tool with it: the caller names no person (decision 6); the call was made through a session, until part 6; a running thing refuses, outermost first.
4. The preview is made by part 4's `preview_of`, for the step of the bound call. It reads nothing.
5. Every thing's `refusal()` is asked a second time, and then `waiting` and `stopped` are set, as part 4's decision 12 rules. The signal is raised.

Steps 3 and 5 are lifted out of `stop_call` into two functions of `src/vfs/jobs/stopping.py`, `may_stop(kernel, who)` and `stop_beneath(kernel, pending)`. `stop_call` uses them too, so the order and the words are written once.

**The raiser** of a tool's question is the tool's name. **The count** is always 1, since each question has a place of its own (decision 4).

`ctx.interrupt` runs `ask` on the kernel's loop as a verb runs, through `_run_async` or `_run_sync`. So a plain tool blocks its own thread and not the loop. Two uses have no answer to give, and raise `RuntimeError` with the words a verb answers there: a context whose call has ended, and a plain context used on the loop's own thread.

A question that is asked again after a resume is asked in a new run of the body. The tool's deadline is counted anew in each run, so the time a person takes is in none.

### 3. One private signal leaves the body, and the `exec` answers what stopped it, whatever the body did

`WorkStopped` is a `BaseException` in `src/vfs/jobs/running.py`, with no message and no payload. It is not exported.

- `ctx.interrupt` raises it where it has no answer to return.
- **A context call raises it too**, before the call and after it, when the tool has ended or the outermost thing has stopped. So a body learns of a stop at its next step.
- It is raised in the body's own task or thread. The task that ran the verb ends normally, so no task is left with an error nobody read.

**When the body has ended, by any road, the arm looks at the running tool.** When the tool has ended with a fact, or the outermost thing has stopped, that outcome is the answer of the `exec`. The body's value, its error and its output are dropped, and `tool failed` is not logged. This look comes before the deadline's answer, so a body that stands still after its question answers the stop once its deadline has passed.

13 shapes of a body were run: plain and `async`; `except Exception`; a bare `except`; a `finally` that returns; `gather`, with and without kept errors; a `TaskGroup`; `wait_for`; and one that goes on for ever. Without the look 8 failed as `tool failed`, 4 succeeded, and one timed out. With it all 13 answered the stop, and a write made after the question was not made (EXECUTED, bodies).

A body that swallowed the signal and went on is one `WARNING` on `vfs.tools`: `tool %s went on after it asked`. The stop stands. A policy that does the same is refused (part 4, decision 4), because its return could let a change through. A tool's cannot: every call it makes afterwards is answered with the stop.

A cancelled caller stores nothing. The `CancelledError` leaves the arm before the store is reached.

### 4. The question is about the bound call, and its place, its step and what the tool had read are all in its digest

**The place** of a running tool is its name, a dot, and the number of the context call in progress, as `translate.2`. A running tool counts its context calls, `interrupt` among them, on the loop, when each begins. The number is held in a context variable that the call's task carries, so what runs beneath two calls made at once has two places. Before the body starts it is 0, which is the place of `approval=True`.

Reason: "each `interrupt` a tool reaches has its own place in the job" (READ, [the how-to](../../documentation/how-to/interrupt-a-job-and-ask-a-person.md)). Two equal appends that a policy asks about, made by one tool, are then two questions and not one yes for both.

**The step's digest** is `digest(["vfs.tool.step.1", fingerprint, step_digest, reads])`. `fingerprint` is decision 9's, `step_digest` is that of the bound call, and `reads` is one text for each running tool of the file system, outermost first.

**What a tool had read** is kept as one number for each running tool. Each answer of a context call is digested when it is given, and the digests are added modulo 2^256. So the order of calls made at once does not matter, and nothing grows with them. A digest is over the verb and:

| The answer | What is digested |
|---|---|
| one with rows that have a path | each row's path, vid and version, sorted, and each error's kind and path |
| a `Run` | the status, the two streams, and the errors |
| any other | its payload, with the job left out |

Two runs of 12 reads gave equal digests while nothing had changed, on both engines. A change of a file moved those of every read that showed it, and a new file beside it moved only the listings (EXECUTED, reads). A search's score is in none of it, so an index pass alone does not ask a person again.

So an answer is used only when the tool is the same, its arguments are the same, and what it had read is the same. Otherwise the question is another one with another id, and the job waits again with part 5's warning that the answer was not used. This holds inside a line and inside another tool as well, since a digest needs nothing stored beside it.

**Departure from the plan.** The plan has a tool answer `answer_holds(place)` from a record of what it had read. `RunningTool.answer_holds` answers `True`, because the digest has already said so. For a question a policy asks beneath a tool, the step is the change itself with its whole content. When the tool still makes the same change, the person's yes is for that change.

### 5. A tool asks before it changes a file, runs another tool or calls a server

`refusal()` of a running tool answers the first that holds, by part 4's `cannot_stop`:

| The tool | `why` |
|---|---|
| has had a step of `WRITE_GATED_OPS` let through | `a tool asks before it changes a file, and {name} has changed one` |
| has started another tool, or a call of a connected server, that does not stand around the question | `a tool asks before it runs another tool, and {name} has run one` |

The first is noted by `let_through`, for every step beneath the tool: its own, and those of a line, a script or a program it runs. A write that was refused by rights or by a policy is not let through, so it does not count. One the storage then refuses does count, as part 4 rules.

The second is a set that a tool keeps of the tools and server calls started beneath it. Each is added just before its body starts or its call is sent. A question is asked with a stack of running things around it. Those that stand in the stack are where the question comes from, and are not counted. So a tool may run a tool that asks. A tool that has run one to its end, or that runs one at the same moment beside the question, may not ask.

For that reason `let_through` of a running tool passes over an `exec`: at that moment it is not known whether the thing will ask.

Reason for the second row: a started tool may do what vfs cannot see, such as send a mail. When the outer body starts again, the inner tool runs again. The job source's rule 3, that what a tool does outside vfs comes after its last question, would be broken by a tool that kept every rule itself.

The honest limits, which the docs say:

- **vfs does not see what a body does by itself**: a request to another service, or a call of a second file system. The author puts it after the last question.
- **A policy that asks about each write of a tool stops it at the first.** At the second the tool has changed a file, and it fails with the first write made. A host that wants a tool judged asks about its `exec`, by `approval=True` or by `review`, or the tool makes its changes in one call.

### 6. A tool whose caller names nobody to ask fails, and so does the system's

`ask` answers part 4's fact when `people_of(who)` is empty: `vfs.invalid`, `a call that names no person is never interrupted; make this call with the authority of the person or agent the work is for`. Its path is the tool's, and `data` holds `{"tool": <name>}`. The tool ends, the `exec` answers 126, and no job is stored.

This covers the system authority, an anonymous caller and a service that acts for itself. A tool marked `approval=True` is therefore refused to them before its body starts. A policy is different, because the system is shown to none. Reason: ruling 7, and the published page, which says that the step then fails.

The body cannot catch it as an ordinary exception and go on without an answer. Choice 5.

### A tool that is held back

### 7. `approval=True` asks once before the body, after the policies have allowed the run

`Tool` and `tool()` gain `approval: bool = False`. A value that is no `bool` is a `TypeError`.

In `answer_bin_exec` the question stands after the policies' judgement of the `exec` and before the deadline and the context are made. So a run that a policy denies asks nobody, and a call whose arguments are wrong is refused first. The message is `A run of {name} needs approval.` and the schema is `Approval`. The preview is the bound call's: the tool's path, and beneath it one line for each argument, within part 4's bounds.

- **A yes** takes the claim, by `ask`, and the body starts.
- **A no** takes the claim and answers `denied_by(path, who, reason)`, with status 126. The body does not start.
- `--help` prints the manual and asks nothing.

The words are those `policies.review` uses for the same thing. A host that has both is asked twice, since they are two questions by two askers. The guide says to use one.

The manual does not change. Reason: ruling 67, that a manual is the docstring and the arguments. A server connected by `add_mcp` has no such option (the plan's choice 12); a policy holds its tools back.

### 8. `version=` says that a tool now means something else

`Tool` and `tool()` gain `version: str | None = None`. It is a `str` of 1 to 64 printable characters, or `None`. Another type is a `TypeError` and a broken bound a `ValueError`, when the function is decorated.

It is used for decision 9 and nothing else. It is on no listing and in no manual. Reason: ruling 63.

### The job of a tool

### 9. An answer is for the tool of the same name, the same manual and the same version

`fingerprint` of a tool is 64 characters: the first 32 of `digest(["vfs.tool.manual.1", name, content_hash])` and the first 32 of `digest(["vfs.tool.version.1", version])`. For a connected server's tool the first half is over `[server, tool, descriptor_digest]`, and the second over `None`. Two halves in one column tell which of the two differs.

- **It is stored** with every job of the kind `tool`, and with a job of the kind `call` whose saved call is an `exec` of either. The arm knows the entry when it has its `exec` admitted. It hands the fingerprint to `_admit`, which hands it to `stop_call` and `store_stop`, each by a new keyword `fingerprint=None`. Reason: a yes to a policy's "may `publish` run" is for the tool as it was, whoever asked.
- **It is compared** in the two arms, once the entry is found, when the `exec` is the call a `Run` was made for. Where it differs the arm answers and starts nothing:

| What differs | The fact |
|---|---|
| the manual, or a server's description of its tool | `vfs.conflict`: `{name} has another manual than when this call was stopped; make the call again` |
| the version | `vfs.conflict`: `{name} has another version than when this call was stopped; make the call again` |

- **A process that does not hold the tool** is told so before the call is made. For a job with a fingerprint, `resume` asks `fs` whether a tool is registered at that path, or a server is connected by that name. When not: `vfs.unsupported`, `this file system has no tool {name}; resume where it is installed`.

None of these claims or records anything, and the job still waits. `Run` gains `other: ResultError | None`, which the arm sets, and part 5's table in its decision 9 gains a first row for it. So a deploy that takes a tool away for an hour loses no approval. A `Cancel` still ends the job.

A mismatch is no new question here, though decision 4 would ask one. Reason: ruling 63 says that a mismatch refuses the waiting call and says what differs.

### 10. `RunningTool` stores the bound call, and a resume makes that call again

`RunningTool` is a `Running` in `src/vfs/jobs/tool_job.py`. `answer_bin_exec` makes one and sets it by `run_thing` once the policies have allowed the run. It stands around the approval and the body.

| Member | What it is |
|---|---|
| `kind` | `tool` |
| `place()`, `refusal()`, `let_through()`, `answer_holds()` | Decisions 4 and 5 |
| `saved()` | The tag `vfs.tool.1` and a newline, eight bytes of length, a JSON head, and `encode_call` of the bound call. The head is `{"rounds": null}` for a host's tool. |
| `inputs_digest()` | `call_digest` of the bound call. The kind of join is `exec`. |
| `ended` | The outcome that ended this tool alone, such as decision 6's |

**The bound call is made only when something asks**, from the checked text the arm already holds. The arm's `policy_call` is the same mapping. So the digest is that of the `exec` when it is itself asked about, and a job of the kind `call` that is approved and then stops inside its tool is joined by the same later call.

A file named by an argument `@/w/a.txt` is not read again at a resume, because the bound call holds its content.

**When the body has ended**, the arm looks as decision 3 says. When this tool is the outermost thing and `waiting` is set, it calls `store_stop` with the kind `tool`. Its answer, with the job set, is the `exec`'s. When it is not the outermost, it answers the stopped outcome, and the outer thing stores.

**`KINDS["tool"]`** decodes the saved part into a `RunningTool` that holds the call. It answers no refusal of its own; a part that cannot be decoded raises `SavedCallError`, which part 5 answers. `carry_on(run)` is `run.door.exec(...)` with the call's path, arguments, directory and environment, and the job's authority. The arm takes `run.thing` in place of a new one when the `exec` is the call the run was made for.

So a resume passes the whole road again: the entry, the rights, the argument checks and every policy.

**The same call made again while the job waits** runs the body again up to its question, joins the job at the store, and gets it back. Only reads stand before a question, so that costs reads.

**A second claim** ends in doubt and starts no body (part 5, decision 11, and the plan's choice 13).

### 11. The claim is taken before anything that counts, and a body between two recorded answers has none

| The moment | The claim |
|---|---|
| The given answer is about to be returned to a body, or starts one | `ask`, decision 2 |
| A change, by any call beneath the tool | `_admit`, part 5's decision 8 |
| A call is about to be sent to a connected server | decision 14 |
| The body ended and never came to the question | `resume`, before it stores the result (part 5, decision 9) |

A lost claim sets `stopped`. The body then gets the signal, and its output is dropped.

**An answer nobody asks for again** does not end the job. The tool goes on to its end, and its result is stored. It is not refused as a lone change is, because the tool is the one who asked: when its facts changed, it may need no answer. A change it makes is judged as any change.

The honest limit: a body that is resumed twice at the same moment, whose reads have changed so that it no longer asks, may do twice what it does outside vfs. Its changes in vfs are still made once. vfs cannot tell such an act from a pure computation. Two resumes of a tool that still asks are kept apart by the claim, because one of them does not get past its question.

### A connected server that asks

### 12. A server is told that vfs carries form questions, on the revision of 2026-07-28 and on no other

`open_mcp_client` (`src/vfs/mcp_servers/transport.py:501`) declares the capability after the revision is agreed. The new function `declare_forms(client)` does nothing for a client with no `discover_result`, which is one of an older revision. Otherwise it makes the session's capabilities again with `ElicitationCapability(form=...)` and adopts the same discovery result.

Three ways were run against a server of each revision (EXECUTED, rounds):

| The way | 2025-11-25 | 2026-07-28 |
|---|---|---|
| no callback, as today | nothing | nothing |
| the SDK's own callback | forms and web addresses | forms and web addresses |
| `declare_forms` | nothing | forms |

Reason: the older revision holds the call open while it asks, which vfs never does. A declared web address would be a false promise. A server that reads the capability asks nothing today, so without this decision most servers would never ask.

The function replaces one private method of the SDK's session, `_build_capabilities`, on that one object. The SDK has no public way. The package pins `mcp>=2.3,<2.4`, and a test reads what a server was told on each revision, so another SDK that moves the method fails there.

A server that asks for anything else is answered as today, `vfs.unsupported`, 126, `the tool asked a question, and no answer can be carried yet`: a question by web address, a request to run a model, a request for roots, and a reply that holds only a state. When one request of a round is of these, the whole round is.

### 13. The person reads which server asks, and the answer is checked against the server's own form

- **The raiser** is the tool's path, as `/mcp/srv/tools/act`.
- **The message** is `The connected server {server} asks: ` and the server's text. Reason: a server's words are not the host's. A person must not take a server's request for one by the application.
- **The schema** is the server's own, read by `AnswerSchema.of_form(schema)`, a new constructor in `src/vfs/jobs/schemas.py`. `of` still refuses a mapping.

`of_form` takes an object whose properties are each one of these, and raises `ValueError` for any other schema:

| The property | A value that fits |
|---|---|
| `string`, with `minLength`, `maxLength`, `enum`, or `oneOf` of `const` | text of that length, or one of the choices |
| `integer` or `number`, with `minimum`, `maximum` | a number in the range; `true` is none, and `2.5` is no integer |
| `boolean` | `true` or `false` |
| `array` of `string`, with `enum` or `anyOf` of `const`, `minItems`, `maxItems` | a list of texts, each of the choices |

`check` refuses a missing `required` name and a name the form does not have. A keyword outside the table, such as `format` or `title`, is shown and not checked, and the server checks again. A `default` is shown and not filled in. An object with no property is answered by `{}`. `read` gives the JSON value back.

The four rows are the protocol's list. The forms the SDK's server writes for a model of six fields were each taken, and it refuses to write a reference or a nested object. The prototype took and refused 12 answers as the table says (EXECUTED, forms). Pydantic cannot build a check from a JSON Schema, and no schema library is a dependency.

A message, with its prefix, past `MESSAGE_CHARS`, or a schema past `SCHEMA_BYTES` or that `of_form` refuses, is answered `vfs.unsupported`, 126: `the tool asked a question of a form that cannot be carried`.

**The questions and the state are searched for the credential** the connection was made with, as a reply is. One that holds it is withheld by the same words (READ, `src/vfs/mcp_servers/owner.py:1236-1253`). Otherwise a credential would be stored in a job.

### 14. The rounds of one `exec` are a loop, and only the questions and the state cross a stop

`CallOutcome` gains `asked: ServerQuestions | None`, a frozen value of `requests`, a mapping from the server's key to a message and a schema, and `state`. `ServerOwner.call_tool` gains `answers` and `state`, which `_run_call_cmd` puts in `input_responses` and `request_state`. The owner sends one round and knows nothing of a job.

`answer_mcp_exec` sets a `RunningConnected`, a `Running` of the kind `tool`, around the rounds, after the `exec` is admitted. Then:

1. Send the call. A result ends the loop, as today.
2. For each question of the reply, in the order of its key as text: `ask`. Its place is `{server}:{tool}.{round}.{index}`, both numbers from the round that asked.
3. When every question has an answer, send the call again, with `{"action": "accept", "content": <answer>}` under each key, and the state as it came. Go to 1.

The deadline of the `exec` covers its rounds. In step 3 the arguments are the bound ones, since a server may bind its state to them: one sent with others was refused (EXECUTED, rounds).

**What is stored.** The head of the saved part is `{"rounds": {"round": n, "requests": {...}, "state": ...}}`, the last reply's. A resume of the outermost call begins at step 2 with these, so the server is not asked the first round twice. A round answered by another client than the one that asked was taken by the server (EXECUTED, rounds). When the server asks once more, `stop_again` writes the new head over the old.

The state is stored as it came and is shown nowhere: not in the preview, not in `details`, not in a log. It lives as long as the saved part.

**Beneath a line or another tool** only the outermost thing is stored. The call then begins at the first round, and an answer is found when the server asks the same question at the same place.

**The claims.** Inside a `Run`, `run.claim()` is awaited before any round is sent. In a nested call this may come before the given answer is used. The answer is then added to the job's list only if the job stops again, and a job that finishes does not name who gave it. A call that asks, or that has a result, may have been acted on by its server, so no two resumes may both send.

`vfs_call_claims` holds one row for each `exec`, by the id of its call in the log. The row is committed before the first round that `exec` sends, and settled after its last. An `exec` that ends with a question settles it with status 126 and the kind `vfs.interrupted`. A resume is another `exec` with another id, so its round has a row of its own.

A `Cancel` ends the job, and nothing is sent to the server. There is no answer that means no, because a form has none.

### 15. A server that no longer knows its state is asked from the first round, once

A round that carried a state and was answered by the JSON-RPC error `-32602`, invalid parameters, is followed by a first round without answers and without state. The loop then goes on as before. This happens once in an `exec`; a second such error is the call's answer, `vfs.invalid` as today.

- The new questions are looked up among the recorded answers and the one just used. A question that is the same is answered from them, and the person is not asked again. Another question is a new stop.
- `CallOutcome` gains `state_refused: bool`, set by `_run_call_cmd` from the error's code.

Reason: a job waits 7 days, and a server's state may not. The SDK's own server seals its state for 600 seconds by default, and with a key of its process. An answer after that time, and one after the server had started again, were both refused with `-32602`, before the tool ran (EXECUTED, rounds). Without this decision an answer given the next morning would be lost for the commonest server there is.

It is safe by the protocol: a server that finds a request's parameters invalid has not carried it out. A server that errs otherwise, or does not answer, is not asked again.

The place of a question after such a start holds round 1 again, so it is the place it had the first time.

### 16. A call whose server has given its result cannot be stopped any more

`RunningConnected.refusal()` is `None` while no result has come. Once one has, it is `cannot_stop("the connected server has given its result")`. What may ask then is a policy that judges the write of the blocks a result holds. That write is refused, and the reply says that its blocks could not be saved, as it does today for a write that fails (READ, `src/vfs/mcp_servers/call.py:380-388`).

`let_through` does nothing for it, and `answer_holds` is `True`.

### The rest

### 17. Reading a tool's arguments cannot be stopped

Part 4's stand-in stays around the reading and checking of the arguments, in both arms. Its words become `it reads the arguments of a tool`. A policy that asks about the `read` of `@/w/a.txt` is refused there. Reason: the call is not bound until its files are read, so there is nothing to store yet. A host allows the read, or asks about the `exec`, whose preview shows the text.

### 18. `exec` is admitted wherever a resume must see it, and a line keeps a journal where a tool may ask

- `has_exec_policy` of both runtimes is also true when `current_run(fs)` is set. Otherwise an `exec` whose policy was removed while its job waited would not reach `_admit`, and part 5's rule for an answer nobody asks for would be missed. Where part 5 has already made this change, nothing is left of it here.
- `decisions.guarded(fs)` of part 7 is also true for a file system that holds a tool, or a server of the revision of 2026-07-28. Any of them may ask, and a line without a journal could not be carried on. The part that lands second of 7 and 9 makes this change.

## Cost

| What | Rides on | Figure |
|---|---|---|
| A tool that asks nothing | an `exec` of a tool, a part of 150,000 calls a day | no statement; one small object |
| What a tool had read | a context call | one SHA-256 over the paths and vids of the rows it returned, 32 bytes kept a tool. In proportion to what the call returned. No budget is needed, because the rows are in memory already. |
| A question | a stop: 1,500 a day by the plan's assumption, 37,500 at the ceiling | no read for the preview; part 3's 3 statements, one read and two in one commit. 4,500 a day, 112,500 at the ceiling |
| An answer | a resume | part 5's 5 statements, and the body's reads made again |
| A tool that asks *k* times | *k* + 1 runs of its body | the reads before question *i* are made *k* + 1 − *i* times more. It grows with the square of a person's acts, so no cap is set. |
| A server's question | a round | the same, and one claim row for each `exec`: 1 commit before, 1 after |
| The saved part of a server's call | a stop | its arguments, its questions of at most 66 KiB each, and its state. The reply's own bound on a frame holds the state; past 64 KiB it goes to part 3's pages. |

**Locks.** None but part 3's commits and the two of a claim row. No transaction is open while a body runs or a server answers. No read waits.

**Threads.** A plain tool that asks frees its thread at once, because the signal ends its body. A body that swallows the signal holds its place until its deadline, as it does today.

## Left as it is

- **A tool that has changed a file and must then ask** fails. A record of each change, played back as a line's is, would lift it, and is not built.
- **A ready-made tool by which an agent asks a person** is not shipped (the plan's choice 4). A host writes it in five lines with `ctx.interrupt`.
- **Questions by web address**, and requests to run a model or to list roots.
- **A read of a server's resource that asks**: today's answer stands (READ, `src/vfs/mcp_servers/owner.py:961`).
- **A policy's yes to a tool's run inside a line** is held to the call and its arguments, and not to the tool's version. The line's job holds one fingerprint, the shell's.
- **A tool's own state in the process** between two runs is the author's.
- **How a tool is found, checked, timed and counted.**

## Tests

Each is written first and seen failing. A tool's body counts its starts. A store is in memory unless it says otherwise. No test reads a clock.

**`tests/base/test_tools_that_ask.py`**, new:

- `test_a_tool_asks_and_its_answer_carries_it_on`: an `async` and a plain tool; at the stop 0 writes and 1 row of the kind `tool`; from a second file system over the same root, the answer reaches the body as the schema's type; 2 starts; 1 write; the version row names the stored caller. On both engines.
- `test_the_job_reads_as_a_question_about_the_run`: the verb, the path, the raiser, the preview's line for each argument, and the agent's text, `needs an answer before it can go on`.
- `test_each_question_gets_its_own_answer`: three in turn, two of them with one message; 4 starts, 1 row, 3 recorded answers.
- `test_a_question_leaves_every_shape_of_body`: the 13 of the probe; the `exec` is `interrupted`, `tool failed` is logged 0 times, and one `WARNING` for each body that went on.
- `test_a_call_after_the_question_reaches_nothing`: a swallowed signal, then a write, a `cli` and a second question; 0 storage calls.
- `test_a_wrong_question_fails_the_tool`: a blank message, a `Cancel` as the schema; status 1, 0 rows. The free `interrupt` in a body names `ctx.interrupt` in the log.
- `test_a_tool_that_changed_a_file_may_not_ask`: a write of its own, of a line, of a script and of a tool it runs; the `why`; 0 rows; a write that rights refused does not count.
- `test_a_tool_that_ran_a_tool_may_not_ask`: one ended before, one running beside the question; and a tool whose inner tool asks may be stopped, with the place `outer.1/inner.1`. It guards against a rule that counts the asking tool itself.
- `test_a_changed_file_asks_again`: the read file changed, a new file in a listing, and nothing changed; the first two wait again under another id with the warning, the third is used. On both engines.
- `test_two_equal_changes_of_a_tool_are_two_questions`: a policy that asks about each append; one yes lets through one.
- `test_a_caller_with_nobody_to_ask_fails`: the system, anonymous, a service; for `ctx.interrupt` and for `approval=True`; 0 rows; for the second, 0 starts.
- `test_an_answer_that_does_not_fit_ends_the_body_and_waits`: the row's revision is the same; the next answer is taken.
- `test_of_twelve_resumes_one_body_passes_its_question`: the lines after the question run once. On both engines.
- `test_an_answer_the_tool_no_longer_needs_ends_the_job`: the read changed so that no question comes; the result is stored after a claim.
- `test_a_lost_run_of_a_tool_is_in_doubt_and_starts_nothing`.
- `test_a_cancelled_caller_stores_nothing`, and `test_a_cancel_starts_no_body`.
- `test_a_right_lost_while_a_tool_waited_shows_nothing_of_the_file`, the leak test: the caller's grant on the file the tool had read is revoked; the resumed body gets `vfs.not_found`; no part of the answer holds the file's text.

**`tests/base/test_tool_approval.py`**, new:

- `test_an_approval_is_asked_before_the_body_and_after_the_policies`: 0 starts at the stop; a policy that denies wins; wrong arguments and `--help` ask nothing.
- `test_a_yes_runs_the_body_once_and_a_no_names_who_gave_it`: 126, `vfs.interrupt.denied`, 0 starts.
- `test_an_argument_read_from_a_file_is_not_read_again`: the file changes while the job waits; the body gets the text that was shown.
- `test_another_tool_of_that_name_does_not_take_the_answer`: a changed manual, a changed version, neither, and no tool; the first two conflicts name what differs; the job waits each time. The same for a job of the kind `call` that a policy asked about.
- `test_reading_an_argument_cannot_be_stopped`.

**`tests/test_tools.py`**: `test_approval_and_version_are_checked_when_decorated`; the manual of a tool is equal with and without each.

**`tests/jobs/test_tool_job.py`**, new: `test_a_tools_saved_part_reads_back`, with and without rounds, cut short, and of another tag; `test_the_digest_of_what_was_read`: the order of two answers, a score, a vid.

**`tests/jobs/test_schemas.py`**: `test_a_form_is_checked`, the answers of the probe; `test_a_schema_that_is_no_flat_form_is_refused`.

**`tests/mcp_servers/test_asking.py`**, new:

- `test_a_server_is_told_of_forms_on_the_new_revision_only`: what each server saw; two revisions, over HTTP and in this process.
- `test_a_servers_question_waits_and_its_answer_is_sent_with_its_state`: the first round 1 time, the second 1 time from another file system; the state equal byte for byte and in no printed form; 2 claim rows, both settled. On both engines.
- `test_two_questions_of_a_round_are_asked_in_turn_and_sent_together`, and `test_a_server_that_asks_again_is_the_same_job`.
- `test_a_refused_state_starts_from_the_first_round_once`: a sealed state past its life and one of a server started again; the person is asked 1 time; a server that refuses each time gets 4 rounds and no more.
- `test_what_is_not_a_form_is_unsupported`: a web address, a model, roots, a state alone, a nested schema, a message past the bound; 0 rows of jobs, 1 settled claim each.
- `test_a_question_that_holds_the_credential_is_withheld`: in the message, in the schema and in the state; 0 rows.
- `test_a_policy_on_the_saved_blocks_cannot_stop_the_call`.
- `test_a_tool_whose_server_call_asks_sends_the_first_round_again`: nested; the recorded answer is used; `claim_job` comes before the send.
- `test_of_two_resumes_one_sends`.

**Existing tests that change.** `tests/mcp_servers/test_call.py:593`, `test_a_tool_that_asks_a_question_is_unsupported_and_sent_once`: its question is a form with no property, so a named caller now gets a job. It moves to the new file, and a state alone takes its place there. `test_what_the_request_carries` (`:1421`) gains the capability on the new revision. Part 4's test of a call that cannot be stopped loses the rows of a tool's body and of a connected tool, and keeps those of their arguments, with the new `why`. `tests/lint/test_code_shape.py` gains the rung of `vfs.jobs.tool_job`.

## Scope

**In.** One pull request, green at its end.

- New: `src/vfs/jobs/tool_job.py` (`RunningTool`, `RunningConnected`, `ask`, the digest of what was read, the saved part), on a rung of its own just beneath that of `vfs.tool_context`; the tests above.
- Changed: `src/vfs/tools.py` (`approval`, `version`); `src/vfs/tool_context.py` (`interrupt` on both contexts, the count, the signal, the digest); `src/vfs/catalogue.py` (`answer_bin_exec`, the look after the body); `src/vfs/base.py` (`_exec_core`'s two arms, the keyword `fingerprint` of `_admit`, whether a tool is here); `src/vfs/decisions.py` (`checked_question`, the words of the `RuntimeError`, `guarded`); `src/vfs/jobs/running.py` (`WorkStopped`, `Run.other`), `stopping.py` (`may_stop`, `stop_beneath`, the keyword of `stop_call`), `resuming.py` (the tool that is not here, and the new row), `schemas.py` (`of_form`), `kinds.py` (the entry); `src/vfs/mcp_servers/call.py`, `owner.py` and `transport.py`.

**Out.**

- A tool or a server's question through a session, filed under its turn: with part 6. The same in a line: with part 8.
- A program that asks: [spec 6's part 14](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-14-a-program-that-needs-an-approval-is-stopped-asked-about-and-continues.md).
- Showing a question to the client of a served vfs: part 10. A connected server's form goes there as any flat question does.
- A way to say that a server's tool only reads, so that a tool may ask after it: no place yet, and additive.

## What the docs must say

- **[The how-to](../../documentation/how-to/interrupt-a-job-and-ask-a-person.md)**, step 8: `files.interrupt(...)` in place of the free `interrupt`, and the same tool as a plain function. The three rules become four, with "runs another tool or calls a connected server" beside "changes a file". A policy that asks about each write of a tool is warned about. Step 9 gains `version=`, and says to use `approval=True` or `review` and not both. "The System Authority Is Never Interrupted" is made exact: any caller with nobody to ask is refused, and the body cannot catch it. Both steps run `translate` in a line through a session. So they keep the mark of what is not built until parts 6 and 8 have landed too, and show the direct `fs.exec` before that.
- **[Tools](../../documentation/reference/python-api/tools.md)** and **[Give an Agent a Tool](../../documentation/how-to/give-an-agent-a-tool.md)**: the two options and the method.
- **[Connect an MCP server](../../documentation/how-to/connect-an-mcp-server.md)**: a server's form waits as a job, what is still unsupported, that the server's name stands before its words, and that an answer given late may make it ask again.
- **`documentation/reference/python-api/jobs.md`**: the kind `tool`, what an answer is held to, and what a resume says where the tool is another or is not there.
- **[The kernel's store](../../documentation/maintainers/kernel-store.md)**: the state of a server stands in a job as the server gave it; a claim row covers the rounds of one `exec`.
- **The docstrings** of `interrupt` on both contexts, and of `tool`.

## Earlier decisions this reverses

- **Job source 38**, its line that a job is resumed by an authority that may run the tool: ruling 6.
- **The published guide's step 8**, a tool that awaits the free `interrupt`: ruling 69.
- **The connected-server spec's answer** that a question cannot be carried, for forms on the new revision.
- **The plan's seam**, for a tool: `answer_holds` answers `True`, and what was read is in the step's digest (decision 4).
- **The plan, part 9**, adds: the rule about another tool (decision 5), the fingerprint on a job of the kind `call` (decision 9), and one more start when a state is refused (decision 15).

## Not checked

- `ask` was not prototyped with a `Run`, a claim and a store. The signal, the look and the digests were run without them. The claim under rivals was run in part 5's own probe, for a change.
- The set of started tools of decision 5 was not run. That a context's calls and a plain tool's thread see the things around them was run for part 4.
- The number of a context call is the same in two runs when a body starts its calls in one order. A body that starts them from threads of its own may not. Its question is then asked again (INFERRED).
- `declare_forms` was run with servers in the same process, and not over HTTP or with a started command.
- No server but the SDK's was asked. That others refuse an old state with `-32602` is the protocol's rule for invalid parameters, and was not seen.
- A server that acts as its caller was not run through a stop. Its credential may be another at the resume, and a state bound to the first would then be refused, which decision 15 meets.

## Choices to confirm

1. **A tool that has run another tool, or called a connected server, may not ask after it.** The other side counts only files, as the published rule does. Taken because the inner tool would run again at each answer, and it may send or spend. An option that marks a tool as only reading can be added.
2. **The system authority is refused a tool marked `approval=True`.** The other side lets it run, as it passes every policy. Taken because the published page says so, and a tool that must not run without a yes should have no caller for whom it does.
3. **A change of anything the tool had read asks again**, a listing among it. The other side holds only the files whose text was read. Taken because a tool may decide on a name as well as on a text.
4. **A server that has forgotten its question is asked once more from the start.** The other side ends the job, and the agent calls again. Taken because the SDK's servers forget after ten minutes, and a person's answer is dear.
5. **A tool with nobody to ask fails, and its body cannot catch that.** The other side raises an error the author may handle, with a default answer. Taken because a tool that answers itself hides that nobody was asked. An argument with a default can be added.
6. **The words of a connected server are shown behind its name.** The other side shows them as they are. Taken because a person must see that the application did not write them.

## One line

A tool that asks is run again from its top with the answer in hand, and a server's question is answered in its next round, each once, for the same tool and the same facts.
