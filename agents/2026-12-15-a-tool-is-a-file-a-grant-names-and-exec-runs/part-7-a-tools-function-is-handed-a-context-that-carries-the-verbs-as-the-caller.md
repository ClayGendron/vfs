# A tool's function is handed a context that carries the verbs as the caller

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 7 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from rulings 1, 2 and 5 of [the host-tool spec](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md), which are rulings 61, 62 and 65 of [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), from the notes under "What the rulings leave" there, and from what is left of that spec's decision 10. Every claim about the tree below is read on `dev` at `c279eb26`. Every result quoted from a run is from [the probe](probes/part_7_what_a_body_run_by_exec_can_see_and_what_its_own_calls_are_shown_as.py), whose [output](probes/part_7_output.md) is beside it.

## The outcome wanted

A tool reads and writes files as whoever called it, and as nobody else.

```python
@tool
async def translate(file: str, to: str, ctx: AsyncToolContext) -> str:
    """Translate a file and save the result beside it."""
    text = (await ctx.read(file)).rows[0].content       # `report.md` is read in the directory the tool was run in
    await ctx.write(f"{file}.{to}", content=render(text, to))
    return "saved\n"
```

Run as `translate report.md fr` in `/work` by a caller who may write there, it reads `/work/report.md` and writes `/work/report.md.fr`. Run by a caller who may not write there, its write is refused as that caller's own write would be. The context is left out of the tool's schema and its manual. When the call ends, the context ends with it.

## Builds on

