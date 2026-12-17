# `exec` of a wasiverse word runs it as the caller, with its words, input, directory and exit status, and a line can type the word

A draft, written on 2026-12-17, reviewed twice ([the review](reviews/part-6-spec-review.md)), amended on 2026-12-17, and found fit to build at its second reading, whose two fix texts are written in; nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `077221fa`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 6 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), the first part a caller can see, written from [spec 5's part 19](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-every-caller-may-run-them.md), [part 9](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-9-a-line-finds-a-command-word-on-path-and-starts-it-by-one-call-of-exec.md) and wasiverse's specification 222. A line marked READ was read in the named file. EXECUTED names a probe under [probes/part-6/](probes/part-6/), each beside its output: [what a run is handed and what it answers](probes/part-6/part_6_what_a_run_is_handed_and_what_it_answers.py) (the run probe), [what vfs answers today for a wasiverse word](probes/part-6/part_6_what_vfs_answers_today_for_a_wasiverse_word.py) (the vfs probe), and [whether `HOME` names code Python loads at start](probes/part-6/part_6_whether_home_names_code_python_loads_at_start.py) (the home probe); the review's two probes are named where cited.

## The outcome wanted

A caller types a wasiverse word in a line, or calls `exec` of its path, and the program runs over the caller's files as the caller.

```
$ cd /work
$ rev names.txt                      # a relative name, read as /work/names.txt
ecila
$ echo '{"a": 41}' | jq '.a + 1'     # connected input, gathered whole
42
$ awk 'BEGIN { print "x" > "out.txt" }'; cat out.txt
x
$ perl -e 'exit 3'; echo $?
3
```

The same from Python: `await fs.exec("/bin/rev", ["names.txt"], cwd="/work", authority=alice)`.

- **Every caller may run a word** (spec 5 part 19 decision 8); a policy may deny one caller the `exec` step, typed or called.
- **The program is handed the words as given, the call's environment, directory and input**, and nothing of the host.
- **The answer is a `Run`**: what the program wrote and its status, or the budget's that ended it.
- **`stat /bin/jq` answers where `jq` is installed**, so a line's lookup finds it; every other face is part 7's.

## Builds on

- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, reviewed, not built: `InstalledPrograms` (decision 12), read once as `self._programs` (11); `store.check_python_set` (15); `store.files_gone` (16); a run off the file system's loop (21), pinned by `test_a_first_run_leaves_the_loop_free`, given to this part; no `cache_dir=` or `artifacts=` (9); the marker `programs(*names)` and the tiers (27).
- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**, reviewed, not built: `CallerFiles` (decision 2), made inside the `exec` call (4), each file call a row beneath it (5), `evidence` (21), a verb's exception passing through (22); `sort_readdir` left off (its Cost).
- **[Part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, reviewed, not built: `caller_mount(files)` writable at `/`, `hold_bytes` (decision 6), a pending body dropped at a run's end (3), `ProgramRouter` and `SessionRouter(guard)` (23), refused changes in `evidence` (21).
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, reviewed, not built: `budget_for` and `RunBudget.keywords` (decision 2), `RunMeter` and `charge` (decisions 7, 9), `stdin_refusal` (12), `RUN_PLACES`, `PLACES` and `acquire` (13, 14), one `_Claim` a run (15), the deadline made at the ask (17), `within` (18), `ENDS` and `answer_of` (23). Each item of its Scope "Out" is a decision below.
- **Spec 5 on this branch, built**: the selection by path in `_exec_core` (`src/vfs/base.py:3702-3843`), `exec_takes_input` (`:3583-3622`), `ExecRunner` (`src/vfs/shell/host_components.py:400-494`), `line_refusal` (`src/vfs/shell/host.py:445-457`), `ENVIRONMENT` (`:170-176`), `_with_tmpdir` (`:794-799`), `check_tool_name_available` and `_shell_clash` (`src/vfs/tools.py:218-226`, `:607-622`).
- **Spec 5's part 19**, drafted, not reviewed, not built, waited on: the shipped entry and its row (decision 6), every caller holding `contribute` at it (decision 8), a grant at it refused (decision 9), a policy as the way to keep a caller from it (decision 10), `exec` through a session (decision 14). This part adds its own shipped entries (decision 2) and is built after part 19.
- **wasiverse as built at `b79f2eb`**: `run_async`'s keywords (READ, `tests_wasiverse/public_api.txt:70`); the word passed as `program` is the program's `argv[0]` (READ, `python/wasiverse/_runner.py:924`, `_artifacts.py:400`); `root=None` grants a private host directory writable at `/` (READ, `_runner.py:419-421`), and `root=False` none.
- **wasiverse's specification 222, "A call names its working directory"**, reviewed twice, not built. Relied on: decision 1, one absolute `cwd`, for Python not the reserved runtime path; 3, a `cwd` no mount serves is refused with `ValueError`; 5, `PWD` in `env=` is refused; 6, a directory that cannot be entered gives one line and status 125; 7, one `stat` of it, counted; 14, a provider never learns it. If its build changes the shape: a renamed keyword changes decision 11's call site alone; another status for a directory that cannot be entered reaches the caller as the program's (decision 14); and without 222 this part is not built, since every relative name of every program but Perl then resolves against `/` (EXECUTED, the run probe: part A asked `d.txt` as `/d.txt`; part B, with `PWD=/work` in `env=`, Perl asked `/work/d.txt`, since the Perl guest reads `PWD`, 222 decision 4); vfs cannot set a working directory from its side for the others.
- **The order**: after parts 2, 3, 4 and 5, and after spec 5's part 19; part 7 follows, and the two reach `dev` together (the plan's seam "Part 6 and part 7").

## What this part asks of wasiverse

Nothing beyond item 1 of part 2's list, specification 222 built and released. Every other behaviour below is wasiverse's today, and the Python program's reserved directory, which wasiverse names only in a private module, is written by vfs as a constant of its own (decision 9).

## Terms

The plan's terms hold, and those of parts 2 to 5. This part adds three.

- **A served word**: a wasiverse word whose program is installed and whose name no table of the shell holds. 30 of the 31 when every program is installed; `sed` is the shell's until part 8.
- **The arm**: the branch of `exec` that runs a served word, `run_word` in `src/vfs/programs/words.py`.
- **A run loop**: one thread of the `vfs-programs` pool and its event loop.

## What the code does today

### vfs

EXECUTED, the vfs probe, as a named caller on an open file system in memory:

- `exec` and `stat` of `/bin/jq` answer `vfs.not_found`, 127; `exec_takes_input("/bin/jq")` is false. In a line `jq` answers 127, "command not found", `python3` 127 with the hint "vfs runs no interpreter inside a line", and `sed` runs, the shell's own.
- `add_tool` of a tool named `jq` is taken; one named `sed` is refused.
- 19 of the 31 words are in the hint table `UNKNOWN_PROGRAMS` (`src/vfs/shell/unavailable.py:25-43`, `:106-112`): `awk`, `base64`, `column`, `comm`, `df`, `du`, `less`, `ln`, `md5sum`, `paste`, `perl`, `python`, `python3`, `readlink`, `realpath`, `rev`, `rg`, `sha256sum`, `yes`. A hint is printed only for a lookup that misses (`host_components.py:392-397`).
- `exec` of a stored script as the system actor answers `vfs.invalid`, 2 (`line_refusal`, `host.py:455-456`).

READ: a line hands `exec` its exported variables, `PWD` among them (`host.py:595`). Beneath `/bin`, the mask, the directory and a consultation are refused first (`base.py:3739-3751`), then `answer_bin_exec` answers `not_found` for a name not in `catalogue.entries` (`src/vfs/catalogue.py:728`), and no session's guard reaches that branch (`base.py:3809-3821`). `ExecStreams` keeps writes as bytes (`src/vfs/results/execution.py:236-244`); `Run.exit_code` is 0 to 255 (`:143`), its streams text with invalid bytes replaced (`:121-122`).

### wasiverse

EXECUTED, the run probe, Perl and Python through `run_async`:

- **Words arrive unchanged**: `;`, `$HOME`, `*`, `--help` and `a b` each arrived as one word.
- **The environment is exactly `env=` but for Python**: Perl saw the keys given, none for `env=None`, never the host's. Python also gets `TMPDIR=/tmp`, `PYTHONTZPATH=""` and a private read-only `HOME`, each unless `env=` names it (READ, `_runner.py:104`, `:1022-1026`).
- **Refused with `ValueError` before the run**: an `env` key beginning `_PYTHON_`, a NUL anywhere, a word not encodable as UTF-8.
- **Statuses are reduced to 0 to 255** (`exit 300` gave 44); **output is bytes, a stream each**; **`None` and `b""` as input each read nothing**.
- **`utils` and `jq` are not at their pinned digests in this build**: `run_async` raises `ArtifactsMissing` for `rev`, `jq` and `utils`.
- **Python's start reads nothing under `HOME`** (EXECUTED, the home probe): with `HOME=/`, a planted user `.pth`, `PYTHONUSERBASE`, `PYTHONSTARTUP` and `PYTHONPATH`, `python3 -c` asked the provider for no path at start.

## The problem

Parts 2 to 5 build a store, a provider and a budget no caller can reach: `exec` of `/bin/jq` answers 127. The arm must keep the file system's loop free, start nothing it cannot bound, and hand a caller's code nothing of the host.

## Decisions

### Which words are served

1. **A served word is each installed wasiverse word whose name the shell does not hold.** `served_words(programs: InstalledPrograms) -> Mapping[str, str]` in `src/vfs/programs/words.py` maps each word to its program, once a file system, from part 2's `program_for`, leaving out a word `shell_clash(word)` answers for. `shell_clash` is `src/vfs/tools.py`'s `_shell_clash` (`:607-622`) made public under that name, its one caller, `check_tool_name_available`, changed, and `served_words` its second. Reason: part 8 settles `sed`, the one word both hold (EXECUTED, the review's probe of the shell's words); one predicate decides what the shell holds, and a second list would drift.
2. **The catalogue gains the wasiverse kind of shipped entry, beside part 19's.** `Catalogue` gains two fields, `programs: InstalledPrograms` and `words: Mapping[str, str]` (the served words), set once when the file system makes its catalogue and kept by `with_added` and `with_removed`. No file system holds `EMPTY_CATALOGUE`: `__init__` makes its catalogue from `self._programs` (`base.py:604` today sets `EMPTY_CATALOGUE`). `NO_PROGRAMS`, in `catalogue.py`, holds no installed program and no word, is used by `EMPTY_CATALOGUE` alone, and is never a file system's. A name in `words` is a shipped entry of this part, answered from `words` and `programs` alone; this part adds no field to the structure where part 19 keeps its shell words, and applies each rule part 19 gives a shipped entry (decisions 6, 8 to 13 and 15, as its decision 18 lists) to a name in `words`. Reason: the plan's row, "the wasiverse kind of shipped entry in the catalogue"; one snapshot holds every name `/bin` answers.
3. **`stat` of `/bin/<word>` answers part 19's row for a shipped entry, and so does a line's lookup.** The row is `kind` `file`, `executable` true, `can_read` true, `can_write` false, and no version, owner or time (part 19 decision 6). Its `size_bytes` is the manual's, which part 7 serves; on this part's commit alone it is `None`, as a row with no size is. A word whose program is not installed answers `vfs.not_found`, as today. `/bin/<word>/x` answers `vfs.wrong_kind`, as a tool's path does (`catalogue.py:730-731`). Reason: a line's lookup needs a `stat` answering a readable file with the bit (`host_components.py:343-353`).
4. **`add_tool` refuses every wasiverse word, installed or not, and `remove_tool` refuses one.** `check_tool_name_available(name, existing, *, programs: Mapping[str, str])` refuses a name in `programs`, "cannot register tool '<name>': clashes with a wasiverse program", and `Catalogue.with_added` passes `self.programs.words`, all 31. `with_removed` of a word in `programs.words` raises `ValueError`, "'<name>' is shipped with vfs", part 19 decision 12's words. Reason: spec 5 part 19 decision 19, "the name stays refused to `add_tool`", so a later fill of the store meets no tool of that name (EXECUTED, the vfs probe: a tool named `jq` is taken today).
5. **Each wasiverse word leaves the hint table.** The 19 words of `UNKNOWN_PROGRAMS` listed above are removed from `_HINTS` and from `UNKNOWN_PROGRAMS` in `src/vfs/shell/unavailable.py`, whether or not a host installs the program. A word whose program is not installed then misses the lookup as any unknown name does: 127, "command not found". Reason: the file's docstring, "a name that is later served leaves this table in the change that serves it"; a fixed "not installed" hint is false where a caller's `PATH` leaves out `/bin`. Choice 2 gives the other side.

### Selecting the arm

6. **`answer_bin_exec` selects the arm for a name in `catalogue.words` before it asks any rung.** A deeper path, such as `/bin/jq/x`, answers `vfs.wrong_kind`, as a tool's does; any other path of a served word is handed to `runtime.run_word`, a coroutine `ToolExecRuntime` gains; no storage question is asked (part 19 decisions 8 and 11). A name in neither `words` nor `entries` answers as today. `_exec_core` builds `run_word` as a closure over the call's `words`, `stdin`, `cwd`, `env`, `call`, the caller, the router of decision 7, `self._lines` and `self._hop_budget_default`, and passes it in the runtime. Reason: the plan's row names `answer_bin_exec`'s selection as this part's change; the mask, the directory and the consultation are refused before it (`base.py:3739-3751`); `_ask_rungs` is a storage question (`catalogue.py:722-726`) part 19 never asks of a shipped entry; `_split_bin_target` names `/bin/jq/x` `jq` (`:1485-1491`).
7. **The router is the kernel, or `SessionRouter(guard)` through a session.** `_exec_core` hands its `guard` to the branch beneath `/bin`, which today drops it, and `run_word` builds `CallerFiles` with `self` where `guard` is `None` and `SessionRouter(guard)` otherwise. Reason: part 4 decision 23; spec 5 part 19 decision 14 has a program's verbs pass the session's guard, as a script's do.
8. **`exec_takes_input` answers true for a served word, so a line gathers its connected input.** `answer_bin_takes_stdin` (`catalogue.py:667-700`) answers true for a name in `catalogue.words` once the mask and the depth of the path are checked, and asks neither a rung nor a binding. The input is gathered by `ExecRunner` up to `DEFAULT_STDIN_BYTES` as built (spec 5 part 9 decisions 15 and 16) and handed over whole as `stdin`. A command whose input is not connected is handed `stdin=None`. Reason: ruled 2026-12-16, input is gathered whole before the run. Part 7 decides whether `--help` as the first word prints the manual, and amends this answer for that word if it does.

### The arm, in order

9. **`run_word` refuses, in this order, before a place is asked for, and each refusal writes nothing and runs nothing:**

    | Check | Answer | Precedent |
    |---|---|---|
    | the caller is the system actor | `line_refusal(who, lines, None)`: `vfs.invalid`, 2, "a line never runs as the system actor; name the caller's authority" | spec 5 part 8 decision 4 |
    | `arguments=` is given | `vfs.invalid`, 2, "a program takes words; pass them in args" | spec 5 part 19 decision 14 |
    | a word, or a key or value of `env`, is not encodable as UTF-8 | `vfs.invalid`, 2, "exec args: a word is not valid UTF-8", or "exec env: …" | wasiverse raises `ValueError` (EXECUTED) |
    | a key of `env` begins `_PYTHON_` | `vfs.invalid`, 2, "exec env: names beginning _PYTHON_ are reserved by the program runner" | the same (EXECUTED) |
    | the program is `python` and `cwd` is `PYTHON_RUNTIME_DIR` or beneath it | `vfs.invalid`, 2, "exec cwd: /usr/local/lib is the Python program's own" | 222 decision 1 |
    | `stdin_refusal(face, stdin)` answers | `vfs.budget_exhausted`, 137 | part 5 decision 12 |
    | `current_exec_depth() >= hop_budget` | `vfs.budget_exhausted`, 137, "<word>: exec depth exceeds <N>" | `catalogue.py:753-755` |
    | a policy denies the `exec` step | the policy's answer, typed in a line or called directly | spec 5 part 19 decision 10 |
    | the program is `python` and `check_python_set(word)` answers | that answer, `vfs.unavailable.program`, 126 | part 2 decision 15 |

    `PYTHON_RUNTIME_DIR: Final = "/usr/local/lib"` is a constant of `words.py`, pinned by a test. A NUL, an empty name and a name holding `=` are already the gate's (`src/vfs/params.py:129-138`). The policy's step is the `call` `_exec_core` built. A line starts a served word by one `exec` of its path (spec 5 part 9 decision 1), so a policy denying a caller `/bin/jq` refuses the word typed in a line with the same answer (EXECUTED, the review's probe of a line's lookup); part 19 decision 10's "a word typed bare in a line is no `exec` step" holds for a shell word alone. Reason: a caller's arguments never reach wasiverse's checks, whose `ValueError` would be part 5's `failed` end, `vfs.internal`; the policies are asked before any work of the host (spec 5 part 8 decision 6), and the Python set is read only for a call they admit.
10. **Then the run starts, in this order.** Inside `with exec_depth():` `run_word` builds `budget = budget_for(lines)`, and asks `PLACES.acquire(budget.deadline)`; false answers `ENDS[End.no_place]`, 124, with nothing run. With the place held it makes `meter = RunMeter(budget, asyncio.get_running_loop())`, `files = CallerFiles(router, who, charge=meter.charge, hold_bytes=budget.hold_bytes)`, takes an idle run loop (decision 18), makes one `_Claim`, submits the run's coroutine with `asyncio.run_coroutine_threadsafe(coro, run_loop)`, wraps it with `asyncio.wrap_future`, awaits `within(run, budget, meter)`, and converts the end by decisions 16 and 19. The `_Claim`'s `finally`, its done callback and the `except` around the submit are part 5 decision 15's, each giving the run loop back before it releases the place. Reason: part 5's Scope "Out" names each step; `CallerFiles` is made inside the call so its context carries the row and the depth (part 3 decision 4); the place and the loop go back together, so a held place always finds a loop. `run_word` sets part 14's `RunningRun` around the run, before `CallerFiles` and `Door` copy the context, and turns an end of `Stop.asked` into part 14's interrupted `Run` (added on 2026-12-17 after the review of part 14).

### The one call

11. **`src/vfs/programs/words.py` holds the one call of `wasiverse.run_async` in vfs**, made in the run's coroutine on its run loop:

    ```python
    await wasiverse.run_async(
        list(words), program=word, root=False, mounts=[hop_mount], env=environment,
        stdin=stdin, cwd=str(cwd), **budget.keywords(meter), **PROGRAM_KEYWORDS.get(program, {}),
    )
    ```

    `hop_mount` is `caller_mount(files)` with its provider replaced by `LoopHop(files, fs_loop)` (decision 17), its guest path `/` and `writable` kept. `root=False` is written although it is the default, since `root=None` grants a private host directory at `/` (READ, `_runner.py:419-421`). Reason: one call site, so one test holds decision 12.
12. **The run is closed: no host directory, no host function and nothing of the host's environment.** The call passes no `grants=`, `host=`, `gate=`, `tools=`, `import_path=`, `cache_dir=` or `artifacts=`; `CLOSED_KEYWORDS` is the frozenset of those seven and `root`. `PROGRAM_KEYWORDS: Final[Mapping[str, Mapping[str, object]]]`, keyed by program name, is empty: parts 9 and 11 each add one row, and part 13 is the one part that adds `tools=`, through this call site. No row may name a key of `CLOSED_KEYWORDS`, which a test holds over every row. No module of `src/vfs/programs/` names `os.environ`, `os.environb`, `os.getenv` or `os.getenvb`. Reason: anything handed beyond the caller's files is a way round the gate (EXECUTED, the run probe, part C: a host variable reached no program).
13. **The words are the call's, unchanged, and `argv[0]` is the word of the path.** `argv` is `words` as given, `--help` included, and `program` is the last name of the path, so `/bin/jaq` runs `jq` as `jaq` and `/bin/rev` runs `utils` as `rev`. No word is parsed, expanded or split. Reason: spec 5 part 19 decision 14; wasiverse dispatches by `program` (READ, `_runner.py:924`); `--help` is the program's until part 7 decides.
14. **The directory is the call's `cwd`, handed as `cwd=` and never checked by vfs.** A directory that does not exist, or names a file, is wasiverse's step: one line on standard error and status 125, the program's (222 decision 6). The step's one `stat` is a file call, charged as any other (part 3 decision 7). A `PWD` in `env` is dropped and `cwd` stands for it. Reason: spec 5 part 8 decision 17 does not check `cwd` exists; 222 decision 5 refuses `PWD` in `env=`, which a line always exports (`host.py:595`); 222 decision 3 accepts every `cwd` under the mount at `/`.
15. **The environment is the call's, with `PWD` taken out and the session's folder as `TMPDIR`.** `run_environment(env: Mapping[str, str] | None, who: Authority) -> dict[str, str]`: a mapping is exactly the variables the program starts with, less `PWD`; `None` is `ENVIRONMENT` (`HOME=/`, `PATH`, `LC_ALL`, `TZ`). Through a session `TMPDIR` is the session's folder unless the mapping names one, by `with_session_tmpdir`, which is `host.py`'s `_with_tmpdir` (`:794-799`) made public under that name. Python alone also receives wasiverse's `TMPDIR=/tmp`, `PYTHONTZPATH` and a private read-only `HOME` for each it is not given (EXECUTED). A variable that names code, `PERL5LIB`, `PERLLIB`, `PERL5OPT`, or `HOME` for jq's search folders, is handed as the caller gives it. Reason: spec 5 part 8 decision 18 and part 19 decision 14 give a script and a shell word this rule; every file such a variable names is read as the caller (Security).

### The answer

16. **A run that exited becomes a `Run` holding its bytes and its status.** `ExecStreams.writes` is `((1, completed.stdout), (2, completed.stderr))`, each present only where not empty, standard output first, as `writes_from_run` orders them. The `Run` holds `ops=("exec",)`, the two streams decoded as UTF-8 with replacement, `exit_code` the program's, `fuel_used` from `Completed.fuel_used`, and `success` true for any status. Reason: spec 5 part 9 decision 17, "inside the kernel the two streams stay bytes"; a program's failure is a status, as a script's is (spec 5 part 8 decision 23). wasiverse keeps the streams apart and reduces a status to 0 to 255 (EXECUTED: 300 gave 44).
17. **Each provider call runs on the file system's loop, through `LoopHop`.** `LoopHop(files: CallerFiles, loop: asyncio.AbstractEventLoop)` has one coroutine for each method of the handle protocol that `CallerFiles` defines, and no other attribute of a protocol name, so wasiverse answers `ENOTSUP` for the same optional calls it would for `CallerFiles` (READ, `_mounts.py:1029-1031`). Each method is `await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(getattr(files, name)(*args, **kwargs), loop))`; a cancel of the run's task cancels the verb's task on the file system's loop, and a closed loop raises `RuntimeError`, which wasiverse records as a fault (decision 20). Reason: part 2 decision 21; part 3's provider is coroutines of the file system's loop.
18. **The `vfs-programs` pool is `RUN_PLACES` run loops, made on the first run in the process.** `RunLoops` in `words.py` starts `RUN_PLACES` daemon threads named `vfs-programs-<n>`, each running one event loop forever, and keeps the idle ones in a `queue.SimpleQueue`; `take()` answers an idle loop without blocking, which a held place guarantees, and `give_back(loop)` returns one. `RunLoops` is made under a module lock on the first run, as `shell_pool` is. A forked child forgets the loops and resets `PLACES` to none held, as `offload.py:673-690` resets each `ToolPlaces`; `RunPlaces._reset_after_fork` is part 5's (its decision 14). The hook is registered with `os.register_at_fork(after_in_child=...)` at the import of `words.py`, and its body carries `# pragma: no cover - runs only in a forked child; pinned by a subprocess test`, as `offload.py:673` does. Reason: part 5 decision 18 needs the loop before the submit, and a first load holds its thread (part 2 decision 21); precedent `shell_pool` (`src/vfs/offload.py:193-207`).
19. **A run that did not exit becomes a failed `Run` from part 5's `Ended`.** `Ended` holds `kind`, `status`, `data` and `line`. The error is `classified(ended.kind, face, detail=<ended.line without its trailing newline and its leading `<word>: `>, data=ended.data)`, fatal; the streams are those `answer_of` keeps, with its line appended to standard error; `exit_code` is `ended.status`; the writes are bytes, as in decision 16. For the end `files_gone`, the error is `store.files_gone(word, program, str(failure))`, part 2's, called here once. For `no_place` and `input`, nothing is written. For the end `trapped`, whose kind is none, the `Run` is the program's, as decision 16 builds an exited run: `success` true, no error, `exit_code` `ended.status`, 134, and the streams `answer_of` keeps with its line appended to standard error. Reason: part 5 decision 23 gives the kind, status and words; part 2 gives its refusal to this part's call site.
20. **What a run kept of its refusals is shown as warnings, and a fault inside vfs once.** Each fact of `files.evidence` is a warning of the `Run`, as a line's kept refusals are (`host.py:1031-1052`), at most `LINE_FACTS`. A run whose `Completed.files.faults` is not empty logs the first fault at `ERROR` on `vfs.programs` with its method, path and error, and the count of the rest in the same line, and the `Run` gains one warning `vfs.internal`, "a file call failed inside vfs; the host's log holds the cause". The program's status stands. Reason: parts 3 and 4 give this part both; a refusal is the evidence a caller needs when the program printed nothing; a fault is vfs's own, its text kept from the caller (part 5 decision 23).

### Who runs a word

21. **Every caller with a name, and a caller with none, may run a served word; the system actor may not.** A named caller's program reaches what its verbs reach; an anonymous caller's program sees `EACCES` at every path its verbs refuse (part 3 decision 20). The system actor is refused by decision 9's first row. A policy that denies a caller the `exec` step at `/bin/<word>` binds a line that types the word exactly as it binds a direct `exec` (decision 9). Reason: spec 5 part 19 decision 8; the system actor's verbs are judged by nothing, and spec 5 part 8 decision 4 refuses it a script for that reason. Choice 1 gives the other side.
22. **The call is one `exec` step and one row, and each file call a row beneath it.** The row is `exec`'s, by `@logged_as("exec")` for a line and the verb for Python (`call_log.py:732`). Through a session the reply is cut and saved as any `exec`'s is (`base.py:3696-3700`). Reason: spec 5 part 19 decision 14; part 3 decision 5.

## Cost

The multipliers are the verb call, about 150,000 a day, 20 a second at peak, and the plan's assumptions: 1,500 runs a day, 50 file calls each.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| `stat` of a word's path; the selection | per verb call beneath `/bin` | one dict lookup, no statement | in proportion |
| Decision 9's refusals | per run | one pass over words and variables, one policy step; part 2's check for `python` | 1,500 a day |
| The hop | per file call | two cross-thread calls | 75,000 a day, 10 a second at peak |
| The run loops | per process | `RUN_PLACES` idle threads | at most 16 |
| The `Run` | per run | two streams decoded once, at most `LINE_FACTS` warnings | 16 MiB a stream at most |

- **A read never waits on a run.** The file system's loop runs only verbs and the hop's callbacks; a run's verification, load and work are on its run loop (part 2 decision 21).
- Part 5's Cost holds for every run; this part adds the rows above.

## Security

A program is code a caller wrote, run as that caller.

- **What it reaches, as whom**: the caller's files through one provider at `/`, each file call a verb as the call's authority, judged by its rights, every policy and a session's guard (parts 3 and 4); and wasiverse's own read-only paths, holding no caller's data (part 3 decision 25). A program never sends an authority.
- **What it cannot reach**: a host directory, a host function, the host process's environment (decision 12), the network, processes and threads (`docs/wasiverse/security.md:9`).
- **Code another caller wrote**: a variable the caller hands, such as `PERL5LIB` or `HOME`, may name a file another caller can write, whose code then runs with this caller's rights, as a sourced script's does. vfs hands such a variable only as given, or `HOME=/`; jq reads `$HOME/.jq` only for a module it does not have (226 decision 10), and Python's start reads nothing under `HOME` (EXECUTED). A grant at the root decides who can write `/.jq`.

## Left as it is

- **How a bare word is resolved**: spec 5 part 9 decision 1, a lookup on `PATH`, then one `exec`.
- **What `close` does to a call in flight**: unchanged; a run whose file system's loop closes is answered `EIO` at each later file call, ends at its own exit or at `deadline_s`, and gives its place and loop back in its `finally`.
- **`HOME` for `env=None`**: `ENVIRONMENT`'s `/` until spec 5 part 18 lands; when it does, `run_environment` sets `HOME` by part 18's function as it sets `TMPDIR` by `with_session_tmpdir`, so a direct call and a line hand a program the same `HOME`, and the Security bullet on `$HOME/.jq` reads the caller's home.

## Tests

Each is seen failing before its code and reads no clock. In `tests/programs/test_words.py`, with no program's files: a double of `wasiverse.catalog` installs the programs named, and a recording double of `wasiverse.run_async` stands in for the run, answering a `Completed` it is given or raising.

- `test_a_served_word_is_each_installed_word_the_shell_does_not_hold`: with `utils`, `jq` and `sed` installed, `served_words` holds the 19 words of `utils` and `jq`, `jaq` among them, and not `sed`.
- `test_stat_of_a_served_word_answers_every_caller`: under a posture of `none` at `/`, a named caller with no grant and a caller with no name each `stat` `/bin/jq` to part 19's row with zero statements, counted; `/bin/python3`, not installed, answers `vfs.not_found`, and the line `python3 -c 1` 127 with no hint; `/bin/jq/x` `vfs.wrong_kind`.
- `test_exec_of_a_served_word_asks_no_rung_and_a_deeper_path_is_wrong_kind`: an `exec` of `/bin/jq` under a posture of `none` issues zero storage statements before the policy step, counted; `exec("/bin/jq/x")` answers `vfs.wrong_kind` with the double of `run_async` called zero times.
- `test_add_tool_refuses_every_wasiverse_word_installed_or_not`: over an empty store, a tool named each of the 31 words raises `ValueError`; `remove_tool` of each raises "is shipped with vfs"; `UNKNOWN_PROGRAMS` holds none of the 31.
- `test_each_refusal_comes_before_a_place_and_runs_nothing`: one case for each row of decision 9; each answers its kind and status, and `PLACES.acquire` and the double of `run_async` are each called zero times; a policy that denies `/bin/jq` for one caller refuses that caller's `exec` and the same word typed in a line, each with the policy's answer, since a line starts a served word by one `exec` of its path; another caller's call runs, both ways.
- `test_the_one_call_is_closed`: the double records one call; its keyword names are exactly `program`, `root`, `mounts`, `env`, `stdin`, `cwd` and the keys of `budget.keywords(meter)`; `root` is `False`; no name of `CLOSED_KEYWORDS` but `root` is present; `mounts` is one `HandleMount` at `/`, writable, whose provider is a `LoopHop` over a `CallerFiles`.
- `test_no_program_row_names_a_closed_keyword`: every row of `PROGRAM_KEYWORDS` is disjoint from `CLOSED_KEYWORDS`; and no module of `src/vfs/programs/` names `os.environ`, `os.environb`, `os.getenv` or `os.getenvb`, by parsing.
- `test_the_words_arrive_unchanged_and_argv0_is_the_paths_word`: `exec` of `/bin/jaq` with `;`, `$HOME`, `*` and `--help`; the double sees `program="jaq"` and those four words.
- `test_the_environment_is_the_calls_less_pwd_with_the_sessions_tmpdir`: `env=None` gives `ENVIRONMENT`; a mapping with `PWD` gives the mapping without it and `cwd` as given; through a session `TMPDIR` is the session's folder, and a mapping's own `TMPDIR` stands; a variable the test sets in `os.environ` is absent.
- `test_a_line_types_a_word_and_hands_it_connected_input`: `echo abc | rev` hands the double `stdin=b"abc\n"`, `cwd` the line's directory and `program="rev"`; `rev x` with no pipe hands `stdin=None`; `exec_takes_input("/bin/rev")` is true.
- `test_a_run_that_exited_is_a_run_of_its_bytes_and_status`: a `Completed` with standard output `b"\xff\xfeok\n"`, standard error `b"e\n"`, exit 3 and `fuel_used` 9; the writes are those bytes, standard output first; `Run.stdout` holds the replacement character; `exit_code` 3, `success` true, `fuel_used` 9.
- `test_each_end_that_is_not_an_exit_is_a_failed_run`: the double answers a trap out of fuel, raises `ArtifactsMissing`, and raises `RuntimeError("pooling allocator exhausted")`; each `Run` carries part 5's kind and status and its line on standard error; `store.files_gone` is called once for the second; a `Completed` trapped `stack overflow` gives `success` true, no error, exit 134 and the line on standard error.
- `test_a_python_run_checks_its_set_first`: `check_python_set` is called once for `/bin/python3`, zero times for `/bin/perl`; a refusal answers 126 and calls neither `acquire` nor the double.
- `test_kept_refusals_are_warnings_and_a_fault_is_shown_once`: a run whose provider was refused two reads answers two warnings; one with two faults answers one `vfs.internal` warning and logs one `ERROR` line on `vfs.programs` naming the first and a count of one more, and keeps the program's status.
- `test_a_first_run_leaves_the_loop_free`, part 2's: a double of `run_async` that blocks its thread on a `threading.Event` before its first `await`; while it blocks, 50 `stat` calls on the file system's loop answer; the double then runs on a thread named `vfs-programs-*`.
- `test_each_file_call_runs_on_the_file_systems_loop`: through `LoopHop`, a recording router notes the thread of each verb: the file system's; the method was sent from a run loop; `LoopHop` has exactly the protocol methods `CallerFiles` has.
- `test_a_place_and_its_loop_are_given_back_once_on_every_path`: a run that ends, a run cancelled before its first step, and a submit to a closed loop; for each, `PLACES.release` is called once and the idle queue holds `RUN_PLACES` loops after.
- `test_a_forked_child_holds_no_place_and_runs`: a subprocess test forks while a run holds a place; the child's held count is 0 and its first run takes a loop.
- `test_through_a_session_a_words_change_passes_the_guard`: through a session's `exec` of `/bin/rev`, the router `CallerFiles` holds is a `SessionRouter` over the session's guard.
- `test_the_call_is_one_exec_row_and_its_file_calls_are_beneath_it`: the call log holds one `exec` row and one row for each verb the double's provider calls made, each with that row as its parent.

In `tests/programs/test_word_runs.py`, through `exec` and `cli`:

- `test_rev_reads_a_relative_name_in_its_directory`, marked `programs("utils")`: `cd /work; rev a.txt` and `exec("/bin/rev", ["a.txt"], cwd="/work")` print the reversed line; `echo abc | rev` prints `cba`; `rev` in a directory that does not exist answers 125 with wasiverse's line.
- `test_jq_reads_connected_input`, marked `programs("jq")`: `echo '{"a": 41}' | jq '.a + 1'` prints `42`, and `jaq` the same.
- `test_awk_writes_beside_its_directory`, marked `programs("awk")`: `cd /work; awk 'BEGIN { print "x" > "out.txt" }'` stores `/work/out.txt`.
- `test_perl_is_handed_its_words_its_environment_and_its_status`, marked `programs("perl")`: the run probe's parts A, C, F and H through `exec`.
- `test_the_python_runtime_directory_is_refused_by_wasiverse`, marked `programs("python")` and `slow`: with one `HandleMount` at `/`, `run_async` with `cwd` `PYTHON_RUNTIME_DIR` and with `PYTHON_RUNTIME_DIR + "/x"` each raise `ValueError`, and `cwd="/usr/local/libx"` runs.

## Scope

In: `src/vfs/programs/words.py` (`served_words`, `run_word`, `run_environment`, `LoopHop`, `RunLoops`, `_Claim`, `PROGRAM_KEYWORDS`, `CLOSED_KEYWORDS`, `PYTHON_RUNTIME_DIR`); `src/vfs/catalogue.py` (`Catalogue.programs` and `.words`, `NO_PROGRAMS`, `answer_bin_exec`'s selection, `answer_bin_takes_stdin`, `ToolExecRuntime.run_word`, the `stat` row); `src/vfs/base.py` (the catalogue made from `self._programs`, `run_word` built in `_exec_core`, the guard handed beneath `/bin`); `src/vfs/tools.py` (`shell_clash`, the `programs` keyword of `check_tool_name_available`); `src/vfs/shell/host.py` (`with_session_tmpdir`); `src/vfs/shell/unavailable.py` (decision 5); `tests/shell/test_developer_verbs.py:57-60`, `tests/shell/test_refusal_words.py` and `tests/shell/test_host_components.py:52`, which pin a removed hint; part 5's `RunPlaces._reset_after_fork` (decision 18); the two test files named. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and `scripts/docs.sh check`; its CI is the gate. It waits on part 19 and on the release of part 2's decision 1, and reaches `dev` with part 7.

Out:

- Every face of a word but `stat` and `exec`, and the manual's size in the row: part 7.
- `sed` and the table of the 31 names: part 8.
- A row of `PROGRAM_KEYWORDS`: parts 9 and 11. `tools=`: part 13.
- Every figure and status of a run: part 5.

## What the docs must say

- `documentation/reference/programs.md`, new, in `navigation.json` beside `shell.md`: what a word runs, as whom, what it is handed and closed to, the statuses by part 5's table of ends, and the errno for each kind by parts 3 and 4.
- `documentation/reference/shell.md`: rows 313 to 316 lose every wasiverse word; a word whose program is installed is typed as `grep` is, and one whose program is not answers 127, `command not found`, with no hint; `git` and `sudo` keep row 313.
- The glossary gains "Wasiverse word": "The name or an alias of a program wasiverse runs, such as `jq` or `python3`; it is in `/bin` where the host installed its program, and every caller may run it."
- Docstrings: part 5's sentence on `shell_budgets`; `exec`, what a word runs and is handed; `Run.fuel_used`, a program's instructions too.

## Not checked

- 222 is not built: `cwd=` was never run.
- `utils`, `jq` and `awk` were not run through `run_async` (the first two are not at their digests here, `awk` is not built); the JavaScript program has never been built here.
- Part 19 is not built or reviewed: its shipped entry and row were read in its text.
- The arm was not prototyped whole: the hop, the cross-loop cancel and the place ran in parts 2's and 5's probes only.
- Whether Python reads `HOME` at the start of a script, not `-c`, was not run.

## Choices to confirm

1. **Whether the system actor may run a word.** The side taken: no (decision 21), as it runs no line and no script. The other side runs every file call judged by nothing.
2. **What a word not installed answers in a line.** The side taken: plain "command not found", 127 (decision 5). The other side keeps a fixed hint, "the host has not installed this program", false where `PATH` leaves out `/bin`.
3. **What a run shows of its refusals.** The side taken: every kept refusal as a warning (decision 20), so `pd.read_csv`'s three opens under `/sys/fs/cgroup` (part 3, EXECUTED) show as three. The other side shows none, leaving a silent program no evidence.
4. **How the two streams reach a line.** The side taken: standard output, then standard error (decision 16). The other side interleaves them, which nothing records.

## One line

`exec` of an installed wasiverse word the shell does not hold, typed in a line or called from Python, runs that program once on a run loop of its own as the caller, with the words as given, the call's directory and environment, connected input gathered whole and nothing of the host, and answers its bytes and status, or the budget that ended it, as a `Run`.
