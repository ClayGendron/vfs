# A tool's function is handed a context that carries the verbs as the caller

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It was reviewed that day, "Not yet" ([the review](plan-reviews/part-7-plan-review.md)); this text answers every finding of that review, and the section "Answers to the review of 2026-12-15" names where. It has not been reviewed again, and nothing is built. It is part 7 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from rulings 1, 2 and 5 of [the host-tool spec](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md), which are rulings 61, 62 and 65 of [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), from the notes under "What the rulings leave" there, and from what is left of that spec's decision 10. Every claim about the tree below is read on `dev` at `c279eb26`. Every result quoted from a run is from [the probe](probes/part_7_what_a_body_run_by_exec_can_see_and_what_its_own_calls_are_shown_as.py), whose [output](probes/part_7_output.md) is beside it.

## The outcome wanted

A tool reads and writes files as whoever called it, and as nobody else.

```python
@tool
async def translate(file: str, to: str, ctx: AsyncToolContext) -> str:
    """Translate a file and save the result beside it."""
    text = (await ctx.read(file)).rows[0].content       # `report.md` is read in the directory the tool was run in
    await ctx.write(path=f"{file}.{to}", content=render(text, to))
    return "saved\n"
```

Run as `translate report.md fr` in `/work` by a caller who may write there, it reads `/work/report.md` and writes `/work/report.md.fr`. Run by a caller who may not write there, its write is refused as that caller's own write would be. The context is left out of the tool's schema and its manual. When the call ends, the context ends with it.

## Builds on

