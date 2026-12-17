# A program calls a verb directly, such as `search`, through the door, as its caller

A draft, written on 2026-12-17. It is not reviewed, and nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `76fd9902`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 13 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), written from decision 8 of [the Python guest](../2026-11-25-the-python-guest-runs-over-wasi-python-as-the-caller/spec.md), read as evidence of intent, from [spec 5's part 7](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-7-a-tools-function-is-handed-a-context-that-carries-the-verbs-as-the-caller.md), and from wasiverse as built. A line marked READ was read in the named file. A line marked EXECUTED was run by one of three probes under [probes/part-13/](probes/part-13/), each beside its output: [what the door does today](probes/part-13/part_13_what_the_door_does_today.py) (the door probe, against the built wheel), [what each verb answers a door caller](probes/part-13/part_13_what_each_verb_answers_a_door_caller.py) (the verb probe, against vfs), and [a prototype door over vfs verbs](probes/part-13/part_13_a_prototype_door_over_vfs_verbs.py) (the prototype probe, vfs and the wheel in one process).

## The outcome wanted

A program asks vfs a question a file cannot answer, such as a ranked search, in one call, as its caller.

```
$ cat find.py
from host import tools
hits = tools.search(query="quarterly budget", limit=5)
for row in hits["rows"]:
    print(row["path"], row["score"])
row = tools.read(path="plan.md")["rows"][0]
tools.write(path="plan.md", content=row["content"] + "done\n", if_vid=row["vid"])
$ VFS_DOOR=1 python3 find.py
/work/plan.md 1.0
/work/notes.md 0.83
```

- **Eight verbs cross the door**: `search`, `glob`, `grep`, `stat`, `read`, `write`, `edit` and `delete`. Each call is one verb call judged as the caller, with its policy step and its row of the call log beneath the `exec` row.
- **The answer is the verb's own**, as JSON: its rows, its errors and `success`. A refusal reads as the caller's own call would.
- **The door is asked for** by `VFS_DOOR=1` in the run's environment, and only `python3`, `node` and `perl` can use it.
- **Every door call draws on the run's verb calls and ends at its deadline**, as a file call does.

## Builds on

- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**, reviewed, not built: the verb run in a copy of the call's context (decision 4), one policy step and one row beneath `exec` (5), a stamp through a session (6), one window per open (11, 12), a window kept past a change (Security).
- **[Part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, reviewed, not built: the record `seen` and `made` (decision 10), a commit guarded by the record (11, 13), `ESTALE` for a refused guard (19), the session guard's `if_vid` on `write` and `delete` (24).
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, reviewed, not built: `RunBudget.tool_calls` and `tool_request_bytes` (decision 2), `RunMeter.charge` drawn by "every file call and door call that makes a verb" (7), the outer deadline `within` (18), a cancelled verb never shielded (19). Its Scope "Out" gives this part the verbs the door serves and how a run that starts a run is ruled out.
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, reviewed, not built: `run_word` and its order (decisions 9, 10), the router (7), the one call and `CLOSED_KEYWORDS` (11, 12), `run_environment` (15), `LoopHop` (17), the run loops (18), faults shown once (20).
- **[Part 11](part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md)**'s decision 18 and its test `test_tmpdir_and_the_door`: without this part, `wasiverse:host`'s `call` throws "host door is not enabled in the sandbox". They hold for every run that does not ask.
- **[Part 12](part-12-exec-of-a-stored-webassembly-module-runs-it.md)**'s decision 10: a stored module gets no door.
- **Spec 5's [part 7](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-7-a-tools-function-is-handed-a-context-that-carries-the-verbs-as-the-caller.md)**, built: a relative path joined to the call's directory and `glob`, `grep` and `search` scoped to it when given no `paths` (decision 4, choice 5). Its context is not reused (decision 3).
- **wasiverse as built at `b79f2eb`**: `tools=` on `run_async` (`python/wasiverse/_runner.py:1230-1234`), the tool protocol (`docs/reference/tool-protocol.md`), the tool host (`python/wasiverse/_tool_host.py`), the Python guest package `host` (`recipes/guest/host/`), Perl's `Host::Door::call` (`guests/perl/recipes/wasiverse-host-door.c`), JavaScript's `wasiverse:host` (`guests/js/c/bootstrap.js:915-917`, `:1030`; `guests/js/c/host_door.c`). No unbuilt wasiverse specification is relied on.
- **The order**: after part 6; part 14 follows (the plan's order).

## What this part asks of wasiverse

Nothing. The door is built today, and the one figure of it vfs reads, the 16 MiB cap on an answer, is written by vfs as a constant of its own and pinned by a test against a run (decision 15), as part 6 writes `PYTHON_RUNTIME_DIR`.

## Terms

The plan's terms hold, and those of parts 3 to 6. This part adds four.

- **A door call**: one `call` frame a program sends through the door, answered by one of the eight tools.
- **A frame**: one JSON object sent through the door, either way (READ, `tool-protocol.md`, "Frames").
- **The door's verbs**: the eight verbs of decision 4.
- **The ask**: the variable `VFS_DOOR` set to `1` in a run's environment.

## What the code does today

### wasiverse

EXECUTED, the door probe, through `run_async` with `async` tools:

- **How a program calls.** Python writes `from host import tools` and calls `tools.<name>(...)` with keywords or positions; the import sends one `list` frame and makes one function per tool, with its signature and docstring. A call is synchronous for the program and returns the tool's JSON value as Python objects. Perl calls `Host::Door::call($frame)` with the frame as bytes and gets the answer frame as bytes. JavaScript imports `call` from `wasiverse:host`, which takes a `Uint8Array` or a string and returns a `Uint8Array` (READ, `host_door.c:16-66`). Without `tools=`, Perl's call dies "no host door configured in the sandbox", and Python's import raises `ImportError` "this run has no tools" (READ, `recipes/guest/host/tools.py`, `_discover`).
- **Which programs reach it.** `python`, `js` and `perl` declare the door (`has_host_door`, `artifacts.toml:13`, `:61`, `:90`); the other six do not import it, so `tools=` reaches nothing in them (READ, `crates/wasiverse-core/src/imports.rs:19-71`). jq could not be run here: its build is not at its pinned digest.
- **Where a tool runs.** An `async` tool runs on the event loop that awaits `run_async`, on that loop's thread; no worker thread is held while it waits.
- **What a tool's exception becomes.** `ToolError("…")` crosses with its message, as `host.ToolError`, kind `tool_error`; `ToolDenied` as `host.ToolDenied`, also a `PermissionError`; any other exception as "fails failed (internal error)", its text kept in the record's `fault` alone.
- **Time.** A tool still waiting at `deadline_s` is cancelled and the run ends "trapped deadline": a tool of 3 s under `deadline_s=1` ended the run at 1.06 s and the tool saw its cancel. So a door call, unlike a file call in flight ([the plan](plan.md), "What wasiverse holds today"), is bounded by wasiverse's own deadline. A cancel of `run_async` during a tool call cancels the tool at once.
- **Size.** A request frame over 1 MiB is refused `too_large` before it is read; an answer over 16 MiB encoded is refused `too_large` after the tool ran (`_tool_host.py:93-94`).
- **Counts.** `max_tool_calls` counts every frame, the `list` frame and refused frames included; past it each frame is `budget_exceeded` and the program runs on. `max_tool_request_bytes` counts the bytes of every frame admitted. Neither ends a run. Door calls are no file calls: 50 under `max_file_calls=40` all answered. A door call costs the program about 178,000 fuel; a tool's waiting costs none.
- **Shapes.** Python refuses a `set`, a `nan` and an unknown keyword before any frame (`ToolArgumentError`); a frame holding `NaN` is answered `protocol`; a key the schema does not name, such as `authority`, is answered `invalid_arguments`; `bytes` where the schema says a string are `invalid_arguments`.

### vfs

- **A verb's answer has a JSON form.** `Outcome.to_payload(include_bytes=, max_errors=)` is "JSON-safe dict for the wire", `success` first, rows without their bytes unless asked, errors rolled up past `max_errors` (READ, `src/vfs/results/envelope.py:342-384`).
- **What the verbs answer a named caller** (EXECUTED, the verb probe, SQLite in memory): a batch `read` answers each readable row and one error per refused path; a batch `write` with one refused path writes nothing and names each refused path; an error beneath a hidden directory names its first hidden segment and `vfs.target`, exactly as one beneath an absent directory does (`/work/secret` and `/work/nodir` alike); `glob`, `grep` and `search` return only rows the caller may see; a stale `if_vid` answers `vfs.conflict` with the stored `version` and `vid`.
- **What a batch costs**: `stat` of 10,000 paths, 4 statements and 5,020,058 bytes of JSON at the default columns; `read` of 10,000 files of 4,000 bytes, 10 statements and 45,280,058 bytes; `glob` over them, 4 statements.
- **The session's guard** has every verb (`src/vfs/session_guard.py:287-575`). Its `write`, `edit` and `delete` take no `if_vids` and its `edit` no `if_vid` (`:310-400`); part 4 adds `if_vid` to its `write` and `delete` alone.
- **No module of `src/vfs/mcp/` can be imported without the `mcp` extra** (`src/vfs/mcp/schemas.py:33-37`; `pyproject.toml`, `mcp` under optional dependencies).

## The problem

Part 3 gives a program the caller's files and nothing else. A program that wants the five files most like a query must read the whole tree, and one that wants every `*.csv` beneath a folder walks it one listing at a time. At the deployment's mean depth of 6 and a median of 2 files a directory, a walk costs a `stat` and an `ls` per directory, each a verb call, where `glob` answers in 4 statements. A program also cannot write under the version it saw except through a file it opened, and it cannot send many small changes at once. The door is wasiverse's way to call a host function; vfs must offer verbs through it without widening whom the program acts as or what it reaches, and without a call that outlives the run or holds the file system's loop.

## Decisions

### What the door is

1. **The door is `src/vfs/programs/door.py`.** It makes `DOOR_TOOLS`, the eight wasiverse tools, once when it is imported; `Door`, one run's state; `DOOR_PROGRAMS`; `DOOR_ASK`; `door_keywords`; and the figures `DOOR_BODY_BYTES`, `DOOR_ROWS`, `DOOR_PAGE` and `WASIVERSE_TOOL_ANSWER_BYTES`. Reason: the plan's row.
2. **A door call is the program's own call, held as its file calls are.** Each is one verb of the run's router, the kernel or the session's guard (part 6 decision 7), as the run's caller, in a copy of the `exec` call's context, so it is one policy step and one row whose parent is the `exec` row, with the call's `via` (part 3 decisions 4 and 5). Reason: the plan's choice 6; a program is code a caller wrote.
3. **The door does not reuse spec 5 part 7's context.** Its verbs pass no session guard (its decision 6), end by the call's end and answer `vfs.cancelled` after it (12), and run on the kernel's loop from the body's own thread (10); a door call passes the guard, ends with the run and hops from a run loop. Reason: the plan's seam "Parts 13 and 14, spec 5 part 7 and spec 3"; reusing it would file a program's call as host code. What is shared is part 7's path rule (decision 6 here).
4. **The door's verbs are eight**, each a tool named as the verb, called in Python as `tools.<verb>`:

    | Tool | Arguments, each optional unless marked | What it gives that a file call does not |
    |---|---|---|
    | `search` | `query` (required), `limit` = 10, `paths`, `globs`, `globs_not`, `ext`, `ext_not`, `columns` | a ranked answer |
    | `glob` | `pattern` (required), `paths`, `kind`, `globs_not`, `ext`, `ext_not`, `case_mode`, `after`, `limit` = `DOOR_PAGE`, `columns` | every match in one call, paged by `after`, where files walk |
    | `grep` | `pattern` (required), `paths`, `globs`, `globs_not`, `ext`, `ext_not`, `case_mode`, `fixed_strings`, `word_regexp`, `invert_match`, `before_context`, `after_context`, `output_mode`, `max_count`, `columns` | the store's index, where files read every body |
    | `stat` | `path` or `paths`, `columns` | many rows in one call, with `vid` and `version` |
    | `read` | `path` or `paths`, `columns`, `start` = 0, `length` | many bodies in one call, with `vid` (decision 9) |
    | `write` | `path` and `content`, or `entries` (a map from path to text); `if_vid`, `if_vids`, `if_absent`, `append`, `parents` | a write under a version the program names, and a batch |
    | `edit` | `path` or `paths`, `old` and `new` (required), `replace_all`, `if_vid`, `if_vids` | a replacement of text, guarded |
    | `delete` | `path` or `paths`, `cascade` = false, `if_vid`, `if_vids` | a batch, guarded |

    Each argument has the verb's meaning and default but where the table names another; a list is passed as a tuple and `columns` as a frozenset. No tool takes `authority`, `provenance`, `request_key`, `verify`, `version`, `allow_scan`, `data` or `executable`. Reason: a door call should give what a file call cannot; `request_key` is for a caller that resends, and a program sends each call once (part 4 decision 25); `allow_scan` reads the corpus, which the deployment forbids per call; bytes and the bit are a file's (parts 3 and 4). `cascade` is false so a program's `delete` of a folder takes its tree only when asked, as `rm` without `-r` and part 4 decision 17 do.
5. **Every other verb is left out, each for its reason.**
    - `exec` and `cli`: a run holds a run place, and a run or a line it started would wait for a place while holding one, so `RUN_PLACES` runs could wait on each other to their deadlines (part 5's Scope "Out"); a program starts no process (`docs/wasiverse/security.md:9`). Left out, no bound on recursion is needed.
    - `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member`: a rights change is a person's act a few times a day, and one open posture change was measured holding every call on a mount (`AGENTS.md`, the reference deployment's concurrency row); reading rights tells a program nothing it needs to read files.
    - `destroy` and `accept_body`: developer verbs, never on an agent's surface (`DEVELOPER_OPS`, `src/vfs/ops.py:286-292`).
    - `ls`, `tree`, `mkdir`, `move`, `copy`, `chmod`: a file call already lists, makes a folder and renames (parts 3 and 4); `glob` gives a listing's rows with their columns.
    - `versions`, `restore`, `mkedge`, `rmedge`, `traverse`: no file call needs them, and each is additive later.
    Reason: the smallest set that gives what files do not; adding a tool later breaks no program, removing one does.

### How a call is made

6. **A relative path in an argument is joined to the run's directory, and `glob`, `grep` and `search` given no `paths` read that directory.** The directory is the `cwd` handed to the run (part 6 decision 14), joined by `vfs.shell.invocation.absolute` (`src/vfs/shell/invocation.py:425`) over `path`, each of `paths`, each key of `entries`, and each key of `if_vids`; a pattern is not joined. A program's own change of directory reaches no host, so a program that changes directory passes absolute paths. Reason: spec 5 part 7 decision 4 and its choice 5; a run in `/work` should not search the whole tree.
7. **`Door(router, authority, cwd, *, charge, loop, session)` is made in `run_word` beside `CallerFiles`, inside the `exec` call.** `router` is part 6 decision 7's, the kernel or `guard`; `charge` is `meter.charge`; `loop` the file system's loop; `session` true when `router` is the guard. It takes `contextvars.copy_context()` when made. Reason: part 3 decision 4; one run's state in one object.
8. **A door call runs in four steps.** (a) On the run loop the tool checks its arguments (decisions 9, 10 and 13) and joins paths; a refusal there answers the verb's `vfs.invalid` payload with no charge and no verb. (b) It sends one coroutine to the file system's loop with `asyncio.run_coroutine_threadsafe` and awaits it with `asyncio.wrap_future`, as `LoopHop` does. (c) On that loop the coroutine calls `charge()`; an `Errno` answers a `vfs.budget_exhausted` outcome, "the run stopped at its verb_calls budget of N", with no verb; otherwise it creates the verb's task on that loop with `context=self._context.copy()` and awaits it. (d) Back on the run loop, the tool returns `answer.to_payload(include_bytes=False, max_errors=LINE_FACTS)`. Reason: a cancel of the tool cancels the verb's task, as part 6 decision 17 says of `LoopHop`; the charge runs on the loop part 5 decision 7 names; the encoding of an answer of up to 16 MiB runs on the run loop, so the file system's loop runs only the verb.

### What a call answers

9. **`read` sends `range=(start, length)` and its bodies are bounded by `DOOR_BODY_BYTES`, 8 MiB, for one call.** With `length` absent it is `min(READ_WINDOW, DOOR_BODY_BYTES // n)` for `n` paths; a given `length` with `n × length` over `DOOR_BODY_BYTES` answers `vfs.invalid`, "read: ask for at most {n} paths of {length} bytes, or a shorter length", with no verb. Each row carries `range_start`, `range_length` and `size_bytes`, so a program sees a body it was not handed whole and asks again from there. Reason: a batch of large files would otherwise be held whole in the host, at most n times the largest file; one range a path is what the verb does (EXECUTED, a range applied to each path of a batch); 8 MiB of bodies beside 10,000 rows of metadata, about 5 MB (EXECUTED), fits the 16 MiB answer.
10. **`glob` and `search` take a `limit` of at most `DOOR_ROWS`, 10,000; `glob`'s default is `DOOR_PAGE`, 1,000.** A larger `limit` answers `vfs.invalid` with no verb. `grep` is bounded by the answer's cap (decision 15). Reason: `glob`'s verb has no default limit (`src/vfs/base.py:2909-2925`), so a pattern over a deployment of 10,000,000 files would hold every row; 10,000 rows at the default columns are 5.0 MB (EXECUTED); 1,000 is the shell's `LISTING_PAGE` (`src/vfs/shell/host.py:198`).
11. **The answer is the verb's payload, without bytes, with at most `LINE_FACTS` errors before a roll-up.** It is a JSON object holding `success`, `ops`, `errors` and the verb's rows; a `search` adds `legs`. A refused call answers the same object with `success` false; the door raises nothing for a verb's answer. Reason: one JSON form of an answer, the one the MCP surface carries; `max_errors` keeps 10,000 refusals of a batch from filling the answer; a refusal is an answer, as every verb answers.
12. **A verb that raises is the program's `ToolError`, "<tool> failed (internal error)", and is shown once as part 6 shows a file fault.** wasiverse keeps the exception's type and first line as the record's `fault` (EXECUTED). Part 6 decision 20 is amended at its call site: a fault in `Completed.tools.outcomes` is logged at `ERROR` on `vfs.programs` beside the file faults, in the same one line, and gives the same one `vfs.internal` warning. Reason: no exception's text reaches a program (part 5 decision 23).

### Guards

13. **Through a session, a door change carries the guard's stamps; `if_vids`, and `edit`'s `if_vid`, are refused there.** Through the kernel every guard keyword of decision 4 is sent as given. Through the guard, `write` and `delete` send `if_vid` by part 4 decision 24; a call naming `if_vids`, or an `edit` naming `if_vid`, answers `vfs.invalid`, "through a session, the session holds this change to what it was shown; send it without if_vids", with no charge, since the guard takes no such keyword (READ, `session_guard.py:310-400`). A door `read` through the guard leaves its stamp (part 3 decision 6), so a later door change of that file is held to what that read saw. Reason: the guard's keywords are part 4's to add, and the plan gives this part no change to the guard; refusing a guard the program asked for is safer than dropping it.
14. **A door change shares nothing with the run's record, and parts 3 and 4 keep every interleaving safe.** The door neither reads nor writes `seen`, `made`, a pending body or a window. So:
    - a file the program holds open to write, changed by the door, refuses the file's commit at the close with `ESTALE` (part 4 decisions 13 and 19), and the door's write stands; EXECUTED with the prototype provider, whose close answered `EEXIST` where part 4 answers `ESTALE` for an `exists` under its own `if_absent`;
    - a file read through a handle and then changed by the door reads on from the window already fetched and answers `ESTALE` at the next fetch (part 3 decisions 12 and Security; EXECUTED);
    - a file the door wrote, then opened, is read as stored;
    - a file the door created is not in `made`, so a later rename of it is one `move` (part 4 decision 16).
    Reason: the program learns of each overlap at once, and no version is replaced unseen; sharing the record would make a file's commit overwrite a door write the program may not have meant. Choice 3 gives the other side.

### Budgets

15. **A door call draws one charge, whatever its rows; it ends at the run's deadline; its answer is at most `WASIVERSE_TOOL_ANSWER_BYTES`, 16 MiB.** One charge, since a batch is one verb, one policy step and one row, chunked by the engine as the verb is (part 5 decision 7). The deadline: wasiverse cancels a tool at `deadline_s` (EXECUTED), and part 5's `within` cancels the run and the verb in flight with it (part 5 decisions 18 and 19). An answer over 16 MiB is wasiverse's `too_large` and the program may ask again for less; `WASIVERSE_TOOL_ANSWER_BYTES: Final = 16 << 20` is pinned by a run (decision 22's test). Part 5's `tool_calls`, `verb_calls`, is wasiverse's count of frames, which includes the `list` frame: a program that makes only door calls meets `budget_exceeded` at its last one, and runs on with one verb call left. Part 5's `tool_request_bytes`, 16 MiB, bounds all of a run's request frames, and each frame is at most 1 MiB. Reason: part 5 owns each figure; this part names only the door's own bounds.
16. **A tool runs on the run loop, and its verb on the file system's loop.** The run loop is the `vfs-programs` thread's loop that awaits `run_async` (part 6 decision 18); the tool and its encoding run there; the verb runs on the file system's loop by decision 8's hop. Reason: EXECUTED, the prototype probe: tools ran on `vfs-programs-0` and `-1`, every verb on the file system's thread; part 2 decision 21.

### Who has the door, and how it is asked for

17. **`DOOR_PROGRAMS` is `{"python", "js", "perl"}`, the programs whose catalogue row declares the door.** A word whose program is not in it never gets `tools=`. Reason: `has_host_door` (`artifacts.toml:13`, `:61`, `:90`); `tools=` reaches nothing in the others.
18. **The door is off unless the run's environment holds `VFS_DOOR=1`.** `DOOR_ASK: Final = "VFS_DOOR"`. The variable is read from the mapping `run_environment` returns (part 6 decision 15) and handed to the program as given. Any other value, or none, leaves the door closed, and the program meets wasiverse's own answer: Python's `ImportError`, Perl's and JavaScript's error (part 11 decision 18). The ask is ignored for a program not in `DOOR_PROGRAMS`. Reason: opening the door for every run later breaks no program, while closing it later would; it is choice 1. A line asks as `VFS_DOOR=1 python3 find.py`, or by `export`; a direct call by `env=`.
19. **`door_keywords(program: str, environment: Mapping[str, str], budget: RunBudget) -> dict[str, object]` is part 6's one call site's only new input.** It returns `{}` unless the program is in `DOOR_PROGRAMS` and the ask is set, and then `{"tools": DOOR_TOOLS, "max_tool_calls": budget.tool_calls, "max_tool_request_bytes": budget.tool_request_bytes}`. Part 6 decision 11's call gains `**door_keywords(program, environment, budget)`. `tools` stays in `CLOSED_KEYWORDS`, so no row of `PROGRAM_KEYWORDS` may name it, and part 6's test of the closed call holds for every run without the ask. No `gate=`, `results=` or `figures=` is passed. Reason: part 6 decision 12 gives `tools=` to this part through that site alone; part 5's table hands the two figures "where part 13 passes `tools=`"; vfs judges each call inside the verb, so wasiverse's gate would be a second judge.
20. **`DOOR_TOOLS` are made once in the process, and each finds its run's `Door` in the context variable `_DOOR`, set by the run's coroutine before it awaits `run_async`.** Reason: building eight tools derives eight schemas, which a run should not pay; a tool's task inherits the context of the run's coroutine (EXECUTED, the prototype probe: two callers' runs at once on two threads each answered its own caller's `glob`, one with the hidden file and one without).
21. **vfs ships nothing inside a program.** Python's `host.tools` is wasiverse's, in its library (`_has_guest_package`, `_runner.py:850-853`); Perl and JavaScript send frames as the protocol says. Reason: wasiverse already gives each program its half, and a vfs module inside a program would need a package image or a stored import (part 9). Choice 4 gives the other side.

### What part 14 is handed

22. **Every door call is judged in one place, the verb's own policy step, reached from `Door._call` on the file system's loop.** A policy's refusal answers the program the verb's payload with the kind `vfs.permission_denied.policy` and the words "Refused by a policy: <reason> (policy <name>)" (EXECUTED). The program is blocked inside its door call while the verb is judged. How a policy that asks stops the run and continues it is part 14's.

## Cost

The multiplier is the verb call: about 150,000 a day, 20 a second at peak, and the plan's 1,500 runs a day. This part adds the *assumption* that a run that asks makes 10 door calls, and that every run asks: 15,000 door calls a day, 2 a second at peak.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| A door call | per door call | one verb call, one policy step, one row; the verb's own statements: `glob` 4, `stat` of 10,000 paths 4, `read` of 10,000 paths 10 (EXECUTED) | 15,000 verb calls a day, a tenth of the day's verb calls; a walk it replaces costs a `stat` and an `ls` a directory |
| The hop | per door call | two cross-thread calls | 15,000 a day |
| The answer | per door call | one `to_payload` and one JSON encoding on the run loop | at most 16 MiB encoded; about 50 MiB held at once (rows, payload, bytes), beside part 5's 600 MiB a place |
| A batch | per door call | one verb over at most about 40,000 paths, the paths a 1 MiB frame holds; chunked by the engine at its own budget | 10,000 paths of 24 bytes made a 240,059-byte frame (EXECUTED) |
| Bodies | per `read` | at most `DOOR_BODY_BYTES` | 8 MiB |
| Rows | per `glob` or `search` | at most `DOOR_ROWS` | 10,000 |

- **The 10,000-file batch contract through the door.** A door call is a verb, so a batch is bounded by the engines' chunking exactly as the verb is. Through the door the request bounds it: 1 MiB a frame and 16 MiB a run (part 5). So 10,000 paths fit one `stat`, `read`, `delete` or `edit` with `paths`, while 10,000 bodies of 4 KB, 40 MB, do not fit a run's door: bodies a program writes in bulk go through files, one `write` a file (part 4's Cost).
- **A read never waits on a writer.** Each door call is its own verb and commits on its own.
- **No lock and no transaction is held across a door call or a run**, and nothing is added to a write, an index pass or a rebuild.
- **No designed scale cap.** `DOOR_BODY_BYTES` and `DOOR_ROWS` bound one call's answer, as a page does, and a program pages past them by `start` and `after`; neither bounds a corpus, a directory or a file.

## Security

A program is code a caller wrote, run as that caller. The door widens what one call does, never whom it acts as or what it reaches.

- **As whom**: the authority fixed when `Door` is made; no tool takes one, and a frame naming `authority` is `invalid_arguments` before any vfs code runs (EXECUTED, Perl), or refused in Python before any frame (EXECUTED).
- **What it reaches**: what the eight verbs reach for the caller, judged by its rights, every policy and the session's guard; no `exec`, `cli`, rights verb or developer verb (decision 5).
- **A path outside the caller's rights** answers as the caller's own call would: `vfs.not_found` at the first hidden segment, the same for a hidden directory and an absent one (EXECUTED); `glob`, `grep` and `search` return no row the caller may not see (EXECUTED).
- **A column the caller may not see**: a row held at `list` is a bare row for `stat` and refused for `read`, as the verbs answer (part 3).
- **A batch mixing allowed and refused paths**: a `read` answers the allowed rows and one error for each refused path; a `write`, `edit` or `delete` changes nothing and names each refused path (EXECUTED). Each error names only a path the program sent or its first hidden segment, so one refusal tells nothing of another file.
- **Error text**: a verb's message and data are the caller's own answer; a stale guard shows the stored `version` and `vid` of a file the caller may read (EXECUTED). An exception's text never crosses (decision 12).
- **An argument that is not JSON-shaped** is refused by wasiverse before vfs is called: Python's `ToolArgumentError` before a frame, a raw frame's `protocol` or `invalid_arguments` (EXECUTED).
- **What one program can spend**: one verb call a door call, from the run's count, inside its deadline, with bounded answers; a program cannot raise a figure.

## Left as it is

- **The provider of parts 3 and 4**, its record and its errno table.
- **The session's guard**: no keyword is added (decision 13).
- **spec 5 part 7's context**, which stays a tool's.
- **A stored module** gets no door (part 12 decision 10).

## Tests

Each is seen failing before its code, counts or states, and reads no clock. In `tests/programs/test_door.py`, with no program's files: a recording double of `wasiverse.run_async` stands for the run, and calls the functions of the tools it is handed directly, inside the run's coroutine, as a program would.

- `test_the_door_offers_eight_tools_named_as_their_verbs`: the names of `DOOR_TOOLS` are the eight; each tool's schema properties are a subset of its verb's parameter names in `vfs.params.PARAMS` plus `entries`, `start` and `length`, and never `authority`, `provenance`, `request_key`, `allow_scan`, `data` or `executable`; each schema closes its object.
- `test_a_door_call_is_one_verb_as_the_caller_one_charge_and_one_row`: a `search` makes one call of the recording router with the run's authority, one charge, and one call-log row whose parent is the `exec` row and whose `via` is the call's.
- `test_a_batch_of_10000_paths_is_one_door_call`: a `stat` of 10,000 paths makes one verb call and one charge, and as many statements as a direct `fs.stat(paths=...)` of the same paths, counted.
- `test_relative_paths_join_the_runs_directory`: with `cwd="/work"`, `read(path="a.md")` reads `/work/a.md`; `glob(pattern="*.md")` with no `paths` sends `paths=("/work",)`; a pattern is not joined.
- `test_a_refusal_before_the_verb_draws_no_charge`: `read` of 20 paths with `length` 1 MiB, `glob` with `limit` 10,001, and, through a session, `write` with `if_vids` and `edit` with `if_vid`: each answers `vfs.invalid`, with zero charges and zero verb calls.
- `test_reads_default_length_splits_the_body_budget`: one path is sent `range=(0, READ_WINDOW)`; 10,000 paths `range=(0, 838)`.
- `test_a_refused_charge_answers_budget_exhausted_and_stops_the_run`: `verb_calls` 1, two door calls; the second answers `vfs.budget_exhausted` with no verb, and the meter's stop is `verb_calls`.
- `test_the_answer_is_the_payload_without_bytes`: a `read` of a bytes file answers a row with no `data`; 150 refused paths answer at most `LINE_FACTS` errors and a roll-up.
- `test_a_verb_that_raises_is_one_fault_and_one_warning`: a router whose `grep` raises `RuntimeError("/srv")`; the tool answers wasiverse's internal error, and a `Completed` whose record holds that fault gives one `vfs.internal` warning and one `ERROR` line, with no `/srv` in the program's streams.
- `test_a_tool_runs_on_the_run_loop_and_its_verb_on_the_file_systems_loop`: the thread of the tool is a `vfs-programs-*` thread and the verb's the file system's.
- `test_a_cancel_of_the_run_cancels_the_verb_in_flight`: a policy holds a door `write`; the run is cancelled; the verb's task is cancelled, one row is kept, and no verb starts after.
- `test_two_runs_of_two_callers_each_reach_their_own`: two runs at once on two run loops, one as a caller granted a file and one not; each `glob` answers its own caller's rows.
- `test_the_door_is_passed_only_when_asked_and_only_to_a_door_program`: `python3`, `perl` and `node` with `VFS_DOOR=1` each hand the double `tools`, `max_tool_calls` and `max_tool_request_bytes`; `python3` without it, with `VFS_DOOR=0`, and `jq` with it hand none.
- `test_the_one_call_with_the_door_counts_its_keywords`: with the ask, the double's keyword names are exactly part 6's set and the three of decision 19; `tools` is still in `CLOSED_KEYWORDS`, and no row of `PROGRAM_KEYWORDS` names it.
- `test_through_a_session_a_door_read_stamps_and_a_door_write_is_held`: through a session, a door `read` of v1 leaves a stamp; another caller writes v2; a door `write` of that file answers `vfs.conflict.changed` and v2 stays.
- `test_a_policy_refusal_reaches_the_program_as_the_verbs_answer`: a policy denying writes under `/work/deny`; the door `write` answers `vfs.permission_denied.policy` with the policy's words.
- `test_a_door_write_under_an_open_file_leaves_the_files_commit_estale`: `CallerFiles` and `Door` over one file system with no program; a write open of `/w/c.txt`, a door `write` of it, then the close with commit: the close answers `ESTALE`, and the stored body is the door's.

In `tests/programs/test_door_runs.py`, through `exec` and `cli`:

- `test_python_searches_globs_and_writes_through_the_door`, marked `programs("python")` and `slow`: the outcome's script with `VFS_DOOR=1` prints its rows and writes under the version read; without the ask, `from host import tools` exits 1 with `ImportError`.
- `test_perl_calls_the_door_with_a_raw_frame`, marked `programs("perl")`: a `call` frame for `glob` answers the caller's rows; a frame naming `authority` answers `invalid_arguments` with zero verb calls.
- `test_wasiverse_cuts_an_answer_at_its_own_cap`, marked `programs("perl")`: a `read` whose payload passes `WASIVERSE_TOOL_ANSWER_BYTES` answers `too_large` and one under it answers, which pins the constant.

## Scope

In: `src/vfs/programs/door.py` (every name of decision 1, `Door`, `_DOOR`); `src/vfs/programs/words.py` (`Door` made in `run_word`, `_DOOR` set in the run's coroutine, `**door_keywords(...)` at the one call, the tools record's faults in decision 20's line); the two test files named. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and `scripts/docs.sh check`; its CI is the gate.

Out:

- How a door call that a policy asks about stops a run and continues: part 14.
- `exec`, `cli`, the rights verbs and the rest of decision 5: left out.
- `if_vids` on the session's guard, and `if_vid` on its `edit`: choice 5.
- A helper module inside a program: choice 4.
- The JavaScript program's first run: part 11.

## What the docs must say

- `documentation/reference/programs.md`, a section "The door": that `python3`, `node` and `perl` can call eight verbs directly when the run's environment holds `VFS_DOOR=1`; each tool with its arguments and what it gives beyond a file; the answer as the verb's JSON with `success`, `errors` and `rows`; that each call is a verb as the caller, one of the run's `verb_calls`, inside its deadline; the bounds (8 MiB of bodies, 10,000 rows, 1 MiB a request, 16 MiB an answer); relative paths from the run's starting directory; through a session, no `if_vids`; and the outcome's example, with a Perl frame beside it. `cat /bin/python3` prints wasiverse's manual, which names no embedder (wasiverse 224 decision 12), so this page is where a caller reads of the door.
- The glossary gains "Door": "The one call through which a program run by `python3`, `node` or `perl` calls a vfs verb directly, such as `search`, as its caller; asked for by `VFS_DOOR=1`."
- Docstrings of `door.py`: each tool's docstring is what a program reads as `tools.<verb>.__doc__`, so it says the verb's use in one line and each argument; they name no spec.

## Earlier decisions this reverses

- Part 6 decision 11's call gains one spread of keywords, and its decision 20's line counts the tools record's faults; part 6 decision 12's rule that no row names `tools` stands.

## Not checked

- The JavaScript program has never been built here; its `wasiverse:host` was READ.
- jq was not run with `tools=`: its build is not at its pinned digest.
- Every vfs fact was run on SQLite in memory; `search` was run with the lexical leg only, and no Postgres leg was run.
- The prototype probe ran the door without parts 3 to 6 built; its provider was part 9's prototype, whose answer for an `exists` differs from part 4's.
- The memory a door call holds was summed from its parts, not measured.

## Choices to confirm

1. **Whether the door is open by default.** The side taken: closed unless `VFS_DOOR=1` is in the run's environment (decision 18), since opening it for everyone later breaks no program. The other side opens it for every run of the three programs: no variable to learn, one `list` frame only where a program imports `host.tools`; reversing it after a release breaks every script that relies on it.
2. **Which verbs cross.** The side taken: eight (decision 4). The other side gives a program every agent verb, as spec 5 part 7 gives a tool, which brings rights changes and runs inside runs.
3. **Whether a door change updates the run's record.** The side taken: it does not (decision 14), so a program's own file commit after its door write of the same path is told `ESTALE`. The other side moves `seen` to each vid a door call made, which lets that commit overwrite the door's write unseen.
4. **Whether vfs ships a module inside a program.** The side taken: no (decision 21). The other side ships a `vfs` module for Python, JavaScript and Perl that wraps the frames, which needs a package image or a stored import for each.
5. **How a door change through a session is guarded.** The side taken: by the guard's stamps and `if_vid` on `write` and `delete`, with `if_vids` and `edit`'s `if_vid` refused (decision 13). The other side adds `if_vids` to the guard's `write`, `edit` and `delete` and `if_vid` to its `edit`, a change outside `src/vfs/programs/` the plan gives to part 4 alone.
6. **One charge a door call.** The side taken: one, whatever its rows (decision 15), as one verb is one step and one row. The other side charges one a path, which makes a batch cost what its file calls would.

## One line

A program run by `python3`, `node` or `perl` whose environment holds `VFS_DOOR=1` calls eight verbs through wasiverse's door, each one verb as its caller through the run's router, charged once to the run's verb calls, inside its deadline, run on the file system's loop by a hop, and answered as the verb's JSON with bounded bodies and rows.
