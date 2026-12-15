# `exec` runs a registered function for a caller who holds `contribute`, given an object

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 5 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 2, 3, 5, 6, 7 and 9 of [the umbrella](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), and from decisions 4, 5, 12, 13 and 14 of [the host-tool spec](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md) with its rulings of 2026-12-06 and the notes under "What the rulings leave". Every claim about the tree below is read on `dev` at `c279eb26`. Every result quoted from a run is from [the probe](probes/part_5_a_deadline_against_a_thread_and_an_object_against_a_signature.py), whose [output](probes/part_5_output.md) is beside it, or from [the plan's probe](probes/plan_what_dev_answers_for_exec_the_meta_root_and_a_command_word_output.md).

## The outcome wanted

A caller who holds `contribute` at a tool's path runs it, and a caller who holds less does not.

```python
run = fs.exec("/.vfs/bin/word_count", arguments={"text": "two words"}, authority=ann)
run.stdout, run.exit_code                                    # ("2\n", 0)

fs.exec("/.vfs/bin/word_count", ["--json", '{"text": "two words"}'], authority=ann)   # the same call
fs.exec("/.vfs/bin/word_count", ["--help"], authority=bob)   # the manual, at `read`; nothing runs
```

The function is called once for each call that is admitted and never for one that is refused. What it returns becomes what was printed, what it raises becomes an exit status, and a function that runs past its deadline is answered for at the deadline. Each call is one step a policy judges and one row of the call log.

## Builds on

- **[Part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**: the catalogue, a tool's compiled model and manual, the served head, and the rule that a name a caller may not list answers as an absent one.
- **[Part 3](part-3-a-storage-answers-the-rung-a-caller-holds-at-each-of-many-paths-in-one-call.md)**: `rungs_at`.
- **The verb `exec`**, on `dev`: its four faces, its argument gate, its step and its answer (`src/vfs/base.py:2440-2496`, `src/vfs/steps.py:703-724`, `src/vfs/results/execution.py:54-99`).
- **The table of statuses**, on `dev`: a refusal's exit status is read from its error's kind (`src/vfs/results/execution.py:37-45`).
- **The policies and the call log**, on `dev`: `_admit` asks the policies that match a verb (`src/vfs/base.py:2656`), and every routed verb leaves one row behind the call (`src/vfs/call_log.py:1-11`).
- **Rulings 48 to 52, 55, 56, 58, 60, 62 and 64** of 2026-12-06, in [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md).

## Terms

- **Object.** The JSON object that holds a tool's arguments, one key an argument.
- **Admitted.** A call that passed the rung, the check of its object and the policies, in that order. Only an admitted call enters the function.
- **Body.** The host's function, while it runs.
- **Tool pool.** The threads a file system runs plain functions on.
- **Deadline.** The time by which a call answers, whether or not the body has returned.

## What the code does today

- **Nothing serves `exec` at a tool's path.** Run: a default file system does not list `exec` among its capabilities, and `exec /.vfs/bin/word_count` answers `vfs.unsupported`, exit status 126, to a named caller and to the system. The docstring says so: "Nothing else runs anything in this release" (`src/vfs/base.py:2465`).
- **The gate of arguments is built.** Run: words and an object together are `vfs.invalid`, status 2, by the shape rule at `src/vfs/params.py:282-288`, and a word that holds a NUL is `vfs.invalid`. `cwd` is resolved before any storage is called (`base.py:2490-2494`).
- **A root may mask `exec`.** Run: a root built with `deny_ops=["exec"]` is accepted, and `exec` there answers `vfs.unsupported`, 126. The capability check is the first thing the gate asks (`base.py:3860-3866`).
- **A storage that serves `exec` judges its own callers, and the policies see the step.** The plan's probe: with the root's posture at `none`, a storage mounted at `/legacy` ran `exec` for a caller with no grant and for one with no name, and a policy was shown one `ExecStep` for each. Where no storage served the path the policy was shown none, since the capability gate refuses before `_admit`.
- **The rung table's row for `exec` is `read`, and nothing reads it.** `VERB_RUNGS["exec"]` is `Needs("read")` (`src/vfs/ops.py:375`). The database storage reads the table for the verbs it serves, and it does not serve `exec`.
- **A `Run` holds text.** `stdout` and `stderr` are `str`, "decoded as UTF-8 with invalid bytes replaced" (`execution.py:70-72`), and the marker of a cut `exec` gives no hint (`execution.py:191-192`).
- **A call's row holds no argument.** `LOGGED_TEXT` names no parameter of `exec` (`ops.py:433-445`), so a string parameter is recorded by its length alone.
- **A session forwards `exec` with its own authority** (`src/vfs/session.py:464-475`).
- **A deadline does not stop a thread.** Run, with a deadline of 0.05 s on work of 0.3 s: a plain function in a thread was answered for with `TimeoutError` at the deadline and had not finished; it finished later. A second call on a pool of one thread, sent while the first still ran, reached its own deadline and its function was never started. An `async` function that waits was cancelled. An `async` function that swallows its cancellation made `asyncio.wait_for` return its value late, with no error, after about 0.35 s.
- **Pydantic checks an object as JSON text.** Run on a model built from a signature, with extra keys and NaN forbidden, in strict mode: a right object was accepted and the keys given were reported apart from the defaults; an integer past 2^53 was kept exact; a missing argument, an unknown key, a string where an integer is asked, `2.0` where an integer is asked, `NaN`, a bad choice inside a nested object, text that is no JSON, an array in place of an object, and an array nested 5,000 deep were each refused, with the place of each error. A key given twice was accepted with the last value. In lax mode the string `"2"` was accepted as the integer 2. The error's own text held the refused value, and its list with `include_input=False` did not.
- **Pydantic writes most returns as JSON.** Run: an integer, a float, `True`, a dict, a list, a model, a tuple and a set were each written compact; an object of an arbitrary class raised; a NaN was written as `NaN`, which is no JSON, by `to_json`, and was refused by `to_jsonable_python` followed by `json.dumps(allow_nan=False)`.

## The problem

A registered function is host code that acts with the host's own reach: it may call an API with the host's key or write to a system no grant describes. So the question "may this caller run it" cannot be left to the function, and it cannot be `read`, which every agent that may see the manual holds. The rulings put it at `contribute` at the tool's own path, proven by the kernel, since no storage holds the tool. Three more things have to be exact before a host can rely on it. A refused call must enter no host code and must tell a caller nothing of a tool it may not see. A function that hangs must not hang its caller, and the answer must not claim the function stopped when it did not. And one call must look the same to a policy and in the log whichever way its arguments were spelled.

## Decisions

### The route

1. **`exec` of a path beneath `/.vfs/bin` of the global root is served by the catalogue.** The selection is made after the argument gate and the resolution of the path, and before the capability gate of the root mount, which declares no `exec`. Every other path is routed as today. `exec` of `/.vfs/bin` itself answers `vfs.unsupported`, status 126, with the words "is a directory". Reason: the umbrella's decision 3, "whoever serves the path runs it"; the tool is the file system's and no storage holds it.
2. **A root that masks `exec` runs no tool.** Where the root mount's `deny_ops` holds `exec`, every path beneath the head answers `vfs.unsupported`, 126, to every caller, before any rung is read. `capabilities()` holds `exec` while the catalogue holds a tool and the root does not mask it, whoever asks. Reason: the mask is the host's own switch and is accepted today; and an answer that is the same for a registered name and an absent one tells nothing.

### The proof

3. **The caller's rung at the tool's path is proven first, and a call needs `contribute`.** The kernel asks the root storage one `rungs_at` of the one path, as the caller, by part 4's decision 14; the system is asked nothing.

    | The rung | A registered name | A name not registered |
    |---|---|---|
    | `none` | `vfs.not_found`, 127 | `vfs.not_found`, 127 |
    | `list`, `read` or `add` | `vfs.permission_denied`, 126, naming `contribute` | `vfs.not_found`, 127 |
    | `contribute` or `read_write` | the call goes on | `vfs.not_found`, 127 |

    A caller with no name who holds less than `list` is answered `vfs.unauthenticated`, 126, in both columns. A failed proof answers its classified refusal. Nothing of the tool is read, checked or run before the proof: no schema error, no usage, no host code. The rung is a constant of the catalogue, `TOOL_CALL_RUNG`; the row of `VERB_RUNGS` stays `read`, which is what a stored file needs in part 8. Reason: rulings 52, 58 and 64. A caller who may list the directory can already see which names exist, so the two columns differ only from `list` up.
4. **`--help` as the only word prints the manual at `read` and runs nothing.** The answer is the manual on standard output with status 0. Below `read` it answers as decision 3's table does, with `read` in the place of `contribute`. It is a call of `exec` like any other: one step for the policies and one row of the log. Reason: the umbrella's decision 6. A policy that refuses every `exec` of a tool refuses its `--help` too, and the manual stays readable by `read`.

### The object

5. **A call brings its arguments as one object, in one of three spellings.** `arguments={...}`; the two words `--json` and the object as JSON text; or no word and no object, which is the empty object. Any other word is bound by part 6, and until part 6 lands it answers `vfs.invalid`, status 2, saying that the tool takes `--json`. Connected input, any `stdin` that is not `None`, answers `vfs.invalid`, status 2, until part 6 binds it; input not connected is never refused. Reason: ruling 51, and the obligations a server of `exec` holds (`src/vfs/storage/protocol.py:580-588`).
6. **The object is checked as JSON text, strictly, by the tool's model, and both spellings take the same path.** An object given as `arguments` is written as JSON with `allow_nan=False`; a value JSON cannot hold is `vfs.invalid`. The text, from either spelling, is checked by the model part 4 compiled, in strict mode, with extra keys and NaN refused. So a string is not an integer, a number with a fraction part is not an integer, and an integer of any size is kept exact. A key given twice keeps its last value, as JSON parsers do. Nesting past what the parser takes is refused by the parser. Reason: the published schema says what a caller may send, and a looser check would accept calls the schema refuses; one path for both spellings is what makes them the same call. Strictness is choice 1.
7. **A refused object is `vfs.invalid`, status 2, and names the place and never the value.** Standard error holds one line for each error: the tool's name, the argument's path such as `target.region`, and the kind of the error in words. The value that was refused is never printed and never logged. Reason: run, Pydantic's own text holds the value, and a value may be a secret; the list without inputs does not.
8. **The text of the object is bounded by `TOOL_INPUT_BYTES`.** It is the machine's default for `memory_bytes`, 67,108,864, read from `SHELL_BUDGETS`. A longer text is `vfs.budget_exhausted`, status 137, before it is parsed. Reason: a line may hold that much, and a direct call is given the same.
9. **A validator the host wrote runs once, here, after the rung and before the policies.** A function in `Annotated[..., AfterValidator(...)]` is host code and is entered for a caller who holds `contribute`. The guide says to keep it free of effects. Reason: Pydantic checks the schema and runs validators in one pass; the source's two passes needed a second validator, which ruling 68 removed with its dependency.
10. **The function is handed the checked values of the keys that were given, and its own defaults for the rest.** Reason: a default is the function's, and a model's copy of it would make a mutable default a different object.

### The judgement and the record

11. **An admitted call is one `ExecStep`, and both spellings show a policy the same step.** The policies are asked after the object is checked and before the body is entered. The step holds `path`, the object in `arguments` as a detached copy, and `args` empty, whichever spelling was used; `--help` is shown as the word it is. A denial is `vfs.permission_denied.policy`, status 126, and the system is asked no policy, as for every verb. Reason: the umbrella's decision 7, "the policy is handed the parsed object"; a policy that had to parse `--json` itself would be a second parser.
12. **Each call leaves one row of the call log, by the wrapper `exec` has today.** The row holds the caller, the path, the outcome and the time taken. Its parent is the line's row when a line made the call, and its session is the session's when a session made it (`src/vfs/call_ids.py:83-89`). It holds no argument and no input. Reason: the log is built; nothing is added to it.
13. **A call sent twice runs twice.** `exec` takes no request key. Reason: ruling 56.
14. **A call through a session is the same call with the session's authority.** `session.exec` forwards as it does today. Reason: the session's guard and its own policies are the session spec's.

### The run

15. **An `async` function is awaited on the kernel's loop, and a plain function runs on the tool pool.** A plain function that returns an awaitable has it awaited on the loop. Reason: ruling 62; and run, `inspect.isawaitable` tells the last case.
16. **The tool pool is 32 threads for each file system.** `TOOL_WORKERS` is 32. The pool is made at the first plain call and shut down at `close()` without waiting for a body. A call that finds every thread busy waits inside its own deadline; when the deadline passes first, its function is never started. Reason: a plain tool mostly waits on a network or on the verbs, so the pool is sized for waiting and not for cores; the number is a starting point that a counted measurement replaces. It is choice 4.
17. **A tool has a deadline, and the call answers at it.** `@tool(deadline=seconds)` takes a positive finite number, and anything else is `ValueError` when the tool is decorated. With none, the deadline is the file system's own ceiling for a line, `shell_deadline_ms`, 30 seconds unless the host set it. A call made by a line is also inside the line's deadline, which the line enforces itself. At the deadline the answer is `vfs.timeout`, status 124, and its message says the tool may still be running. Reason: the umbrella's decision 9. The source took the smaller of the tool's deadline and `WALL_TIME_BUDGET`, 10 seconds, which is the wall of one stage of a read and would end a tool that calls a slow service; it is choice 3.
18. **A deadline that fired is a timeout, whatever the body does next.** For an `async` function the task is cancelled and is not waited for; for a plain function the thread runs on and holds its place in the pool until it returns. A value returned or an exception raised after the deadline is dropped and logged at `DEBUG`. Reason: run, a body that swallows its cancellation returns late with no error, and a thread cannot be stopped; an answer that waited for either would hang its caller, and one that took the late value would report a success past the deadline.
19. **A caller that cancels its call cancels the task.** `CancelledError` leaves `exec` as it leaves any verb. A plain function's thread runs on. Reason: cancellation is the caller's control and is not turned into an answer.

### The answer

20. **One conversion turns what the function returns into what was printed.**

    | The return | Standard output | Status |
    |---|---|---|
    | `None` | nothing | 0 |
    | a `str` | its UTF-8 bytes, with no newline added | 0 |
    | `bytes`, a `bytearray` or a `memoryview` | the bytes | 0 |
    | a `Run` | the `Run` is the answer: its streams and its status | its own |
    | any other answer of a verb | its text, as `to_str()` gives it; where it failed, the text goes to standard error and its errors are carried | 0, or the status of its first error |
    | anything else | one line of compact JSON and a newline | 0 |

    JSON is written by Pydantic's conversion to plain values and then `json.dumps` with `allow_nan=False`, compact, with no escaping of non-ASCII. A return that cannot be written is a failure by decision 22. Inside the kernel the two streams stay bytes, so a line can redirect them exactly; the `Run` a direct caller gets holds them as text, decoded as a `Run` decodes today. Reason: the source's decision 12, moved from observations, which no answer holds now, to the two streams. The `mime_type=` keyword has no reader and is not carried. A `bytes` return that is no text reaches a direct caller with its bad bytes replaced; it is exact through a line's redirect and through a file the tool writes. That is choice 5.
21. **The two streams together are bounded by `TOOL_OUTPUT_BYTES`.** It is the machine's default for `output_bytes`, 16,777,216. A return past it answers `vfs.budget_exhausted`, status 137, and no part of the output. Reason: it is what a line may print, and a tool with more to give writes a file.
22. **A failure of the tool is an exit status and not an error of the call.** `ToolError` is exported from `vfs`. `raise ToolError("no such target")` answers status 1 with the message and a newline on standard error. Any other `Exception`, and a return that cannot be written, answers status 1 with `<name>: tool failed` on standard error, and the exception is logged with its traceback on the logger `vfs.tools`, without the arguments. Both answers have `success` true and no error fact, as a program that exits 1 does. An exception that is no `Exception` is not caught. Reason: the source's decision 13 and the notes under its rulings; a host's traceback is not shown to an agent.
23. **`exec` saves nothing.** The `Run` holds the streams whole, inside the budget. Cutting them to what a reply holds is the renderer's, as for every `Run`, and saving the cut part in a session's folder is the session spec's rule for a line's output, applied to this `Run` by whichever of the two lands second. With no session nothing is saved and the marker says so. Reason: ruling 60.

### The statuses

24. **The statuses are the shell's, and each has one cause here.**

    | Status | When |
    |---|---|
    | 0 | the function returned |
    | 1 | the function raised, or its return could not be written |
    | 2 | the words or the object were refused: `vfs.invalid` |
    | 124 | the deadline passed: `vfs.timeout` |
    | 126 | found and not run: a rung below what is needed, a policy's denial, a masked `exec`, a caller with no name |
    | 127 | no such name, or one the caller may not list: `vfs.not_found` |
    | 137 | the object or the output passed its budget: `vfs.budget_exhausted` |

## Cost

The multiplier is the verb call. No public figure gives the share of the 150,000 a day that are `exec`.

| What | Cost for each call |
|---|---|
| The lookup | one dictionary probe |
| The proof | one `rungs_at` of one path: for a named caller the reads of one resolution and one posture read of four keys; none for the system |
| The check | one pass of the parser and the model over the object's text, linear in its bytes |
| The policies | those that match `exec`, as for any verb |
| The row | one record buffered behind the call; no statement before the call returns |
| The body | the host's own |

If every one of the 150,000 calls were a tool call, the day would add 150,000 posture reads of four keys and no visit of the corpus. No statement grows with the catalogue. No transaction is open and no lock is held while a body runs, so no read waits on a tool. One thing is shared: the 32 threads. Thirty-two plain functions that have each passed their deadline and not returned stop every plain tool of that file system until one returns, and each waiting call then answers `vfs.timeout` at its own deadline. `async` tools, every other verb and every other file system are not touched. This is named and not hidden; a host that calls services that hang writes those tools `async`.

## Left as it is

- **The signature of `exec`**, its argument gate and its `Run`.
- **`VERB_RUNGS`.**
- **A storage that declares `exec`** is called as today and judges its own callers.
- **The call log and the policy machinery.**
- **The rung of a manual**, which is part 4's.

## Tests

Each is written first and seen failing. Counts and states, never clocks: a deadline is driven by an event the test sets, and by a clock the test holds.

`tests/base/test_tools.py`:

- The table of decision 3, one case a cell: a spy on the function counts one entry for an admitted call and zero for every refusal, and a spy on a host validator counts zero below `contribute`.
- The leak test: two file systems that differ by one tool the caller cannot list. `exec` with no word, with `--help`, with a wrong object and with a right one answers with equal kinds, statuses, streams and counts of statements in both.
- A caller with no name beneath a posture of `none`: `vfs.unauthenticated`, 126, for a registered name and an absent one.
- A root built with `deny_ops=["exec"]`: `vfs.unsupported` for every caller and every name, zero rights reads, and `capabilities()` without `exec`. With no mask and one tool, `capabilities()` holds `exec`; with no tool it does not.
- `--help` at `read` prints the manual byte for byte, runs nothing, and is one `ExecStep`; at `list` it is `vfs.permission_denied`.
- `arguments={...}` and `--json` of the same object: equal answers, and a policy is shown equal steps, with `args` empty. A policy that denies answers `vfs.permission_denied.policy` and the function is not entered. The system is asked no policy.
- One case for each refusal the probe lists under strict mode, each with status 2, the place named, and a marker value absent from the streams, the errors and the log.
- An object one byte past `TOOL_INPUT_BYTES` is 137 and the parser is not called. Any other word, and connected input, are `vfs.invalid` until part 6.
- The function is handed only the keys given: a function with a mutable default sees its own object.
- The table of decision 20, one case a row, with exact bytes; a model, a tuple and a set as JSON; a NaN and an arbitrary object as a failure.
- An output one byte past `TOOL_OUTPUT_BYTES` is 137 with empty streams.
- `ToolError` is status 1 with its message; another exception is status 1 with `<name>: tool failed`, one log record on `vfs.tools` that holds the traceback and not a marker placed in the arguments; `KeyboardInterrupt` is not caught.
- The deadline, on a held clock: a plain function that waits on an event is answered 124 while it still waits, and its late return changes nothing; an `async` function that swallows its cancellation is answered 124 at the deadline; a pool of one thread whose thread is held answers the next call 124 without starting its function. `@tool(deadline=0)` and `deadline=float("inf")` raise `ValueError`.
- A cancelled call raises `CancelledError` and cancels the tool's task.
- One call leaves one row of the log, with its parent unset for a direct call and the session's id for a call through a session; the row holds no value of the object.
- A call sent twice enters the function twice.

`tests/test_sync.py`: the blocking face answers as the `async` one for an admitted call, a refusal and a timeout.

The gate is `scripts/ci.sh`, and `scripts/docs.sh check` because the docstring of `exec` and one exported name change.

## Scope

In: `src/vfs/tools.py` (`ToolError`, the `deadline=` keyword); `src/vfs/catalogue.py` (the proof, the check, the run, the conversion, the pool); `src/vfs/base.py` (the selection of the head in `exec`, `capabilities()`, the pool's shutdown in `close()`, the docstring of `exec`) and the same docstring on the other three faces; `src/vfs/__init__.py`; and the tests named.

Out, and where each goes:

- Words other than `--json` and `--help`, `--json -`, connected input and `@path`: part 6.
- The context a function is handed, and the closing of it at a deadline: part 7.
- A stored file: part 8. A line that finds a tool by name, and the exact bytes of a redirect: part 9.
- `exec` in the list at `/mcp/verbs`, and the refusal of `serve` to start: part 10.
- `approval=True`, a tool that asks, and the identity of a waiting call: the second part of spec 3. The seam is fixed here: approval is asked after the policies of decision 11 and before the body.
- Saving cut output: the session spec's part 4.
- A request key for `exec`: after 0.1.0, by ruling 56.

## What the docs must say

- The docstring of `exec` on the four faces: the sentence "Nothing else runs anything in this release" becomes what runs a tool, at which rung, and that a tool's failure is an exit status.
- The how-to page part 4 adds, "Give an agent a tool": call a tool with an object, read a refusal's status, raise `ToolError`, set a deadline, and write a tool that may hang as `async`.
- `documentation/reference/access-levels.md`: `contribute` at a tool's path admits its call, `read` its manual; a caller who may write everywhere may call every tool.
- `documentation/how-to/take-vfs-to-production.md`: close `/.vfs/bin` with a posture before agents are given tools, since a tool's rights follow the tree.

## Earlier decisions this reverses

- **The host-tool spec's decision 4**: `run` as the door and `arguments` as its one shape, by rulings 49 and 51.
- **Its decision 5**: a call admitted at `read`, by ruling 52; the batch-rights and catalogue-capability wording, which parts 3 and 4 replace; and the two passes of validation, by decision 9.
- **Its decision 12**: observations, a returned `Result` and `mime_type=`, by decision 20.
- **Its decision 13's deadline**, the smaller of the tool's and `WALL_TIME_BUDGET`, by decision 17.
- **Its decision 14** as one decision: the budgets are kept with their sources named, and the catalogue's caps were dropped in part 4.
- **The catalogue-posture spec's line "`read` admits its call"**, by ruling 52.
- **The plan's row for this part**, in one place: it said this part changes the row of `VERB_RUNGS`. The row stays, by decision 3.

## Not checked

- Nothing was built and no test was run.
- That strict mode still lets a `bytes` argument be read from base64 text, and what it does to a validator in `Annotated`, was not run.
- The call that answers at the deadline without waiting for a cancelled task (decision 18) was not prototyped; the probe ran `asyncio.wait_for`, which waits.
- The pool's size is not measured.
- What the row of the log holds for `exec` was read in `src/vfs/call_log.py` and `src/vfs/ops.py` and not run.
- How `_admit` builds the step from the call's arguments was read as far as `base.py:2656-2716`; that it accepts an object the catalogue substituted was not run.
- Whether `to_str()` of every verb's answer is the text a tool's author expects on standard output was not run.
- No spec review was run on this part.

## Choices to confirm

1. **Whether an object is checked strictly.** The side taken: it is, so `"2"` is not the integer 2 (decision 6). The other side accepts what Pydantic's lax mode accepts, which is kinder to a model that quotes a number and makes the published schema say less than the check.
2. **Whether `--help` is a step the policies judge.** The side taken: it is (decision 4).
3. **A tool's default deadline.** The side taken: the file system's ceiling for a line, 30 seconds by default, and a host may set a tool's own longer or shorter (decision 17). The other side is the source's 10 seconds as a ceiling no tool passes.
4. **The size of the tool pool.** The side taken: 32 threads a file system, to be replaced by a measurement (decision 16).
5. **What a direct caller gets for a `bytes` return that is no text.** The side taken: the text of a `Run`, with bad bytes replaced; exact bytes are a line's redirect or a file the tool writes (decision 20). The other side adds a bytes field to `Run`, which every reader of a `Run` then has to know.
6. **What an agent sees when a tool raises an exception that is no `ToolError`.** The side taken: `<name>: tool failed`, and the traceback in the host's log (decision 22).
7. **Whether a tool may return a `Run`.** The side taken: it may, and that is how a tool sets a status other than 0 and 1 (decision 20).

## One line

`exec` of `/.vfs/bin/<name>` proves `contribute` at that path, checks the caller's object strictly against the function's own signature, asks the policies once, and then runs the function under a deadline, turning its return into what was printed and its failure into an exit status, with nothing of the tool shown or run for a caller who was refused.
