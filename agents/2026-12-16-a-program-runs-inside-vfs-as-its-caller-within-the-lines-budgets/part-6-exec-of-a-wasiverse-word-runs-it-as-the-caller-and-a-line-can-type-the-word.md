# `exec` of a wasiverse word runs it as the caller, and a line can type the word

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for the release of wasiverse 0.1.0 and for `/bin` as spec 5 built it. It is part 6 of [the plan](plan.md), and it holds what is left of [part 7](part-7-every-wasiverse-word-is-listed-in-bin-with-its-manual.md), which is withdrawn. It was reviewed twice on 2026-12-22 and amended to answer every finding of both rounds of [that review](reviews/part-6-spec-review.md). [Part 7's review](reviews/part-7-spec-review.md) read the text of 2026-12-17, which git holds. It was built on 2026-12-22. It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, tag `wasiverse-v0.1.0`, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe under [probes/release-0.1.0/](probes/release-0.1.0/), each beside its output; where no probe is named it is `what_a_word_is_handed_and_what_exec_answers`, written for this part.

## The outcome wanted

A caller types a wasiverse word in a line, or calls `exec` of its path, and the program runs over the caller's files as the caller.

```
$ cd /work
$ rev names.txt                                    # a relative name, read as /work/names.txt
ecila
bob
$ cat names.txt | rev | sort | head -1             # a shell word on either side
bob
$ awk 'BEGIN { print "x" > "out.txt" }'; cat out.txt
x
$ perl -e 'exit 3'; echo $?
3
$ jq --help | head -1                              # the manual, as cat /bin/jq prints it
NAME
```

- **From Python it is the same call**: `await fs.exec("/bin/rev", ["names.txt"], cwd="/work", authority=alice)`.
- **23 words of six programs are served.** They are `awk`; `jq` and `jaq`; `perl`; `rg` and `ripgrep`; `sqlite3`; and 16 of `utils`: `base64`, `cmp`, `column`, `comm`, `df`, `diff`, `du`, `less`, `ln`, `md5sum`, `paste`, `readlink`, `realpath`, `rev`, `sha256sum` and `yes`.
- **A word is an entry of `/bin` like any other.** `ls`, `cat`, `stat`, `which`, `grep` and `search` meet it with no code of their own, and the posture and the grants at its path decide who sees and runs it. Each word is an entry of its own, so a program is closed by closing each of its words.
- **The answer is a `Run`**: what the program wrote and its status, or the budget that ended it.

## Builds on

- **Ruled 2026-12-22**: one shared `/bin`, and one application over one database, so no mix of processes with and without a program is built for.
- **Ruled 2026-12-18**: everything a program calls passes the session its `exec` was made through; a session is not required.
- **Spec 5, built on `spec-5-side-specs`**: `ShippedWord` and `Catalogue` (`src/vfs/catalogue.py:138`, `:153`), a start that writes the entries that differ (`src/vfs/base.py:6568-6643`), the judgement at an entry (`:4246-4294`), and `_exec_shipped`, which asks the policies, answers `--help` and calls `run_word` (`src/vfs/catalogue.py:672-696`).
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**: `shared_wasiverse()`, through which every call of wasiverse goes, `PROGRAM_WORDS`, `downloaded_programs()`, the kept answer `self._downloaded_programs`, `files_gone(word, error)`, the marker `programs(*names)`, and the change to the shell's engine.
- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) and [part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**: `CallerFiles`, made inside the call of `exec`, its `evidence`, `ProgramRouter`, and `caller_mount(files)`, writable at `/`. Where either changes a name, this part follows it.
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**: `stdin_refusal`, `budget_for`, `RunMeter`, `within`, `answer_of`, `Ended.error`, `RunRefused`, `RouterLines.run_places`, and the table that gives each end its kind, status and words.
- **wasiverse 0.1.0**: `run_async`, `manual`, `Completed` and `NotDownloaded`.

## Terms

The plan's terms hold. This part adds one.

- **A served word**: one of the 23 words above, in a file system whose program store held its program at the start.

## What is so today

- **`/bin` holds 112 entries, all shell words, and none of the 23 is among them** (EXECUTED). With the 23 added it held 135.
- **One field and one branch are enough.** The probe added a `ShippedWord` for each word and replaced only `run_word`. Then `stat`, `ls`, `type`, `command -v`, `which`, `--help`, a pipe both ways, `$(...)`, `xargs`, `timeout`, and a stored script's line all worked (EXECUTED). So did `cat`, and `search` for grouping a table by a column ranked `/bin/awk` (EXECUTED, `words_ride_the_shipped_catalogue`).
- **`shipped_catalogue()` also says which words the shell itself holds.** `words_held` asks the caller's rung at each of its paths, and the machine of a line is handed those words (`src/vfs/catalogue.py:638-651`, `src/vfs/shell/host.py:595`, `:646-665`). A wasiverse word added there would be asked about by every line and run by none.
- **A line finds the word on `PATH` and starts it by one `exec` of its path.** The lookup is one `stat` and the start is `exec_streams` (`src/vfs/shell/host_components.py`, `CommandLookup` and `ExecRunner`). So a policy that denied one caller `/bin/awk` refused the word typed in a line too, 126; another caller ran it (EXECUTED). A shell word typed in a line is no `exec` step (`tests/test_bin_words.py:383`).
- **The posture and a grant decide a wasiverse word as they decide a tool.** With a posture of `none` at `/bin/perl`, a caller got 127 in a line, 127 from `exec`, and a listing without it. A caller granted `read` there ran it. With no posture set, a caller with no name ran `rev` (EXECUTED).
- **`utils` runs any of the other 16 words of its program, whatever their entries say.** With a posture of `none` at `/bin/rev`, `rev f` answered 127 and `utils rev f` ran. A policy that denied `/bin/sha256sum` refused `sha256sum` and let `utils sha256sum` print the sum (EXECUTED, `what_closes_a_program_and_what_a_run_meets`).
- **`jaq` is `jq` and `ripgrep` is `rg`, each at an entry of its own.** With `/bin/jq` and `/bin/rg` closed, `jaq` and `ripgrep` ran; with all four closed, none did (EXECUTED, the same probe).
- **17 of the 23 have a hint for a line that cannot find them**, such as `perl`'s "sed -i edits a file in place" (`src/vfs/shell/unavailable.py`, `_HINTS` and `UNKNOWN_PROGRAMS`).
- **`add_tool` takes a tool named `jq`** (EXECUTED).
- **wasiverse refuses three things of a call with `ValueError`** that `exec`'s own gate lets by: a word, or a variable's name or value, that is not UTF-8; a variable whose name begins `_PYTHON_`; and `PWD` in `env` (EXECUTED). It refuses also a NUL in a word, a name or a value, an empty name, and a name that holds `=`. `exec`'s gate answers each of those first, `vfs.invalid`, 2, and no run began (`src/vfs/params.py:626-654`; EXECUTED, `what_closes_a_program_and_what_a_run_meets`). `-Xhost-results`, which an earlier wasiverse refused to every program, is an ordinary word to `rev` in 0.1.0 (EXECUTED).

## The problem

Parts 2 to 5 give a store, a provider and a budget that no caller can reach: `jq` in a line answers 127. The words must reach a caller through what `/bin` already is, so that rights, policies, listings and search hold for a program with no second rule. The one new thing is the run, and it must hand a caller's code nothing of the host.

## Decisions

### Which words are entries

1. **`ShippedWord` gains one field, `program: str | None = None`.** It is the name of the wasiverse program that runs the word, and `None` for a shell word. No class, table or face is added beside it. Reason: every face of `/bin` reads the entry and not its kind, so the field is read at the run alone (decisions 7 and 9).
2. **`Catalogue.with_programs(words: Mapping[str, str]) -> Catalogue` answers a snapshot with one `ShippedWord` more for each word of `words`, which gives each its program**, in the one order by name. The mapping is made by `served_words(downloaded: frozenset[str]) -> Mapping[str, str]` in `src/vfs/programs/words.py`: the words of part 2's `PROGRAM_WORDS` whose program is in `downloaded`, less those decisions 3 and 4 keep back. `shipped_catalogue()` is not changed. Reason: it is one value for the process and says what the shell holds, and which programs are downloaded is a file system's own fact.
3. **`UNSERVED_PROGRAMS: Final = frozenset({"js", "python", "sed"})`, in `words.py`, names the programs whose part has not landed**, and their seven words are listed nowhere. Part 8 takes `sed` out, part 9 `python` and part 11 `js`, each in the change that makes its words work. The last of the three deletes the constant. Reason: a word is listed by the part that runs it and not before, so no commit lists a word that fails.
4. **`WITHHELD_WORDS: Final = frozenset({"utils"})`, beside it, names the one word that is never served, and no later part empties it.** Reason: `utils NAME` runs NAME from inside one run, where vfs asks nothing, so it would run a word whose own entry a posture, a grant or a policy closed. It adds nothing, since each of the 16 is typed as itself. This is choice 4.
5. **The words are added at the file system's start, once, by `_programs_ready()`, which stands where part 2's read of the store stands in `_tools_ready`**: after the root is found to keep tool entries, and before `self._catalogue` is read. It returns at once where `self._downloaded_programs` is not `None`. Otherwise it keeps the answer of `downloaded_programs()` there and the process's id in `self._programs_pid`, and under `_tool_lock` it sets `self._catalogue` to `with_programs(served_words(...))`. It awaits nothing, so two first calls add the words once. Reason: part 2 decisions 10 and 11, and spec 5's start then writes the entries with no change of its own. The read takes about 7 ms, once.
    - **A word's manual is `shared_wasiverse().manual(word)`, served as it ships.** The entry is made once a process for each word, by a private function of `catalogue.py` under `functools.cache`, and holds the text's hash as a shell word's does. `jq` and `jaq` hold one text, because wasiverse gives both the same. Nothing is cut or added. Reason: ruled 2026-12-15, a program's manual is the text wasiverse ships. The 23 are 44,031 bytes (EXECUTED), the longest 4,706. A release that changes a manual changes its hash, and the next start writes that entry again.
6. **What `/bin` holds**, before any tool of the application:

    | Programs downloaded | This part alone | With parts 9 and 11 |
    |---|---|---|
    | none | 112 | 112 |
    | every one | 135 | 141 |

    At the end 30 of the entries are wasiverse's words: these 23, `python` and `python3`, JavaScript's four, and `sed`. `sed` is one name in both sets, so part 8 leaves the count at 141, and what `/bin` holds of `sed` with nothing downloaded is part 8's to say.

    The table is for a root that vfs may write at `/bin`. Where the root's permission is `read`, where `write` is masked on it, or where its storage keeps no tool entries, no entry is written and a program answers 127 in a line, though the line still runs the shell's words. Where `exec` is masked, the entries stand and a program answers 126 (EXECUTED for the first two and the last, `what_closes_a_program_and_what_a_run_meets`; READ for the storage, `src/vfs/base.py:4261-4263`). It is spec 5's rule for a tool. The production page says that a file system that serves programs needs a root the system may write.

### The run

7. **`_run_word`, the closure of `_exec_core`, sends a word that names a program to `run_program`, and any other to the shell as today** (`src/vfs/base.py:4175-4201`). The branch stands inside `with exec_depth():`, after the three refusals the closure makes for a shell word: the system actor, words and variables over `TOOL_INPUT_BYTES`, and the depth. It hands `run_program` the environment decision 12 makes. Reason: those rules are about a call and not about what runs it. The checks before the closure hold unchanged too: the caller's `stat`, schema arguments, the policies, and `--help`.
8. **`run_program` is the one function that runs a wasiverse word**, in `src/vfs/programs/words.py`:

    ```python
    async def run_program(
        word: ShippedWord, words: tuple[str, ...], *, router: ProgramRouter, windows: Router | None, who: Authority,
        lines: RouterLines, left: LeftToolTasks, stdin: bytes | None, cwd: Path, env: Sequence[tuple[str, str]],
    ) -> ExecStreams: ...
    ```

    `router` is what the closure hands a shell word: the session's guard, handed as it is by part 4 decision 25, where `exec` was called through a session, and the file system otherwise. `windows` is what every fetch of part 3's decision 11 calls `read` on, and is `router` where it is `None`. The closure hands the file system itself there when `router` is a session's guard, and `None` otherwise; part 3's decision 6 says why. `left` is the file system's `_left_tool_tasks`. In order the function:

    - asks part 5's `stdin_refusal`, and refuses what decision 10 refuses;
    - makes `budget_for(lines)`, the `RunMeter` and `CallerFiles(router, who, windows=windows, charge=meter.charge, hold_bytes=budget.hold_bytes)`;
    - awaits part 5's `within`, with `places=lines.run_places`, `left`, the word, and a `start` that makes the one call of decision 9;
    - turns the end into an answer, by decisions 13 to 16.

    **Each refusal made before `within` is `ExecStreams((), run_of(refused("exec", error)))`**, with empty streams, as the closure's other refusals are, and a line prints its reason (`src/vfs/shell/host_components.py:575-585`).

    Everything is awaited on the file system's own event loop, and vfs starts no thread and no loop. Reason: wasiverse 0.1.0 works on its own workers and calls the provider on the caller's loop and in its context (EXECUTED, `what_the_release_checks_and_where_a_run_waits`). Amended on 2026-12-23: the work runs on threads of the file system's own, handed to wasiverse (part 5, decision 15).
9. **`words.py` holds the one call of `run_async` in vfs, a method of part 2's `shared_wasiverse()`**, inside `start`, whose argument `limits` is the budget's keywords:

    ```python
    await shared_wasiverse().run_async(
        word.name, list(words), root=False, mounts=[caller_mount(files)],
        env=dict(env), cwd=str(cwd), stdin=stdin, **limits, **await program_keywords(word.program),
    )
    ```

    The program is the word itself, so `/bin/rev` runs `utils` as `rev` and `/bin/jaq` runs `jq` as `jaq`. No word is parsed, expanded or split: `a b`, `*`, `;` and a later `--help` each arrived as one word (EXECUTED). `program_keywords` reads a table by program, `PROGRAM_KEYWORDS`, whose values are `async` functions that answer more keywords, and answers none for a program with no row. It is awaited inside `start`, so whatever a row must wait for is waited for inside the run's deadline, and a row that forbids the run raises part 5's `RunRefused`. The table is empty here; part 9 adds Python's row, which waits for Python's image there and widens the function's arguments for it, and part 13 adds the door at this call. No `grants`, `on_host_call`, `tools`, `import_path` or `determinism` is handed, and `root=False` is written out although it is the default. Reason: whatever is handed beyond the caller's files is a way round the gate, and one call is one thing to test.
10. **Two inputs that `exec`'s gate lets by are refused before the run, each `vfs.invalid`, 2**, before a place is asked for, with nothing run. Reason: wasiverse raises `ValueError` for them, which part 5 would report as a fault of vfs's.
    - A word, or a variable's name or value, that is not valid UTF-8, in the words a shell word answers: "the line, directory, arguments, and environment are Unicode text, and one holds a lone surrogate" (`src/vfs/shell/host.py:517`).
    - A variable whose name begins `_PYTHON_`: "names beginning _PYTHON_ are reserved by the program runner".

    A NUL in a word, a name or a value, an empty name, and a name that holds `=` are refused with the same kind and status by `exec`'s gate, before the policies (EXECUTED). No second check is written for them, and a test holds that each answers `vfs.invalid` and begins no run.
11. **The working directory is the call's, handed as `cwd=` and not checked by vfs.** One that does not exist is the program's own failure: status 125 and one line, `wasiverse: cannot enter working directory /gone: No such file or directory`, with `success` true (EXECUTED). `PWD` in `env` is dropped, since a line always exports it and wasiverse refuses it. A directory that exists and whose path holds a name wasiverse refuses answers the same status with `Invalid argument`: a name with a colon or a backslash, one that ends in a dot or a space, or a device name of Windows, such as `aux`. Every program fails there and a shell word does not (EXECUTED, `what_closes_a_program_and_what_a_run_meets`).
12. **The environment is the one a shell word would start with.** `None` is the shell's `ENVIRONMENT`, and a mapping is exactly the variables given. `HOME` is then the caller's home, or `/`, whatever the mapping says, and `TMPDIR` is the session's folder where the mapping names none. The rules are the tree's (`src/vfs/shell/host.py:391`, `:603`, `:813-824`), made one function: `start_environment(fs: Router, authority: Authority, env: Mapping[str, str] | None) -> list[tuple[str, str]]`, in `src/vfs/shell/host.py`. The closure of `_exec_core` calls it, with the file system or the guard, and a shell word's start applies the same two functions it is made of, one for the variables given and one for `HOME` and `TMPDIR`, so `run_program` asks its router for no more than verbs. Nothing of the host's environment is handed. Reason: one rule for what a command starts with. `HOME` matters here, since jq looks for modules in `$HOME/.jq` (READ, wasiverse `docs/programs.md`), and a caller's home is its own. **A caller without one has `HOME=/`**: a caller with no name, a set of subjects, and everyone in a file system without homes. Its jq script that imports a module with no `search` key and no `-L` reads `/.jq`, which any caller who may write at `/` can fill (EXECUTED, `what_closes_a_program_and_what_a_run_meets`). The module runs with that caller's rights, so the reference page says to name the folder.

### The answer

13. **A program that exited becomes a `Run` of its bytes and its status, and `success` is true whatever the status.** `ExecStreams.writes` holds standard output, then standard error, each only where it is not empty, as bytes. The `Run` holds `ops=("exec",)`, both streams decoded with replacement, `exit_code`, and `fuel_used`, 0 where wasiverse gives none. Reason: a program's failure is a status, as a script's is. A pipe then carries bytes: one byte 0xFF and a newline counted 2 through `wc -c` (EXECUTED). `exit 300` is 44, reduced by wasiverse (EXECUTED).
14. **The two streams have no order between them.** wasiverse keeps them apart, so a terminal shows what went to standard error last. This is choice 2.
15. **Every other end is part 5's `answer_of`, and `files_gone` for an end of that name.** The error is `Ended.error` as it stands where that is set, and what `files_gone` answers for its end; neither is built again. For every other end that has a kind it is `classified(kind, word.face, detail=, data=)`, whose detail is the end's one line without the word. The streams are those part 5 kept, with that line put after standard error; the status is the table's, never `Completed.exit_code`, which is `None` for a stopped program. What a caller meets, in short:

    | What happened | Kind | Status |
    |---|---|---|
    | a budget was spent: fuel, memory, file calls, verb calls, output, or standard input | `vfs.budget_exhausted` | 137 |
    | the deadline passed, or passed before a place was free | `vfs.timeout` | 124 |
    | the program's files have gone (`NotDownloaded`) | `vfs.unavailable.program` | 126 |
    | wasiverse raised anything else | `vfs.internal`, its text in the host's log alone | 126 |
    | `start` refused the run (the end `refused`, from `RunRefused`); a row of `PROGRAM_KEYWORDS` may, and none here does | the error's | that kind's |
    | the program trapped on something that is no limit | none, and `success` is true | 134 |

    Because the reason stands in standard error, a line that typed the word prints it.

    **A worker forked after the start answers 126, `vfs.unsupported`, "jq: the tool is not available in this process", and wasiverse is not called.** It is the answer spec 5 gives for an entry this process cannot run, `_tool_not_here`. `_run_word` gives it where `os.getpid()` is not `self._programs_pid`, before `run_program`. The first such answer of a file system logs one `ERROR` on `vfs.base`: "programs cannot run in this process, which was forked after the file system's first call; make that call in the worker". Reason: wasiverse's engine does not survive a fork, and each run there would raise `RuntimeError` (EXECUTED, `what_a_forked_worker_can_run`). The words are listed only by a file system that read the catalogue, so the process that read it is the one fact to compare, and no text of wasiverse's is matched. `vfs.unavailable.program` would tell the host to restore files that are all there. Any other `RuntimeError` is part 5's `failed`, 126, `vfs.internal`.
16. **What a run was refused is shown, and a fault inside vfs is shown once.** The program's status stands in both cases.
    - **Each fact `CallerFiles.evidence` holds is a warning of the `Run`.** `CallerFiles` does not keep one kind of fact: a refused `read` or `ls`, of kind `vfs.not_found` or `vfs.unauthenticated`, at or beneath `/dev`, `/etc`, `/proc` or `/sys`, held in the constant `HOST_FOLDERS` of `caller_files.py`. It is left out where the fact would be kept, since a fact does not name its verb and a refused write can have the same kind and path (EXECUTED in the review, M4). Nor is such a refusal kept at a name that begins with a dot in the program's `HOME` itself, which is the caller's home or `/`: `sqlite3` opens `.sqliterc` there at every start, whoever runs it. A dot name in any other folder is kept, since `vfs.not_found` is also what a caller is told of a file closed to it, `.env` for one (EXECUTED in the code review, M1). Reason: a refusal is a caller's only evidence when a program prints nothing or, as `awk` and `node` can, exits 0 with a save refused. But `rg` opens `/etc/gitconfig` and `sqlite3` opens `/dev/urandom` at every start (EXECUTED, the same two for a named caller and for one with no name), and pandas opens three paths under `/sys/fs/cgroup`. A warning on every run teaches a caller to read none. What is lost is small: a program that needed such a file says so itself. A file there that exists and is refused, `vfs.permission_denied`, is shown, and so is every refused write.
    - **Where `Completed.files.faults` is not empty**, vfs logs one `ERROR` on `vfs.programs.words` with the first fault and the count of the rest, and the `Run` gains one `vfs.internal` warning, "a file call failed inside vfs; the host's log holds the cause". Reason: a fault is vfs's own, so its text is not the caller's.

### In a line

17. **A pipe hands a program its whole input, and its whole output is handed on when it ends.** `ExecRunner` gathers the input up to `DEFAULT_STDIN_BYTES`, 16 MiB, and past it the word is not run and answers 137, as built (`src/vfs/shell/host_components.py:483-510`). So a program before `head` runs to its own end: `yes | head -2` printed two lines, but only after `yes` had run until a budget stopped it (EXECUTED). Its status in the pipeline was then 141, as bash's is. Nothing is built for this. Reason: ruled 2026-12-16, input is whole bytes gathered before the run. The reference page says that a program without an end costs its whole budget whatever reads it.

    **`rg` reads its input only where `-` is its path.** With no path it searches the working directory, though a pipe is connected: `echo zzz-piped | rg zz` answered a line of a file there, with status 0, and `echo zzz-piped | rg zz -` answered the piped line (EXECUTED, `what_closes_a_program_and_what_a_run_meets`). vfs changes no word, so the pages say to write `cat log | rg x -`, or `grep`. It is an ask of wasiverse: `rg` should see that its input is connected, as ripgrep does on a host.
18. **The 17 hints of served words leave the hint table**, in `src/vfs/shell/unavailable.py`: `awk`, `base64`, `column`, `comm`, `df`, `du`, `less`, `ln`, `md5sum`, `paste`, `perl`, `readlink`, `realpath`, `rev`, `rg`, `sha256sum` and `yes`. `python` and `python3` stay until part 9. A word the host did not download, or one hidden from the caller, then answers 127, `command not found`, and leaves no warning. `utils` has no hint today and gains none. Reason: the table's own rule, "a name that is later served leaves this table in the change that serves it" (`:6-7`), and "not a program in this shell" is false of `rev` once some hosts serve it. This is choice 1.
19. **A leading `--help` prints the entry's manual and runs nothing, as for a shell word.** `jq -h` and every other option are the program's own; `jq -h` printed jq's own text (EXECUTED). The `--help` is still one policy step (EXECUTED).

### Names an application uses

20. **`add_tool` refuses all 31 wasiverse words, `utils` among them, whatever is downloaded and whether or not the start has run.** `check_tool_name_available` raises `ValueError`, "cannot register tool 'jq': clashes with a wasiverse program", for a name in `PROGRAM_WORDS`, after its checks of registered tools and shell words. An application that has such a tool renames it. Reason: what tools an application may add must not depend on what was downloaded, and later parts serve seven more.
21. **An entry an earlier version of the application stored under such a name is written over by the start.** With a tool `jq` stored by one file system, the next one's start put wasiverse's manual at the path (EXECUTED). An unmarked file there is written over and named in the start's warning, and a directory is left and named, as spec 5 built.
22. **An entry whose program is no longer downloaded stays in `/bin`, and `exec` of it answers 126**, `jq: the tool is not available in this process`, `vfs.unsupported` (EXECUTED). It is spec 5's rule for a tool no longer registered. Nothing removes it. Reason: the start cannot tell a program taken away for good from a build that forgot its fill step. `remove_tool` refuses a served word, "is shipped with vfs", with no change.

### The suite

23. **A test's file system sees no program unless the test asks for some.** An autouse fixture in `tests/conftest.py` makes the `downloaded_programs` that `base.py` calls answer the names in the test's `programs(...)` marker, and the empty set with none. A test of part 2's own function at the start takes the fixture `real_program_store`, which puts it back. Reason: CI fills the program store, and the tests of spec 5 state that `/bin` is the shell's words alone. Without this they would pass or fail by what a machine has downloaded.

## Security

- **What a program reaches**: the caller's files through one provider, each call a verb judged by the caller's rights, the policies and the session's guard; its words, input, directory and environment. It never names an authority.
- **What it cannot reach**: a folder of the host, a host function, the host's environment, the network, a process or a thread.
- **A posture of `read` at `/bin` opens these words too.** An application that closed its root and gave back `/bin` gives its callers, those with no name among them, `perl` and `awk` on the day it downloads them. Each reaches only what its caller reaches, and spends part 5's budgets. The production page says so.
- **To close a program is to close each of its words.** A posture, a grant or a policy at one path does not hold for another name of the same program: with `/bin/jq` closed, `jaq` runs (EXECUTED). With every one of its words closed, no word runs it, since `utils`, the one word that runs another, is not served. The production page gives this table, and part 8, 9 and 11 each add their row. A posture set before the start stands when the entry is written (EXECUTED), so a host can close a word before it downloads the program.

    | Program | Close each of |
    |---|---|
    | `awk`, `perl`, `sqlite3` | the word itself |
    | `jq` | `/bin/jq`, `/bin/jaq` |
    | `rg` | `/bin/rg`, `/bin/ripgrep` |
    | `utils` | each of its 16 words by itself; none runs another |
- **A variable can name code**, such as `PERL5LIB`. vfs hands it as the caller gave it, and every file it leads to is read as the caller.

## Cost

| What | Multiplier | Bound |
|---|---|---|
| Asking which programs are downloaded | once a file system | about 7 ms |
| The manuals | once a process, 23 texts | 44,031 bytes |
| Entries of `/bin` | written once a database, and again for a changed manual | 23 rows more, 29 at the end |
| A word typed in a line | per word | one `stat` for the lookup, then the `exec`: what a tool of `/bin` costs |
| A line that types none | 150,000 a day at most | nothing: the question of the words it holds still asks 112 paths |
| A run | 1,500 a day, the plan's figure | part 5's budgets; no lock and no transaction is held across it |

A verb called directly never waits on a run. A line does wait where every turn is taken, and a line that runs a program holds its turn until the program ends, its wait for a place included: 4 lines a core by default against 4 places. With one turn, another caller's `cat` in a line ended after the program did, and a `read` called directly ended before (EXECUTED, `what_closes_a_program_and_what_a_run_meets`). The line's deadline bounds that wait. The 23 manuals are 23 more files in the index.

## Left as it is

- **Every face of `/bin`**: listing, reading, `grep`, `glob`, `search`, `which` and an edge to a tool. `exec("/bin/jq/x")` answers `vfs.wrong_kind`, 126 (EXECUTED). A program that writes `/bin/jq` is refused (EXECUTED, `words_ride_the_shipped_catalogue`).
- **`man jq` and `help jq`**, which know the shell's words alone: [a spec of their own](../2026-12-17-man-and-help-print-the-manual-of-a-word-in-bin/spec.md).
- **What `close` does to a call in flight.** Each later file call of the run is refused as on any closed file system, and the run ends by itself or at its deadline.
- **`tools()` and the open-posture check**, which name an application's tools and never a shipped word.

## Tests

Each is written and seen failing before its code, and counts or states, never times. A double stands for the object `shared_wasiverse()` answers unless a program is named. A session guard's stamps are put behind, so a test drains the kernel's store after `exec` returns before it reads them.

- `tests/test_catalogue_programs.py`, new, on `Catalogue` alone: `test_the_words_of_the_programs_named_are_added_in_order`; `test_no_program_adds_no_word`; `test_a_words_entry_holds_the_manual_wasiverse_ships_and_its_hash`; `test_the_shells_own_words_do_not_change`; `test_an_application_tool_added_first_is_kept`.
- `tests/programs/test_words.py`, new, through `exec` and `cli`:
  - `test_the_served_words_are_23_and_the_words_of_unserved_programs_are_not_listed`: with a double that downloads all nine, `/bin` holds 135 entries, none of Python's two or JavaScript's four, and `sed` is the shell's; `UNSERVED_PROGRAMS` names `js`, `python` and `sed`. Parts 8, 9 and 11 each change it.
  - `test_utils_is_never_a_word`: `WITHHELD_WORDS` names it alone, `/bin/utils` is no entry, and `utils rev` in a line is 127 with the double called zero times.
  - `test_a_program_with_every_word_closed_runs_by_no_word`: for each served program, by its words in `PROGRAM_WORDS`, a posture of `none` at each; every one of them, and `utils` before it, answers 127 and the double is called zero times. With one word left open, that word alone runs.
  - `test_bin_holds_112_entries_with_no_program`, `test_a_root_that_is_not_written_lists_no_program`, for the permission `read` and for `write` masked, where `tr` still runs in a line, and `test_the_start_adds_the_words_once`, with two first calls at once.
  - `test_the_call_is_handed_the_word_its_words_and_the_callers_files_alone`: the double records exactly the keywords of decision 9 and part 5's; one mount at `/`; `/bin/jaq` hands `jaq`; `;`, `*` and a later `--help` arrive unchanged; a variable of the test's own process arrives nowhere; and no module of `src/vfs/programs/` names `os.environ`, `os.environb`, `os.getenv` or `os.getenvb`, by parsing.
  - `test_a_program_row_adds_its_keywords_inside_the_deadline`, on a double row.
  - `test_a_program_starts_with_the_environment_a_shell_word_starts_with`: for `None`, a mapping, a mapping with `PWD` and `HOME`, and through a session, `run_program` and the shell are handed equal variables.
  - `test_each_refusal_runs_nothing_and_takes_no_place`: the system actor, schema arguments, a surrogate in a word, a name and a value, `_PYTHON_X`, a NUL in a word and in a value, an empty name, a name that holds `=`, words over the budget, the depth, input over the bound, and a policy, each with its kind and status, and with empty `writes`.
  - `test_a_policy_that_denies_a_word_denies_it_typed_in_a_line_too`, for one caller and not another.
  - `test_a_posture_and_a_grant_decide_who_sees_and_runs_a_word`: named, granted, and with no name.
  - `test_an_exit_is_a_run_of_its_bytes_and_status`: bytes that are not UTF-8, status 3, `success` true, `fuel_used`.
  - `test_each_other_end_answers_its_kind_status_and_line`: one case for each row of decision 15, with `NotDownloaded` calling `files_gone` once, a double row of `PROGRAM_KEYWORDS` that raises `RunRefused` answering that same error, and a trap answering 134 with no error.
  - `test_a_word_in_a_forked_worker_answers_126_and_is_logged_once`, with `_programs_pid` set to another process's: two runs, `vfs.unsupported`, the words of decision 15, one log line, and the double called zero times; a shell word still runs.
  - `test_a_runtime_error_of_a_run_is_internal`, in the process that made the start.
  - `test_refusals_are_warnings_and_faults_are_logged_once`: two refused reads, a refused write after which the program exits 0, and two faults with one log line.
  - `test_an_absent_host_folder_is_no_warning`: a refused `read` of `/dev/urandom`, `/etc/gitconfig` and `/sys/fs/cgroup/cpu.max`, `vfs.not_found` and `vfs.unauthenticated`, is not shown; the same at `/etcetera`, a denied read of `/etc/secret`, and a commit at `/etc/x` refused with each of the two kinds, after a read of `/etc/x` refused with the same, are.
  - `test_through_a_session_the_router_is_the_guard_and_with_none_the_file_system`, with `windows` the file system in the first case and `None` in the second.
  - `test_the_call_is_one_exec_row_with_its_file_calls_beneath_it`.
  - `test_a_line_hands_connected_input_whole_and_none_where_nothing_is_connected`.
  - `test_help_prints_the_manual_and_runs_nothing`, piped and not.
  - `test_an_entry_whose_program_is_gone_answers_126`, and `test_a_tool_stored_under_a_words_name_is_written_over`, each over one storage and two file systems.
- `tests/programs/test_word_runs.py`, new, on real programs, each test marked with those it runs. `utils`: each of its 16 served words once, a relative name, input, a missing directory answering 125, one named `d:1` answering 125, `yes | head -2`, and `xargs`. `jq` and `awk`: a pipe in both directions, and a file written beside the working directory. `jq`: a `-f` file that imports the one beside it by `search`. `perl`: words, variables, both streams, a status, and a script that loads the module beside it, from another directory. `sqlite3` and `rg`: one run each over the caller's files, with no warning. `rg` with input and `-`, which reads it, and without `-`, which does not. `test_a_rewind_puts_back_what_a_word_changed`, marked `programs("perl")`: a file written over, one made and one deleted in a session's turn.
- `tests/test_tools.py`: `test_add_tool_refuses_every_wasiverse_word_with_nothing_downloaded`, all 31. `tests/shell/test_refusal_words.py` and `tests/shell/test_host_components.py:54` lose the removed hints, and `test_no_served_word_has_a_hint` joins the first. `tests/test_suite_guards.py`: `test_a_test_with_no_marker_sees_no_program`.

## Scope

In: `src/vfs/catalogue.py` (the field, the manuals, `with_programs`, and the refusal of schema arguments at `:686`, which says "a program takes words" for a program); `src/vfs/base.py` (`_programs_ready`, `_programs_pid`, the branch of `_run_word`); `src/vfs/programs/words.py`; `src/vfs/programs/caller_files.py` (`HOST_FOLDERS` and the refusals not kept); `src/vfs/tools.py` (the name check); `src/vfs/shell/host.py` (`start_environment`); `src/vfs/shell/unavailable.py`; `tests/conftest.py` and the tests named; `tests/lint/test_code_shape.py`; the docs below.

**The ladder of imports.** `words.py` imports `vfs.catalogue`, `vfs.shell` and part 5's `limits.py`, while `vfs.catalogue` and `vfs.tools` import `vfs.programs.store` beneath them. So `LAYERS` names `vfs.programs.words` on a rung of its own, above `vfs.programs.limits` and below `vfs.base`. `vfs.programs` itself, with `store.py`, stays where part 2 puts it, and its `__init__.py` imports none of the others. Part 5 gives `vfs.programs.limits` a rung of its own between `vfs.catalogue` and `vfs.base`, and part 3 puts `vfs.programs.caller_files` on the rung of `vfs.caller_rights`, above `vfs.shell`. Without a name of its own, `ladder_faults` refuses each import (EXECUTED in the review, M2).

The docs:

- `documentation/reference/programs.md`, new, listed in `documentation/navigation.json` beside `/reference/shell`, since the docs build refuses a page that file does not list (READ, `docs-app/src/lib/docs/content.server.ts:58`). It holds:
    - the words, with the table of each program's words; what a run is handed and what it cannot reach; every status; that input and output are whole; and `cat log | rg x -`;
    - part 3's errno table, and the names a program cannot open or start in though the caller's verbs can: a name with a colon or a backslash, a device name of Windows, and a name that ends in a dot or a space. `rg` over a folder that holds one prints an error for it and exits 2 (EXECUTED in the review, L3). A program that stops at its first error stops at such a name, and `/bin/:` is one, so `du /bin` exits 1 with no total (EXECUTED, part 3's decision 23);
    - part 4's other three points: that a program told `ESTALE` should read the file again; that `awk`, `node` and Perl can exit 0 when a save was refused, so the warnings must be read; that a rewind of the turn puts a program's changes back; and that a program which saves by a rename, as `sed -i` and `perl -pi` do, leaves its temporary file in the trash with the folder's rights, so a file closed to its folder's readers is changed with `edit`, `write` or `>`, or kept in a folder closed as it is (part 4, Security);
    - what is not shown as a warning (decision 16), and that a jq script of a caller with no home names its module folder;
    - that a manual's examples name files under `/examples`, and that its text names a page, `docs/programs.md`: both are wasiverse's own and no vfs file system holds them.
- `documentation/reference/shell.md`: the rows of removed hints go, the text above them names the programs, and it says how `rg` reads a pipe.
- `documentation/how-to/give-an-agent-a-tool.md`: a posture at `/bin` decides the programs too, and the 31 names a tool cannot take. The production page gains Security's warning and its table, what decision 6 says of the root, and that a server which forks its workers makes its first call after the fork; the glossary gains "Wasiverse word".
- The docstrings of `exec`, `add_tool`, `remove_tool` and `Run.fuel_used`.

Out: `sed` (part 8), Python's two words, their checks and their image (part 9), JavaScript's four words (part 11), a `#!` line (part 10), a stored module (part 12), the door (part 13), every figure of a budget (part 5).

Out, as separate work: the warnings of a line in `vfs sh`. `_write_run_output` of `src/vfs/cli.py` writes the two streams, and the errors only of a line that failed, so `perl -e 'unlink "/ro/f"; print "said\n"'` prints `said` there and nothing of the refused delete (EXECUTED in the code review, L4). MCP shows the warning. Printing every warning would also print what `2>/dev/null` hid, so which are printed is a choice that work has to make.

## Earlier decisions this reverses

The text of 2026-12-18: `Catalogue.programs` and `Catalogue.words` as a second kind of entry (its decisions 2 to 4 and 6); every caller holding a word whatever the posture (21); the pool `vfs-programs`, `RunLoops`, `LoopHop` and `_Claim` (10, 17, 18); the check of Python's files before a run (9); a caller's own `HOME` handed as given (15). Part 7's `WordManuals`, its own faces, and its rule that a `--help` gathers no input go with it.

## Not checked

- The probe's provider answers by path, with no budget and no session. `CallerFiles`, the guard and part 5's ends were not run together with a word; `tests/programs/test_word_runs.py` is their first meeting.
- A run through a session with part 4's guard and part 3's `windows`.
- A real fork. A file system over SQLite that had made a call hung in a child forked from it, shell words and listings too, until it was stopped (EXECUTED, `what_a_forked_worker_answers_for_a_word`). So decision 15's answer is met only over a storage that survives the fork, and its test sets the process's id. That hang is older than this part.
- Any effect of 23 more manuals on what `search` ranks first.
- What most of the 16 words of `utils` print inside vfs. Each but `yes` was started once over one file and only its refusals were read; the output was read for `rev`, `yes`, `md5sum` and `sha256sum`.
- macOS and Windows.

## Choices to confirm

1. **What a line says of a word the host did not download.** The side taken: `command not found`, as for any unknown name (decision 18). The other side keeps a hint, "this file system's host has not downloaded this program", which is false for a caller the word is hidden from.
2. **How the two streams of a program reach a terminal.** The side taken: standard output, then standard error (decision 14). The other side would interleave them from the pieces `on_output` receives, in the order they arrive.
3. **Which refused file calls are shown as warnings.** The side taken: all but an absent file in a host's folder or at a name that begins with a dot in the caller's home: up to 100 refused changes and unsaved bodies first, and then up to 100 refused reads and listings, each with one fact that counts the rest (decision 16). One other side shows those too, and every run of `rg` and `sqlite3` carries a warning. The other shows none, and a save that `awk` lost leaves no sign.
4. **Whether `utils` is a word.** The side taken: no, for good (decision 4), so that no word runs another. The other side serves it as wasiverse ships it, one entry more in each count, and says on the page that to close `/bin/rev` is to close `/bin/utils` as well.
5. **Whether closing one word closes its program's other names.** The side taken: no; each word is an entry, a program of two names has two, and the page gives the table. The other side judges `jaq` at `/bin/jq` as well, a second rule beside the one every entry of `/bin` keeps.
6. **What a word answers in a worker forked after the start.** The side taken: 126, `vfs.unsupported`, with no call of wasiverse (decision 15). The other side makes the call and answers `vfs.internal` for what it raises.

## One line

A wasiverse word is a `ShippedWord` that names its program, added to `/bin` at the start where the program is downloaded, judged as every entry is, and run by one call of wasiverse on the file system's own loop, whose bytes and status, or the budget that ended it, are the `Run`.

## Built

Built on 2026-12-22. Departures: a refused read or listing that found nothing at a name beginning with a dot in the caller's home is no warning, beside those in a host's folders (decision 16). The first build left out a dot name in every folder, which hid a closed `.env`; the code review found that and the rule was narrowed (`test_only_a_programs_settings_in_its_home_may_be_missing_in_silence`). `sqlite3` opens `$HOME/.sqliterc` at every start, for a named caller and for one with no name (EXECUTED on the build), so without this every run of it carried a warning, which `test_sqlite3_and_rg_run_over_the_callers_files_with_no_warning` holds against.

`start_environment` is one function for the closure, and a shell word's start applies its two halves apart, since a line of `cli` and of a session passes the second half too (decision 12). `test_a_program_starts_with_the_environment_a_shell_word_starts_with` holds the two equal.

The check of a server's open tools compared the whole catalogue before and after its question, and the first start's added words would have failed it. It compares the application's tools now. `test_a_start_is_no_change_of_the_tools_a_caller_may_call` holds it.

`input_refusal` and `streams_of` are functions of `words.py` from the start, since parts 9, 11 and 12 use them. `program_environment`, which part 12's text names, was removed after the code review: `start_environment` has dropped `PWD` before a run is reached, so `env=dict(env)` is enough wherever the variables come from it. The double of a run is `ProgramDouble` in `tests/support/programs.py`, and the fixture `double` that puts it in place is in `tests/programs/conftest.py`.

A line that gives a program `/dev/null` hands it no input, `None`, as it does any word started by `exec`; an empty pipe hands it `b""`.

`tests/documentation/test_programs_page.py` holds the pages' tables of words, of names a tool cannot take and of errnos to the code.
