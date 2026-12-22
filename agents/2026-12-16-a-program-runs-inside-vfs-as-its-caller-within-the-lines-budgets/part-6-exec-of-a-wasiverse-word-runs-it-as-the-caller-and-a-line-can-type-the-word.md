# `exec` of a wasiverse word runs it as the caller, and a line can type the word

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for the release of wasiverse 0.1.0 and for `/bin` as spec 5 built it. It is part 6 of [the plan](plan.md), and it holds what is left of [part 7](part-7-every-wasiverse-word-is-listed-in-bin-with-its-manual.md), which is withdrawn. Nothing is built, and this text has not been reviewed; [the review](reviews/part-6-spec-review.md) and [part 7's](reviews/part-7-spec-review.md) read the texts of 2026-12-17, which git holds. It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, tag `wasiverse-v0.1.0`, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe under [probes/release-0.1.0/](probes/release-0.1.0/), each beside its output; where no probe is named it is `what_a_word_is_handed_and_what_exec_answers`, written for this part.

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
- **24 words of six programs are served.** They are `awk`; `jq` and `jaq`; `perl`; `rg` and `ripgrep`; `sqlite3`; and the 17 of `utils`: `utils`, `base64`, `cmp`, `column`, `comm`, `df`, `diff`, `du`, `less`, `ln`, `md5sum`, `paste`, `readlink`, `realpath`, `rev`, `sha256sum` and `yes`.
- **A word is an entry of `/bin` like any other.** `ls`, `cat`, `stat`, `which`, `grep` and `search` meet it with no code of their own, and the posture and the grants at its path decide who sees and runs it.
- **The answer is a `Run`**: what the program wrote and its status, or the budget that ended it.

## Builds on

- **Ruled 2026-12-22**: one shared `/bin`, and one application over one database, so no mix of processes with and without a program is built for.
- **Ruled 2026-12-18**: everything a program calls passes the session its `exec` was made through; a session is not required.
- **Spec 5, built on `spec-5-side-specs`**: `ShippedWord` and `Catalogue` (`src/vfs/catalogue.py:138`, `:153`), a start that writes the entries that differ (`src/vfs/base.py:6568-6643`), the judgement at an entry (`:4246-4294`), and `_exec_shipped`, which asks the policies, answers `--help` and calls `run_word` (`src/vfs/catalogue.py:672-696`).
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**: `PROGRAM_WORDS`, `downloaded_programs()`, `files_gone(word, error)`, the marker `programs(*names)`, and the change to the shell's engine.
- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) and [part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**: `CallerFiles`, made inside the call of `exec`, its `evidence`, and `caller_mount(files)`, writable at `/`. Where either changes a name, this part follows it.
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**: `stdin_refusal`, `budget_for`, `RunMeter`, `within`, `answer_of`, `RouterLines.run_places`, and the table that gives each end its kind, status and words.
- **wasiverse 0.1.0**: `run_async`, `manual`, `Completed` and `NotDownloaded`.

## Terms

The plan's terms hold. This part adds one.

- **A served word**: one of the 24 words above, in a file system whose program store held its program at the start.

## What is so today

- **`/bin` holds 112 entries, all shell words, and none of the 24 is among them** (EXECUTED). With the 24 added it held 136.
- **One field and one branch are enough.** The probe added a `ShippedWord` for each word and replaced only `run_word`. Then `stat`, `ls`, `type`, `command -v`, `which`, `--help`, a pipe both ways, `$(...)`, `xargs`, `timeout`, and a stored script's line all worked (EXECUTED). So did `cat`, and `search` for grouping a table by a column ranked `/bin/awk` (EXECUTED, `words_ride_the_shipped_catalogue`).
- **`shipped_catalogue()` also says which words the shell itself holds.** `words_held` asks the caller's rung at each of its paths, and the machine of a line is handed those words (`src/vfs/catalogue.py:638-651`, `src/vfs/shell/host.py:595`, `:646-665`). A wasiverse word added there would be asked about by every line and run by none.
- **A line finds the word on `PATH` and starts it by one `exec` of its path.** The lookup is one `stat` and the start is `exec_streams` (`src/vfs/shell/host_components.py`, `CommandLookup` and `ExecRunner`). So a policy that denied one caller `/bin/awk` refused the word typed in a line too, 126; another caller ran it (EXECUTED). A shell word typed in a line is no `exec` step (`tests/test_bin_words.py:383`).
- **The posture and a grant decide a wasiverse word as they decide a tool.** With a posture of `none` at `/bin/perl`, a caller got 127 in a line, 127 from `exec`, and a listing without it. A caller granted `read` there ran it. With no posture set, a caller with no name ran `rev` (EXECUTED).
- **17 of the 24 have a hint for a line that cannot find them**, such as `perl`'s "sed -i edits a file in place" (`src/vfs/shell/unavailable.py`, `_HINTS` and `UNKNOWN_PROGRAMS`).
- **`add_tool` takes a tool named `jq`** (EXECUTED).
- **wasiverse refuses three things of a call with `ValueError`** that `exec`'s own gate lets by: a word, or a variable's name or value, that is not UTF-8; a variable whose name begins `_PYTHON_`; and `PWD` in `env` (EXECUTED). A NUL is refused by the gate first (`src/vfs/params.py:626-654`). `-Xhost-results`, which an earlier wasiverse refused to every program, is an ordinary word to `rev` in 0.1.0 (EXECUTED).

## The problem

Parts 2 to 5 give a store, a provider and a budget that no caller can reach: `jq` in a line answers 127. The words must reach a caller through what `/bin` already is, so that rights, policies, listings and search hold for a program with no second rule. The one new thing is the run, and it must hand a caller's code nothing of the host.

## Decisions

### Which words are entries

1. **`ShippedWord` gains one field, `program: str | None = None`.** It is the name of the wasiverse program that runs the word, and `None` for a shell word. No class, table or face is added beside it. Reason: every face of `/bin` reads the entry and not its kind, so the field is read at the run alone (decisions 7 and 9).
2. **`Catalogue.with_programs(programs: frozenset[str]) -> Catalogue` answers a snapshot with one `ShippedWord` more for each word of each program in `programs`**, in the one order by name. The words come from part 2's `PROGRAM_WORDS`. `shipped_catalogue()` is not changed. Reason: it is one value for the process and says what the shell holds, and which programs are downloaded is a file system's own fact.
3. **`UNSERVED_PROGRAMS: Final = frozenset({"js", "python", "sed"})`, in `src/vfs/programs/words.py`, names the programs whose part has not landed**, and their seven words are listed nowhere. Part 8 takes `sed` out, part 9 `python` and part 11 `js`, each in the change that makes its words work. The last of the three deletes the constant. Reason: a word is listed by the part that runs it and not before, so no commit lists a word that fails.
4. **A word's manual is `wasiverse.manual(word)`, served as it ships.** The entry is made once a process for each word, by a private function of `catalogue.py` under `functools.cache`, and holds the text's hash as a shell word's does. `jq` and `jaq` hold one text, because wasiverse gives both the same. Nothing is cut or added. Reason: ruled 2026-12-15, a program's manual is the text wasiverse ships. The 24 are 45,739 bytes, the longest 4,706 (EXECUTED by a command). A release that changes a manual changes its hash, and the next start writes that entry again.
5. **The words are added at the file system's start, once.** `_tools_ready` calls a new `_programs_ready()` after it has found a root that keeps tool entries and before it reads `self._catalogue`. That method takes `_tool_lock`, sets `self._catalogue` to `with_programs(downloaded_programs() - UNSERVED_PROGRAMS)`, and notes that it has run. It awaits nothing. Reason: part 2 decision 10, and spec 5's start then writes the entries with no change of its own. The read takes about 7 ms, once. A program store whose folder is missing answered no program and raised nothing (EXECUTED by a command).
6. **What `/bin` holds**, before any tool of the application:

    | Programs downloaded | This part alone | With parts 9 and 11 |
    |---|---|---|
    | none | 112 | 112 |
    | every one | 136 | 142 |

    `sed` is one name in both sets. So part 8 leaves the count at 142, and what `/bin` holds of `sed` with nothing downloaded is part 8's to say.

### The run

7. **`_run_word`, the closure of `_exec_core`, sends a word that names a program to `run_program`, and any other to the shell as today** (`src/vfs/base.py:4175-4201`). The branch stands inside `with exec_depth():`, after the three refusals the closure makes for a shell word: the system actor, words and variables over `TOOL_INPUT_BYTES`, and the depth. Reason: those rules are about a call and not about what runs it. The checks before the closure hold unchanged too: the caller's `stat`, schema arguments, the policies, and `--help`.
8. **`run_program` is the one function that runs a wasiverse word**, in `src/vfs/programs/words.py`:

    ```python
    async def run_program(
        word: ShippedWord, words: tuple[str, ...], *, router: Router, who: Authority, lines: RouterLines,
        left: LeftToolTasks, stdin: bytes | None, cwd: Path, env: Mapping[str, str] | None,
    ) -> ExecStreams: ...
    ```

    `router` is what the closure hands a shell word: the session's guard where `exec` was called through a session, and the file system otherwise. Part 4 says how a guard is held to the version a program read. `left` is the file system's `_left_tool_tasks`. In order the function:

    - asks part 5's `stdin_refusal`, and refuses what decision 10 refuses;
    - makes `budget_for(lines)`, the `RunMeter` and `CallerFiles(router, who, charge=meter.charge, hold_bytes=budget.hold_bytes)`;
    - awaits part 5's `within`, with `places=lines.run_places` and a `start` that makes the one call of decision 9;
    - turns the end into an answer, by decisions 13 to 16.

    Everything is awaited on the file system's own event loop, and vfs starts no thread and no loop. Reason: wasiverse 0.1.0 works on its own workers and calls the provider on the caller's loop and in its context (EXECUTED, `what_the_release_checks_and_where_a_run_waits`).
9. **`words.py` holds the one call of `run_async` in vfs**, inside `start`, whose argument `limits` is the budget's keywords:

    ```python
    await wasiverse.run_async(
        word.name, list(words), root=False, mounts=[caller_mount(files)],
        env=environment, cwd=str(cwd), stdin=stdin, **limits, **await program_keywords(word.program),
    )
    ```

    The program is the word itself, so `/bin/rev` runs `utils` as `rev` and `/bin/jaq` runs `jq` as `jaq`. No word is parsed, expanded or split: `a b`, `*`, `;` and a later `--help` each arrived as one word (EXECUTED). `program_keywords` reads a table by program, `PROGRAM_KEYWORDS`, whose values are `async` functions that answer more keywords, and answers none for a program with no row. The table is empty here; part 9 adds Python's row, and part 13 adds the door at this call. No `grants`, `on_host_call`, `tools`, `import_path` or `determinism` is handed, and `root=False` is written out although it is the default. Reason: whatever is handed beyond the caller's files is a way round the gate, and one call is one thing to test.
10. **A word, or a variable's name or value, that is not valid UTF-8 answers `vfs.invalid`, 2, in the words a shell word answers**: "the line, directory, arguments, and environment are Unicode text, and one holds a lone surrogate" (`src/vfs/shell/host.py:517`). **A variable whose name begins `_PYTHON_` answers `vfs.invalid`, 2**, "names beginning _PYTHON_ are reserved by the program runner". Both are answered before a place is asked for, and nothing runs. Reason: wasiverse raises `ValueError` for them, which part 5 would report as a fault of vfs's.
11. **The working directory is the call's, handed as `cwd=` and not checked by vfs.** One that does not exist is the program's own failure: status 125 and one line, `wasiverse: cannot enter working directory /gone: No such file or directory`, with `success` true (EXECUTED). `PWD` in `env` is dropped, since a line always exports it and wasiverse refuses it.
12. **The environment is the one a shell word would start with.** `None` is the shell's `ENVIRONMENT`, and a mapping is exactly the variables given. `HOME` is then the caller's home, or `/`, whatever the mapping says, and `TMPDIR` is the session's folder where the mapping names none. The rules are the tree's (`src/vfs/shell/host.py:391`, `:603`, `:813-824`), made one function, `start_environment`, that a line and a program both call. Nothing of the host's environment is handed. Reason: one rule for what a command starts with. `HOME` matters here, since jq looks for modules in `$HOME/.jq` (READ, wasiverse `docs/programs.md`), and a caller's home is the folder nobody else writes unless it is shared.

### The answer

13. **A program that exited becomes a `Run` of its bytes and its status, and `success` is true whatever the status.** `ExecStreams.writes` holds standard output, then standard error, each only where it is not empty, as bytes. The `Run` holds `ops=("exec",)`, both streams decoded with replacement, `exit_code`, and `fuel_used`, 0 where wasiverse gives none. Reason: a program's failure is a status, as a script's is. A pipe then carries bytes: one byte 0xFF and a newline counted 2 through `wc -c` (EXECUTED). `exit 300` is 44, reduced by wasiverse (EXECUTED).
14. **The two streams have no order between them.** wasiverse keeps them apart, so a terminal shows what went to standard error last. This is choice 2.
15. **Every other end is part 5's `answer_of`, and `files_gone` for an end of that name.** The error is `classified(kind, word.face, detail=, data=)`, whose detail is the end's one line without the word; the streams are those part 5 kept, with that line put after standard error; the status is the table's, never `Completed.exit_code`, which is `None` for a stopped program. What a caller meets, in short:

    | What happened | Kind | Status |
    |---|---|---|
    | a budget was spent: fuel, memory, file calls, verb calls, output, or standard input | `vfs.budget_exhausted` | 137 |
    | the deadline passed, or passed before a place was free | `vfs.timeout` | 124 |
    | the program's files have gone (`NotDownloaded`) | `vfs.unavailable.program` | 126 |
    | wasiverse raised anything else | `vfs.internal`, its text in the host's log alone | 126 |
    | the program trapped on something that is no limit | none, and `success` is true | 134 |

    Because the reason stands in standard error, a line that typed the word prints it.
16. **What a run was refused is shown, and a fault inside vfs is shown once.** Each fact `CallerFiles.evidence` kept is a warning of the `Run`, at most `LINE_FACTS`, 100. Where `Completed.files.faults` is not empty, vfs logs one `ERROR` on `vfs.programs` with the first fault and the count of the rest, and the `Run` gains one `vfs.internal` warning, "a file call failed inside vfs; the host's log holds the cause". The program's status stands in both cases. Reason: a refusal is a caller's only evidence when a program prints nothing, and a line shows its refusals the same way. A fault is vfs's own, so its text is not the caller's.

### In a line

17. **A pipe hands a program its whole input, and its whole output is handed on when it ends.** `ExecRunner` gathers the input up to `DEFAULT_STDIN_BYTES`, 16 MiB, and past it the word is not run and answers 137, as built (`src/vfs/shell/host_components.py:483-510`). So a program before `head` runs to its own end: `yes | head -2` printed two lines, but only after `yes` had run until a budget stopped it (EXECUTED). Its status in the pipeline was then 141, as bash's is. Nothing is built for this. Reason: ruled 2026-12-16, input is whole bytes gathered before the run. The reference page says that a program without an end costs its whole budget whatever reads it.
18. **The 17 hints of served words leave the hint table**, in `src/vfs/shell/unavailable.py`: `awk`, `base64`, `column`, `comm`, `df`, `du`, `less`, `ln`, `md5sum`, `paste`, `perl`, `readlink`, `realpath`, `rev`, `rg`, `sha256sum` and `yes`. `python` and `python3` stay until part 9. A word the host did not download, or one hidden from the caller, then answers 127, `command not found`, and leaves no warning. Reason: the table's own rule, "a name that is later served leaves this table in the change that serves it" (`:6-7`), and "not a program in this shell" is false of `rev` once some hosts serve it. This is choice 1.
19. **A leading `--help` prints the entry's manual and runs nothing, as for a shell word.** `jq -h` and every other option are the program's own; `jq -h` printed jq's own text (EXECUTED). The `--help` is still one policy step (EXECUTED).

### Names an application uses

20. **`add_tool` refuses all 31 wasiverse words, whatever is downloaded and whether or not the start has run.** `check_tool_name_available` raises `ValueError`, "cannot register tool 'jq': clashes with a wasiverse program", for a name in `PROGRAM_WORDS`, after its checks of registered tools and shell words. An application that has such a tool renames it. Reason: what tools an application may add must not depend on what was downloaded, and later parts serve the other seven.
21. **An entry an earlier version of the application stored under such a name is written over by the start.** With a tool `jq` stored by one file system, the next one's start put wasiverse's manual at the path (EXECUTED). An unmarked file there is written over and named in the start's warning, and a directory is left and named, as spec 5 built.
22. **An entry whose program is no longer downloaded stays in `/bin`, and `exec` of it answers 126**, `jq: the tool is not available in this process`, `vfs.unsupported` (EXECUTED). It is spec 5's rule for a tool no longer registered. Nothing removes it. Reason: the start cannot tell a program taken away for good from a build that forgot its fill step. `remove_tool` refuses a served word, "is shipped with vfs", with no change.

### The suite

23. **A test's file system sees no program unless the test asks for some.** An autouse fixture in `tests/conftest.py` makes the `downloaded_programs` that `base.py` calls answer the names in the test's `programs(...)` marker, and the empty set with none. A test of part 2's own function at the start takes the fixture `real_program_store`, which puts it back. Reason: CI fills the program store, and the tests of spec 5 state that `/bin` is the shell's words alone. Without this they would pass or fail by what a machine has downloaded.

## Security

- **What a program reaches**: the caller's files through one provider, each call a verb judged by the caller's rights, the policies and the session's guard; its words, input, directory and environment. It never names an authority.
- **What it cannot reach**: a folder of the host, a host function, the host's environment, the network, a process or a thread.
- **A posture of `read` at `/bin` opens these words too.** An application that closed its root and gave back `/bin` gives its callers, those with no name among them, `perl` and `awk` on the day it downloads them. Each reaches only what its caller reaches, and spends part 5's budgets. The production page says so, and says how to close one word: a posture of `none` at its path.
- **A variable can name code**, such as `PERL5LIB`. vfs hands it as the caller gave it, and every file it leads to is read as the caller.

## Cost

| What | Multiplier | Bound |
|---|---|---|
| Asking which programs are downloaded | once a file system | about 7 ms |
| The manuals | once a process, 24 texts | 45,739 bytes |
| Entries of `/bin` | written once a database, and again for a changed manual | 24 rows more, 30 at the end |
| A word typed in a line | per word | one `stat` for the lookup, then the `exec`: what a tool of `/bin` costs |
| A line that types none | 150,000 a day at most | nothing: the question of the words it holds still asks 112 paths |
| A run | 1,500 a day, the plan's figure | part 5's budgets; no lock and no transaction is held across it |

A read never waits on a run: the event loop carries only verbs and the run's own callbacks. The 24 manuals are 24 more files in the index.

## Left as it is

- **Every face of `/bin`**: listing, reading, `grep`, `glob`, `search`, `which` and an edge to a tool. `exec("/bin/jq/x")` answers `vfs.wrong_kind`, 126 (EXECUTED). A program that writes `/bin/jq` is refused (EXECUTED, `words_ride_the_shipped_catalogue`).
- **`man jq` and `help jq`**, which know the shell's words alone: [a spec of their own](../2026-12-17-man-and-help-print-the-manual-of-a-word-in-bin/spec.md).
- **What `close` does to a call in flight.** Each later file call of the run is refused as on any closed file system, and the run ends by itself or at its deadline.
- **`tools()` and the open-posture check**, which name an application's tools and never a shipped word.

## Tests

Each is written and seen failing before its code, and counts or states, never times. A double stands for `wasiverse.run_async` unless a program is named.

- `tests/test_catalogue_programs.py`, new, on `Catalogue` alone: `test_the_words_of_the_programs_named_are_added_in_order`; `test_no_program_adds_no_word`; `test_a_words_entry_holds_the_manual_wasiverse_ships_and_its_hash`; `test_the_shells_own_words_do_not_change`; `test_an_application_tool_added_first_is_kept`.
- `tests/programs/test_words.py`, new, through `exec` and `cli`:
  - `test_the_served_words_are_24_and_the_words_of_unserved_programs_are_withheld`: with a double that downloads all nine, `/bin` holds 136 entries, none of Python's two or JavaScript's four, and `sed` is the shell's; `UNSERVED_PROGRAMS` names `js`, `python` and `sed`. Parts 8, 9 and 11 each change it.
  - `test_bin_holds_112_entries_with_no_program`, and `test_the_start_adds_the_words_once`, with two first calls at once.
  - `test_the_call_is_handed_the_word_its_words_and_the_callers_files_alone`: the double records exactly the keywords of decision 9 and part 5's; one mount at `/`; `/bin/jaq` hands `jaq`; `;`, `*` and a later `--help` arrive unchanged; a variable of the test's own process arrives nowhere; and no module of `src/vfs/programs/` names `os.environ`, `os.environb`, `os.getenv` or `os.getenvb`, by parsing.
  - `test_a_program_row_adds_its_keywords_inside_the_deadline`, on a double row.
  - `test_a_program_starts_with_the_environment_a_shell_word_starts_with`: for `None`, a mapping, a mapping with `PWD` and `HOME`, and through a session, `run_program` and the shell are handed equal variables.
  - `test_each_refusal_runs_nothing_and_takes_no_place`: the system actor, schema arguments, a surrogate in a word, a name and a value, `_PYTHON_X`, words over the budget, the depth, input over the bound, and a policy, each with its kind and status.
  - `test_a_policy_that_denies_a_word_denies_it_typed_in_a_line_too`, for one caller and not another.
  - `test_a_posture_and_a_grant_decide_who_sees_and_runs_a_word`: named, granted, and with no name.
  - `test_an_exit_is_a_run_of_its_bytes_and_status`: bytes that are not UTF-8, status 3, `success` true, `fuel_used`.
  - `test_each_other_end_answers_its_kind_status_and_line`: one case for each row of decision 15, with `NotDownloaded` calling `files_gone` once and a trap answering 134 with no error.
  - `test_refusals_are_warnings_and_faults_are_logged_once`: two refused reads, and two faults with one log line.
  - `test_through_a_session_the_router_is_the_guard_and_with_none_the_file_system`.
  - `test_the_call_is_one_exec_row_with_its_file_calls_beneath_it`.
  - `test_a_line_hands_connected_input_whole_and_none_where_nothing_is_connected`.
  - `test_help_prints_the_manual_and_runs_nothing`, piped and not.
  - `test_an_entry_whose_program_is_gone_answers_126`, and `test_a_tool_stored_under_a_words_name_is_written_over`, each over one storage and two file systems.
- `tests/programs/test_word_runs.py`, new, on real programs, each test marked with those it runs. `utils`: each of its 17 words once, a relative name, input, a missing directory answering 125, `yes | head -2`, and `xargs`. `jq` and `awk`: a pipe in both directions, and a file written beside the working directory. `perl`: words, variables, both streams and a status. `sqlite3` and `rg`: one run each over the caller's files. `test_a_rewind_puts_back_what_a_word_changed`, marked `programs("perl")`: a file written over, one made and one deleted in a session's turn.
- `tests/test_tools.py`: `test_add_tool_refuses_every_wasiverse_word_with_nothing_downloaded`, all 31. `tests/shell/test_refusal_words.py` and `tests/shell/test_host_components.py:54` lose the removed hints, and `test_no_served_word_has_a_hint` joins the first. `tests/test_suite_guards.py`: `test_a_test_with_no_marker_sees_no_program`.

## Scope

In: `src/vfs/catalogue.py` (the field, `with_programs`, and the refusal of schema arguments at `:686`, which says "a program takes words" for a program); `src/vfs/base.py` (`_programs_ready`, the branch of `_run_word`); `src/vfs/programs/words.py`; `src/vfs/tools.py` (the name check); `src/vfs/shell/host.py` (`start_environment`); `src/vfs/shell/unavailable.py`; `tests/conftest.py` and the tests named; the docs below.

The docs:

- `documentation/reference/programs.md`, new: the words, what a run is handed and what it cannot reach, every status, that input and output are whole, and part 3's errno table with the names a program cannot open. It says that a manual's examples name files under `/examples`, and that its text names a page, `docs/programs.md`: both are wasiverse's own and no vfs file system holds them.
- `documentation/reference/shell.md`: the rows of removed hints go, and the text above them names the programs.
- `documentation/how-to/give-an-agent-a-tool.md`: a posture at `/bin` decides the programs too, and the 31 names a tool cannot take. The production page gains the warning of Security, and the glossary "Wasiverse word".
- The docstrings of `exec`, `add_tool`, `remove_tool` and `Run.fuel_used`.

Out: `sed` (part 8), Python's two words, their checks and their image (part 9), JavaScript's four words (part 11), a `#!` line (part 10), a stored module (part 12), the door (part 13), every figure of a budget (part 5).

## Earlier decisions this reverses

The text of 2026-12-18: `Catalogue.programs` and `Catalogue.words` as a second kind of entry (its decisions 2 to 4 and 6); every caller holding a word whatever the posture (21); the pool `vfs-programs`, `RunLoops`, `LoopHop` and `_Claim` (10, 17, 18); the check of Python's files before a run (9); a caller's own `HOME` handed as given (15). Part 7's `WordManuals`, its own faces, and its rule that a `--help` gathers no input go with it.

## Not checked

- The probe's provider answers by path, with no budget and no session. `CallerFiles`, the guard and part 5's ends were not run together with a word; `tests/programs/test_word_runs.py` is their first meeting.
- `sqlite3` was run on a database in memory. A database file of the caller's, which it locks, syncs and keeps a journal beside, was not run over any provider of vfs.
- Of the 17 words of `utils`, only `rev` and `yes` were run inside vfs; the rest were listed.
- macOS and Windows.

## Choices to confirm

1. **What a line says of a word the host did not download.** The side taken: `command not found`, as for any unknown name (decision 18). The other side keeps a hint, "this file system's host has not downloaded this program", which is false for a caller the word is hidden from.
2. **How the two streams of a program reach a terminal.** The side taken: standard output, then standard error (decision 14). The other side would interleave them from the pieces `on_output` receives, in the order they arrive.
3. **Whether every refused file call is shown as a warning.** The side taken: yes, up to 100 (decision 16). The other side shows none, and a program that prints nothing leaves no reason.

## One line

A wasiverse word is a `ShippedWord` that names its program, added to `/bin` at the start where the program is downloaded, judged as every entry is, and run by one call of wasiverse on the file system's own loop, whose bytes and status, or the budget that ended it, are the `Run`.
