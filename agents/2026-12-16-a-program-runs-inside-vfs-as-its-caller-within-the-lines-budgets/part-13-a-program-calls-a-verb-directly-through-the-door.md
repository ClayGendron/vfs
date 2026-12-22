# A program calls a verb directly, such as `search`, through the door, as its caller

Not yet revised to [the plan](plan.md) of 2026-12-22, which stands where the two disagree: see "What changes in each part" there. This part is revised before it is built.

A draft, written on 2026-12-17, reviewed twice ([the review](reviews/part-13-spec-review.md), "Not yet", then "Fit to build") and amended on 2026-12-17 to answer the first, the second review's six Lows written in; nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `76fd9902`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It was read again on 2026-12-18 against wasiverse on `wasiverse-build` at `75c8eeb`, 266 commits later, by reading alone; no probe was run again and the text has not been reviewed since. It is part 13 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), written from decision 8 of [the Python guest](../2026-11-25-the-python-guest-runs-over-wasi-python-as-the-caller/spec.md), read as evidence of intent, from [spec 5's part 7](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-7-a-tools-function-is-handed-a-context-that-carries-the-verbs-as-the-caller.md), and from wasiverse as built. A line marked READ was read in the named file; one marked EXECUTED was run by a probe under [probes/part-13/](probes/part-13/), each beside its output, named here by its subject: the door probe and the frame probe against the built wheel, the verb, holding, levelling and cut probes against vfs, the prototype probe with both in one process, and the review's three.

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

- **Eight verbs cross the door**: `search`, `glob`, `grep`, `stat`, `read`, `write`, `edit` and `delete`, each call one verb judged as the caller, with its row beneath the `exec` row.
- **The answer is the verb's own JSON**; a refusal reads as the caller's own call would. A body comes whole with its `vid`, or as a named range without one.
- **The door is asked for** by `VFS_DOOR=1` in the run's environment, and only `python3`, `node` and `perl` can use it.
- **Every door call draws on the run's verb calls and ends at its deadline**, as a file call does.

## Builds on

- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**, reviewed, not built: the verb in a copy of the call's context (decision 4), one policy step and one row beneath `exec` (5), a stamp through a session (6), the window (11 to 13), a window kept past a change (Security).
- **[Part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, reviewed, not built: `seen` and `made` (decision 10), a commit guarded by the record (11, 13), `ESTALE` (19), the guard's `if_vid` on `write` and `delete` (24).
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, reviewed, not built: `RunBudget` and its `tool_calls` and `tool_request_bytes` rows (decision 2), `RunMeter.charge` (7), `within` (18), a cancelled verb never shielded (19); its Scope "Out" gives this part the door's verbs.
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, reviewed, not built: `run_word` (decisions 9, 10), the router (7), the one call and `CLOSED_KEYWORDS` (11, 12), `run_environment` (15), `LoopHop` (17), the run loops (18), faults shown once (20).
- **[Part 11](part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md)** decision 18 and **[part 12](part-12-exec-of-a-stored-webassembly-module-runs-it.md)** decision 10 hold for a run that does not ask.
- **Spec 5's [part 7](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-7-a-tools-function-is-handed-a-context-that-carries-the-verbs-as-the-caller.md)**, built: its path rule (decision 4, choice 5). Its context is not reused (decision 3).
- **wasiverse as built at `b79f2eb`**: `tools=` on `run_async` (`python/wasiverse/_runner.py:1230-1234`), the tool protocol (`docs/reference/tool-protocol.md`) and host (`_tool_host.py`), and each program's half. No unbuilt wasiverse specification is relied on. At `75c8eeb` the tool path was rewritten around the Rust front door: `run_async(program, args=(), *, ..., tools, gate, max_tool_calls, max_tool_request_bytes, ...)` (`python/wasiverse/_runner.py:86-110`; `tests_wasiverse/public_api.txt:85`); the front door reads each frame, checks it against the tool's schema and the run's budgets, answers `list`, decides whether a call may start and keeps the record (`crates/wasiverse/src/tools/host.rs`, `tools/bound.rs`), and Python runs the gate and the tool it hands out (`python/wasiverse/_door_tools.py:1-9`); `_tool_host.py` was deleted by `818cddd`. The protocol is `docs/wasiverse/tool-protocol.md`, version 1, unchanged in its frames and kinds. `wasiverse.tools` keeps the same public names, `tool`, `Tool`, `ToolCall`, `ToolError`, `ToolDenied`, `ToolOutcome`, `ToolRecord`, `stubs` and `PROTOCOL` (`public_api.txt`, "module wasiverse.tools"), and `Completed.tools` is still a `ToolRecord` (`python/wasiverse/_run.py:179`).

## What this part asks of wasiverse

Nothing. The door is built today, and the one figure of it vfs reads, the 16 MiB cap on an answer (at `75c8eeb`, `RESPONSE_BYTES`, `crates/wasiverse/src/tools/host.rs:17`), is written by vfs as a constant of its own and pinned by a test against a run (decision 15), as part 6 writes `PYTHON_RUNTIME_DIR`.

## Terms

The plan's terms hold, and those of parts 3 to 6. This part adds four.

- **A door call**: one `call` frame a program sends through the door, answered by one of the eight tools.
- **A frame**: one JSON object sent through the door, either way (READ, `tool-protocol.md`, "Frames"; at `75c8eeb`, `docs/wasiverse/tool-protocol.md:22-46`).
- **The door's verbs**: the eight verbs of decision 4.
- **The ask**: the variable `VFS_DOOR` set to `1` in a run's environment.

## What the code does today

### wasiverse

EXECUTED, the door probe and the frame probe, through `run_async` with `async` tools:

- **Calls.** Python's `from host import tools` sends one `list` frame and makes one synchronous function per tool; Perl's `Host::Door::call` and JavaScript's `call` (READ) take and return frame bytes. Without `tools=` each fails. Only `python`, `js` and `perl` declare the door (`has_host_door`, `artifacts.toml:13`, `:61`, `:90`, READ). At `75c8eeb`, READ: Python's `host` package is unchanged since `b79f2eb` (`recipes/guest/host/`); JavaScript and Perl gained calls by name (`42b46a6`): `const { tools } = require("wasiverse:host")` then `tools.<name>({...})`, and `Host::Tools->name(key => value)`, each asking for the list once, as Python does (`docs/wasiverse/tools.md:234-249`); Perl's raw `Host::Door::call` remains beneath it (`guests/perl/recipes/Host/Tools.pm:85`). The catalogue rows are `artifacts.toml:13`, `:63`, `:103`, and Python's `Program` carries the key as `tools` (`crates/wasiverse/src/program.rs:113`).
- **Where a tool runs and what its exception becomes.** An `async` tool runs on the loop awaiting `run_async`. `ToolError` crosses with its message; any other exception as "<tool> failed (internal error)", its text kept in the record alone, which lists the first 1,000 frames (`_RECORD_OUTCOMES`, `_tool_host.py:97`, READ). At `75c8eeb`, READ: an `async` tool still runs as a task on the loop that awaits `run_async`, and any other on a thread of its own (`python/wasiverse/_door_tools.py:408-445`); the words are the front door's, "<tool> failed (internal error)" (`crates/wasiverse/src/tools/host.rs:513`), and the record keeps the first 1,000 frames (`RECORD_OUTCOMES`, `host.rs:21`).
- **Time.** A tool still waiting at `deadline_s` is cancelled and the run ends "trapped deadline", and a cancel of `run_async` cancels the tool at once; so a door call, unlike a file call in flight, is bounded by wasiverse's own deadline. At `75c8eeb`, READ and not run: the front door bounds each call (`818cddd`, `a1af119`). A call waits at most its tool's `timeout_s` or the time to the run's deadline less 20 ms, the sooner (`crates/wasiverse/src/tools/bound.rs:20-22`, `:134-143`). Past that the program is answered `timeout` (`ToolTimeout`) and runs on, the tool's task is cancelled, and the call counts as left running until the task ends (`_door_tools.py:436-445`). A call is refused `timeout` before its tool when the deadline is that near or four calls are left running, and `cancelled` once the run is cancelled (`bound.rs:113-130`; `docs/wasiverse/tools.md:232`). A cancel of `run_async` still cancels the tool's task at once (`_door_tools.py:437-439`). So the door call is still ended by wasiverse, 20 ms before the deadline, with the program answered rather than the run ended then.
- **Size.** A request frame over 1 MiB is refused `too_large` before it is read; an answer over 16 MiB encoded is refused `too_large` after the tool ran (`_tool_host.py:93-94`; at `75c8eeb`, `crates/wasiverse/src/tools/host.rs:15`, `:17`, and answers are encoded as ASCII JSON, `docs/wasiverse/tool-protocol.md:106`).
- **Counts.** `max_tool_calls` counts every frame, `list` and refused frames included; past it a frame is `budget_exceeded`, the tool is not called, and the program runs on. Python's fourth call reaches the tool under `max_tool_calls` 5, not 4; Perl's, sending only `call` frames, under 4 (the frame probe). Door calls are no file calls. At `75c8eeb` every frame still counts, the `list` frame included, 1,000 by default (`docs/wasiverse/tool-protocol.md:104`, `:84`); a Perl or JavaScript program that calls by name now sends one `list` frame as Python does, and only a raw `Host::Door::call` sends none. Not run again.
- **Shapes.** Python refuses an unknown keyword or a value that is not JSON before any frame; a raw frame with a key the schema does not name, such as `authority`, is answered `invalid_arguments`.

### vfs

- **A verb's answer has a JSON form**, `Outcome.to_payload(include_bytes=, max_errors=)`, errors rolled up past `max_errors` (READ, `src/vfs/results/envelope.py:342-384`).
- **What the verbs answer a named caller** (EXECUTED, the verb probe): a batch `read` answers each readable row and one error per refused path; a batch `write` with one refused path writes nothing and names each refused path; an error beneath a hidden directory names its first hidden segment, as one beneath an absent directory does; `glob`, `grep` and `search` return only rows the caller may see; a stale `if_vid` answers `vfs.conflict` with the stored `version` and `vid`.
- **A ranged `read` hands a part with the file's true `vid`, and a guarded write puts it back as the whole file.** A `read` of a 20,000,000-byte file at `range=(0, 838860)`, written back with a line added under that `vid`, left the file at 838,865 bytes (EXECUTED, the cut probe, E; the review's cut probe at 1 MiB for one path).
- **The tree's ambient ceilings** (`src/vfs/deadline.py`): `verb_ceilings(read_bytes=, edit_bytes=, glob_max_count=, search_limit=, …)` and `row_ceiling(n)` tighten a context, the tighter of two always binding. Under `read_bytes`, a batch `read` admits whole rows until the next would pass it, drops the rest with one `truncated` warning, and always admits the first body whole; `edit_bytes` refuses an edit's result after the body was fetched (EXECUTED).
- **What one call of each verb holds**, measured as Python's memory by `tracemalloc`, is the Cost's table (EXECUTED, the holding and levelling probes).
- **The session's guard** has the eight verbs (`src/vfs/session_guard.py:287-567`, READ): `stat`, `glob`, `grep` and `search` pass every keyword; `read` takes `columns` and `range`; `write`, `edit` and `delete` take no `if_vids`, and `edit` no `if_vid` (`:310-400`); part 4 adds `if_vid` to `write` and `delete` alone.
- **No module of `src/vfs/mcp/` can be imported without the `mcp` extra** (`src/vfs/mcp/schemas.py:33-37`). MCP runs every call, `exec` included, inside `wire_ceilings()` and `row_ceiling(WIRE_LIST_ROWS)` (`verb_tool.py:142-153`, `:242`; `line_tool.py:168`, READ).

## The problem

Part 3 gives a program the caller's files and nothing else. A program that wants the five files most like a query must read the whole tree, and one that wants every `*.csv` beneath a folder walks it, a `stat` and an `ls` a directory, where `glob` answers in 4 statements. vfs must offer verbs through wasiverse's door without widening whom the program acts as or what it reaches, without a call that outlives the run or holds the file system's loop, without one call holding memory in proportion to the corpus, and without handing a part of a file that a guarded write puts back as the whole.

## Decisions

### What the door is