- **[Part 5](part-5-exec-runs-a-registered-function-for-a-caller-who-holds-contribute-given-an-object.md)**, drafted and not built: the call, its deadline, the count of places and the thread a plain function runs on, and the point where the body is entered. This part is built after it.
- **[Part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**, drafted and not built: hints resolved once when a tool is installed, and the model built from the parameters.
- **The session spec**, on the branch `a-session-is-stored-under-its-owner-and-remembers-what-it-read` and not on `dev`: nothing of it is relied on at this landing.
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

1. **`ToolContext` and `AsyncToolContext` are exported from `vfs`, and a tool asks for one by the type of one parameter.** The parameter is found by its resolved hint, at any position and under any name. It is left out of the tool's model, schema, manual and options, and no object or word can set it. A tool that needs nothing from vfs declares none. A parameter typed `Annotated[ToolContext, ...]` is a context parameter and its extras are dropped. A context type inside a union other than the refused optional, or inside a container, is refused with `TypeError` naming the tool and the parameter. A subclass of a context type is not a context type. Reason: rulings 61 and 65.
2. **The parameter is checked when the tool is installed, with the hints part 4 resolves.** `TypeError`, naming the tool and the parameter, is raised for: two context parameters, naming both; a context that is optional or has a default; a plain function that asks for `AsyncToolContext`; and an `async` function, or an object whose `__call__` is `async`, that asks for `ToolContext`. The message for a mismatch names the right type. Reason: ruling 65 and the notes under the rulings. The ruling says "when it is decorated"; the hint of a module under postponed evaluation is a string until it is resolved, and part 4's decision 3 resolves hints at installation, so that is where a mismatch can be told without guessing. It is choice 1.

### What it carries

3. **A context has the verbs a session has, each as the caller of the call.** They are the routed verbs and `cli`, the set `src/vfs/session.py:47` names and which is 29 names on `dev`, `exec` and the grant verbs included, with the same parameters and the same answers. A method a later spec adds to a session's handle and not to that set, such as a turn, is not a verb of a context. None takes an authority. A context guards against a careless tool and is no sandbox: the body is host code, and only what it does through the context is held to the caller. `AsyncToolContext` awaits them and `ToolContext` blocks on them. Reason: ruling 61; authority comes from the caller alone, so a tool can do through its context exactly what its caller could do without the tool.
4. **A relative path is resolved from the directory the tool was run in.** A path with no leading slash is joined to `ctx.cwd` before the verb is called, and `..` is resolved as a path resolves it. An absolute path is unchanged. Joined to `ctx.cwd`: every parameter of kind `path` or `path_seq`; the path of each item of `entries` and `edits`; both paths of each item of `moves`, `copies` and `edges`; `to=` of `restore`; `cwd=` of `cli` and `exec`; and each item of `paths=` of `glob`, `grep` and `search`. Not joined: a pattern (`pattern`, `globs`, `globs_not`), a cursor (`after`), a principal, a group, and the words of `exec`. `glob`, `grep` and `search` given no `paths=` are scoped to `ctx.cwd`, as a line's `grep` with no operand reads its directory (`src/vfs/shell/served.py:272`); it is choice 5. A verb that needs a path and is given none answers as it does today. `ctx.exec("name")` runs `<cwd>/name`; a tool is run by its full path under `/.vfs/bin`. The join is the line's own function (`vfs.shell.invocation.absolute`, `src/vfs/shell/invocation.py:404-406`), one pass over a batch, and a path the gate then refuses is the verb's `vfs.invalid` and never an exception of the context. A line run by `ctx.cli` and a thing run by `ctx.exec` start in `ctx.cwd` unless the call names another. Reason: ruling 61; run, a bare verb reads `report.md` from the root.
5. **A context names four facts of its call.** `ctx.authority` is the authority the call was judged as, which is the file system's default or the anonymous caller where the call named none. `ctx.cwd` is the `cwd` of the call, a `Path`. `ctx.env` is the `env` of the call as a mapping that cannot be changed, empty where the call gave none. `ctx.session` is the id of the session the call was made through, a `str`, or `None`. Reason: ruling 61, which names the four. A context exposes no file system object, no mount table, no policy and no registry.
6. **A context hands out no session handle, and a nested call names the session in its row.** A nested call is made on the file system with the caller's authority, inside the session's scope (`call_ids.session_scope`), so its row names the session. Whether a nested call also passes the session's guard, which turn it is filed under and whether a line it runs reads or moves the session's shell are decided by the part that lands second, in a decision of its own; until then a tool's change is not held to what the session was shown, and `ctx.cli` keeps nothing of the session's shell. Reason: a handle never ends (`src/vfs/session.py:74-113`), so a body that kept one would write after its call had ended, which decision 12 forbids; a `Session` is made from a blocking file system and blocks with no end (`src/vfs/sync_session.py:57-59`), so a `ToolContext` on an `AsyncVirtualFileSystem` has none to hand out; and the session spec's line starts with the session's variables and stores where a `cd` took it, which would move the caller's shell from inside a tool. Run, the id is bound where the body runs. It is choice 6.

### How a nested call is treated

7. **A nested call is a verb call of its own.** It passes the gate, is judged by every policy that matches it, and leaves its own row of the log, whose parent is the row of the `exec` that runs the tool. Admitting the tool admits nothing the tool does. Reason: run, this is what `dev` does for a verb called from inside `exec`; the body is run outside the set that skips the policies, and a test pins it.
8. **A nested step carries the `via` of the call that ran the tool.** A tool run by a line makes steps whose `via` is that line, and a tool run directly makes steps whose `via` is `None`. No new kind of `via` is added. If a policy is later shown which tool made a step, it is a new optional field of a step and `via` is not widened, so no policy written for 0.1.0 changes. Until then a policy cannot tell a tool's call from its caller's own when the tool was run directly; the log's parent row is written behind the call and is not shown to a policy. Reason: `Step.via` is a `Line` or `None` today, and a third kind is a change to every policy's type; the log's parent row already says which tool made a call. It is choice 2.
9. **A tool that runs a tool is bounded by the depth of `exec`, counted apart from the hops.** Each `exec` the catalogue answers adds one to the depth of `exec` for as long as it runs. The depth is a context variable of `src/vfs/deadline.py`, where the kernel, the catalogue and a line's host can each read it, and its ceiling is the file system's `hop_budget`, 16 where none is named. A call that would take the depth past it answers `vfs.budget_exhausted`, status 137. The count is given back when the call returns, so it bounds depth and never the number of tools a body runs one after another. No hop is taken, so a body's `stat`, `ls`, `tree`, `glob` and `grep`, and a line it runs with `ctx.cli`, have the hops its caller had. Reason: the source's decision 10; a tool that calls itself must end. The hop budget counts the kernels a call passes through, and a tool enters none. A hop taken from a tool was this decision's first answer, and the review of part 8 ran what it costs: a line with no hop left answers false to a test of a file that exists and names no budget, which a body's `ctx.cli` would have met. Part 8's decision 7 counts a script in the same depth.

### The two kinds

10. **A plain function's body runs in a copy of the call's context, and its verbs block on the kernel's loop.** The thread part 5 starts runs the function with `contextvars.copy_context().run`. Each verb of a `ToolContext` hands its coroutine to the loop the call is running on and waits for the answer. A plain tool that a plain body runs through its `ToolContext` runs under its caller's place of part 5's count and awaits none of its own, since the thread that called it is blocked for as long as it runs; one run through an `AsyncToolContext` awaits a place as any call does, and an `async` body holds none. So a plain tool can run a plain tool where `TOOL_WORKERS` is one, and thirty-two callers of a composing tool do not stall one another. A verb of a `ToolContext` called on that loop's own thread answers `vfs.invalid` and waits for nothing; the refusal's words are the context's own, "called on the kernel's loop thread; an async tool declares AsyncToolContext", since the blocking face's words name a facade there may not be (`sync.py:75-77`). A plain function that returns an awaitable is handed a `ToolContext`, and since its awaitable runs on the loop, every verb it calls there is refused so; such a tool is written `async`. No second loop and no second kernel is started. Reason: ruling 62 and the source's decision 10; run, a thread without the copy sees no call, and the wait from a thread returns the answer.
11. **A wait inside a `ToolContext` verb ends when the call ends.** Reason: a thread that waits on the loop past its deadline would hold a call open that part 5 has already answered.

### The end

12. **A context ends when its call ends, and an ended context does nothing.** The call ends when the body returns or raises, when the deadline of part 5 passes, and when the call is cancelled. From then every verb of the context answers `vfs.cancelled` and a verb started after the end reaches no storage. When a context ends, each nested call in flight through it is cancelled as any verb is cancelled: a change that had not reached its commit changes nothing, one that had reached it has landed whole, and a change across several mounts may have landed on some. The context cannot tell which, and its answer says so: `vfs.cancelled`, "the tool's call has ended; a change in flight may have landed". A plain function's wait is ended at once and returns that answer while the cancelled call unwinds on the loop. In an `async` function the `await` raises `CancelledError`, as any cancelled `await` does, and no verb of `AsyncToolContext` catches it; a body that catches it and calls a verb again is answered `vfs.cancelled`. The context holds every nested call in flight, one made by a task or a thread the body started included, and cancels each when it ends. Whether a context has ended is read on the loop, inside the coroutine handed over, so a verb handed over before the end and started after it reaches no storage; a hand-over to a loop that has closed answers the same and raises nothing. An ended context's answer is made by the context: it leaves no row of the log and is shown to no policy. The four facts of decision 5 still read. A task or a thread the body started holds the same context object, whichever copy of the context variables it runs in. Run by the review: a thread whose wait was ended was told so while its `write` was still running in 198 of 207 runs, and the file was there afterwards in 18, which is the tree's contract for any cancelled verb. Reason: the notes under the rulings, "the context is closed at the deadline, so nothing more reaches vfs through it". An answer and not an exception, as every verb answers.
13. **A context cannot be pickled, and it is not the session.** Ending it ends no session and closes no file system. Reason: a session's handle refuses pickling today (`session.py:112`), and a context is narrower.

### What is left out

14. **A context has no way to ask a person.** `ctx.interrupt` is added by the second part of spec 3, on this type. A context also has no `jobs`, no `resume`, and no method that registers a tool, mounts a storage or adds a policy. Reason: rulings 63, 66 and 69 belong to the job.

## Cost

Building a context is one small object for each call of a tool that declares one, and none for a tool that does not. It issues no statement. A nested call costs what the same verb costs its caller: its own rights read, its own policies and its own row. A `ToolContext` verb adds one hand-over to the loop and one wake of the thread. Nothing rides on the corpus or the catalogue. Ending a context is a flag set once, read on the loop by each later verb, and one cancel for each nested call in flight. A plain body that runs a plain tool holds one place of part 5's count for the whole tree of calls beneath it, so the count bounds the plain bodies running at the top and not their depth; the depth is bounded by decision 9's count. At 150,000 verb calls a day the nested calls are among the 150,000; the figure in AGENTS.md counts every verb call an agent's action makes.

## Left as it is

- **`AsyncSession` and `Session`.** A context hands out neither.
- **`Step.via`** and the policies' types.
- **The call log**, which already records a parent.
- **The verbs**: none gains a parameter.

## Tests

Each is written first and seen failing.

`tests/test_tools.py`:

- A context parameter at the first, a middle and the last position, under three names, is found; the schema, the manual and the options do not hold it; an object that names it is refused as an unknown key.
- One case for each refusal of decision 2, raised at installation, with both parameters named for two and the right type named for a mismatch. A module under postponed evaluation, and a context type imported under `TYPE_CHECKING` alone, which is refused as a hint that cannot be resolved.

`tests/base/test_tools.py`:

- `test_a_tool_reads_and_writes_as_its_caller`: the outcome's tool, run in `/work` by a caller who may write there (the clause on options waits on part 6 and is marked so): one read of `/work/report.md` and one write of `/work/report.md.fr`. Run by a caller who holds `contribute` at the tool and `read` at `/work`: the write is `vfs.permission_denied`, no file is changed, and the tool's own answer is what it made of that.
- `test_a_context_has_the_routed_verbs_and_cli`: every name of the set `session.py:47` holds exists on both contexts with the same parameters, less the authority; the test reads that set and fails when a verb joins it and not the contexts.
- `test_a_context_has_no_way_to_ask_or_to_configure`: neither context has `interrupt`, `jobs`, `resume`, `start_turn`, `turns`, `add_tool`, `add_mount` or `add_policy`.
- `test_a_relative_path_is_joined_to_the_directory`: one case for each row of decision 4's rule: `./x`, `../x` and an absolute path through `read`, `write`, `move`, `copy`, `ls`, `edit`, `mkedge` and `restore`; each item of `paths=` of `glob`, `grep` and `search`; the three with no `paths=` scoped to `ctx.cwd`; a pattern and a cursor left as given; `ctx.cli("pwd")` prints `ctx.cwd`; `ctx.exec` of a thing that prints its directory prints `ctx.cwd`; and a path the gate refuses is the verb's `vfs.invalid`.
- `test_a_batch_of_relative_paths_costs_what_absolute_ones_cost`, marked `slow`: a `write` of 10,000 entries with relative paths issues the statements the same batch of absolute paths issues.
- `test_the_four_facts_of_a_call`: the authority, the `cwd`, an `env` that raises on assignment, and `ctx.session` as the session's id, a `str`, through a session and `None` without one; a nested call's row holds the session's id; a call that named no authority reads the file system's default.
- A policy that counts steps is shown the `exec` step and then one step for each nested call; a policy that denies `write` denies the tool's write and lets the tool run. Each nested row's parent is the `exec`'s row.
- A tool run directly makes nested steps whose `via` is `None`. A tool run by a line makes nested steps whose `via` is the line; that case waits on part 9 and is marked so.
- `test_the_depth_of_exec_bounds_depth_and_not_count`: a tool that runs itself ends with status 137 after `hop_budget` calls, with the function entered that many times; a body that runs `hop_budget + 1` tools one after another has every one answered; and on a file system built with `hop_budget=1` the body's `stat` and `ls` answer rows and its `ctx.cli` of `[ -f ]` on a file that exists answers true.
- A plain tool: its verbs return answers; a verb called from the loop's thread is `vfs.invalid` in the context's own words; a plain function that returns an awaitable has each verb of that awaitable refused so; `current_call()` inside the body is the `exec`'s.
- `test_a_plain_tool_runs_a_plain_tool_under_one_place`: with `TOOL_WORKERS` patched to one, a plain tool that runs a plain tool through its context answers 0, with the nested function entered once.
- The end: after a return, a verb on a kept context is `vfs.cancelled`, a spy on the root storage counts zero calls, no row is added to the log and no policy is asked, and the four facts still read; a task the body started holds the same ended context; cancelling the call ends the context; ending a context leaves the session's handle and the file system serving.
- `test_a_nested_write_in_flight_at_the_end`: a nested write held at its commit by a storage the test controls, with the context ended there: the answer says a change in flight may have landed, and the count of rows shows which of the two states holds. A verb handed over before the end and scheduled after it counts zero calls on the root storage. A spawned task's call in flight is cancelled at the end.
- `test_an_async_body_is_cancelled_at_its_await`: at the deadline `await ctx.write(...)` raises `CancelledError` in the body, and a body that catches it and calls a verb again is answered `vfs.cancelled`.
- A context type inside `Annotated` is found; one inside a list or a union with a string is refused at installation; a subclass is not a context.
- `pickle.dumps` of a context raises.

`tests/test_sync.py`: a plain tool and an `async` tool, each with a context, run through the blocking face.

The gate is `scripts/ci.sh`, and `scripts/docs.sh check` for the two exported names.

## Scope

In: a new `src/vfs/tool_context.py` (the two classes); `src/vfs/tools.py` (finding and checking the parameter, and leaving it out of the model); `src/vfs/catalogue.py` (building, handing over and ending a context; the copy of the context for a thread; the nested calls in flight; the depth of `exec` and the place a nested plain call runs under); `src/vfs/deadline.py` (the context variable of the depth of `exec`); `src/vfs/base.py` (the docstring at `:315`, which says the same number bounds it); `src/vfs/__init__.py`; the documentation pages named under What the docs must say; and the tests named.

Out, and where each goes:

- `ctx.interrupt`, and the record of what a tool read and wrote before it asked: the second part of spec 3.
- What a session's guard, its turn and its shell do for a nested call: decided by whichever of this part and the session spec lands second, by decision 6.
- A context for a script or a stored program: they are handed nothing; they call verbs as a line does.
- A tool's own grant, by which it could do what its caller cannot: not built. Ruling 61 gives a tool its caller's authority alone.

## What the docs must say

- The how-to page "Give an agent a tool" gains a section on the context: declare it by type, read and write through it, relative paths, and the sentence that a tool does through its context only what its caller may do.
- `documentation/how-to/interrupt-a-job-and-ask-a-person.md` shows a tool that awaits the free function `interrupt` (`:371-391`); that step is rewritten by the second part of spec 3. The guide's step 8 hands its tool an `AsyncSession` (lines 377 and 394) and its closing section says a tool's session is `AsyncSession` (line 557); both become the context. Line 47 gains "or a call a tool made when it was run directly".
- The Python reference gains `ToolContext` and `AsyncToolContext` from their docstrings, each with the list of its verbs.
- The glossary gains "context".

## Earlier decisions this reverses

- **The host-tool spec's decision 10**, by ruling 61: the annotation `AsyncSession` or `Session`, the "restricted handle", and the handle's refusal of `jobs` and `resume`, which a context does not have at all.
- **Its decision 11's `via`**, a tool-call value on a nested step, by decision 8.
- **Ruling 65's "when it is decorated"**, narrowed to "when it is installed" by decision 2, if choice 1 stands.
- **The published guide's step 8**, where a tool awaits the free `interrupt`, by ruling 66; the rewrite is spec 3's. Its `files: AsyncSession` parameter is reversed here, by ruling 61.
- **The plan's wiring of `ctx.session` as a handle** by whichever part lands second: a context hands out an id and no handle (decision 6).

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-7-plan-review.md) ended "Not yet", with three findings ranked High, five Medium and eight Low. Each is answered in the text above, and none is left open.