- **[Part 5](part-5-exec-runs-a-registered-function-for-a-caller-who-holds-contribute-given-an-object.md)**: the call, its deadline, the tool pool, and the point where the body is entered.
- **[Part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**: hints resolved once when a tool is installed, and the model built from the parameters.
- **The session handles**, on `dev`: `AsyncSession` and `Session` forward each verb with one authority filled in (`src/vfs/session.py:74-496`, `src/vfs/sync_session.py:34`).
- **What the kernel binds for a call**, on `dev`: the call's row, the session's id and the line that made the call are context variables (`src/vfs/call_ids.py:101-103`, `src/vfs/decisions.py:239-248`).
- **The blocking face's refusal on its own loop thread**, on `dev` (`src/vfs/sync.py:75-78`, `:963`).
- **Rulings 61, 62 and 65** of 2026-12-06.

## Terms

- **Context.** The object a tool's function is handed for one call. It is a `ToolContext` for a plain function and an `AsyncToolContext` for an `async` one.
- **Context parameter.** The one parameter of a tool's function whose type is a context.
- **Ended.** A context whose call has returned, failed, passed its deadline or been cancelled.
- **Nested call.** A verb a tool calls through its context.

## What the code does today

- **Nothing is handed to a function, since no function is run.** `ToolContext` and `AsyncToolContext` are absent from `src/`.
- **The call's row and its session are bound where a body runs.** Run, from inside a storage's `exec`, which is where a tool's body will stand: the call's row was bound; called through a session `s1`, the row's session and `current_session_id` were both `s1`, and called directly both were `None`.
- **A verb called from inside `exec` is judged and is logged beneath it.** Run: a `write` and a `stat` made from the body as the caller were each shown to the policy as a step of their own, after the `exec` step, and each one's row had the `exec`'s row as its parent. The file system was not in the set that skips the policies, `inner` (`src/vfs/base.py:2684`).
- **A thread sees the call only when it is started with a copy of the context.** Run: a thread started through `contextvars.copy_context().run` saw the call's row and the session's id, and a blocking wait from it on `asyncio.run_coroutine_threadsafe` returned the verb's answer; a thread started without the copy saw no call and no session.
- **A step names the line that made it and nothing else of its origin.** `Step.via` is a `Line` or `None` (`src/vfs/steps.py:257`). Run: every step above had `via=None`.
- **The hop budget is unset in a direct call.** Run: it read `None` inside the body. It is set when a call first passes through a kernel that another kernel holds (`base.py:3731-3737`).
- **A verb has no directory.** Run: `stat` of `from-the-body.txt` and of `./from-the-body.txt` answered `vfs.not_found`, since a path with no leading slash is read from the root; `Path("/work") / "report.md"` is `/work/report.md`.
- **A session has no directory either**, and a call over MCP or a bare `fs.exec` has no session, which is why ruling 61 did not hand a tool a session.

## The problem

A tool that only computes needs nothing from vfs. A tool that reads a file, writes a result or runs another tool needs a way to do it, and the way must not be the host's own file system object: that object takes any authority its holder names, so a tool written carelessly, or a tool that passes its handle on, would act for anyone. The function must be handed something that can act only as the caller of this one call. It must also resolve `report.md` from where the tool was run, since that is what the agent that typed it meant. And it must stop working when the call is over: part 5 answers at the deadline while a thread may run on, and a thread that could still write through its handle an hour later would be writing with no call to judge it, log it or cancel it.

## Decisions

### The parameter

1. **`ToolContext` and `AsyncToolContext` are exported from `vfs`, and a tool asks for one by the type of one parameter.** The parameter is found by its resolved hint, at any position and under any name. It is left out of the tool's model, schema, manual and options, and no object or word can set it. A tool that needs nothing from vfs declares none. Reason: rulings 61 and 65.
2. **The parameter is checked when the tool is installed, with the hints part 4 resolves.** `TypeError`, naming the tool and the parameter, is raised for: two context parameters, naming both; a context that is optional or has a default; a plain function that asks for `AsyncToolContext`; and an `async` function, or an object whose `__call__` is `async`, that asks for `ToolContext`. The message for a mismatch names the right type. Reason: ruling 65 and the notes under the rulings. The ruling says "when it is decorated"; the hint of a module under postponed evaluation is a string until it is resolved, and part 4's decision 3 resolves hints at installation, so that is where a mismatch can be told without guessing. It is choice 1.

### What it carries

3. **A context has the verbs a session has, each as the caller of the call.** They are the verbs of `AsyncSession` as it stands when this lands, `cli` and `exec` and the grant verbs included, with the same parameters and the same answers. None takes an authority. `AsyncToolContext` awaits them and `ToolContext` blocks on them. Reason: ruling 61; authority comes from the caller alone, so a tool can do through its context exactly what its caller could do without the tool.
4. **A relative path is resolved from the directory the tool was run in.** A path with no leading slash, in any path parameter of any verb of the context, is joined to `ctx.cwd` before the verb is called, and `..` is resolved as a path resolves it. An absolute path is unchanged. A line run by `ctx.cli` and a thing run by `ctx.exec` start in `ctx.cwd` unless the call names another. Reason: ruling 61; run, a bare verb reads `report.md` from the root.
5. **A context names four facts of its call.** `ctx.authority` is the caller's `Authority`. `ctx.cwd` is the `cwd` of the call, a `Path`. `ctx.env` is the `env` of the call as a mapping that cannot be changed, empty where the call gave none. `ctx.session` is the session the call was made through, or `None`. Reason: ruling 61, word for word. A context exposes no file system object, no mount table, no policy and no registry.
6. **Where the call was made through a session, a nested call is made through that session.** `ctx.session` is then an `AsyncSession` on an `AsyncToolContext` and a `Session` on a `ToolContext`, and the context's own verbs go through it, so what the session remembers and refuses holds for the tool. Where there is no session, the verbs go to the file system with the caller's authority. Until the session's handle can be found from a call, `ctx.session` is `None` and nested calls carry the session's id alone, which the kernel binds today. Reason: the session spec is in flight, and the plan gives this wiring to whichever of the two lands second; run, the id is bound where the body runs.

### How a nested call is treated

7. **A nested call is a verb call of its own.** It passes the gate, is judged by every policy that matches it, and leaves its own row of the log, whose parent is the row of the `exec` that runs the tool. Admitting the tool admits nothing the tool does. Reason: run, this is what `dev` does for a verb called from inside `exec`; the body is run outside the set that skips the policies, and a test pins it.
8. **A nested step carries the `via` of the call that ran the tool.** A tool run by a line makes steps whose `via` is that line, and a tool run directly makes steps whose `via` is `None`. No new kind of `via` is added. Reason: `Step.via` is a `Line` or `None` today, and a third kind is a change to every policy's type; the log's parent row already says which tool made a call. It is choice 2.
9. **A tool that runs a tool spends the hop budget.** Each `exec` of a tool takes one from the budget the outer call holds, starting from the file system's `hop_budget` where none is set, and a call with none left answers `vfs.budget_exhausted`, status 137. Reason: the source's decision 10; a tool that calls itself must end.

### The two kinds

10. **A plain function's body runs in a copy of the call's context, and its verbs block on the kernel's loop.** The tool pool starts the function with `contextvars.copy_context().run`. Each verb of a `ToolContext` hands its coroutine to the loop the call is running on and waits for the answer. A verb of a `ToolContext` called on that loop's own thread answers `vfs.invalid` in the words the blocking face uses today, and waits for nothing. No second loop and no second kernel is started. Reason: ruling 62 and the source's decision 10; run, a thread without the copy sees no call, and the wait from a thread returns the answer.
11. **A wait inside a `ToolContext` verb ends when the call ends.** Reason: a thread that waits on the loop past its deadline would hold a call open that part 5 has already answered.

### The end

12. **A context ends when its call ends, and an ended context does nothing.** The call ends when the body returns or raises, when the deadline of part 5 passes, and when the call is cancelled. From then every verb of the context answers `vfs.cancelled`, with the words "the tool's call has ended", and reaches no storage; a nested call that is waiting is cancelled and answers the same. The four facts of decision 5 still read. A copy of the context, and a task or a thread the body started, hold the same ended context. Reason: the notes under the rulings, "the context is closed at the deadline, so nothing more reaches vfs through it". An answer and not an exception, as every verb answers.
13. **A context cannot be pickled, and it is not the session.** Ending it ends no session and closes no file system. Reason: a session's handle refuses pickling today (`session.py:112`), and a context is narrower.

### What is left out

14. **A context has no way to ask a person.** `ctx.interrupt` is added by the second part of spec 3, on this type. A context also has no `jobs`, no `resume`, and no method that registers a tool, mounts a storage or adds a policy. Reason: rulings 63, 66 and 69 belong to the job.

## Cost

Building a context is one small object for each call of a tool that declares one, and none for a tool that does not. It issues no statement. A nested call costs what the same verb costs its caller: its own rights read, its own policies and its own row. A `ToolContext` verb adds one hand-over to the loop and one wake of the thread. Nothing rides on the corpus or the catalogue. Ending a context is a flag set once, read by each later verb. At 150,000 verb calls a day the nested calls are among the 150,000; the figure in AGENTS.md counts every verb call an agent's action makes.

## Left as it is

- **`AsyncSession` and `Session`.**
- **`Step.via`** and the policies' types.
- **The call log**, which already records a parent.
- **The verbs**: none gains a parameter.

## Tests

Each is written first and seen failing.

`tests/test_tools.py`:

- A context parameter at the first, a middle and the last position, under three names, is found; the schema, the manual and the options do not hold it; an object that names it is refused as an unknown key.
- One case for each refusal of decision 2, raised at installation, with both parameters named for two and the right type named for a mismatch. A module under postponed evaluation, and a context type imported under `TYPE_CHECKING` alone, which is refused as a hint that cannot be resolved.

`tests/base/test_tools.py`:

- The outcome's tool, run in `/work` by a caller who may write there: one read of `/work/report.md` and one write of `/work/report.md.fr`. Run by a caller who holds `contribute` at the tool and `read` at `/work`: the write is `vfs.permission_denied`, no file is changed, and the tool's own answer is what it made of that.
- Every verb of `AsyncSession` exists on both contexts with the same parameters, less the authority; the test reads the two classes and fails when a verb is added to one and not the other.
- A relative path, `./x`, `../x` and an absolute one, through `read`, `write`, `move` and `ls`; `ctx.cli("pwd")` prints `ctx.cwd`.
- The four facts: the authority, the `cwd`, an `env` that raises on assignment, and the session's id through a session and `None` without one.
- A policy that counts steps is shown the `exec` step and then one step for each nested call; a policy that denies `write` denies the tool's write and lets the tool run. Each nested row's parent is the `exec`'s row.
- A tool run by a line makes nested steps whose `via` is the line. This case waits on part 9 and is marked so.
- A tool that runs itself ends with status 137 after `hop_budget` calls, with the function entered that many times.
- A plain tool: its verbs return answers; a verb called from the loop's thread is `vfs.invalid`; `current_call()` inside the body is the `exec`'s.
- The end: after a return, a verb on a kept context is `vfs.cancelled` and a spy on the root storage counts zero calls; at the deadline, a plain function blocked in a nested verb is woken with `vfs.cancelled`, and its later writes change nothing; a task the body started holds the same ended context; cancelling the call ends the context.
- `pickle.dumps` of a context raises.

`tests/test_sync.py`: a plain tool and an `async` tool, each with a context, run through the blocking face.

The gate is `scripts/ci.sh`, and `scripts/docs.sh check` for the two exported names.

## Scope

In: a new `src/vfs/tool_context.py` (the two classes); `src/vfs/tools.py` (finding and checking the parameter, and leaving it out of the model); `src/vfs/catalogue.py` (building, handing over and ending a context; the copy of the context for a thread; the hop); `src/vfs/__init__.py`; and the tests named.

Out, and where each goes:

- `ctx.interrupt`, and the record of what a tool read and wrote before it asked: the second part of spec 3.
- `ctx.session` as a handle with a folder: wired with the session spec, by decision 6.
- A context for a script or a stored program: they are handed nothing; they call verbs as a line does.
- A tool's own grant, by which it could do what its caller cannot: not built. Ruling 61 gives a tool its caller's authority alone.

## What the docs must say

- The how-to page "Give an agent a tool" gains a section on the context: declare it by type, read and write through it, relative paths, and the sentence that a tool does through its context only what its caller may do.
- `documentation/how-to/interrupt-a-job-and-ask-a-person.md` shows a tool that takes no context and awaits the free function `interrupt` (`:371-391`); that step is rewritten by the second part of spec 3, and until then the page says the context is how a tool reaches vfs.
- The Python reference gains `ToolContext` and `AsyncToolContext` from their docstrings, each with the list of its verbs.
- The glossary gains "context".

## Earlier decisions this reverses

- **The host-tool spec's decision 10**, by ruling 61: the annotation `AsyncSession` or `Session`, the "restricted handle", and the handle's refusal of `jobs` and `resume`, which a context does not have at all.
- **Its decision 11's `via`**, a tool-call value on a nested step, by decision 8.
- **Ruling 65's "when it is decorated"**, narrowed to "when it is installed" by decision 2, if choice 1 stands.
- **The published guide's step 8**, where a tool awaits the free `interrupt`, by ruling 66; the rewrite is spec 3's.

## Not checked

- Nothing was built and no test was run.
- How a waiting nested call of a plain function is cancelled from the loop, and that the thread then wakes with an answer and not an exception, was not prototyped.
- That the session spec's handle can be found from inside a call was not read on its branch beyond its plan; decision 6 holds either way.
- Whether `AsyncSession` gains or loses a verb in the session spec's parts was not read; decision 3 follows the class as it stands.
- That the hop budget, which counts kernels today, can also count tools without changing what a mounted kernel is allowed was read at `base.py:3731-3743` and not run.
- No spec review was run on this part.

## Choices to confirm

1. **When a wrong context type is refused.** The side taken: when the tool is installed (decision 2). The ruling's words are "when it is decorated", which cannot be told for a module whose hints are strings.
2. **Whether a nested step says which tool made it.** The side taken: it does not; `via` stays the line or `None`, and the log's parent row names the tool (decision 8). The other side adds a second kind of `via`, which lets a policy allow a write made by one tool and refuse the same write typed by hand.
3. **What an ended context answers.** The side taken: `vfs.cancelled` from every verb (decision 12). The other side raises, which stops a body that ignores answers sooner and is unlike every other verb.
4. **Whether a context has the grant verbs.** The side taken: it has every verb a session has (decision 3). The other side leaves `grant`, `revoke`, `set_posture` and the membership verbs out, so that no tool changes rights even for a caller who may.

## One line

A tool's function declares one parameter of type `ToolContext` or `AsyncToolContext` and is handed, for that one call, the verbs as its caller with paths resolved from where it was run; each verb it calls is judged and logged as a call of its own, and when the call ends the context answers nothing more.
