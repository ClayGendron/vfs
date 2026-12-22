# A program calls a verb directly, such as `search`, through the door, as its caller

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for wasiverse 0.1.0, on one event loop. It was reviewed in two rounds on 2026-12-22 and amended for every finding, and [the review](reviews/part-13-spec-review.md) holds each finding and what was done about it. The review's standing verdict is "Fit to build". It was built on 2026-12-22. It is part 13 of [the plan](plan.md). It was checked against `spec-5-side-specs` at `14eed554`, and against wasiverse 0.1.0, commit `08726512`. READ marks what was read, and EXECUTED what a probe ran.

## The outcome wanted

A program asks vfs a question that a file cannot answer, such as a ranked search, in one call and as its caller.

```
$ cat find.py
from host import tools
for row in tools.search("quarterly budget", limit=2)["rows"]:
    print(row["path"])
plan = tools.read(path="plan.md")["rows"][0]
tools.write(path="plan.md", content=plan["content"] + "done\n", if_vid=plan["vid"])
$ VFS_DOOR=1 python3 find.py
/work/plan.md
/work/notes.md
```

- **Eight verbs cross the door**: `search`, `glob`, `grep`, `stat`, `read`, `write`, `edit` and `delete`.
- **Each call is one verb, judged as the caller**, with its own policy step and its own row beneath the `exec` row.
- **The answer is the verb's own JSON.** A refusal is an answer too, and says what the caller's own call would say.
- **The caller asks for the door** with `VFS_DOOR=1` in the run's environment. `python3`, `node`, `bun` and `perl` can use it, and no other word can.

## Builds on

- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**: how a file call is judged and recorded (decisions 4 and 5), and which refusals are kept (21).
- **[Part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**: `SessionGuard.write` and `delete` with `if_vid` (decision 26), the guard handed as it is (25), and a rewind of a program's changes (27).
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**: `RunMeter.charge`, `within`, and the wait for a cancelled run (decisions 8 and 17 to 22).
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**: `run_program`, its one call of `run_async`, and its answers.
- **Parts [9](part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md) and [11](part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md)**: the words of Python and JavaScript. Perl is served by part 6, so the door can land before either.

## Terms

- **The door**: the way a program calls a vfs verb by name. wasiverse calls it tools, and `run_async` takes it as `tools=`.
- **Tool**: one function of the host's that a program can call through the door. Here each tool is one verb.
- **Request**: one message a program sends to wasiverse through the door: a call of a tool, or a question for the list of tools.
- **Ask**: `VFS_DOOR=1` in the environment of a run.
- **Whole body**: a body handed from its first byte to its last.

## What wasiverse 0.1.0 does

EXECUTED in [three programs over real verbs](probes/release-0.1.0/a_door_over_vfs_verbs_called_by_three_programs.py) ([output](probes/release-0.1.0/a_door_over_vfs_verbs_called_by_three_programs.txt)):

- **`run_async(tools=[...])` gives the door to three programs, `python`, `js` and `perl`.** `wasiverse.catalog()` says so in `Program.tools`. Another program handed `tools=` runs as if it had none: `jq` answered 2 and no error was raised.
- **Python writes `from host import tools`, JavaScript `require("wasiverse:host").tools`, and Perl `use Host::Tools`.** All three are part of wasiverse. A fork of the image of part 9, made with no tools, has them, and a stored `host.py` beside the script did not take the name.
- **A tool may be an `async` method.** `wasiverse.tools.tool` reads its schema from its type hints and its docstring. Eight were made in 1.4 ms.
- **An `async` tool runs on the loop that awaits `run_async`, in a copy of its context.** So a verb awaited in it is a child of the `exec`, with the line's `via`.
- **wasiverse checks each call against the schema first.** An unknown argument, a missing one or a wrong type is `invalid_arguments`, and the tool does not run.
- **A call by name is preceded by one `list` request a run.** A program makes one call at a time.

EXECUTED in [what ends a door call](probes/release-0.1.0/what_ends_a_door_call_and_what_a_stop_leaves.py) ([output](probes/release-0.1.0/what_ends_a_door_call_and_what_a_stop_leaves.txt)):

- **wasiverse cancels a tool at a stop and does not wait for it.** With a door `write` in the middle of its commit, a cancelled run ended in 0.3 s with no file there, and the file was there later. The same happened when `timeout_s` passed, where the program is told `timeout` a little before the limit. A run that waits for the tool's task had the file there when it answered.
- **`max_tool_requests` counts every request**, a `list` and a refused one too. Past it a call answers `budget_exceeded`, the tool does not run, and the program goes on to its own exit.
- **A request is at most 1 MiB, and an answer at most 16 MiB as JSON in ASCII.** Past either the call answers `too_large`; an answer is too large only after its tool has run. 8 MiB of Cyrillic text is 24 MiB of such JSON and is refused; 4 MiB passes.
- **A tool that raises answers `tool_error`, "<tool> failed (internal error)"**, and its own text stays on the host's side.

READ: `on_host_call=`, the other way in, takes raw bytes and refuses an `async` function (`python/wasiverse/_validate.py:322-324`), so it cannot call a verb on vfs's loop.

## The problem

A program that wants a ranked search must read every file it may see. It must also run a second program to use the store's index, which a run cannot do. Part 6 hands no `tools`, so `from host import tools` fails with `ImportError` (EXECUTED).

## Decisions

### The verbs

1. **`src/vfs/programs/door.py` holds the door**: `Door`, `DoorRouter`, `door_keywords`, `DOOR_PROGRAMS`, `DOOR_ASK` and the figures of this part. Reason: one file is the whole of what crosses.
2. **The door offers eight tools, each named as its verb.** An argument in bold is required.

    | Tool | Arguments |
    |---|---|
    | `search` | **`query`**, `limit` = 10, `paths`, `globs`, `globs_not`, `ext`, `ext_not` |
    | `glob` | **`pattern`**, `paths`, `kind`, `globs_not`, `ext`, `ext_not`, `case_mode`, `after`, `limit` = 1,000 |
    | `grep` | **`pattern`**, `paths`, `globs`, `globs_not`, `ext`, `ext_not`, `case_mode`, `fixed_strings`, `word_regexp`, `invert_match`, `max_count`, `output_mode` = `"files"` or `"count"` |
    | `stat` | `path` or `paths` |
    | `read` | `path` or `paths`, `start`, `length` |
    | `write` | `path` and `content`, or `entries`, an object from path to text; `if_vid`, `if_absent`, `append`, `parents` |
    | `edit` | **`path`**, **`old`**, **`new`**, `replace_all` |
    | `delete` | `path` or `paths`, `cascade` = false, `if_vid` |

    - Each argument means what it means to the verb, with the verb's default unless the table gives another. The verb's own gate judges how they combine, such as `path` with `paths`.
    - `cascade` is false, as `rm` without `-r` is.
    - `if_vid` holds for one path, as it does for the verb. `"absent"` says that no file may be there.
    - Reason: these give what files do not, which is a ranking, the index, many rows in one call, and a change held to a version the program names.
3. **These arguments of the verbs are not offered.** wasiverse refuses each by name, before any code of vfs runs.
    - `authority`: the caller is fixed.
    - `allow_scan`: it reads the whole corpus, which the reference deployment forbids for one call. So `grep` refuses a pattern that does not hold three plain characters in a row, such as `\d+` or `hi`, even with `paths` naming one file (EXECUTED in the code review), and its refusal names an argument the door does not have. The help of `pattern` and the page say so, and send the program to the files.
    - `data` and `executable`: bytes and the bit belong to a file, so a program uses one.
    - `request_key`, `verify` and `version`: no program has needed them.
    - `columns`: a row is about 500 bytes without its body, and the figures below bound the rows.
    - `if_vids`, and `if_vid` on `edit`: the session's guard takes neither, so a program would work outside a session and fail in one. A guarded batch is one call a file, and `edit` is held to the text of `old`.

    Reason: an argument can be added later and break no program, and one cannot be taken away.
4. **Every other verb is left out.**
    - `exec` and `cli`: a run that starts a run would wait for a place while it holds one, and four such runs would wait for ever. With these two out, no rule on nesting is needed.
    - `grant`, `revoke`, `set_posture` and the other rights verbs: a rights change is a person's act.
    - `destroy`, `accept_body` and the other developer verbs: they are not an agent's.
    - `ls`, `mkdir`, `move`, `copy` and `chmod`: a program has them as file calls, or in `glob`'s rows.
    - `tree`, `versions`, `restore`, `mkedge`, `rmedge` and `traverse`: none is asked for yet, and each can be added.

### One call

5. **`Door` is one run's door, made by `run_program` beside `CallerFiles`.**

    ```python
    class Door:
        def __init__(
            self, router: DoorRouter, who: Authority, cwd: Path,
            *, charge: Callable[[], Errno | None], windows: DoorRouter | None = None,
        ) -> None: ...
        def tools(self) -> list[Tool]: ...
        async def settled(self) -> None: ...
        evidence: list[ResultError]
        faults: list[DoorFault]  # the tool, and at most 1,000 characters of the error
    ```

    `tools()` makes the eight tools from the eight `async` methods of this object. All eight go through one private method, `Door._call`. `router` and `windows` are the two that `CallerFiles` is handed; decision 16 says what `windows` is for. Reason: a bound method knows its run, so no global and no context variable says whose call it is; two runs at once each reached their own caller's files (EXECUTED).

    `DoorRouter` is a protocol that extends part 4's `ProgramRouter`. It adds `search`, `glob`, `grep` and `edit`, and declares `stat`, `read`, `write` and `delete` again with the door's keywords, `range` among them. The file system and `SessionGuard` both satisfy it. Its `range` is a plain pair of an offset and a length. **This part changes `run_program` as it lands**: in part 6 decision 8's signature, `router: ProgramRouter` becomes `router: DoorRouter`, and `windows: Router | None` becomes `windows: DoorRouter | None`. `CallerFiles` keeps `router: ProgramRouter`, and its `windows` (part 4 decision 8) becomes `ProgramRouter | None`, since only `read` is called on it and a `DoorRouter` is no shell `Router`. The closure hands the same two objects as before.
6. **A call takes these steps, in this order.**
    1. The paths of decision 7 and the bounds of decisions 9 and 10 are checked. `entries` becomes one `Entry(path=, content=)` for each key. A refusal here is a `vfs.invalid` answer in the verb's form, of the whole call. It costs no charge and calls no verb.
    2. `charge()` is called once.
    3. The verb is awaited on the router, as the run's caller, inside `verb_ceilings(read_bytes=DOOR_BODY_BYTES, edit_bytes=DOOR_BODY_BYTES)`.
    4. Its answer becomes a payload (decision 8).

    An `Entry` that refuses its path or its text answers "write: <key>: <reason>", at that path where it can be one. Two keys that name one path after decision 7 are refused the same way. Reason: `Entry` raises for a NUL, a path past 1,024 bytes, `/` and a lone surrogate (EXECUTED, [the session probe](probes/release-0.1.0/what_a_door_read_leaves_in_a_session_and_what_odd_input_answers.txt)), and by decision 12 a program's own mistake would else be told as a fault of vfs.

    Everything is awaited in the tool's own task, on the file system's loop. A tighter ceiling already set, such as MCP's, still binds (EXECUTED, [the ceilings probe](probes/release-0.1.0/what_the_doors_ceilings_make_the_verbs_answer.txt)). So each call is one policy step and one row beneath the `exec` row (EXECUTED), as a file call is.
7. **A relative path is read from the run's directory.** `absolute` of `vfs.shell.invocation` joins `cwd` to `path`, `paths`, `after` and each key of `entries`. A pattern is not joined. `search`, `glob` and `grep` whose `paths` is absent or null read the run's directory, and `paths=["/"]` reads everything. An empty `paths` is handed on as it is and answers no row, as the verb does (EXECUTED). Reason: the program's own `open("plan.md")` reads from there.

    **An empty string among `path`, `paths`, `after` and the keys of `entries` is refused** by decision 6's first step, `vfs.invalid`, "<tool>: a path is empty". Reason: `absolute` reads it as the run's directory (EXECUTED), so a `delete` of a variable that was never set would remove that directory, where the verb and `rm` both refuse it.

### The answer

8. **The answer is `to_payload(include_bytes=False, max_errors=LINE_FACTS)` of the verb's result**: an object of `success`, `ops`, `errors` and `rows`, with `next_after` where a listing was cut and `legs` for a `search`. A refused verb is the same object with `success` false, and nothing is raised in the program. It names no path the caller did not send or may not see. Reason: MCP carries the same form, and a program that sends ten paths needs the nine good rows beside the one refusal.
9. **`read` hands a whole body with its `vid`, or a part without one.** The door always sends `range=(start, length)`, where `start` is 0 and `length` is `DOOR_BODY_BYTES`, 4 MiB, unless named. A `start` of 0 that is named is an ask for a part, so a loop over the parts of a long file begins with it. A larger `length` is refused before the verb, "read: ask for at most 4194304 bytes a call", and so is a `start` past 2**31 - 1, the largest the verb takes. Then, for each row of a text file:
    - a row whose range runs from 0 to its `size_bytes` stays as it is;
    - a part the program asked for, by `start` or `length`, loses its `vid`;
    - a part it did not ask for is taken out, and an error stands at its path: `vfs.budget_exhausted.truncated`, "read: <path> is <size> bytes; read it with start and length".

    A row whose `source` is `bytes` keeps its `vid` and loses its `content`, and the page says to open such a file.

    The verb reads the paths in order and stops at the first body that does not fit in what is left of the 4 MiB. That path and every later one have no row, and one `truncated` warning with no path says so, while `success` stays true (EXECUTED, the session probe). So a program compares the rows with the paths it sent, and asks again from the first that is missing. A file past 4 MiB is told by name only where it is the first body of its call. That error has the severity `error`, so `success` is false where it stands, and `Door` keeps it as a refused read. A warning is not a refusal and is not kept.

    Reason: the outcome's program writes back what it read under the `vid` it was handed. The verb itself hands the first 4 MiB of a 20 MB file with its `vid` (EXECUTED, the ceilings probe), and writing that back would cut the file with no refusal. With this rule the program gets an error, or a `KeyError` at `row["vid"]`, and writes nothing (EXECUTED on 2026-12-22 over the verb, [the cut probe](probes/part-13/part_13_whether_the_amended_door_read_ever_hands_a_cut_body_with_its_vid.py), at 8 MiB). The `content` of a bytes file is a rendering, so writing it back would replace the bytes with text.
10. **The figures, each a constant of `door.py`:**

    | Constant | Figure | What it bounds, and why |
    |---|---|---|
    | `DOOR_BODY_BYTES` | 4 MiB | the bodies of one `read`, and the result of one `edit`; MCP's figure, and text in two- and three-byte letters still fits an answer |
    | `DOOR_ROWS` | 10,000 | `glob`'s `limit`, and the items of `paths` and `entries`; the batch vfs promises |
    | `DOOR_SEARCH_ROWS` | 1,000 | `search`'s `limit`; MCP's figure |
    | `DOOR_REQUESTS_PER_VERB_CALL` | 4 | decision 13 |
    | `DOOR_REQUEST_BYTES` | 16 MiB | the bytes of all requests of a run; wasiverse's default |

    A larger ask is refused by decision 6's first step, and the message names the bound. `grep` needs no `limit`: it matches at most 25,000 files a call (`SCAN_TIER_BUDGET`, `src/vfs/ops.py:426`) and answers a row for each, about 12 MB. A `read` of control characters, six bytes of JSON for one, or 25,000 very long paths can still pass 16 MiB. The program is then told `too_large` and asks for less. Reason: each bounds one call and none a file, a folder or a corpus, since `start`, `after` and a second call go on.
11. **`grep` answers files or counts, and never lines.** Reason: `grep` in the mode `lines` held 844 MB for 50 MiB of stored text (EXECUTED on 2026-12-17, on SQLite, [the level probe](probes/part-13/part_13_whether_grep_search_and_edit_holdings_level_as_the_scan_grows.txt)), and no budget of the verb bounds it. A program that wants the lines reads the files it was named. One whose pattern does not hold three plain characters in a row (decision 3) opens the files and searches them itself. Choice 6 gives the other side.
12. **A verb that raises is a fault of vfs, and its text reaches no caller.** `Door` catches any `Exception` of the verb, adds its tool and at most 1,000 characters of it to `faults`, and raises `ToolError("<tool> failed (internal error)")`. `run_program` treats `faults` as it treats those of `CallerFiles` (part 6 decision 16): one `ERROR` in the log with the first and a count, and one `vfs.internal` warning on the `Run` for the two together.

### Budgets, and a stop

13. **A door call is one of the run's verb calls, whatever its rows.** Past `verb_calls`, `charge` answers `EDQUOT` and settles the run's stop: the door answers a `vfs.budget_exhausted` payload, no verb is called, and the run ends 137, as after a file call. Reason: a batch is one verb, one step and one row.

    wasiverse's own count must not come first, because it stops nothing. So `max_tool_requests` is four times `verb_calls`, 40,000 by default, never fewer than four, and at most 2**64 - 1, past which `run_async` raises (EXECUTED). The `list` request, and calls refused before a verb, are then counted by wasiverse alone. A program that spends all 40,000 is told `budget_exceeded` and goes on without the door until its fuel or its deadline ends it. A request that would pass `DOOR_REQUEST_BYTES` is answered `budget_exceeded` as well and calls no verb; a smaller one after it still passes (EXECUTED). Neither figure is a host's to set.
14. **A run does not end before its door's verb has ended.** The `start` of `run_program` awaits `run_async` in a `try`, and `door.settled()` in its `finally`. `Door` keeps the task of each call (`asyncio.current_task()`) until it is done; a done callback then takes it out of the set, so an answer is not held after it is handed over. `settled` waits for those tasks, reads their errors, and keeps a cancel that arrives meanwhile, to raise it once they are done.

    ```python
    while running := {task for task in self._tasks if not task.done()}:
        try:
            await asyncio.wait(running)
        except asyncio.CancelledError as cancel:
            kept = cancel
    ```

    Reason: part 5 promises that no change lands after its `exec` has answered, and keeps that by awaiting the run's task. wasiverse ends that task with the tool still at work, so the promise would fail for the door alone. With the wait, a cancel, a `timeout_s`, and a cancel that came during the wait after a `timeout_s` each answered after the commit (EXECUTED). The verb has been cancelled by then, so what is waited for is one commit.
15. **What a run was refused at the door is shown as its refused files are.** `Door` keeps refused answers by the rule of part 3 decision 21, part 4 decision 23 and part 6 decision 16. Refused `write`, `edit` and `delete` calls go to one `RefusalLog` of `LINE_FACTS`, and refused reads to a second. A `stat` of an absent path and an absent file in `HOST_FOLDERS` are not kept, the second by `is_a_start_miss` of `caller_files`, which is public for it. `evidence` gives the changes first, so a lost change is named however many reads were refused. The `Run` shows them as warnings after those of `CallerFiles`. A refusal made before the verb is not kept. A kept refusal has at most 1,000 characters of its message, and no `raw` in its `data`, while the program is handed both whole. Reason: a refused `grep` quotes its pattern, so 100 kept refusals could else fill the answer of `exec` with text the program sent, past the run's output budget; and a program that drops the answer of a `write` leaves no other sign.

### A session, and a program's own files

16. **Through a session the router is the guard, and the door adds no rule.** A door `read` leaves a stamp, a door change is held to the stamps, and `if_vid` is held as well (part 4 decision 26). EXECUTED: a program read a file, another caller changed it, and the next program of the session was refused `vfs.conflict.changed`. A door change is filed under the session and turn of its `exec`, and a rewind of that turn put back an edited file and removed a new one (EXECUTED). A stamp names a version and not the bytes shown, so a part that was handed over leaves one too, as part 3 decision 6 says of files.

    **A body the door does not hand over leaves no stamp.** Where the router is a guard, `windows` is the file system itself, and a door `read` is made on it. So the call has its step and its row under the session, and leaves nothing. The rows whose `content` decision 9 hands over, each as the verb answered it and so with its `vid`, and the verb's own errors, are given to the guard's new method, `SessionGuard.remember(result: Rows[EntryRow]) -> None`. A part of no bytes, of a file that is not empty, is not among them, since it shows nothing. `remember` leaves the stamps that the guard's own `read` leaves (`self._leave(self._shown(result))`, `src/vfs/session_guard.py:666-719`). `Door` knows the guard by `isinstance(router, SessionGuard)`. So a file refused for its size, and a bytes file, leave none.

    Reason: a stamp says that the session was shown a version. The guard stamps every file its `read` returns, before the door cuts the answer. EXECUTED (the session probe): a session had read a file, another caller changed it, and a door `read` then handed over nothing, once for its size and once for its bytes. With the read made on the guard the session's next write landed over the change, and with this rule it was refused `vfs.conflict.changed`. A whole body and a part that was asked for each moved the stamp, as they must.
17. **The door and the program's open files share nothing.** The door reads and writes the store. It does not see text that the program has written to a file and not yet closed. If it changes a file the program holds open to write, the close answers `ESTALE` and the door's change stands (part 4). A file read through a handle answers `ESTALE` at its next fetch (part 3 decision 12). Reason: each overlap is told to the program, and none replaces a version unseen.

### Who gets it

18. **The door is closed unless the run's environment holds `VFS_DOOR=1`.** `DOOR_ASK: Final = "VFS_DOOR"`. It is read from what `start_environment` answers, and any other value leaves the door closed. A line writes `VFS_DOOR=1 python3 find.py` or exports it; a direct call passes it in `env=`. The program sees the variable like any other. A policy can refuse the door by denying an `ExecStep` whose `env` holds it (`src/vfs/steps.py:700`). Reason: the ask is no permission (Security), and it earns three things. A program that did not ask runs as part 6 runs it, with nothing more handed in. A policy has one value to judge, on the `exec`, before any program starts. And opening the door for every run later breaks no program, while closing it later would. Choice 1 gives the other side.
19. **`DOOR_PROGRAMS` is `frozenset({"js", "perl", "python"})`, and the ask is ignored for every other program.** A test holds the set to `Program.tools` of the catalogue. Reason: an exported `VFS_DOOR=1` must not stop the `jq` of the same line.
20. **`door_keywords(program: str, env: Mapping[str, str], door: Door, verb_calls: int) -> dict[str, object]` answers the keywords of the one call.** With no ask it answers none. With one it answers `tools`, `max_tool_requests` and `max_tool_request_bytes`. Part 6's call of `run_async` gains `**door_keywords(...)`, and `RunBudget.keywords` names none of the three. Reason: a run that did not ask is handed what part 6 hands and no more.
21. **vfs puts no file and no module inside a program.** The three modules are wasiverse's. The docstring of each method is what `help(tools.search)` shows, so it is written for the caller.
22. **Part 14 finds a door call at the verb's own policy step**, and says what an ask does to the run. `Door._call` is where that part adds its branch. Until it is built, a policy that asks answers as it does for any call inside an `exec`: the program is handed the verb's own answer, no run is stopped and none is started again.

## Cost

The multiplier is the verb call, about 150,000 a day. If each of the plan's 1,500 runs a day makes 10 door calls, an *assumption*, that is 15,000 a day.

| Call | Held in Python's memory | Its JSON |
|---|---|---|
| `read` of 4 MiB | 17.9 MB | 4.2 MB |
| `edit` in a file of 4 MiB | 21.1 MB | small |
| `edit` in a file of 20 MB, refused by the ceiling | 60.1 MB | small |
| `write` of 1 MB in 250 files | 5.2 MB | 76 KB |
| `glob` of 10,000 rows | 46.9 MB | 4.9 MB |
| `stat` of 10,000 paths | not measured | 5.0 MB |
| `search`, over 50 to 200 MiB of text | 53 to 102 MB | 8 KB at 10 rows |
| `grep`, files or counts, the same | 27 to 70 MB | about 500 bytes a row |
| `delete` of a folder of 20,000 files | 0.2 MB, 15 statements | small |

EXECUTED on SQLite: `read`, the first `edit` and `glob` by the ceilings probe; `write` and `delete` on 2026-12-17 by [the holding probe](probes/part-13/part_13_what_each_door_verb_holds_under_the_doors_ceilings.txt); `stat` that day by [the answers probe](probes/part-13/part_13_what_each_verb_answers_a_door_caller.txt); the rest that day by the level probe.

- **A program makes one call at a time**, so a door call's holding takes the place of a file call's and is not added to it. The largest, about 102 MB, is inside the 330 MiB that part 5 counts for a place beside the program's own memory. `edit` holds about five times its file, as on every surface, and no figure of the door bounds that.
- **A run that does not ask pays for no tool.** One that asks pays 1.4 ms.
- **10,000 files.** One `stat`, `read` or `delete` names 10,000 paths. Bodies are sent 1 MiB a request and 16 MiB a run, so a program that writes many files writes them as files.
- **An answer is made on the file system's loop**, and every other caller waits meanwhile. The payload and its JSON held it for about 0.1 s at 10,000 rows (EXECUTED, the session probe) and 0.2 s at 25,000 (EXECUTED in the review), beside what the verb itself holds. This is research and no test. It is the size of one fork's gap in the plan. A program that asks for less holds less, and `glob`'s default is 1,000. Making the payload on a worker is the way on if it is felt.
- **No read waits on a writer, and no lock or transaction is held across a call.** Nothing is added to a write, an index pass or a rebuild.

## Security

- **As whom**: the caller, fixed when `Door` is made. A program that sends `authority` is refused before any code of vfs runs (EXECUTED).
- **What the ask is not**: a permission. `VFS_DOOR=1` guards against accident and protects nobody. A stored script can export it for the words it starts, so whoever wrote a script that a caller runs can open the door in that caller's name, as they can type `rm`. It adds no right, since every call is the caller's own.
- **What closes the door is a policy** that denies an `exec` whose `env` holds the ask. One such policy refused a word in a line, an export in a line, a stored script and a direct call, each with 126 (EXECUTED, the session probe).
- **What it reaches**: what the eight verbs reach for that caller, under its rights, every policy and the session's guard.
- **What it cannot learn.** A hidden file and an absent one both answered `vfs.not_found` (EXECUTED). `search`'s `legs` were equal with 50 hidden files that match and with none (EXECUTED, [the legs probe](probes/part-13-review/review_whether_a_searchs_legs_tell_a_caller_of_files_it_cannot_see.py)).
- **What it can spend**: the run's verb calls, fuel and deadline. One `delete` with `cascade` removes a whole tree for one charge, as `rm -r` in a line does.
- **What it can hide**: nothing. Each call has its row, and each refused change its warning.

## Left as it is

The verbs, the guard but for part 4's keywords and `remember` of decision 16, the provider but for the type of its `windows`, its record, and vfs's own tools (`add_tool`), whose bodies run on the host and call verbs by another way.

## Tests

Each is written and seen failing before its code. Each counts or states, and none reads a clock. `tests/programs/test_door.py`, new, calls the methods of `Door` directly, over a file system in memory or a recording router, with no program:

- `test_the_door_offers_eight_tools_named_as_their_verbs`: each schema's properties are decision 2's row, and each is a parameter of its verb or one of `start`, `length` and `entries`; each schema refuses an unknown one; `output_mode` of `grep` has no `"lines"`.
- `test_the_doors_programs_are_the_catalogues`: `DOOR_PROGRAMS` equals the names whose `Program.tools` is true.
- `test_the_file_system_and_the_guard_are_door_routers`: each of the two takes every keyword the door sends.
- `test_a_call_is_one_charge_one_verb_one_step_and_one_row`: a `stat` of 1 path and of 10,000; the row's parent is the `exec` row.
- `test_a_relative_path_is_read_from_the_runs_directory`: `path`, `paths`, `after`, a key of `entries`; `glob` with no `paths` and with null sends the directory, and its pattern as given; an empty `paths` is sent empty.
- `test_an_empty_path_is_refused_with_no_charge_and_no_verb`: in `path`, `paths`, `after` and a key of `entries`; after `delete(path="", cascade=True)` the run's directory is there.
- `test_an_entry_that_cannot_be_made_is_an_answer_and_no_fault`: a NUL, 1,025 bytes, `/`, a surrogate in a text, and `a` beside `./a`; `faults` is empty and no verb is called.
- `test_an_ask_past_a_bound_is_refused_with_no_charge_and_no_verb`: 10,001 `paths` and `entries`; a `limit` of 0 and of 10,001 for `glob`, and of 0 and 1,001 for `search`; a `length` of 0 and of 4 MiB and 1 byte; a `start` of -1, 2**31 and 2**63.
- `test_the_largest_start_is_one_the_verb_takes`: 2**31 - 1 is answered.
- `test_every_argument_reaches_its_verb`: each tool that takes options, called with none at its default; the recording router was sent each. `delete` with its path alone is sent `cascade` false.
- `test_grep_needs_three_plain_characters_in_a_row_and_says_so`: `\d+`, and `hi` as an expression and as plain text, are refused, on one named file too; the help of `pattern` says so.
- `test_a_whole_body_keeps_its_vid`: an empty file, 3,000,000 bytes, and 4 MiB exactly.
- `test_a_part_that_was_asked_for_has_no_vid`: by `length`, and by `start` alone; a `length` past the end of a small file is whole and keeps it.
- `test_a_part_that_was_not_asked_for_is_an_error`: a file of 4 MiB and 1 byte. Alone: no row, one `truncated` error with its size, `success` false, and the error in `evidence`. Before a small file: the same, and the verb's warning. Between two small files: the first row and the warning alone, `success` true, and `evidence` empty.
- `test_a_bytes_file_is_a_row_with_its_vid_and_no_content`: before and after its rendering.
- `test_a_refused_verb_is_an_answer`: absent, hidden, denied by a policy, and a batch of one good path and one hidden; no exception.
- `test_150_refused_paths_answer_a_rollup`: at most `LINE_FACTS` errors and the roll-up.
- `test_a_tighter_ceiling_binds`: inside `verb_ceilings(read_bytes=100)`, a `read` of two files is cut at 100.
- `test_an_edit_past_the_body_bound_is_refused`: a result of 4 MiB and 1 byte is `vfs.invalid`, and the file is as it was.
- `test_a_refused_charge_is_the_answer`: `vfs.budget_exhausted`, and no verb.
- `test_a_verb_that_raises_is_a_tool_error_and_a_fault`: the text of the exception is in `faults` and not in the `ToolError`.
- `test_settled_waits_for_the_verb`: a router whose `write` is held by an event and finishes its work after a cancel; `settled` has not returned while it is held; a cancel of `settled` is raised only after the verb has ended; with no call it returns at once; after a call that ended, `Door` holds no task.
- `test_what_the_door_keeps_as_evidence`: a refused `write`, a conflict and a refused `read` are kept; a `stat` of an absent path, a `read` of an absent `/etc/x` and a refusal before the verb are not; after 150 refused reads a refused `write` is still the first fact.
- `test_an_ordinary_miss_is_no_evidence`: the two misses alone leave no evidence.
- `test_a_kept_refusal_is_bounded_and_the_programs_answer_is_whole`: five patterns of 100,000 characters leave five facts of 1,000 characters; a path of 100,000 characters is in no kept fact; the program's own answers hold both.
- `test_door_keywords_by_program_and_ask`: `python`, `js` and `perl` with `VFS_DOOR=1` give the three keywords and the request count is 4 times the verb calls, and 2**64 - 1 for `verb_calls` of 2**63; `RunBudget.keywords` names none of the three; with `0`, an empty value or no variable, none; `jq` with it, none.
- `test_through_a_session_a_door_change_is_held_and_can_be_put_back`: a door `read`, another caller's write, a door `write` refused `vfs.conflict.changed`; in a later turn a new file and an edit, both put back by `rewind`.
- `test_a_body_not_handed_over_leaves_no_stamp`: a stamp at one version, another caller's change, a door `read` past 4 MiB, one of a bytes file and one with a `start` past the end; each later `write` is refused `vfs.conflict.changed`. A whole read and a part that was asked for each move the stamp. Each door `read` has its row under the session.
- `test_a_run_of_a_session_leaves_no_stamp_of_a_body_not_handed_over`: the same through `session.exec`, so `run_program` hands the door its `windows`.
- `test_a_door_write_beneath_an_open_file_leaves_the_close_estale`: `CallerFiles` and `Door` over one file system; the door's text stays. A handle open to read answers `ESTALE` at its next fetch.

`tests/programs/test_door_runs.py`, new, runs real programs:

- `test_python_reads_searches_and_writes_through_the_door`, `programs("python")`, `slow`: the outcome's script; a stored `host.py` beside it does not take the name; without the ask, status 1 and `ImportError`.
- `test_node_calls_the_door`, `programs("js")`, and `test_perl_calls_the_door`, `programs("perl")`: a `search`, a refused `read`, and an argument `authority` that answers `invalid_arguments` with no verb.
- `test_the_call_past_verb_calls_ends_the_run`, `programs("perl")`: with `verb_calls` 5, a loop of door calls ends 137, and five verbs ran, the program's own file calls among them.
- `test_wasiverses_count_is_not_met_first`, `programs("perl")`: with `verb_calls` 5, the program sends `list` first and still ends 137.
- `test_a_stopped_run_answers_after_its_door_write`, `programs("perl")`: a storage whose write is held by an event and lands though its caller was cancelled; the `exec` is cancelled, and has not answered until the event is set; then the file is there. The same at the deadline.
- `test_a_body_too_large_as_json_is_told_to_the_program`, `programs("perl")`: 4 MiB of the character 1 answers `too_large`; a small file after it answers its text. The test of Python holds that 4 MiB of Cyrillic passes, since Perl spends more than the default fuel on such an answer.
- `test_a_program_without_the_door_runs_with_the_ask`, `programs("jq")`.
- `test_a_run_shows_what_the_door_refused_and_what_failed`, `programs("perl")`: one warning for a refused `write`; one `vfs.internal` warning and one `ERROR` for two door calls whose verbs raise and one fault of `CallerFiles`, with their text in the log alone.
- `test_a_policy_can_refuse_the_ask`, `programs("perl")`: for the word typed in a line, exported in a line, started by a stored script and called directly: 126, and no program ran.

`tests/base/test_session_guard.py` gains `test_remember_leaves_the_stamps_a_read_leaves`: a row with its vid, and an absent path.

In part 6's `tests/programs/test_words.py`, `test_the_call_is_handed_the_word_its_words_and_the_callers_files_alone` gains the case of the ask: the three keywords more, and no other. In `tests/lint/test_code_shape.py`, `vfs.programs.door` gets a rung of its own above `vfs.session_guard`, which it imports, and below `vfs.programs.words`. `HOST_FOLDERS` is in `caller_files`, on a rung beneath both.

## Scope

In: `src/vfs/programs/door.py`; the type of `windows` in `src/vfs/programs/caller_files.py`; `SessionGuard.remember` in `src/vfs/session_guard.py`; in `src/vfs/programs/words.py`, the types of `router` and `windows` in `run_program`'s signature, the making of `Door`, the keywords at the one call, the `finally` in `start`, and the evidence and faults; the tests named; the docs below.

Out: a policy that asks, part 14; the door for a stored module, which part 12 leaves closed; a bound on `grep`'s lines, and an `edit` that does not hold its whole file, which are the kernel's; `if_vids` on the guard; an answer from `grep` for a pattern nested too deep. `grep` of 500 pairs of parentheses round one letter raises `RecursionError`, and the verb called directly does the same (EXECUTED in the code review), so it is older than this part. The door contains it as decision 12 says: the program is told `tool_error`, the run has one `vfs.internal` warning, and the log one `ERROR`. A program's own mistake is so told as a fault of vfs. That `grep` answer `vfs.invalid` is separate work, with a spec of its own.

## What the docs must say

- `documentation/reference/programs.md`, a section "The door": which words have it and the ask; the import line of each language, with the outcome's example and one in JavaScript; the table of decision 2; the answer's form, and that a refusal is an answer while a wrong argument is an exception; that a call is one of the run's verb calls; decision 10's bounds; that a file over 4 MiB is read in parts, each next `start` being the last row's `range_start` plus its `range_length`, since a part ends on a whole character; that a part must not be written back as the file; that a `read` of many files compares the rows with the paths it sent; that a call that answers `timeout` may have changed the file, so `stat` it before trying again; that bytes and large writes go through files; that `grep` names files and counts, and needs three plain characters in a row; how Perl sends true and a number; and how each language reads a long file for fewest instructions.
- `documentation/how-to/take-vfs-to-production.md`: a program can call these verbs when its caller asks, always as that caller, that the ask is no permission, and the policy that refuses it.
- The glossary gains "Door": "The way a program that vfs runs calls a verb directly, such as `search`, as its caller."

## Earlier decisions this reverses

The text of 2026-12-17: `DOOR_TOOLS` made at import and the context variable `_DOOR` (its decisions 7 and 20); a second event loop and the hop between the two (8 and 16); `tool_calls` as `verb_calls + 2` (15); `if_vids`, `if_vid` on `edit`, and what each answered through a session (4 and 13); `columns` (4); 8 MiB as the body bound, which text in Cyrillic would pass as JSON (9).

This part also changes what parts 4, 5 and 6 built. Each change is made as this part lands, and their texts stand until then.

- `src/vfs/programs/caller_files.py`, part 4 decisions 8 and 25: the type of `windows` (decision 5). No behaviour and no test moves; `ty` holds it.
- `src/vfs/programs/words.py`, part 6 decision 8: the types of `router` and `windows` (decision 5), and `Door` made beside `CallerFiles`.
- The same file, part 6 decision 9: the one call gains `**door_keywords(...)`, and `start` its `finally`. The sentence that no `tools` is handed holds for a run that did not ask. `test_the_call_is_handed_the_word_its_words_and_the_callers_files_alone` gains its second case.
- The same file, part 6 decision 16: the warnings and the one `vfs.internal` warning count the door's too.
- Part 6's Security: its two lists hold for a run that did not ask. One that did reaches the eight verbs as well, as its caller.
- Part 5 decision 20, no code: the wait it states covers a door verb only with decision 14 here. Part 5 decision 21 says that at most one verb is cut at a stop. With the door it can be two, since a program told `timeout` has about 20 ms to send one more change (READ, `crates/wasiverse/src/tools/bound.rs:29`). Both are waited for. No test of part 5 moves.

## Not checked

- When this was written parts 3 to 6 were not built. The probes ran wasiverse's programs inside a real `exec`, with a sketch of `Door` and a small provider in place of `CallerFiles`. `within`, `RunMeter` and the door were first run together by the tests of this part.
- Every vfs fact was run on SQLite. What `search` and `grep` hold on Postgres, and how a commit in flight settles there, were not run.
- The `ESTALE` of decision 17 is parts 3's and 4's, and was not run again with this door.
- Memory is what `tracemalloc` counts. SQLite's own, and wasiverse's buffers of a request and an answer, at most 1 MiB and 16 MiB, are not in it.

## Choices to confirm

1. **Whether the door is open by default.** The side taken: closed unless the run's environment asks (decision 18), for the three things that decision names and not as a protection. The other side opens it for every run, with nothing to learn and no way back after a release.
2. **Which verbs cross.** The side taken: eight (decisions 2 and 4). The other side offers every verb an agent has, and must then settle rights changes and a run inside a run.
3. **Whether a door change moves the program's record of a file it has open.** The side taken: no, so the later close is told `ESTALE` (decision 17). The other side lets the close replace the door's change unseen.
4. **Whether a door call is one charge.** The side taken: one, whatever its rows (decision 13). The other side charges one a path, as the same files opened one at a time would cost.
5. **Whether a batch can be guarded.** The side taken: no `if_vids`, in or out of a session (decision 3). The other side adds it to the session's guard, a change outside `src/vfs/programs/`.
6. **Whether `grep` hands lines.** The side taken: no (decision 11). The other side does, once the verb bounds what it holds.

## Built

Built on 2026-12-22. Departures: `Door.faults` holds `DoorFault`, the tool and at most 1,000 characters of the error, and not whole texts, since a storage's error may hold a body and a run can meet 10,000 (decisions 5 and 12). A run whose only faults are the door's is told "a call through the door failed inside vfs"; where a file call failed too, the warning and the log name the file call and count the rest.

`max_tool_requests` is never fewer than four, so a run of no verb calls still ends at its first door call, by `verb_calls` and with 137 (decision 13), as part 5 does for file calls.

A `start` that is named, 0 among them, is an ask for a part (decision 9), and a `start` past 2**31 - 1 is refused before the verb, as a negative one is.

`_is_a_start_miss` of `caller_files` is `is_a_start_miss`, since the door asks it too (decision 15). A file whose name begins with a dot in the caller's home is kept as a refused read at the door, where part 6 leaves it out for a file call: no program asks for its settings through the door.

wasiverse refuses a lone surrogate in an argument as `invalid_arguments` (EXECUTED on the build), so none reaches vfs.

A long answer costs Perl and JavaScript most of the default fuel, which the text did not say. A `read` of 1 MiB of ASCII took 9.9 billion of the 20 billion instructions in Perl, 4.8 in `node` and 0.07 in Python. One MiB of Cyrillic took 22.6, 14.1 and 0.2 (EXECUTED on the build). So Perl cannot take a whole answer of 4 MiB by default. The page says so. The bounds were left as they are, since a program can open the file instead. Naming a `length` saves nothing on a whole file, and `node` saves only where it keeps the file a `Buffer` (EXECUTED in the code review).

A run by a script's first line has the door with no code of its own, which `test_a_script_run_by_its_first_line_has_the_door` holds. The test of `settled` and the runs that are stopped hold decision 14: with the wait taken out, a cancel and a deadline each answered before the write had landed.

`tests/documentation/test_programs_page.py` holds the page's tables of tools and of bounds to the code.

Amended on 2026-12-22 for [the code review](code-reviews/part-13-code-review.md), whose Disposition says what was done about each finding: decisions 3, 9, 11 and 15, six tests, and the page.

## One line

A program whose caller set `VFS_DOOR=1` calls eight verbs by name; each call is one verb judged, recorded and charged as the caller's own, and no change of its lands after the run has answered.
