# `exec` runs a registered function for a caller who holds `contribute`, given an object

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It was reviewed that day, "Not yet" ([the review](plan-reviews/part-5-plan-review.md)); this text answered every finding of that review. It was reviewed a second time that day, "Not yet" ([the second review](plan-reviews/part-5-plan-review-2.md)), and this text answers every finding of the second, as the section "Answers to the second review of 2026-12-15" names. It has not been reviewed a third time, and nothing is built. It is part 5 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 2, 3, 5, 6, 7 and 9 of [the umbrella](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), and from decisions 4, 5, 12, 13 and 14 of [the host-tool spec](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md) with its rulings of 2026-12-06 and the notes under "What the rulings leave". Every claim about the tree below is read on `dev` at `c279eb26`. Every result quoted from a run is from [the probe](probes/part_5_a_deadline_against_a_thread_and_an_object_against_a_signature.py), whose [output](probes/part_5_output.md) is beside it, or from [the plan's probe](probes/plan_what_dev_answers_for_exec_the_meta_root_and_a_command_word_output.md).

## The outcome wanted

A caller who holds `contribute` at a tool's path runs it, and a caller who holds less does not.

```python
run = fs.exec("/bin/word_count", arguments={"text": "two words"}, authority=ann)
run.stdout, run.exit_code                                    # ("2\n", 0)

fs.exec("/bin/word_count", ["--json", '{"text": "two words"}'], authority=ann)   # the same call
fs.exec("/bin/word_count", ["--help"], authority=bob)   # the manual, at `read`; nothing runs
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
- **Place.** One of the `TOOL_WORKERS` plain bodies a file system runs at once. A call holds one from before its thread starts until the thread ends, and a large check or conversion holds one while it runs.
- **Deadline.** The time by which a call answers, whether or not the body has returned.

## What the code does today

- **Nothing serves `exec` at a tool's path.** Run: a default file system does not list `exec` among its capabilities, and `exec /.vfs/bin/word_count`, the address a tool had when the probe was run, answers `vfs.unsupported`, exit status 126, to a named caller and to the system. The docstring says so: "Nothing else runs anything in this release" (`src/vfs/base.py:2465`).
- **The gate of arguments is built.** Run: words and an object together are `vfs.invalid`, status 2, by the shape rule at `src/vfs/params.py:282-288`, and a word that holds a NUL is `vfs.invalid`. `cwd` is resolved before any storage is called (`base.py:2490-2494`).
- **A root may mask `exec`.** Run: a root built with `deny_ops=["exec"]` is accepted, and `exec` there answers `vfs.unsupported`, 126. The capability check is the first thing the gate asks (`base.py:3860-3866`).
- **A storage that serves `exec` judges its own callers, and the policies see the step.** The plan's probe: with the root's posture at `none`, a storage mounted at `/legacy` ran `exec` for a caller with no grant and for one with no name, and a policy was shown one `ExecStep` for each. Where no storage served the path the policy was shown none, since the capability gate refuses before `_admit`.
- **The rung table's row for `exec` is `read`, and nothing reads it.** `VERB_RUNGS["exec"]` is `Needs("read")` (`src/vfs/ops.py:375`). The database storage reads the table for the verbs it serves, and it does not serve `exec`.
- **A `Run` holds text.** `stdout` and `stderr` are `str`, "decoded as UTF-8 with invalid bytes replaced" (`execution.py:70-72`), and the marker of a cut `exec` gives no hint (`execution.py:191-192`).
- **A call's row holds the object.** Run by the review on `dev`: `exec(path, arguments={"token": ...})` left a row whose `arguments` column holds the object, one level of collection deep, and the `--json` spelling left a row that holds the words, the JSON text among them; `stdin` and the values of `env` were written as sizes. That is decision 4 of [the call log's part 7](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/part-7-a-row-holds-what-its-call-was-asked-and-what-it-printed-and-never-a-body.md), "A tool's arguments are kept as given", ruled on 2026-12-12 and built (`src/vfs/call_log.py:1078-1112`, `:1200-1201`). The row also keeps the head of each stream and the error's message (`call_log.py:644-651`). `LOGGED_TEXT` governs parameters of kind `str` alone (`ops.py:433-445`), and `exec` has none.
- **One lint holds the threads and the deadlines.** `tests/lint/test_code_shape.py:658-675`: `ThreadPoolExecutor(` may stand in `src/vfs/offload.py` alone, `to_thread` and `run_in_executor` in `src/vfs/embedding/provider.py` alone, and the text `deadline: float` nowhere in `src/vfs`. The docstring of `offload.py` lists "the tree's deliberate threads, and there are no others" (`:44-55`), and a forked child forgets each pool (`:359-373`).
- **A caller with no name is `unauthenticated` at any rung it lacks.** Read by the review: an anonymous call that needs a rung and is given less by the posture rows is `vfs.unauthenticated` (`src/vfs/storage/backends/database/rights.py:401-411`).
- **`SystemExit` from a served `exec` ends the blocking face.** Run by the review with a storage double whose `exec` raises `SystemExit(2)`: the call raised it to its caller, and the next verb on the blocking face raised `RuntimeError: Event loop is closed`. The blocking face's `close()` did not return within 3 seconds while a task swallowed its cancellation (`src/vfs/sync.py:948-951`).
- **A queue of an executor keeps a cancelled call.** Run by the review: with one thread held, 1,000 submitted calls were each cancelled and all stayed in the executor's queue.
- **A session forwards `exec` with its own authority** (`src/vfs/session.py:464-475`).
- **A deadline does not stop a thread.** Run, with a deadline of 0.05 s on work of 0.3 s: a plain function in a thread was answered for with `TimeoutError` at the deadline and had not finished; it finished later. A second call on a pool of one thread, sent while the first still ran, reached its own deadline and its function was never started. An `async` function that waits was cancelled. An `async` function that swallows its cancellation made `asyncio.wait_for` return its value late, with no error, after about 0.35 s.
- **Pydantic checks an object as JSON text.** Run on a model built from a signature, with extra keys and NaN forbidden, in strict mode: a right object was accepted and the keys given were reported apart from the defaults; an integer past 2^53 was kept exact; a missing argument, an unknown key, a string where an integer is asked, `2.0` where an integer is asked, `NaN`, a bad choice inside a nested object, text that is no JSON, an array in place of an object, and an array nested 5,000 deep were each refused, with the place of each error. A key given twice was accepted with the last value. In lax mode the string `"2"` was accepted as the integer 2. The error's own text held the refused value, and its list with `include_input=False` did not.
- **Pydantic writes most returns as JSON.** Run: an integer, a float, `True`, a dict, a list, a model, a tuple and a set were each written compact; an object of an arbitrary class raised; a NaN was written as `NaN`, which is no JSON, by `to_json`, and was refused by `to_jsonable_python` followed by `json.dumps(allow_nan=False)`.

## The problem

A registered function is host code that acts with the host's own reach: it may call an API with the host's key or write to a system no grant describes. So the question "may this caller run it" cannot be left to the function, and it cannot be `read`, which every agent that may see the manual holds. The rulings put it at `contribute` at the tool's own path, proven by the kernel, since no storage holds the tool. Three more things have to be exact before a host can rely on it. A refused call must enter no host code and must tell a caller nothing of a tool it may not see. A function that hangs must not hang its caller, and the answer must not claim the function stopped when it did not. And one call must look the same to a policy whichever way its arguments were spelled.

## Decisions

### The route

1. **`exec` of a path beneath `/bin` of the global root is served by the catalogue.** The selection is made after the argument gate and the resolution of the path, and before the capability gate of the root mount, which declares no `exec`. Every other path is routed as today. `exec` of `/bin` itself answers `vfs.unsupported`, status 126, with the words "is a directory", before the rung is read, since the head is shown to every caller. A closed file system answers its closed refusal before anything else. `cwd` and `env` are accepted and reach nothing until part 7. Reason: the umbrella's decision 3, "whoever serves the path runs it"; the tool is the file system's and no storage holds it.
2. **A root that masks `exec` runs no tool.** Where the root mount's `deny_ops` holds `exec`, every path beneath the head answers `vfs.unsupported`, 126, to every caller, before any rung is read. `capabilities()` holds `exec` while the catalogue holds a tool and the root does not mask it, whoever asks. `capabilities()` takes no caller, so it tells every caller whether at least one tool is registered and tells nothing of which; part 4's rule of no trace covers names, not this bit. The verbs endpoint lists what the capabilities hold (`src/vfs/mcp/serve.py:711`), so a served file system with a registered tool lists and serves `exec` from this part's landing, and the call is judged by decision 3 as any call; part 10 adds the names to the refusal of `serve` and the tests of the list. Reason: the mask is the host's own switch and is accepted today; and an answer that is the same for a registered name and an absent one tells nothing.

### The proof

3. **The caller's rung at the tool's path is proven first, and a call needs `contribute`.** The kernel asks the root storage one `rungs_at` of the one path, as the caller, by part 4's decision 14; the system is asked nothing.

    | The rung | A registered name | A name not registered |
    |---|---|---|
    | `none` | `vfs.not_found`, 127 | `vfs.not_found`, 127 |
    | `list`, `read` or `add` | `vfs.permission_denied`, 126, naming `contribute` | `vfs.not_found`, 127 |
    | `contribute` or `read_write` | the call goes on | `vfs.not_found`, 127 |

    A caller with no name who holds less than `contribute` is answered `vfs.unauthenticated`, 126, in both columns and at every rung, as the tree answers an anonymous call that lacks a rung; the table's rows are a named caller's. A failed proof answers its classified refusal. A call of a tool made while a policy of this file system is consulted is refused `vfs.invalid` for a caller other than the system before the rung is read and before any host code is entered; the system's is admitted with no policy asked. The refusal of another word, of connected input and of a text past `TOOL_INPUT_BYTES` each come after the proof, so a caller below `contribute` is answered by this table whatever it sent. Nothing of the tool is read, checked or run before the proof: no schema error, no usage, no host code. The rung is a constant of the catalogue, `TOOL_CALL_RUNG`; the row of `VERB_RUNGS` stays `read`, which is what a stored file needs in part 8. Reason: rulings 52, 58 and 64. A caller who may list the directory can already see which names exist, so the two columns differ only from `list` up.
4. **`--help` as the only word prints the manual at `read` and runs nothing.** The answer is the manual on standard output with status 0. Below `read` it answers as decision 3's table does, with `read` in the place of `contribute`. It is a call of `exec` like any other: one step for the policies and one row of the log. Reason: the umbrella's decision 6. A policy that refuses every `exec` of a tool refuses its `--help` too, and the manual stays readable by `read`.

### The object

5. **A call brings its arguments as one object, in one of three spellings.** `arguments={...}`; the two words `--json` and the object as JSON text; or no word and no object, which is the empty object. Any other word is bound by part 6, and until part 6 lands it answers `vfs.invalid`, status 2, saying that the tool takes `--json`. Connected input, any `stdin` that is not `None`, answers `vfs.invalid`, status 2, until part 6 binds it; input not connected is never refused. Reason: ruling 51, and the obligations a server of `exec` holds (`src/vfs/storage/protocol.py:580-588`).
6. **The object is checked as JSON text, strictly, by the tool's model, and both spellings take the same path.** An object given as `arguments` is written as JSON with `allow_nan=False`. `arguments=` holds what JSON holds, and a `bytes` argument is sent as base64 text in both spellings. The kernel walks `arguments=` once before it is written, and refuses, each as `vfs.invalid`, status 2, with the argument's path as decision 7 writes it: a key that is no `str`; a value that is no `dict`, `list`, `str`, `int`, `float`, `bool` or `None`; a float that is not finite; and an object met a second time on its own path. Run by the second review: `json.dumps` names no place in what it refuses, and writes an integer key as a string where the kernel must refuse it. The text, from either spelling, is checked by the model part 4 compiled, in strict mode, with extra keys and NaN refused. So a string is not an integer, and an integer of any size is kept exact. A number written with a decimal point is refused where an integer is asked, `2.0` included, which is stricter than the published schema; an integer is accepted where a float is asked. A small object is checked on the kernel's loop, and a large one on a thread admitted by decision 16's count, since a validator is host code and cannot go to the process pool. For `--json` the measure is the text's bytes: fewer than `TOOL_CHECK_OFFLOAD_BYTES`, 262,144, is small. For `arguments=` the measure is the walk's own count, since the size of an object is not known until it is written: the walk counts the values it meets and the characters of their strings, and at the first of `TOOL_CHECK_OFFLOAD_VALUES`, 4,096, and `TOOL_CHECK_OFFLOAD_BYTES` it stops on the loop, and the walk, the writing and the check then run whole on the admitted thread. The loop's share of any object is so bounded by the two numbers, at about a millisecond by the rates the two reviews measured: 46 MiB parsed and checked in about 0.19 s, and 47 MiB written in 0.17 s and read back in 0.56 s. A call whose deadline passes while it awaits the check's place answers `vfs.timeout`, 124, with its object unparsed and no validator entered, and holds nothing after it answers. One whose deadline passes while the check runs answers the same, and the check's thread holds its place until it ends. The budget of decision 8 is read from the text on the thread that wrote it. A key given twice keeps its last value, as JSON parsers do. Nesting past what the parser takes is refused by the parser. Reason: the published schema says what a caller may send, and a looser check would accept calls the schema refuses; one path for both spellings is what makes them the same call. Strictness is choice 1.
7. **A refused object is `vfs.invalid`, status 2, and names the place and never the value.** Standard error holds one line for each error: the tool's name, the argument's path such as `target.region`, and Pydantic's `type` string as it stands, such as `missing`, `int_type`, `extra_forbidden` or `value_error`. Two fields of each error are read, `loc` and `type`; `msg`, `ctx` and `input` are never read. The value that was refused is never printed and never written to the logger `vfs.tools`. Reason: run, Pydantic's own text holds the value, and a value may be a secret; run by the review, a validator's own message holds it in `msg` and `ctx` even with inputs left out. The call log is another matter and is decision 12's.
8. **The text of the object is bounded by `TOOL_INPUT_BYTES`.** It is the machine's default for `memory_bytes`, 67,108,864, read from `SHELL_BUDGETS`. A longer text is `vfs.budget_exhausted`, status 137, before it is parsed. Reason: a line may hold that much, and a direct call is given the same.
9. **A validator the host wrote runs once, here, after the rung and before the policies.** A function in `Annotated[..., AfterValidator(...)]` is host code and is entered for a caller who holds `contribute`. The guide says that a validator runs before a policy or an approval is asked, for every caller who holds `contribute`, and that it must have no effect and must not block. Reason: Pydantic checks the schema and runs validators in one pass; the source's two passes needed a second validator, which ruling 68 removed with its dependency.
10. **The function is handed the checked values of the keys that were given, and its own defaults for the rest.** Reason: a default is the function's, and a model's copy of it would make a mutable default a different object.

### The judgement and the record

11. **An admitted call is one `ExecStep`, and both spellings show a policy the same step.** The policies are asked after the object is checked and before the body is entered. The step holds `path`, the object in `arguments`, and `args` empty, whichever spelling was used. The step's `arguments` is `json.loads` of the checked text, made for the step and handed to nothing else. It is made on the thread that ran the check, so for a large object it is made off the loop, and only for a call some policy matches; the function is handed the model's own values, so a policy that changes what it was shown changes nothing the function sees; `--help` is shown as the word it is. A denial is `vfs.permission_denied.policy`, status 126, and the system is asked no policy, as for every verb. Reason: the umbrella's decision 7, "the policy is handed the parsed object"; a policy that had to parse `--json` itself would be a second parser.
12. **Each call leaves one row of the call log, by the wrapper `exec` has today.** The row holds the caller, the path, the outcome and the time taken. Its parent is the line's row when a line made the call, and its session is the session's when a session made it (`src/vfs/call_ids.py:83-89`). The row holds what the call log keeps for `exec` today, by the ruling of 2026-12-12: the object as given, one level of collection deep, for `arguments=`; the words, the JSON text among them, for `--json`; the first 8,192 characters of each stream; and no input and no value of the environment. A value sent to a tool, a refused one included, is therefore stored for the log's lifetime, and the two spellings differ in the row. This part changes nothing of the log. Reason: the log is built and its rule for a tool's arguments is ruled; a row that hid the object would reverse that ruling, and is choice 8.
13. **A call sent twice runs twice.** `exec` takes no request key. Reason: ruling 56.
14. **A call through a session is the same call with the session's authority.** `session.exec` forwards as it does today. Reason: the session's guard and its own policies are the session spec's.

### The run

15. **An `async` function is awaited on the kernel's loop, and a plain function runs on a thread of its own.** The thread and its place are decision 16's. A plain function that returns an awaitable has it awaited on the loop. Reason: ruling 62; and run, `inspect.isawaitable` tells the last case.
16. **A plain function runs on a thread of its own, admitted by a count of 32 places for each file system.** `TOOL_WORKERS` is 32. The count is an object of `src/vfs/offload.py`, one for each file system, guarded by a lock of its own and bound to no loop: a waiter is a future of its own loop, woken through that loop, and a waiter whose loop has closed is passed over. A call awaits a place inside its deadline and a thread is started only once it holds one; the place is given back when the thread ends, not when the call answers. A call whose deadline passes while it waits was never handed to a thread, and holds nothing after it answers. There is no pool and no queue: the thread is a daemon, started for the one call by a function of `src/vfs/offload.py`, which hands the result to the loop, and the inventory of deliberate threads in that module's docstring gains its line. The thread gives its place back itself when it ends, whether or not its loop still runs: a result handed to a loop that has closed is dropped with no record above `DEBUG` and no exception left on the thread. The module's hook for a forked child (`src/vfs/offload.py:359-373`) makes every count whole in the child, where no thread of the parent runs. So `close()` waits for no plain body and has nothing to shut down, a body that never returns does not hold the process open, a file system used from one loop after another loses no place, and a forked child starts with a whole count and no thread. Run by the second review on a prototype whose count was held on one loop: a thread that ended after its loop closed raised `RuntimeError` and kept its place, and a child forked with a place held began one place short. Reason: a plain tool mostly waits on a network or on the verbs, so the count is sized for waiting and not for cores; the number is a starting point that a counted measurement replaces. Run by the review, an executor's own queue keeps every cancelled call, each holding its checked object, until a thread returns; a count on the loop has no queue to grow. It is choice 4.
17. **A tool has a deadline, and the call answers at it.** `@tool(deadline=seconds)` takes a positive finite number, and anything else, a `bool` included, is `ValueError` when the tool is decorated. The keyword is annotated `float | None` in `src/vfs/tools.py`, and the lint that holds the text `deadline: float` out of `src/vfs` excepts that one file, where the number is a host's and is never read against a clock. The deadline is made at the first wait a call makes for a place. That is before the check, where the check is handed to an admitted thread by decision 6; otherwise it is when the policies have admitted the call, before the body's place is awaited and before the body is entered. The proof is under no deadline of the tool's, as the gates of any verb are under none; the check and the policies of a call whose check was handed to a thread are inside it. No wait for a place is so under no deadline. The catalogue reads the number from the descriptor and holds no field of its own annotated as a float: it makes a `Deadline` of `src/vfs/deadline.py` from it. With none, the deadline is the file system's own ceiling for a line, `shell_deadline_ms`, 30 seconds unless the host set it. A call made by a line is also inside the line's deadline, which the line enforces itself. At the deadline the answer is `vfs.timeout`, status 124, and its message says the tool may still be running. Reason: the umbrella's decision 9. The source took the smaller of the tool's deadline and `WALL_TIME_BUDGET`, 10 seconds, which is the wall of one stage of a read and would end a tool that calls a slow service; it is choice 3.
18. **A deadline that fired is a timeout, whatever the body does next.** For an `async` function the task is cancelled and is not waited for; for a plain function the thread runs on and holds its place until it returns. A value returned or an exception raised after the deadline is dropped and logged at `DEBUG` on `vfs.tools`. A task left at a deadline is held in a set of the catalogue, so it is not collected while it runs, with a callback that takes its result or its exception, logs it and drops it from the set. `close()` cancels each left task once more and awaits none of them on the `async` face, where the host's loop owns them. On the blocking face the loop thread's own shutdown waits for every task it cancelled (`src/vfs/sync.py:948-951`), so an `async` body that swallows its cancellation and never returns holds that face's `close()` open, as any such task of that loop does today; it is named in the guide and is choice 9. Reason: run, a body that swallows its cancellation returns late with no error, and a thread cannot be stopped; an answer that waited for either would hang its caller, and one that took the late value would report a success past the deadline.
19. **A caller that cancels its call cancels the task.** `CancelledError` leaves `exec` as it leaves any verb. A plain function's thread runs on. Reason: cancellation is the caller's control and is not turned into an answer.

### The answer

20. **One conversion turns what the function returns into what was printed.**

    | The return | Standard output | Status |
    |---|---|---|
    | `None` | nothing | 0 |
    | a `str` | its UTF-8 bytes, with no newline added | 0 |
    | `bytes`, a `bytearray` or a `memoryview` | the bytes | 0 |
    | a `Run` | its standard output, with its standard error on standard error | its own |
    | any other answer of a verb | its text, as `to_str()` gives it; where it failed, the text goes to standard error | 0, or 1 where it failed |
    | anything else | one line of compact JSON and a newline | 0 |

    A returned `Run` or answer of a verb is made the answer of this call before it leaves: its `ops` is `("exec",)`, `statuses` and `fuel_used` are dropped, extras are dropped, and each fatal error is carried as a warning, as a line carries what vfs refused inside it. `success` is therefore true whenever the function returned inside its deadline and its output was inside the budget, which is what `exec` promises on `dev`: "`success` says the thing was run" (`base.py:2469-2470`). JSON is written by Pydantic's conversion to plain values, with bytes inside a container written as base64 text, as a `bytes` argument is read, and then `json.dumps` with `allow_nan=False`, compact, with no escaping of non-ASCII. A plain function's return is converted on the function's own thread, before its place is given back, so no return of a plain function is converted on the loop. An `async` function's return that is `None`, a `str` or bytes needs no pass. Any other return of an `async` function is counted as the walk of decision 6 counts an object, entering a `dict`, a `list`, a `tuple`, a `set` and a model's fields: below `TOOL_CHECK_OFFLOAD_VALUES` values and `TOOL_CHECK_OFFLOAD_BYTES` characters it is converted on the loop, and from there on an admitted thread, inside the call's deadline. Run by the second review: a `dict` that converts to 1,988,900 bytes reports 184 from `sys.getsizeof`, so the measure is a count and not a size. A return that cannot be written is a failure by decision 22. Inside the kernel the two streams stay bytes, so a line can redirect them exactly; the `Run` a direct caller gets holds them as text, decoded as a `Run` decodes today. Reason: the source's decision 12, moved from observations, which no answer holds now, to the two streams. The `mime_type=` keyword has no reader and is not carried. A `bytes` return that is no text reaches a direct caller with its bad bytes replaced; it is exact through a line's redirect and through a file the tool writes. That is choice 5.
21. **The two streams together are bounded by `TOOL_OUTPUT_BYTES`.** It is the machine's default for `output_bytes`, 16,777,216. A return past it answers `vfs.budget_exhausted`, status 137, and no part of the output. The message says that the tool ran and its output was dropped, so a caller does not send the call again as one that never ran. Reason: it is what a line may print, and a tool with more to give writes a file.
22. **A failure of the tool is an exit status and not an error of the call.** `ToolError` is exported from `vfs`. `raise ToolError("no such target")` answers status 1 with the message and a newline on standard error. Any other `Exception`, and a return that cannot be written, answers status 1 with `<name>: tool failed` on standard error, and the exception is logged with its traceback on the logger `vfs.tools`, without the arguments. Both answers have `success` true and no error fact, as a program that exits 1 does. `CancelledError`, where the caller cancelled the call, passes through. `KeyboardInterrupt` passes only from an `async` body on a loop that runs on the main thread, where it may be the user's own interrupt. From a plain body, and from any body on a loop that runs on another thread, as the blocking face's does, it is a failure of the tool, status 1, since a signal is delivered to the main thread alone and the body raised this one itself. Run by the second review: raised on a loop that runs on its own thread, it ended the loop, and the next call raised `RuntimeError: Event loop is closed`. `SystemExit`, `GeneratorExit` and every other exception a body raises are a failure of the tool, status 1 with `<name>: tool failed`; a plain function that calls `sys.exit`, or runs an argument parser on a bad word, therefore fails its own call and leaves the file system serving. Reason: the source's decision 13 and the notes under its rulings; a host's traceback is not shown to an agent.
23. **`exec` saves nothing.** The `Run` holds the streams whole, inside the budget. Cutting them to what a reply holds is the renderer's, as for every `Run`, and saving the cut part in a session's folder is the session spec's rule for a line's output, applied to this `Run` by whichever of the two lands second. With no session nothing is saved and the marker says so. The catalogue's answer leaves `exec` through the same `run_of` as a storage's, so the session spec's save applies to it in either order of landing; this part changes no marker and pins none. Reason: ruling 60.

### The statuses

24. **The statuses are the shell's, and each has one cause when the kernel answers; a status a tool returned in a `Run` is the tool's, whatever its number.** A reader tells the two apart by the error: a kernel's refusal carries an error fact of its kind, and a tool's `Run` carries none that is fatal.

    | Status | When |
    |---|---|
    | 0 | the function returned |
    | 1 | the function raised, its return could not be written, or it returned a failed answer of a verb |
    | 2 | the words or the object were refused: `vfs.invalid` |
    | 124 | the deadline passed: `vfs.timeout` |
    | 126 | found and not run: a rung below what is needed, a policy's denial, a masked `exec`, a caller with no name who holds less than `contribute` |
    | 127 | no such name, or one the caller may not list: `vfs.not_found` |
    | 137 | the object or the output passed its budget: `vfs.budget_exhausted` |

## Cost

The multiplier is the verb call. No public figure gives the share of the 150,000 a day that are `exec`.

| What | Cost for each call |
|---|---|
| The lookup | one dictionary probe |
| The proof | one `rungs_at` of one path: for a named caller the reads of one resolution and one posture read of four keys; none for the system |
| The check | one pass of the parser and the model over the object's text, linear in its bytes; on the loop below 262,144 bytes or 4,096 values, and on an admitted thread from there, with the writing of `arguments=` and the step's object on the same thread |
| The conversion | one pass over the return; a plain function's on its own thread, an `async` function's on the loop below the same two numbers and on an admitted thread from there |
| The policies | those that match `exec`, as for any verb |
| The row | one record buffered behind the call; no statement before the call returns |
| The body | the host's own |

If every one of the 150,000 calls were a tool call, the day would add 150,000 posture reads of four keys and no visit of the corpus. No statement grows with the catalogue. No transaction is open and no lock is held while a body runs, so no read waits on a tool. Two things are shared. The first is the 32 places. Thirty-two plain functions that have each passed their deadline and not returned stop every plain tool of that file system until one returns, and each waiting call then answers `vfs.timeout` at its own deadline and leaves nothing behind: no queue holds it. An `async` tool whose object or return is at the two numbers or past them waits on a place for its check or its conversion, inside its deadline; below them it is not touched. Every other verb and every other file system are not touched. A host that calls services that hang writes those tools `async`. The second is the kernel's loop. An `async` body or a validator that blocks without awaiting holds the loop, and with it every call of that file system, for as long as it blocks; nothing in vfs can end it, and the guide says so. Both are named and not hidden.

## Left as it is

- **The signature of `exec`**, its argument gate and its `Run`.
- **`VERB_RUNGS`.**
- **A storage that declares `exec`** is called as today and judges its own callers.
- **The call log and the policy machinery.** The log's rule for a tool's arguments is the ruling of 2026-12-12 and stands (decision 12).
- **The rung of a manual**, which is part 4's.

## Tests

Each is written first and seen failing. Counts and states, never clocks: the deadline tests give a tool a short deadline and hold its body on an event; they assert states and no elapsed time.

`tests/base/test_tools.py`:

- The table of decision 3, one case a cell: a spy on the function counts one entry for an admitted call and zero for every refusal, and a spy on a host validator counts zero below `contribute`. A proof made to fail enters no host code. A root storage that keeps no grants runs the tool for every caller, and one that declares a grant verb and cannot answer `rungs_at` answers `vfs.unsupported` for a registered name and an absent one.
- `exec` of `/bin` answers `vfs.unsupported`, 126, "is a directory", with zero rights reads. A closed file system answers its closed refusal.
- The leak test: two file systems that each hold one other tool and differ by one tool the caller cannot list. `exec` with no word, with `--help`, with a wrong object, with a right one, with another word, with connected input and with a text past `TOOL_INPUT_BYTES` answers with equal kinds, statuses, streams and counts of statements in both.
- A caller with no name: beneath a posture of `none`, and beneath postures of `list`, `read` and `add`, `vfs.unauthenticated`, 126, for a registered name and an absent one.
- A call of a tool made from inside a policy's consultation is `vfs.invalid` for a named caller with zero rights reads and zero entries of a validator; the system's runs with no policy asked.
- A root built with `deny_ops=["exec"]`: `vfs.unsupported` for every caller and every name, zero rights reads, and `capabilities()` without `exec`. With no mask and one tool, `capabilities()` holds `exec`; with no tool it does not.
- `--help` at `read` prints the manual byte for byte, runs nothing, and is one `ExecStep`; at `list` it is `vfs.permission_denied`.
- `arguments={...}` and `--json` of the same object: equal answers, and a policy is shown equal steps, with `args` empty. No word and no object runs the function with the empty object. A policy that denies answers `vfs.permission_denied.policy` and the function is not entered. The system is asked no policy. A policy that changes the step's `arguments` changes nothing the function is handed.
- One case for each refusal the probe lists under strict mode, each with status 2, the place and the `type` string named, and a marker value absent from the streams, the errors and the records of `vfs.tools`. A validator that puts the marker in its own message: the same absence. `2.0` for an integer is refused and `1` for a float accepted.
- `arguments=` holding a `set`, a date, an integer key, a float that is not finite and an object that refers to itself are each `vfs.invalid`, 2, each naming the place; a `bytes` argument sent as base64 text in each spelling reaches the function as the bytes.
- A validator is entered once for an admitted call and before the first policy is asked, by one ordered list both spies write to.
- With the tool thread's start spied and `call_offloaded` counted at zero: a text one byte below `TOOL_CHECK_OFFLOAD_BYTES` is checked on the loop's thread, and one at it on an admitted thread. An `arguments=` object of `TOOL_CHECK_OFFLOAD_VALUES` values is walked, written and checked on an admitted thread, with the writer never called on the loop's thread, and its step's object is made there. A plain function's `dict` is converted on the function's own thread; an `async` function's return of that many values is converted on an admitted thread, and a small one on the loop.
- With `TOOL_WORKERS` patched to one and its place held, each of N calls whose text is at `TOOL_CHECK_OFFLOAD_BYTES`, to a plain tool and to an `async` one, answers 124 with the parser not called, no validator entered and no policy asked, and the count of waiting calls is zero afterwards.
- A key given twice keeps its last value, and an integer past 2^53 reaches the function exact. `cwd` and `env` are accepted and reach nothing.
- A call cancelled while it awaits a place leaves the count whole. A task left at a deadline that later raises leaves one `DEBUG` record and none above it, and `close()` cancels each left task.
- A thread let go after its loop has closed leaves no record above `DEBUG` and no uncaught exception, and its place is free to a call on a second loop. A subprocess that forks with a place held counts `TOOL_WORKERS` free in the child.
- An output past the budget and a return after the deadline each answer `success` false with a message that says the tool ran.
- An object one byte past `TOOL_INPUT_BYTES` is 137 and the parser is not called. Any other word, and connected input, are `vfs.invalid` until part 6.
- The function is handed only the keys given: a function with a mutable default sees its own object.
- The table of decision 20, one case a row, with exact bytes; a model, a tuple and a set as JSON; bytes inside a dict as base64 text; a NaN and an arbitrary object as a failure.
- A returned `Run` with `ops` of another verb, a fatal error of a policy's kind, `statuses`, `fuel_used` and status 126 reaches the caller with `ops` `("exec",)`, `success` true, the error as a warning, neither field, and status 126. A returned failed answer of `read` is status 1 with its text on standard error and `success` true.
- An output one byte past `TOOL_OUTPUT_BYTES` is 137 with empty streams.
- `ToolError` is status 1 with its message; another exception is status 1 with `<name>: tool failed`, one log record on `vfs.tools` that holds the traceback and not a marker placed in the arguments; `KeyboardInterrupt` from an `async` body on the main thread's loop is not caught, and from a plain body it is status 1. A plain function and an `async` function that each raise `SystemExit(2)` answer status 1, and the next verb answers.
- A plain function records the thread it ran on, which is not the loop's; a plain function that returns an awaitable has it awaited and its value printed.
- The deadline: a plain function that waits on an event is answered 124 while it still waits, with a message that says the tool may still be running, and its late return changes nothing and leaves one `DEBUG` record on `vfs.tools`; an `async` function that swallows its cancellation is answered 124 at the deadline. A tool with no `deadline=` on a file system built with a short `shell_deadline_ms` is answered 124 at that ceiling. `@tool(deadline=0)`, `deadline=float("inf")` and `deadline=True` raise `ValueError`.
- The count, with `TOOL_WORKERS` patched to one and its one place held: each of N further calls answers 124 without its function being started, and the count of waiting calls is zero afterwards. When the held body returns, the next call runs.
- `close()` with one plain body still held and one `async` body left at its deadline returns on the `async` face, and a subprocess that ends with a plain body held exits.
- A cancelled call raises `CancelledError` and cancels the tool's task.
- One call leaves one row of the log, with its parent unset for a direct call and the session's id for a call through a session. The row of an `arguments=` call holds the object as the log keeps it today and the row of a `--json` call holds the words; the test pins what each holds and changes nothing of the log.
- A call sent twice enters the function twice.

`tests/test_sync.py`: the blocking face answers as the `async` one for an admitted call, a refusal and a timeout; after a tool raised `SystemExit`, and after a plain tool and an `async` tool each raised `KeyboardInterrupt`, a later verb answers; and `close()` returns with a plain body still held.

`tests/lint/test_code_shape.py`: the line that holds `deadline: float` out of `src/vfs` excepts `src/vfs/tools.py`.

The gate is `scripts/ci.sh`, and `scripts/docs.sh check` because the docstring of `exec` and one exported name change.

## Scope

In: `src/vfs/tools.py` (`ToolError`, the `deadline=` keyword); `src/vfs/catalogue.py` (the proof, the walk and the check, the run, the conversion, the set of left tasks); `src/vfs/offload.py` (the count of places and its reset in a forked child, the function that starts a tool's thread and hands its result to the loop, and one line of the inventory in its docstring); `tests/lint/test_code_shape.py` (the one excepted file); `src/vfs/base.py` (the selection of the head in `exec`, `capabilities()` and its docstring, the cancelling of left tasks in `close()`, the docstring of `exec`) and the same docstring on the other three faces; `src/vfs/__init__.py`; the pages named under "What the docs must say"; and the tests named.

Out, and where each goes:

- Words other than `--json` and `--help`, `--json -`, connected input and `@path`: part 6.
- The context a function is handed, and the closing of it at a deadline: part 7.
- A stored file: part 8. A line that finds a tool by name, and the exact bytes of a redirect: part 9.
- The naming of tools in the refusal of `serve`, and the tests of the list at `/mcp/verbs`: part 10.
- `approval=True`, a tool that asks, and the identity of a waiting call: the second part of spec 3. The seam is fixed here: approval is asked after the policies of decision 11 and before the body's place is awaited, and the time a call waits for an approval is not counted against the tool's deadline.
- Saving cut output: the session spec's part 4.
- A request key for `exec`: after 0.1.0, by ruling 56.

## What the docs must say

- The docstring of `exec` on the four faces: the sentence "Nothing else runs anything in this release" becomes what runs a tool, at which rung, and that a tool's failure is an exit status.
- The how-to page part 4 adds, "Give an agent a tool": call a tool with an object, read a refusal's status, raise `ToolError`, set a deadline, and write a tool that may hang as `async`. It says that a validator runs before a policy or an approval is asked, for every caller who holds `contribute`, and must have no effect and must not block; that a body which blocks the loop holds every call; that an `async` body which swallows its cancellation holds the blocking face's `close()`; and that the call log keeps the arguments of a call, so a secret is not sent as one.
- `ToolError` is drawn on the reference page part 4 gives `tool` and `Tool`.
- The docstring of `capabilities()`: `exec` is listed while a tool is registered and the root does not mask it.
- `documentation/reference/access-levels.md`: `contribute` at a tool's path admits its call, `read` its manual; a caller who may write everywhere may call every tool.
- `documentation/how-to/take-vfs-to-production.md`: close `/bin` with a posture before agents are given tools, since a tool's rights follow the tree.

## Earlier decisions this reverses

- **The host-tool spec's decision 4**: `run` as the door and `arguments` as its one shape, by rulings 49 and 51.
- **Its decision 5**: a call admitted at `read`, by ruling 52; the batch-rights and catalogue-capability wording, which parts 3 and 4 replace; and the two passes of validation, by decision 9.
- **Its decision 12**: observations, a returned `Result` and `mime_type=`, by decision 20.
- **Its decision 13's deadline**, the smaller of the tool's and `WALL_TIME_BUDGET`, by decision 17.
- **Its decision 14** as one decision: the budgets are kept with their sources named, and the catalogue's caps were dropped in part 4.
- **The catalogue-posture spec's line "`read` admits its call"**, by ruling 52.
- **The host-tool spec's decision 12, on a returned answer**: it gave one status 0 or 1, and the first draft of this part gave it the status of its first error; decision 20 returns to 0 or 1 and keeps a returned `Run`'s own status.

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-5-plan-review.md) ended "Not yet", with three findings ranked High, seven Medium and twelve Low. Each is answered in the text above, and none is left open.

- **H1, the call log already holds the object.** The fact is corrected, decision 7 promises the streams, the errors and the logger and not the log, decision 12 states what the row holds, the tests pin it, and the other side is choice 8.
- **H2, a returned `Run` or a failed answer could make `success` false.** Decision 20: the return is made this call's own answer, `success` is true whenever the function returned, and a failed answer is status 1. Decision 24 says whose a status is. Choice 7.
- **H3, how a call waits for a thread.** Decision 16: a count of places on the loop, a thread for each admitted call, no queue. The count test.
- **M1, `close()` and the end of the process.** Decisions 16 and 18: plain bodies run on daemon threads and hold nothing open; left tasks are held, logged and cancelled at `close()`; the blocking face's wait is named and is choice 9.
- **M2, `SystemExit` from a tool.** Decision 22: a failure of the tool, with a test that a later verb answers.
- **M3, the lints.** Decisions 16 and 17 and Scope: no pool is made, the thread is started in `offload.py` and listed there, and the keyword's file is the lint's one exception.
- **M4, a validator's message can carry the value.** Decision 7: `loc` and `type` alone are read, with a test.
- **M5, where the check and the conversion run, and when the deadline starts.** Decisions 6, 17 and 20 and Cost: a named count of bytes, an admitted thread above it, and a deadline made when the policies have admitted the call.
- **M6, a caller with no name.** Decision 3: `vfs.unauthenticated` below `contribute`, at every rung, as in part 4's revised decision 11.
- **M7, promises with no test.** Tests names each.
- **L1 to L12.** A call from inside a policy's consultation and the place of the three refusals (decision 3); the step's own object (decision 11); what `arguments=` may hold and where strict is stricter (decision 6); bytes in a container (decision 20); the stale reversal is removed; `capabilities()` (decision 2 and the docs); the deadline tests' clock (Tests); the save (decision 23); the small write-ins (decisions 1 and 17); and the guide's sentence on validators.

## Answers to the second review of 2026-12-15

[The second review](plan-reviews/part-5-plan-review-2.md) ended "Not yet", with one finding ranked High, three Medium and eight Low. It found the first review's H1, H2, M3, M4, M6 and M7 closed, and H3, M1, M2 and M5 closed in part. Each of its findings is answered in the text above.

- **H1, a wait for a place under no deadline.** Decision 17 makes the deadline at the first wait for a place, and decision 6 says what a call answers that waits for, or runs, a check past it. Cost says when an `async` tool waits on a place, and a test holds one place and counts.
- **M1, three passes with no stated thread.** Decision 6 bounds the loop's share of `arguments=` by the walk's own count, `TOOL_CHECK_OFFLOAD_VALUES`; decision 11 makes the step's object where the check ran; decision 20 names the thread of every conversion. The Cost table has a row for the conversion, and a test counts each hop.
- **M2, `KeyboardInterrupt`.** Decision 22 lets it pass from an `async` body on the main thread's loop alone, and a test of the blocking face holds the rest.
- **M3, a closed loop, a second loop and a fork.** Decision 16 moves the count to `src/vfs/offload.py`, bound to no loop and made whole by the fork hook, and says what a thread does once its loop has closed. Two tests hold it.
- **L1 to L8.** The sentence of "The problem" (L1); "place" for "pool" in Terms and decisions 15 and 18 (L2); `success` in decisions 20, 21 and 24 (L3); the kernel's own walk of `arguments=` (L4); the verbs endpoint in decision 2 and Scope (L5); the `Deadline` and the seam of approval (L6); six test lines (L7); the pages in Scope and `ToolError`'s page (L8).

## Not checked

- Nothing was built and no test was run.
- The count of places was prototyped by the second review with the count held on one loop, which is the design decision 16 then left. The count as it now stands, bound to no loop and reset in a forked child, was run by nothing.
- The walk's two thresholds are a starting point. No object was walked for this part, and the figure of a millisecond is carried from the two reviews' rates.
- `TOOL_CHECK_OFFLOAD_BYTES` rests on one measurement by the review, 46 MiB in about 0.19 s on one machine.
- That a fatal error is carried as a warning by a field `Run` already has was read from the review and not run.
- The call that answers at the deadline without waiting for a cancelled task (decision 18) was not prototyped; the probe ran `asyncio.wait_for`, which waits.
- The number of places is not measured.
- How `_admit` builds the step from the call's arguments was read as far as `base.py:2656-2716`; that it accepts an object the catalogue substituted was not run.
- Whether `to_str()` of every verb's answer is the text a tool's author expects on standard output was not run.
- The text as revised has not been reviewed again.

## Choices to confirm

1. **Whether an object is checked strictly.** The side taken: it is, so `"2"` is not the integer 2 (decision 6). The other side accepts what Pydantic's lax mode accepts, which is kinder to a model that quotes a number and makes the published schema say less than the check.
2. **Whether `--help` is a step the policies judge.** The side taken: it is (decision 4).
3. **A tool's default deadline.** The side taken: the file system's ceiling for a line, 30 seconds by default, and a host may set a tool's own longer or shorter (decision 17). The other side is the source's 10 seconds as a ceiling no tool passes.
4. **How many plain bodies run at once.** The side taken: 32 places a file system, to be replaced by a measurement (decision 16).
5. **What a direct caller gets for a `bytes` return that is no text.** The side taken: the text of a `Run`, with bad bytes replaced; exact bytes are a line's redirect or a file the tool writes (decision 20). The other side adds a bytes field to `Run`, which every reader of a `Run` then has to know.
6. **What an agent sees when a tool raises an exception that is no `ToolError`.** The side taken: `<name>: tool failed`, and the traceback in the host's log (decision 22).
7. **Whether a tool may return a `Run`.** The side taken: it may, and that is how a tool sets a status other than 0 and 1; the `Run` is made this call's own answer first, so `success` stays true and no kernel's error is forged (decision 20). The other side refuses a returned `Run` as a failure, which leaves a tool two statuses.
8. **Whether a call's row holds the object.** The side taken: it does, as the ruling of 2026-12-12 has it for a tool's arguments, and this part changes nothing of the log (decision 12). The other side hides the object for a tool of the catalogue; it reverses that ruling and puts `src/vfs/call_log.py` in scope.
9. **What the blocking face's `close()` does with an `async` body that swallows its cancellation.** The side taken: it waits, as it waits for any such task today (decision 18). The other side bounds that wait by a new number and leaves the loop thread with a task still on it.

## One line

`exec` of `/bin/<name>` proves `contribute` at that path, checks the caller's object strictly against the function's own signature, asks the policies once, and then runs the function under a deadline, turning its return into what was printed and its failure into an exit status, with nothing of the tool shown or run for a caller who was refused.