1. **The door is `src/vfs/programs/door.py`.** It makes `DOOR_TOOLS`, the eight wasiverse tools, once when it is imported; `Door`, one run's state; the protocol `DoorRouter`; `DOOR_PROGRAMS`; `DOOR_ASK`; `door_keywords`; and the figures `DOOR_BODY_BYTES`, `DOOR_ROWS`, `DOOR_PAGE`, `DOOR_SEARCH_LIMIT` and `WASIVERSE_TOOL_ANSWER_BYTES`. Reason: the plan's row.
2. **A door call is the program's own call, held as its file calls are.** Each is one verb of the run's router, the kernel or the session's guard, as the run's caller, in a copy of the `exec` call's context, so it is one policy step and one row whose parent is the `exec` row, with the call's `via` (part 3 decisions 4 and 5). Reason: the plan's choice 6; a program is code a caller wrote. Decided 2026-12-18, a ruling: everything a program calls goes through the session of its `exec` and the public verbs, so that a rewind treats a program as it treats a line. A door change through a session is therefore filed under the session and the turn of the `exec`, as a file call's change is, and a rewind puts it back; a door `read` leaves a stamp a rewind removes with its turn (part 4 decision 26). Nothing is added for it: the door calls the guard's verbs in a copy of the `exec` call's context.
3. **The door does not reuse spec 5 part 7's context.** Its verbs pass no session guard, end by the call's end, and run on the kernel's loop from the body's own thread; a door call passes the guard, ends with the run and hops from a run loop. Reason: reusing it would file a program's call as host code; its path rule is shared (decision 6).
4. **The door's verbs are eight**, each a tool named as the verb, called in Python as `tools.<verb>`:

    | Tool | Arguments, each optional unless marked | What it gives that a file call does not |
    |---|---|---|
    | `search` | `query` (required), `limit` = 10, `paths`, `globs`, `globs_not`, `ext`, `ext_not`, `columns` | a ranked answer |
    | `glob` | `pattern` (required), `paths`, `kind`, `globs_not`, `ext`, `ext_not`, `case_mode`, `after`, `limit` = `DOOR_PAGE`, `columns` | every match in one call, paged by `after` |
    | `grep` | `pattern` (required), `paths`, `globs`, `globs_not`, `ext`, `ext_not`, `case_mode`, `fixed_strings`, `word_regexp`, `invert_match`, `output_mode` = `"files"`, `max_count`, `columns` | the store's index, where files read every body |
    | `stat` | `path` or `paths`, `columns` | many rows in one call, with `vid` and `version` |
    | `read` | `path` or `paths`, `columns`, `start` = 0, `length` | many bodies in one call, each whole with its `vid` (decision 9) |
    | `write` | `path` and `content`, or `entries` (a map from path to text); `if_vid`, `if_vids`, `if_absent`, `append`, `parents` | a write under a version the program names, and a batch |
    | `edit` | `path` (required), `old` and `new` (required), `replace_all`, `if_vid` | a replacement of text in one file, guarded |
    | `delete` | `path` or `paths`, `cascade` = false, `if_vid`, `if_vids` | a batch, guarded |

    Each argument has the verb's meaning and default but where the table names another. `paths`, `entries` and `if_vids` hold at most `DOOR_ROWS`, 10,000, items. No tool takes `authority`, `provenance`, `request_key`, `verify`, `version`, `allow_scan`, `data` or `executable`. Reason: `request_key` is for a caller that resends (part 4 decision 25); `allow_scan` reads the corpus, which the deployment forbids per call; bytes and the bit are a file's. `edit` takes one path: the verb fetches each body whole before it edits (`write_checks.py:101-104`), and a batch edit held 3.2 to 4 times the stored bytes of its paths (EXECUTED, the review's holding probe); a batch of text changes is a loop of door calls or of files. `cascade` is false, as `rm` without `-r` and part 4 decision 17. 10,000 items is the batch contract; a larger batch is two calls.
5. **Every other verb is left out, each for its reason.**
    - `exec` and `cli`: a run started from a run would wait for a run place while holding one (part 5's Scope "Out"); left out, no bound on recursion is needed.
    - `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member`: a rights change is a person's act, and one open posture change held every call on a mount (`AGENTS.md`, the concurrency row).
    - `destroy` and `accept_body`: developer verbs (`DEVELOPER_OPS`, `src/vfs/ops.py:286-292`).
    - `ls`, `tree`, `mkdir`, `move`, `copy`, `chmod`: a file call already lists, makes a folder and renames (parts 3 and 4), and `glob` gives a listing's rows with their columns. `copy` of a folder of 20,000 files held 79.2 MB, `move` 25.6 MB and `ls` 58.4 MB (EXECUTED), which a door would have to bound.
    - `versions`, `restore`, `mkedge`, `rmedge`, `traverse`: no file call needs them, and each is additive later.
    Reason: the smallest set that gives what files do not; adding a tool later breaks no program, removing one does.

### How a call is made

6. **A relative path in an argument is joined to the run's directory, and `glob`, `grep` and `search` given no `paths` read that directory.** The directory is the `cwd` handed to the run (part 6 decision 14), joined by `vfs.shell.invocation.absolute` (`src/vfs/shell/invocation.py:425`) over `path`, each of `paths`, each key of `entries` and of `if_vids`; a pattern is not joined. Reason: spec 5 part 7 decision 4 and its choice 5.
7. **`Door(router, kernel, authority, cwd, *, charge, loop)` is made in `run_word` beside `CallerFiles`, inside the `exec` call.** `router: DoorRouter`, a protocol in `door.py` naming the eight verbs with the keywords both the kernel and `SessionGuard` take: `if_vid` on `write` and `delete` (part 4 decision 24), no guard keyword on `edit`, and no `if_vids`. `run_word` hands the kernel, or the session's `SessionGuard` itself, never part 4's `SessionRouter`, whose protocol has no `search`, `glob`, `grep` or `edit`. `kernel` is the router itself when it is the kernel and `None` through a session; `if_vids` and `edit`'s `if_vid` are sent through it alone (decision 13). `charge` is `meter.charge`; `loop` the file system's loop. It takes `contextvars.copy_context()` when made. Reason: one run's state in one object, typed so `ty` checks each call.
8. **A door call runs in four steps.** (a) On the run loop the tool checks its arguments (decisions 4, 9, 10 and 13) and joins paths; a refusal there answers the verb's `vfs.invalid` payload with no charge and no verb. (b) It sends one coroutine to the file system's loop and awaits it, as `LoopHop` does. (c) On that loop the coroutine calls `charge()`; an `Errno` answers a `vfs.budget_exhausted` outcome, "the run stopped at its verb_calls budget of N", with no verb; otherwise it creates the verb's task with `context=self._context.copy()` and awaits it. The task runs inside `row_ceiling(DOOR_ROWS)` and `verb_ceilings(read_bytes=DOOR_BODY_BYTES, edit_bytes=DOOR_BODY_BYTES, glob_max_count=DOOR_ROWS, search_limit=DOOR_SEARCH_LIMIT)`, set inside the copied context, so a ceiling the `exec` call already carried binds too and the tighter answers: through MCP, `wire_ceilings()` and `row_ceiling(WIRE_LIST_ROWS)`, so a door `read` admits 4 MiB of bodies, not 8. (d) Back on the run loop, the tool applies decision 9 to a `read` and returns `answer.to_payload(include_bytes=False, max_errors=LINE_FACTS)`. Reason: a cancel of the tool cancels the verb's task (part 6 decision 17); the charge runs on the loop part 5 decision 7 names; the ceilings are the tree's own, and tighter-wins keeps a program from widening what its surface gave its caller. After part 14's `Stop.asked`, `ECANCELED` answers a `vfs.cancelled` outcome, "the run is ending", and a verb whose answer is interrupted answers the same and sets `Stop.asked` (added on 2026-12-17 after the review of part 14).

### What a call answers

9. **`read` hands each body whole with its `vid`, or as the range the program named without one.** The door always sends `range=(start, length)`, `length` defaulting to `DOOR_BODY_BYTES`, 8 MiB; a `length` over it answers `vfs.invalid`, "read: ask for at most 8388608 bytes a call", with no verb. A `start` above 0 with no `length` answers `vfs.invalid`, "read: give length with start", with no verb. Under decision 8's `read_bytes`, the verb drops the rows past 8 MiB with one `truncated` warning; a program learns which by the paths that have no row. A row is whole when `range_start` is 0 and `range_length` is at least `size_bytes`. A row that is not whole, where the program gave no `length`, is replaced by one error at its path, kind `vfs.budget_exhausted.truncated`, "read: <path> is <size_bytes> bytes; read it with start and length". Where the program gave a `length`, it keeps its body and range fields and loses its `vid`. So a body arrives with a `vid` only whole, and `row["vid"]` on a part raises `KeyError` before any write. Reason: EXECUTED, the cut probe: a 6 MB file came whole and its write back kept every byte; a 20 MB file with no `length` was one error; with a `length` of 1 MiB the outcome's write back raised `KeyError` and wrote nothing; the unamended call cut a 20 MB file to 838,865 bytes. A `vid` from `stat` or from an earlier whole read guards whatever is written as the whole file, so a program that writes a part back under it cuts the file, as the same verbs called directly would (EXECUTED, the review's second cut probe: a part of a 10,000,000-byte file written under the `vid` from `stat` left 1,000,005 bytes). One 8 MiB body held 25.3 MB (EXECUTED). A row whose `source` is `bytes` is handed without `content` and with its `vid`, and is not judged whole or part: its `content` is a rendering, not the body, and a write of it would replace the bytes; a program reads a bytes file through a file.
10. **`glob` takes a `limit` of at most `DOOR_ROWS`, 10,000, default `DOOR_PAGE`, 1,000; `search` a `limit` of at most `DOOR_SEARCH_LIMIT`, 1,000; `grep` answers `files` or `count`.** A larger `limit`, or `output_mode` `"lines"`, answers `vfs.invalid` with no verb, the `grep` refusal saying "grep: through the door, ask for files or count, then read the files". Reason: `glob`'s verb has no default limit (`src/vfs/base.py:2909-2925`); 1,000 is the shell's `LISTING_PAGE`. `search` takes MCP's bound, "so vector recall stays bounded per request" (`verb_tool.py:69-70`), as the door's own constant because `vfs.mcp` needs its extra; raising it later breaks no program. `grep`'s `lines` held 843.9 MB for 50 MiB scanned, and nothing bounds the lines it matches, where `files` and `count` levelled at about 70 MB (EXECUTED); a program then reads the files named, under decision 9. Choice 7 gives the other side.
11. **The answer is the verb's payload, without bytes, with at most `LINE_FACTS` errors before a roll-up.** It is a JSON object holding `success`, `ops`, `errors` and the verb's rows; a `search` adds `legs`. A refused call answers the same object with `success` false; the door raises nothing for a verb's answer. Reason: the JSON form MCP carries; a refusal is an answer.
12. **A verb that raises is the program's `ToolError`, and is counted by the door.** `Door._call` catches any exception of the verb's task but `CancelledError`, logs it once at `ERROR` on `vfs.programs` with the tool, its type and first line, adds one to `Door.faults`, and raises `ToolError("<tool> failed (internal error)")`. `run_word` gives the `Run` one `vfs.internal` warning where `files.faults` or `door.faults` is not empty. wasiverse's record, which lists the first 1,000 frames, is not read. Reason: a run may make 10,000 door calls, and a fault at the 1,001st must be shown; no exception's text reaches a program (part 5 decision 23).

### Guards

13. **Through a session, a door change carries the guard's stamps; `if_vids`, and `edit`'s `if_vid`, are refused there.** Through the kernel every guard keyword of decision 4 is sent as given. Through the guard, `write` and `delete` send `if_vid` by part 4 decision 24; a call naming `if_vids` answers `vfs.invalid`, "through a session, a batch is held to the session's stamps; send one path a call with if_vid to hold it to what this program read", and an `edit` naming `if_vid` "through a session, an edit is held to the session's stamps", with no charge, since the guard takes no such keyword (READ, `session_guard.py:310-400`). Reason: the guard's keywords are part 4's to add; refusing a guard the program asked for is safer than dropping it.
14. **A door change shares nothing with the run's record, and parts 3 and 4 keep every interleaving safe.** The door neither reads nor writes `seen`, `made`, a pending body or a window. So:
    - a file the program holds open to write, changed by the door, refuses the file's commit at the close with `ESTALE` (part 4 decisions 13 and 19), and the door's write stands; EXECUTED with the prototype provider, whose close answered `EEXIST` where part 4 answers `ESTALE`;
    - a file read through a handle and then changed by the door reads on from the window already fetched and answers `ESTALE` at the next fetch (part 3 decision 12; EXECUTED);
    Reason: the program learns of each overlap at once, and no version is replaced unseen by a door change that names `if_vid` or `if_vids`; a door change that names neither replaces what is stored, as the same verb called directly does. Choice 3 gives the other side.

### Budgets

15. **A door call draws one charge, whatever its rows; it ends at the run's deadline; its answer is at most `WASIVERSE_TOOL_ANSWER_BYTES`, 16 MiB.** A batch is one verb, one step and one row (part 5 decision 7). `within` and wasiverse's `deadline_s` cancel the verb in flight (part 5 decisions 18, 19). At `75c8eeb` wasiverse cancels the tool's task 20 ms before `deadline_s` and answers the program `timeout`, and it refuses a call after four are left running; a door verb is never shielded (part 5 decision 19), so a cancelled tool ends with its verb and is not left running (READ, `crates/wasiverse/src/tools/bound.rs:17-22`, `python/wasiverse/_door_tools.py:436-445`; not run). `WASIVERSE_TOOL_ANSWER_BYTES: Final = 16 << 20` is pinned by a run. Part 5's `tool_calls` is `verb_calls + 2`, so the door call past the run's count reaches the meter, answers `vfs.budget_exhausted` and stops the run 137 at `verb_calls`, as a file call does: Python's import spends one frame on `list`, and its call N+1 is frame N+2 (EXECUTED, the frame probe: under N+1 it is `budget_exceeded`, under N+2 it reaches the tool; a Perl program sending no `list` frame reaches it under either). At `75c8eeb` JavaScript's `tools` and Perl's `Host::Tools` also spend one `list` frame (`42b46a6`), so the rule is the same for the three programs; a raw `Host::Door::call` still sends none (READ, not run). wasiverse's count then binds only frames that make no charge: `list` frames and pre-verb refusals. A program that sends further `list` frames, or calls refused before the verb, spends wasiverse's count without the meter's, so it can meet `budget_exceeded` before the meter's stop; it makes no verb past `verb_calls`, and its run ends at its own exit, its fuel or its deadline. `tool_request_bytes`, 16 MiB, bounds a run's request frames. Reason: the stop must be the meter's, so a door-only run ends 137 as a file-only run does.
16. **A tool runs on the run loop, and its verb on the file system's loop.** The run loop is the `vfs-programs` thread's loop that awaits `run_async` (part 6 decision 18). Reason: EXECUTED, the prototype probe; part 2 decision 21. At `75c8eeb` an `async` tool is still a task created on the loop that awaits `run_async` (READ, `python/wasiverse/_door_tools.py:432`).

### Who has the door, and how it is asked for

17. **`DOOR_PROGRAMS` is `{"python", "js", "perl"}`, the programs whose catalogue row declares the door.** A word whose program is not in it never gets `tools=`; a test pins `DOOR_PROGRAMS` to the programs whose catalogue row has `has_host_door` true, by part 2's reading of the catalogue, which at `75c8eeb` reads it as `Program.tools` from `wasiverse.catalog()` (READ, `crates/wasiverse/src/program.rs:113`; `public_api.txt`, `Program`). Reason: `artifacts.toml:13`, `:61`, `:90` (at `75c8eeb`, `:13`, `:63`, `:103`); `tools=` reaches nothing in the others.
18. **The door is off unless the run's environment holds `VFS_DOOR=1`.** `DOOR_ASK: Final = "VFS_DOOR"`. It is read from the mapping `run_environment` returns (part 6 decision 15) and handed to the program as given; any other value leaves the door closed, and the ask is ignored for a program not in `DOOR_PROGRAMS`. A line asks by prefix or `export`; a direct call by `env=`, which passes its whole environment (part 6 decision 15). The ask is the caller's alone: a program cannot set it, and a `#!` line cannot carry it, since part 10 decision 3 names a word only as `/…/env WORD`. A policy refuses the door by denying an `ExecStep` whose `env` holds `VFS_DOOR=1` (`src/vfs/steps.py:718-724`); each door call is still judged at its own step. Reason: opening the door for every run later breaks no program, while closing it later would; choice 1.
19. **`door_keywords(program: str, environment: Mapping[str, str], budget: RunBudget) -> dict[str, object]` is part 6's one call site's only new input.** It returns `{}` unless the program is in `DOOR_PROGRAMS` and the ask is set, and then `{"tools": DOOR_TOOLS, "max_tool_calls": budget.tool_calls, "max_tool_request_bytes": budget.tool_request_bytes}`. `RunBudget.keywords(meter)` never returns `max_tool_calls` or `max_tool_request_bytes`; `door_keywords` alone hands them, so the two spreads share no key. Part 6 decision 11's call gains `**door_keywords(program, environment, budget)`. `tools` stays in `CLOSED_KEYWORDS`, so no row of `PROGRAM_KEYWORDS` may name it. No `gate=`, `results=` or `figures=` is passed. Reason: part 6 decision 12 gives `tools=` to this part through that site; vfs judges each call inside the verb, so wasiverse's gate would be a second judge.
20. **`DOOR_TOOLS` are made once in the process, and each finds its run's `Door` in the context variable `_DOOR`, set by the run's coroutine before it awaits `run_async`.** `_DOOR` has no default; a tool called outside a run raises `LookupError`, which wasiverse answers as an internal error, so a tool never acts without its run's caller (at `75c8eeb`, READ: an exception that is not a `ToolError` is answered "<tool> failed (internal error)", `python/wasiverse/_door_tools.py:133-142`, `crates/wasiverse/src/tools/host.rs:513`). Reason: a run should not pay for eight schemas; a tool's task inherits the run's context (EXECUTED: two callers' runs at once each answered its own caller's `glob`).
21. **vfs ships nothing inside a program.** Python's `host.tools` is wasiverse's, in the Python set's `python-stdlib.zip` and its `MANIFEST`, which `run_async` requires of a run handed `tools=` (`_runner.py:850-853`), so part 2's pin of the set carries it. At `75c8eeb` that check is gone with the old driver; no code reads the set's `MANIFEST` for the package before a run with tools, and the package is built into the set from `recipes/guest/host/` (READ). The pin still carries it; a set without it would fail at the program's `from host import tools`, not before the run. A stored `host.py` beside a script comes after the runtime under `local_imports` (part 9 decision 2), so it never shadows `host`. Reason: a vfs module inside a program would need a package image or a stored import. Choice 4 gives the other side.

### What part 14 is handed

22. **Every door call is judged in one place, the verb's own policy step, reached from `Door._call` on the file system's loop.** A policy's refusal answers the program the verb's payload with the kind `vfs.permission_denied.policy` and the words "Refused by a policy: <reason> (policy <name>)" (EXECUTED). The program is blocked inside its door call while the verb is judged. How a policy that asks stops the run and continues it is part 14's.

## Cost

The multiplier is the verb call, about 150,000 a day. On the *assumption* that each of the plan's 1,500 runs a day asks and makes 10 door calls, that is 15,000 door calls a day, a tenth of the day's verb calls.

| Verb | What bounds one call's holding and answer | Measured (EXECUTED) |
|---|---|---|
| `read` | `DOOR_BODY_BYTES`, 8 MiB of bodies, by the range and `read_bytes`; at most `DOOR_ROWS` paths | 25.3 MB held for one 8 MiB body; 17.6 MB for 200 bodies of 41,943 bytes |
| `write` | the 1 MiB request frame; at most `DOOR_ROWS` entries | 5.2 MB held for 1 MB of entries |
| `edit` | the one file it names, fetched whole, on every surface; `edit_bytes` refuses a result over 8 MiB | 100.1 MB for a 20 MB file; 60.1 MB when refused |
| `delete` | nothing in proportion to the tree: the engine deletes by statement | 0.2 MB and 15 statements for 20,000 files |
| `stat` | `DOOR_ROWS` paths, about 500 bytes a row; `columns` carry no body | 5.0 MB answer at 10,000 paths |
| `glob` | `DOOR_ROWS` rows, by `limit`, `glob_max_count` and `row_ceiling` | as `stat` |
| `search` | `DOOR_SEARCH_LIMIT` rows; its own scoring, on every surface | levels at about 101 MB from 100 MiB scoped on |
| `grep` | `files` and `count` only; bodies fetched 32 MiB a batch, at most 25,000 candidates (`SCAN_TIER_BUDGET`), 10 s (`WALL_TIME_BUDGET`) | levels at about 70 MB from 100 MiB scanned on |

- **Every answer** is at most 16 MiB encoded; a larger one is computed and refused, a bounded waste.
- **`edit` is bounded by the file, not the door**, about five times it, as on MCP and in a line; the kernel's whole-body fetch is the direction, and a `stat` first would be a second verb.
- **A door call's holding takes the place of a commit's, never beside it.** A program's calls are made one at a time, so a door call's holding, at most about 101 MB for `search` and 25 MB with a 16 MiB answer for `read` on SQLite, takes the place of part 4's commit term of 256 MiB in part 5's 600 MiB a place; `RUN_PLACES` door calls at once hold at most about 1.6 GB, inside part 5's 9.4 GiB. An `edit` of a file of F bytes holds about 5F, the one holding no door figure bounds, as on every surface.
- **`search`'s holding is the verb's own**, levelling on SQLite; Postgres was not measured.
- **One `delete` with `cascade` true removes a folder's whole tree in one door call and one charge**, as a line's `rm -r` is one verb. So `verb_calls` bounds a run's calls, the 16 MiB of requests the paths it names, and the deadline its time; none bounds the rows one call reaches.
- **The 10,000-file batch contract.** 10,000 paths fit one `stat`, `read` or `delete`; 10,000 bodies of 4 KB do not fit a run's 16 MiB of requests, so bulk writes go through files (part 4's Cost).
- **A read never waits on a writer.** Each door call is its own verb; no lock or transaction is held across a door call, and nothing is added to a write, an index pass or a rebuild.
- **No designed scale cap.** `DOOR_BODY_BYTES`, `DOOR_ROWS` and `DOOR_SEARCH_LIMIT` bound one call, as a page does; a program pages past them by `start`, `after` and a second call; none bounds a corpus, a directory or a file.

## Security

A program is code a caller wrote, run as that caller. The door widens what one call does, never whom it acts as or what it reaches.

- **As whom**: the authority fixed when `Door` is made; a frame naming `authority` is `invalid_arguments` before any vfs code runs (EXECUTED).
- **What it reaches**: what the eight verbs reach for the caller, judged by its rights, every policy and the session's guard, inside the ceilings of the surface the `exec` came through; no `exec`, `cli`, rights verb or developer verb (decision 5).
- **A path outside the caller's rights** answers as the caller's own call would, the same for a hidden directory and an absent one; `glob`, `grep` and `search` return no row the caller may not see, and `search`'s `legs` were equal with and without 50 hidden files holding the query (EXECUTED).
- **A batch mixing allowed and refused paths** answers the allowed rows, or changes nothing, and names only a path sent or its first hidden segment (EXECUTED).
- **Error text** is the caller's own answer; an exception's text never crosses (decision 12).
- **A part of a file is never handed with a `vid`** (decision 9), so the guarded write the docs teach cannot put a part back as the whole.
- **Through a session, a batch `write` or `delete` is held to the session's stamps alone**; another call of the session that reads a newer version moves the stamp, so such a batch can replace a version the program did not read. A program that must hold a change to what it read sends one path a call with `if_vid`. Adding `if_vids` to the guard is additive, and is choice 5's other side.
- **What one program can spend**: one verb call a door call, inside its deadline, with bounded answers; a program cannot raise a figure.

## Left as it is

- **The provider of parts 3 and 4**, its record and its errno table.
- **The session's guard**: no keyword is added (decision 13).

## Tests

Each is seen failing before its code, counts or states, and reads no clock. In `tests/programs/test_door.py`, a recording double of `wasiverse.run_async` calls the tools it is handed directly, inside the run's coroutine.

- `test_the_door_offers_eight_tools_named_as_their_verbs`: each tool's schema properties are a subset of its verb's parameters in `vfs.params.PARAMS` plus `entries`, `start` and `length`, never one decision 4 excludes; `edit` has no `paths`; each schema closes its object.
- `test_door_programs_are_the_catalogues_door_programs`: `DOOR_PROGRAMS` equals the programs whose catalogue row has `has_host_door` true, read at `75c8eeb` as the names of `wasiverse.catalog()` whose `Program.tools` is true.
- `test_a_door_call_is_one_verb_as_the_caller_one_charge_and_one_row`: a `search` makes one router call with the run's authority, one charge, and one row beneath the `exec` row with the call's `via`.
- `test_a_batch_of_10000_paths_is_one_door_call`: a `stat` of 10,000 paths is one verb call, one charge and as many statements as a direct `fs.stat`; 10,001 paths answer `vfs.invalid` with no charge.
- `test_relative_paths_join_the_runs_directory`: with `cwd="/work"`, `read(path="a.md")` reads `/work/a.md`, and `glob(pattern="*.md")` sends `paths=("/work",)` and the pattern as given.
- `test_a_refusal_before_the_verb_draws_no_charge`: `read` with `length` 8 MiB + 1, `read` with `start` 1 and no `length`, `glob` with `limit` 10,001, `search` with `limit` 1,001, `grep` with `output_mode="lines"`, and, through a session, `write` with `if_vids` and `edit` with `if_vid`: each answers `vfs.invalid`, with zero charges and zero verb calls.
- `test_a_cut_body_is_an_error_not_a_row`: 10 paths, one of 20,000,000 bytes, with no `length`: that path has no row and one `truncated` error, and the nine others are whole, each with its `vid`.
- `test_a_named_range_hands_a_part_without_its_vid`: one path of 20,000,000 bytes with `length` 1 MiB: one row, its body 1 MiB, `range_start`, `range_length` and `size_bytes` present, and no `vid`; the same file at 6,000,000 bytes with no `length` is one whole row with its `vid`.
- `test_reads_bodies_stop_at_the_body_budget`: ten files of 1,049,000 bytes answer seven whole rows and one `truncated` warning.
- `test_the_doors_ceilings_bind_the_verbs_task`: the recording router sees `current_verb_ceilings()` with `read_bytes` and `edit_bytes` 8 MiB, `glob_max_count` 10,000 and `search_limit` 1,000, and `current_row_ceiling()` 10,000.
- `test_an_exec_through_mcp_carries_its_ceilings_into_the_door`: inside `wire_ceilings()` and `row_ceiling(WIRE_LIST_ROWS)`, a door `search` of limit 1,000 answers, and a door `read` of 200 stored files of 41,943 bytes answers 100 whole rows and `truncated`.
- `test_a_refused_charge_answers_budget_exhausted_and_stops_the_run`: `verb_calls` 1, two door calls; the second answers `vfs.budget_exhausted` with no verb, and the meter's stop is `verb_calls`.
- `test_the_answer_is_the_payload_without_bytes`: a bytes file's row has no `data`; a rendered bytes file's row has no `content`, keeps its `vid`, and has no `truncated` error; 150 refused paths answer `LINE_FACTS` errors and a roll-up.
- `test_a_verb_that_raises_is_one_fault_and_one_warning`: a router whose `grep` raises `RuntimeError("/srv")`; the tool raises `ToolError`, `door.faults` holds one, one `ERROR` line is logged and the `Run` has one `vfs.internal` warning, with no `/srv` in the program's streams; a fault at the 1,001st door call is logged.
- `test_a_tool_outside_a_run_acts_for_no_one`: a tool called with no `_DOOR` set raises `LookupError` and makes no verb call.
- `test_a_tool_runs_on_the_run_loop_and_its_verb_on_the_file_systems_loop`: by thread name.
- `test_a_cancel_of_the_run_cancels_the_verb_in_flight`: a policy holds a door `write`; the run is cancelled; the verb's task is cancelled, one row is kept, and no verb starts after.
- `test_two_runs_of_two_callers_each_reach_their_own`: two runs at once, one caller granted a file and one not; each `glob` answers its own caller's rows.
- `test_the_door_is_passed_only_when_asked_and_only_to_a_door_program`: `python3`, `perl` and `node` with `VFS_DOOR=1` each hand the double `tools`, `max_tool_calls` and `max_tool_request_bytes`; `python3` without it, with `VFS_DOOR=0`, and `jq` with it hand none.
- `test_the_one_call_with_the_door_counts_its_keywords`: with the ask, the double's keyword names are exactly part 6's set and the three of decision 19; each keyword name appears in exactly one of `budget.keywords(meter)` and `door_keywords(...)`; `tools` is still in `CLOSED_KEYWORDS`, and no row of `PROGRAM_KEYWORDS` names it.
- `test_through_a_session_a_door_read_stamps_and_a_door_write_is_held`: the router handed is the session's `SessionGuard`; a door `read` of v1 leaves a stamp; another caller writes v2; a door `write` of that file answers `vfs.conflict.changed` and v2 stays.
- `test_a_rewind_puts_back_a_door_change`: in a session's turn 2 a program writes `/w/a.txt` and edits `/w/b.txt` through the door; the session's record holds a row for each under turn 2, and `rewind(before_turn=<turn 2>, files=True)` leaves both as before the turn.
- `test_a_policy_refusal_reaches_the_program_as_the_verbs_answer`: a door `write` under a denying policy answers `vfs.permission_denied.policy` with its words.
- `test_a_door_write_under_an_open_file_leaves_the_files_commit_estale`: `CallerFiles` and `Door` over one file system; a write open, a door `write` of the file, then the close: `ESTALE`, and the stored body is the door's.

In `tests/programs/test_door_runs.py`, through `exec` and `cli`:

- `test_python_searches_globs_and_writes_through_the_door`, marked `programs("python")` and `slow`: the outcome's script with `VFS_DOOR=1` prints its rows and writes under the version read; without the ask, `from host import tools` exits 1 with `ImportError`; with a stored `/work/host.py`, `from host import tools` imports wasiverse's.
- `test_a_door_only_run_stops_at_its_verb_calls`, marked `programs("perl")` and, for Python, `programs("python")`: with `verb_calls` 3 and `tool_calls` 5, four door calls end the run 137 with the stop `verb_calls`, in each program.
- `test_perl_calls_the_door_with_a_raw_frame`, marked `programs("perl")`: a `call` frame for `glob` answers the caller's rows; frames naming `authority`, and `edit` naming `paths`, answer `invalid_arguments` with zero verb calls.
- `test_wasiverse_cuts_an_answer_at_its_own_cap`, marked `programs("perl")`: a `read` of one stored file of 8 MiB of `"`, each escaped to two bytes, answers `too_large`, and of 7 MiB answers, which pins the constant.

## Scope

In: `src/vfs/programs/door.py` (every name of decision 1, `Door`, `_DOOR`); `src/vfs/programs/words.py` (`Door` made in `run_word`, `_DOOR` set in the run's coroutine, `**door_keywords(...)` at the one call, `door.faults` in decision 20's warning); the two test files named. Part 5's `RunBudget.keywords` already leaves out the two tool keywords, as amended. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and `scripts/docs.sh check`; its CI is the gate.

Out:

- How a door call that a policy asks about stops a run and continues: part 14.
- `exec`, `cli`, the rights verbs and the rest of decision 5: left out.
- `if_vids` on the session's guard, and `if_vid` on its `edit`: choice 5.
- A byte budget on `grep`'s matched lines, and an `edit` that streams its body: the kernel's, on every surface.
- A helper module inside a program: choice 4.

## What the docs must say

- `documentation/reference/programs.md`, a section "The door": that `python3`, `node` and `perl` can call eight verbs when the run's environment holds `VFS_DOOR=1`; each tool with its arguments; the answer as the verb's JSON; each call one of the run's `verb_calls`; the bounds (8 MiB of bodies, 10,000 rows and paths, 1,000 search rows, 1 MiB a request, 16 MiB an answer); that a body the door cannot hand whole is an error, and a program that names `length` gets that range without a `vid` and must not write it back as the file under any `vid`; that `grep` names files and counts; relative paths; through a session, no `if_vids`; and the outcome's example, with a Perl frame.
- The glossary gains "Door": "The one call through which a program run by `python3`, `node` or `perl` calls a vfs verb directly, such as `search`, as its caller; asked for by `VFS_DOOR=1`."
- Each tool's docstring is what a program reads as `tools.<verb>.__doc__`: the verb's use in one line and each argument, naming no spec.

## Earlier decisions this reverses

- Part 5 decision 2's `tool_calls` row reads `verb_calls + 2`, 10,002 at the default, with the reason of decision 15; the row's figure was `verb_calls`.
- Part 5's test `test_keywords_name_every_limit_and_the_meters_on_output` loses "with tools, `max_tool_calls` and `max_tool_request_bytes` too" and gains "and never `max_tool_calls` or `max_tool_request_bytes`, which part 13's `door_keywords` hands"; part 5 decision 2's table keeps the two rows, which `door_keywords` reads, and part 5 decision 2's sentence reads "returns the wasiverse keywords of the table but `max_tool_calls` and `max_tool_request_bytes`, which part 13's `door_keywords` hands".
- Part 6 decision 10: `run_word` makes `Door` beside `CallerFiles`, and its run's coroutine sets `_DOOR`.
- Part 6 decision 11: the one call gains `**door_keywords(...)`; decision 12's rule that no row names `tools` stands.
- Part 6 decision 20: the one `vfs.internal` warning also counts `door.faults`.
- Part 6's test `test_the_one_call_is_closed` holds for a run without the ask.

## Not checked

- The JavaScript program has never been built here; its `wasiverse:host` was READ.
- jq was not run with `tools=`: its build is not at its pinned digest.
- No probe was run again at `75c8eeb`. Every EXECUTED line about wasiverse ran through `_tool_host.py` at `b79f2eb`, which `818cddd` deleted; the front door's bounds on a call (`818cddd`, `a1af119`, `a14b4f2`, `dfb2573`) and JavaScript's and Perl's calls by name (`42b46a6`) were read and not run. Not found at `75c8eeb`: the requirement that a run handed `tools=` has the Python set's tools package, which decision 21 cited.
- Every vfs fact was run on SQLite in memory; `search` with the lexical leg only; no Postgres leg was run, so `search`'s and `grep`'s holding on Postgres is not known.
- Memory was measured as Python's own by `tracemalloc`; SQLite's memory is not counted.
- Parts 3 to 6 are not built: the prototype probe used part 9's provider, and decision 9's rule ran as a prototype over the verb, not through wasiverse.

## Choices to confirm

1. **Whether the door is open by default.** The side taken: closed unless `VFS_DOOR=1` is in the run's environment (decision 18), since opening it for everyone later breaks no program. The other side opens it for every run: no variable to learn, and no way back after a release.
2. **Which verbs cross.** The side taken: eight, `edit` of one path (decision 4). The other side gives every agent verb, as spec 5 part 7 gives a tool, bringing rights changes, runs inside runs, and `copy` and `ls` to bound; or leaves `edit` out, cheaper still.
3. **Whether a door change updates the run's record.** The side taken: it does not (decision 14), so a program's own file commit after its door write of the same path is told `ESTALE`. The other side moves `seen` to each vid a door call made, which lets that commit overwrite the door's write unseen.
4. **Whether vfs ships a module inside a program.** The side taken: no (decision 21). The other side ships a `vfs` module for Python, JavaScript and Perl that wraps the frames, which needs a package image or a stored import for each.
5. **How a door change through a session is guarded.** The side taken: by the guard's stamps and `if_vid` on `write` and `delete`, with `if_vids` and `edit`'s `if_vid` refused (decision 13). The other side adds them to the guard, a change outside `src/vfs/programs/` the plan gives to part 4 alone.
6. **One charge a door call.** The side taken: one, whatever its rows (decision 15), as one verb is one step and one row. The other side charges one a path, as its file calls would cost.
7. **What a door `read` and `grep` hand.** The side taken: a body whole with its `vid` or a named part without one (decision 9), and `grep` as `files` or `count` (decision 10). The other side hands parts with their `vid` and `grep`'s lines, as the verbs do, which lets a guarded write cut a file and one `grep` hold hundreds of megabytes; adding `lines` later breaks no program.

## One line

A program run by `python3`, `node` or `perl` whose environment holds `VFS_DOOR=1` calls eight verbs through wasiverse's door, each one verb as its caller through the run's router, charged once to the run's verb calls, inside its deadline and the door's ceilings, answered as the verb's JSON, with a body handed whole with its `vid` or as a named part without one.