- **H1, what an ended context does to a nested call in flight.** Decision 12, with the review's text: the call is cancelled as any verb is, the answer says a change may have landed, an `async` body's `await` raises, and the end is read on the loop. Four tests.
- **H2, `ctx.session` as a handle.** Decisions 5 and 6: the id and no handle; the guard, the turn and the shell are left to the part that lands second. Choice 6.
- **H3, which parameters are joined to the directory.** Decision 4, with the review's rule and the default of the three search verbs. Choice 5.
- **M1, a plain tool that runs a plain tool.** Decision 10 and Cost: the nested call runs under its caller's place. A counted test at one place.
- **M2, the surface as a class two specs add to.** Decision 3: the set of routed verbs and `cli`, with a second test of the absent names.
- **M3, the outcome's write.** The example names `path=`.
- **M4, the hop.** Decision 9: given back at the return. Its first answer took a hop from the tool; after the review of part 8 it counts the depth of `exec` on its own, so a body keeps its hops. `base.py` and its docstring are in Scope, with one test.
- **M5, five promises with no test.** Tests holds each.
- **L1 to L8.** The guide's lines (docs and Scope); a later field and not a wider `via` (decision 8); the refusal's own words and a plain function that returns an awaitable (decision 10); a context type inside another type (decision 1); the state of what is built on; the same context object (decision 12); the three sentences of the surface (decisions 3, 5 and 12); and the clause that waits on part 6.

## Not checked

- Nothing was built and no test was run.
- The review prototyped the end of a plain function's wait and counted its outcomes; the holding of nested calls in flight and the check of the end on the loop were not built.
- A nested plain call under its caller's place was not prototyped.
- The session spec was read by the review at its parts 5 and 6 on its branch and not read again for this text.
- What a spent hop costs a body's own verbs was run by the review at `hop_budget=1`, and what it costs a line by the review of part 8; the depth of `exec` was not run, since it is not built.
- The text as revised has not been reviewed again.

## Choices to confirm

1. **When a wrong context type is refused.** The side taken: when the tool is installed (decision 2). The ruling's words are "when it is decorated", which cannot be told for a module whose hints are strings.
2. **Whether a nested step says which tool made it.** The side taken: it does not; `via` stays the line or `None`, and the log's parent row names the tool (decision 8). The other side adds a second kind of `via`, which lets a policy allow a write made by one tool and refuse the same write typed by hand.
3. **What an ended context answers.** The side taken: `vfs.cancelled` from every verb (decision 12). The other side raises, which stops a body that ignores answers sooner and is unlike every other verb.
4. **Whether a context has the grant verbs.** The side taken: it has every routed verb (decision 3). The other side leaves `grant`, `revoke`, `set_posture` and the membership verbs out, so that no tool changes rights even for a caller who may.
5. **What `glob`, `grep` and `search` read through a context when given no `paths=`.** The side taken: the directory the tool was run in, as a line's `grep` with no operand does (decision 4). The other side reads the whole file system, as the bare verbs do, which makes a tool run in `/work` search everything its caller may read.
6. **What `ctx.session` is.** The side taken: the session's id (decision 6). The other side is a handle, which outlives the context and brings the session's guard and shell into a tool before the session spec has decided either.

## One line

A tool's function declares one parameter of type `ToolContext` or `AsyncToolContext` and is handed, for that one call, the verbs as its caller with paths resolved from where it was run; each verb it calls is judged and logged as a call of its own, and when the call ends the context answers nothing more.
