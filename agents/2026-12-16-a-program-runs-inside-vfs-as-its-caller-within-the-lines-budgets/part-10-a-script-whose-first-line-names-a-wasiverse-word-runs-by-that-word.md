# A stored script whose `#!` line names a wasiverse word runs as one run of that word, with the script's path and the caller's words, as its caller

Not yet revised to [the plan](plan.md) of 2026-12-22, which stands where the two disagree: see "What changes in each part" there. This part is revised before it is built.

A draft, written on 2026-12-17, reviewed twice that day ([the review](reviews/part-10-spec-review.md)) and amended to answer each reading, the second reading's fix text written in as given; nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `26b90f33`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It was read again on 2026-12-18 against wasiverse on `wasiverse-build` at `75c8eeb`, 266 commits later, by reading alone; no probe was run again and the text has not been reviewed since. The start probe ran through wasiverse's Python host at `b79f2eb`, which was rewritten after it around wasiverse's Rust "front door" (commit `7d40fea` deletes the old driver), so no line marked EXECUTED of that probe was run again at `75c8eeb`. It is part 10 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from [spec 5's part 8](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md), decisions 12 and 13, which it amends, and from wasiverse's specification 222 through [part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md). A line marked READ was read in the named file. EXECUTED names a probe under [probes/part-10/](probes/part-10/), each beside its output: [what vfs answers today for a first line naming a wasiverse word](probes/part-10/part_10_what_vfs_answers_today_for_a_first_line_naming_a_wasiverse_word.py) (the vfs probe), run in the vfs environment, and [how Perl and Python take a script started by its first line](probes/part-10/part_10_how_perl_and_python_take_a_script_started_by_its_first_line.py) (the start probe), run against the built wheel with a path provider at `/`.

## The outcome wanted

A caller keeps a script for a program in vfs, marks it executable, and runs it by its path, as on Linux.

```
$ cat /work/report.py
#!/usr/bin/env python3
import sys; print(sys.argv)
$ /work/report.py a b                 # one exec of /work/report.py; python3 runs it as the caller
['/work/report.py', 'a', 'b']
$ ./count.awk data.csv                # first line: #!/usr/bin/awk -f
3
$ ./check.pl                          # first line: #!/usr/bin/perl -w
```

The same from Python: `await fs.exec("/work/report.py", ["a", "b"], cwd="/work", authority=alice)`.

- **The first line picks the word, and the word runs the file**: `#!/usr/bin/env python3` runs `python3 /work/report.py a b`, part 6's run.
- **Every check a stored script passes today is kept, in its order.**
- **A policy denying a caller `/bin/python3` denies that caller every script naming it.**
- **The program reads the script itself, as the caller**; the kernel hands it a path, never text.

## Builds on

- **Spec 5's part 8**, built on this branch: the arm `_exec_script_streams` (`src/vfs/base.py:3845-3886`), its order (decision 1), its read (8, 9, 12), the bit (10), the size (11), the kind and the `#!` line (12, 13), in `read_stored_script` and `_check_shebang` (`src/vfs/shell/scripts.py:55-89`, `:209-241`).
- **Spec 5's part 9**, built: a line starts a stored path by one `exec_streams` and gathers its connected input up to 16 MiB (`exec_takes_input`, `src/vfs/base.py:3583-3622`); `bash FILE` reads with `check_shebang=False` (`src/vfs/shell/host.py:993-1000`).
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, fit to build: `Catalogue.words` (decisions 1, 2), the router (7), `run_word`, its refusals and start (9, 10), the one call (11, 12), the words (13), `cwd` (14), the environment (15), the `Run` (16, 19, 20), the row (22).
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**: `budget_for` (decision 2), a run inside a line (4), `stdin_refusal` (12), `PLACES` (13, 14), the deadline at the ask (17), `ENDS` (23).
- **[Part 9](part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md)**, fit to build: the `python` row (1), a script path (5, 7), the folder (10 to 13), `-Xhost` (6), the start's count (17).
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)** (decisions 6, 16, 22) and **[part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)** (decisions 9, 12, 20).
- **Part 11**, not written: what `node`, `bun` and `qjs` do with a file (the plan's row for it). This part decides only that such a script reaches `run_word`.
- **wasiverse's specification 222**, through part 6: one `cwd` a call (decision 1). Nothing else of 222 to 226 is relied on. At `75c8eeb` 222 is built on the branch by commit `a6ea535` and in no release; `run` and `run_async` take `cwd: str | None = None` (READ, `tests_wasiverse/public_api.txt:84-85`), and decision 1's text is unchanged in its Landing notes.
- **How a word and its words reach wasiverse, READ at `75c8eeb`**: `run_async(program, args=(), *, ...)`, the program's name the first argument with no default and its words the second, where `b79f2eb` had `run_async(argv, *, program=...)` (`tests_wasiverse/public_api.txt:85`, `python/wasiverse/_runner.py:88-120`). The program sees the name typed as its `argv[0]` for every program but `python`, which sees `/usr/local/bin/python.wasm` (`crates/wasiverse/src/program.rs:333-338`), so `node` and `python3` still dispatch as at `b79f2eb`.
- **The order**: after part 6, which reaches `dev` with part 7 (decision 17).

## What this part asks of wasiverse

Nothing. Every behaviour relied on is wasiverse's today (EXECUTED at `b79f2eb`, the start probe) or part 6's item, 222 built and released; at `75c8eeb` 222 is built on the branch and not released. wasiverse's repository is changed by its own work; this part edits nothing there.

## Terms

The plan's terms hold, and those of parts 2 to 9. This part adds three.

- **A word script**: a stored file with the bit whose `#!` line names a served word (decisions 2, 3).
- **The `#!` argument**: what Linux passes between the interpreter and the script: the rest of the `#!` line after the interpreter's path, blanks trimmed at both ends, as one word, or nothing.
- **The kernel's read**: spec 5 part 8's `read` of the script (decisions 8, 12), not the program's.

## What the code does today

EXECUTED, the vfs probe, `alice` holding `read_write` at `/work`, the posture `none` at `/`:

- **Every first line naming a program answers `vfs.wrong_kind`, 126, "bad interpreter"**, by a direct `exec` and typed as `./s`, `/work/s` or `s` on `PATH`: `#!/usr/bin/env python3` and `#!/usr/bin/env -S python3 -u` name `python3`, since `env`'s options are passed over (`scripts.py:227-240`); `#!/usr/bin/python3 -u`, `#!/usr/bin/perl -w`, `#!/usr/bin/awk -f`, `#!/usr/bin/jq -f` and `#!/usr/bin/python3.15` name the path. `#!/bin/bash` runs all four ways.
- **The checks before the kind hold.** Without the bit: `vfs.permission_denied`, 126. A caller holding `list` and not `read`: `vfs.permission_denied`, 126. Over 1 MiB: `vfs.budget_exhausted`, 137. A body written with `data=` answers row 3.

READ: the arm takes one level of the depth of `exec` around its read and its machine (`base.py:3875-3886`). A tool's run already asks the policies a second `ExecStep` inside one `exec`, made from the call's template with its own `args` (`src/vfs/catalogue.py:841-850`).

EXECUTED at `b79f2eb`, the start probe, the argv Linux hands an interpreter, through `run_async(argv, program=...)`, which is `run_async(program, args)` at `75c8eeb`; not run again:

- `perl` with `["-w", "/work/s.pl", "x y", "z"]` printed `$0` `/work/s.pl`, the words and `-w`'s warning, and warned with `["/work/s.pl"]` too, reading its own `#!` line; one `stat` and one `read` of the script.
- `python3` with `["-u", "/work/s.py", "a"]` printed `sys.argv` `['/work/s.py', 'a']` after 2 `stat` and 4 `read` of the script; a traceback read it again. wasiverse's own build of 223 counts the script read 4 times with `local_imports` on or off (its Landing notes, EXECUTED by wasiverse on the Python set it rebuilt).
- Decisions 2, 14 and 15 cite the rest.

## The problem

A script that names its program on its first line, as Python, Perl and awk scripts are written on Linux, answers 126, though part 6 runs the word typed. The first line is a caller's text: it must reach nothing a typed word cannot, skip no policy a typed word meets, and hand the program no text its caller may not read. A word script may add one `read` and one policy step to a run, and nothing that grows.

## Decisions

### Which first lines name a word

1. **The words a `#!` line may name are the served words, `Catalogue.words`, and no others.** All of them, not only the four: `#!/usr/bin/jq -f`, `#!/bin/sed -f` once part 8 serves `sed`, and `#!/usr/bin/env bun` name a word. The arm hands `self._catalogue.words` to the reading. A word not installed, `sed` while the shell holds it, a host's tool and a shell word other than `bash` and `sh` are not served, and answer spec 5 part 8's row 3. Reason: one predicate decides what `/bin` runs (part 6 decision 1), and a second list would drift; `jq -f` and `sed -f` scripts are written this way on Linux; a small word named as an interpreter reads the script as input, as the caller, as on Linux. Choice 1 gives the other side.
2. **A path names a word as Linux's kernel reads it.** The line is spec 5 part 8 decision 13's: the bytes after `#!`, behind at most one dropped byte-order mark, to the first newline or the end. A blank is a space or a tab. Leading blanks are skipped; the interpreter is the run of bytes up to the next blank; the rest of the line, blanks trimmed at both ends, is the `#!` argument, one word with any inner blanks kept, or none where nothing is left. The interpreter names a word where it begins with `/` and its last name, the bytes after its last `/`, is a served word. The directories before that name are not read: `#!/usr/bin/python3`, `#!/bin/python3`, `#!/usr/local/bin/python3` and `#!/work/bin/python3` all name `python3`, and no stored file at any such path is run. So `#!/usr/bin/awk -f` hands `-f`, and `#!/usr/bin/python3 -u -B` the one word `-u -B`, which Python answers "unknown option -u -B", 2 (EXECUTED). A line that names a served word is at most `FIRST_LINE_BYTES`, 253 bytes in UTF-8, the bytes after `#!` up to the newline: Linux reads a `#!` line from a buffer of 256 bytes (`BINPRM_BUF_SIZE`), two of them `#!` and the last its newline or its terminator (EXECUTED, [the review's round 2 probe](probes/part-10/review_r2_how_long_a_first_line_linux_takes.py): Linux 6.18 kept 253 bytes of every longer line). A longer line naming a served word answers `vfs.wrong_kind`, 126, "bad interpreter: the #! line is longer than 253 bytes" (`_LONG_LINE_DETAIL`), and runs nothing, where Linux would cut its argument silently; a refusal names the cause, a cut changes what runs. The bound is checked first, once the line is known to name a served word by this decision's path or decision 3's `env` form, so a line over it answers `_LONG_LINE_DETAIL` whatever else it holds; a line naming the shell or nothing served answers as decision 13 answers it today, at any length. A `#!` argument not encodable as UTF-8, a lone surrogate a storage returned, answers row 3 with the interpreter shown, before any step of the word; wasiverse would refuse such a word with `ValueError`, "is not valid UTF-8" (READ at `75c8eeb`, `python/wasiverse/_types.py:430-433`), which vfs's refusal comes before. Reason: Linux's `binfmt_script` passes the rest of the line as one argument, so a script within Linux's buffer does here what it does there, failing in the program's own words where it fails there; without the bound a line of up to `source_bytes` becomes one word of `argv`, which wasiverse takes at any length and Python echoes whole (EXECUTED at `b79f2eb`, the review's long-word probe: 200,000 bytes handed, 200,018 bytes of standard error; READ at `75c8eeb`, still no bound on a word's length: the Python host checks each word for its type, a NUL byte and UTF-8 alone, `python/wasiverse/_validate.py:303-306` and `python/wasiverse/_types.py:425-434`, and the runtime hands the words whole, `crates/wasiverse-wasi-p1/src/syscalls/args_env.rs:46-84`; not run again); decision 13 already reads any directory for `bash`, and vfs has no `/usr/bin`. Choice 5 gives the other side.
3. **`env` names a word only as `/…/env WORD`, one word and nothing else.** Where the interpreter's last name is `env`, the line is split into words on blanks as decision 13 splits it. Where exactly one word follows `env` and it is a served word, that word runs with no `#!` argument: `#!/usr/bin/env python3`, `#!/usr/bin/env node`, `#!/usr/bin/env perl`. Where the first word not beginning `-` is a served word with a dash word before it or any word after it, as in `#!/usr/bin/env -S python3 -u` and `#!/usr/bin/env python3 -u`, the call answers `vfs.wrong_kind`, 126, "bad interpreter: env is taken here with the program's name alone; for an option write #!/bin/<word> <option>", with `<word>` that word, and runs nothing. Every other `env` line answers as decision 13 answers it today. Reason: `env -S` splits and expands by a language of its own, a second parser in vfs; on Linux `env python3 -u` fails, since `env` receives one word; the path form carries one option, and the words name that fix, as decision 13's do for `bash -e`. Choice 3 gives the other side.
4. **What names no word keeps spec 5 part 8's answer.** `#!/usr/bin/python3.15` names `python3.15`, which wasiverse's catalogue does not hold (READ, `artifacts.toml:7-8`, the same lines at `75c8eeb`), and answers "/usr/bin/python3.15: bad interpreter: No such file or directory", 126. So does a word whose program is not installed (part 2 decision 6: a default install holds none), a line ending in a carriage return, whose interpreter is shown with `\x0d`, and a path not beginning `/`. Reason: an alias of vfs's own would run a name `stat` does not find; Linux answers a missing interpreter so; part 6 answers a word not installed plainly (its choice 2).
5. **The reading lives in `src/vfs/shell/scripts.py`.** `read_stored_script` gains the keyword `served: Mapping[str, str] = EMPTY_WORDS`, an empty `MappingProxyType`, and answers `str | WordScript | list[ResultError]`. `WordScript` is a frozen dataclass with `slots=True` of that module: `word: str`, `argument: str | None`. `_check_shebang(text, path, served)` answers `ResultError | WordScript | None`, and `_finish_script_text` passes a `WordScript` through and drops the text. The refusals of decisions 2 and 3 are the constants `_LONG_LINE_DETAIL` and `_ENV_WORD_DETAIL`, the second formatted with the word, and the bound is the module constant `FIRST_LINE_BYTES: Final = 253`. `bash FILE` calls with `check_shebang=False` and no `served`, so `bash s.py` still runs any text as the shell (spec 5 part 9); its call (`host.py:993-1000`) narrows with `assert not isinstance(loaded, WordScript)`, since that call never answers one. Reason: the plan's row names `_check_shebang`; the kernel needs only the word and the argument, and a caller passing no `served` sees what it sees today.
6. **Every check before the kind is kept, in spec 5 part 8's order, and the size bound holds.** The system actor (decision 4), the consultation's refusal (`base.py:3863`), `arguments=` (5), the depth of `exec` (7), the script's `ExecStep` (6), the kernel's read (8, 9, 12), the bit (10) and `source_bytes`, 1 MiB by default (11), each answer as built before the first line is read. A word script longer than `source_bytes` answers `vfs.budget_exhausted`, 137, and runs nothing, though its program would read it whole. A body stored as bytes is read twice and must be UTF-8 text with no NUL to have a first line read (decision 12). Reason: the plan's seam keeps "the system's refusal, the policies, the read, the bit and the size"; the kind comes from the same bounded read, and reading it first would need a second read for every script; a script over 1 MiB runs as `python3 big.py`, where no size is refused (part 3 decision 27). Choice 2 gives the other side.

### How a word script runs

7. **The arm runs a word script by `words.run_word`, the coroutine part 6's `/bin` branch runs, through one method of the kernel.** `_run_word_streams(face, word, program, argv, *, stdin, cwd, env, call, who, guard)`, a private method of `AsyncVirtualFileSystem`, binds `run_word` to `self._lines`, `self._hop_budget_default` and part 6 decision 7's router, `self` or `SessionRouter(guard)`; part 6's closure in `_exec_core` becomes a call of it, and the arm is its second caller, passing `face` `/bin/<word>`, `program` `self._catalogue.words[word]`, the argv of decision 8, and the call's `stdin`, `cwd`, `env` and guard. The kernel's own read stays as built. Reason: one function runs every word, so each refusal, budget and end of part 6 binds a word script with no second copy, and part 6's call site is unchanged.
8. **The program's words are the `#!` argument, the script's full path, then the caller's words, unchanged; `argv[0]` is the word.** `program` is the word of the line, so `#!/usr/bin/env node` runs `js` as `node` and `#!/usr/bin/python` runs `python` as `python` (part 6 decision 13); at `75c8eeb` it is `run_async`'s first argument and the words its `args`, and the front door puts the name typed first in the program's argv for every program but `python` (READ, `crates/wasiverse/src/program.rs:333-338`). The path is the resolved path `exec` was given, whatever a line typed: `./s.py` typed in `/work` hands `/work/s.py`. No word is split or expanded. Reason: Linux builds this argv, with the path as typed; vfs hands the full path, as spec 5 part 8 decision 15 gives a shell script, so the script's folder is named whatever the directory (part 9 decision 5).
9. **The policies see two `ExecStep`s in one row: the script's, then the word's.** The script's step is asked before the kernel's read, as built. The word's is asked by `run_word`'s own row of part 6 decision 9, with `call` `{**call, "path": "/bin/<word>", "args": argv}`: the same caller, input, directory and environment, the word's path and the program's words. So a policy denying a caller `/bin/python3` refuses that caller's `./report.py` with its answer, after the kernel's read and before any run, as it refuses `python3 report.py` typed. The call is one row, the script's `exec`; the word's step is judged inside it, and each file call is a row beneath it. Reason: a typed word meets the word's step (part 6 decisions 9, 21), and a first line must not be a way round it; precedent, a tool's second step in one `exec`, made from the call's template (`catalogue.py:841-850`).
10. **A word script counts one level of the depth of `exec`, as a typed word does.** The arm's `with exec_depth():` covers the kernel's read and, for the shell, the machine. `run_stored_script_streams` gains `served` and answers `ExecStreams | WordScript`; for a `WordScript` the arm leaves its `with exec_depth():` before calling `_run_word_streams`, and `run_word` checks the depth and takes its own level (part 6 decisions 9 and 10). The arm has already refused a depth at the budget before its read, so `run_word`'s check never refuses where the arm admitted. Reason: on Linux the script and its interpreter are one `execve`, one process; two levels would halve how deep scripts may run each other.
11. **Everything else of the run is part 6's, part 5's and part 9's, and this part re-decides none.** Before a place, part 6 decision 9's refusals; part 9's `-Xhost` scan reads a `#!` argument as any leading word. One place of `PLACES` (part 5 decision 13) and no place of `lines`, since no machine starts; spec 5 part 8 decision 20 binds a machine. Budgets by `budget_for(lines)`: the file system's at the top, a line's ceilings and sooner deadline inside it (part 5 decision 4), the deadline made at the ask (17). The directory is the call's `cwd`, never the script's folder (part 6 decision 14), as Linux runs an interpreter in its caller's directory. The environment is `run_environment` (part 6 decision 15). Input is the call's, whole: a line gathers a stored path's up to 16 MiB, as built; a direct call's meets `stdin_refusal`. The answer is part 6's `Run` (decisions 16, 19, 20), cut and saved through a session by `_exec_call`. A `#!` argument of `--help` reaches the program, since part 7's manual answers only in `answer_bin_exec`. Reason: the plan's row for this part ends at how the script is run; each item has its owner.
12. **What a program does with the path is its own.** `python3` runs it in part 9's script mode: the `python` row, `local_imports` with the script's folder last, `sys.argv` the path and the words (EXECUTED). `perl` runs it with the `#!` argument as a switch, and reads the switches of the script's own `#!` line as well (EXECUTED). `jq -f` reads the file as its program and the caller's words as its input files, its first line a comment (EXECUTED, the review's jq probe); `awk -f` does the same by POSIX `awk`'s `-f progfile` (READ, the POSIX `awk` page; `awk` is not built here). What `node`, `bun` and `qjs` do with a file is part 11's. Reason: part 6 hands the words unchanged, and each program parses its own.

### The script is read twice

13. **The program reads the script itself, through the provider, as the caller; nothing of the kernel's read reaches it but the word and the `#!` argument, at most 253 bytes the caller's own read admitted.** The arm keeps the word and the `#!` argument and drops the text before a place is asked for. Python reads it with 2 `stat` and 4 `read` calls, and again for a traceback; Perl with one of each (EXECUTED; part 9 decision 17 counts Python's through parts 3 and 4's provider). Each is a verb as the caller, a row beneath the `exec`, through a session the guard's read. Reason: handing over the kernel's text would need the provider to answer one path from memory, a second rule for one file; the program's own read proves the caller may read what runs, when it runs.
14. **A file changed between the kernel's read and the program's runs as the program reads it.** The word is the kernel's read's; the bit is not checked again; the text is what the program read, one version an open (part 3 decision 12). A file deleted or made unreadable between them gives the program's own error at its open, `ENOENT` or `EACCES` (part 3 decision 20): "can't open file …", 2, for Python, "Can't open perl script …", 13, for Perl, with no byte of the file (EXECUTED), and the refusal a warning of the `Run` (part 6 decision 20). Reason: the same caller makes both reads, so a change lends nothing; Linux opens a script by path twice in the same way; a pin would need part 3's provider to take a path and a version before the run. Its two halves are the program's and are pinned by `test_a_script_its_program_may_not_read_shows_no_text`; a file changed between the reads is not tested, since only the program's own read would show it. Choice 4 gives the other side.
15. **A script its caller may run but not read cannot be read through its program.** Running needs the kernel's read as the caller, so a caller holding `list` and not `read` is refused 126 before any run (EXECUTED). The state arises only where a policy tells the two reads apart by their columns and ranges (spec 5 part 8 decision 8; part 3 decision 9), or a right changes between them. The program's open is then refused and it prints the path and the errno alone; a traceback's source comes from the program's own reads, so a read refused after the start prints none (EXECUTED). Reason: decision 13 hands the program nothing of the script's text beyond its first line, which the caller's own read admitted; every other byte it shows it read as the caller.

### A word not installed, or whose files have gone

16. **A word not installed answers row 3, and a word whose files have gone answers part 2's refusal.** Not installed: "bad interpreter", 126, by decision 4, after the kernel's read alone. Read as installed with its files since gone: `run_word` answers `vfs.unavailable.program`, 126, at `/bin/<word>`, before any file call (part 2 decisions 16, 19). Reason: part 6 serves only installed words; part 2 gives the one answer for files gone.

### The build

17. **The pull request follows part 6, and holds each program's end-to-end test as its program is runnable.** It is built after part 6 is on `dev`. Its Python test asserts a sibling import where part 9 is on `dev`. `test_a_node_script_runs_by_its_first_line` is written by whichever of this part's pull request and part 11's lands second; until then the route to `node` is pinned with part 6's double. Reason: the plan's order, "Part 10 follows 6, and runs a script by each of the four words once parts 9 and 11 hold `python3` and `node`"; the JavaScript program has never been built here.

## Cost

The multiplier is the verb call, about 150,000 a day, with the plan's 1,500 runs a day; this part takes the *assumption* that every run is a word script, the costliest case.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| The kernel's read | per word script | one `read`, three statements for a named caller (spec 5 part 8's Cost), a second for a body of bytes | 1,500 to 3,000 reads a day; 4,500 to 9,000 statements |
| The bytes it fetches | per word script | the body up to `source_bytes` plus four, 1,048,580; 4 KB at the median file | held until the first line is read, never during the wait for a place or the run |
| The program's reads of the script | per run | part 9 decision 17: 6 verb calls at `/` for Python, 7 elsewhere; Perl 2 (EXECUTED, path provider) | inside part 9's count; nothing added to a typed run |
| The word's `ExecStep` | per word script | one policy step, no row | 1,500 a day, 1% of the day's verb calls |

- **A read never waits on a run, and no lock or transaction is held across one**: the kernel's read returns before a place is asked for, and each of the program's reads is part 3's verb. Nothing is added to a write, an index pass or a rebuild.
- **No designed cap**: `source_bytes` is spec 5's existing bound on a text run by its name, the host's to raise (decision 6).

## Security

A word script is code a caller stored, run by a program as the caller who runs it.

- **What it reaches, as whom**: what part 6's run reaches, the caller's files, each call judged by the caller's rights, every policy and a session's guard. The first line chooses which served word runs and nothing else: no host directory, host function, keyword or authority (part 6 decision 12; spec 5 part 8 decision 22).
- **What a first line cannot name**: a stored file, since the path's directories are never read, so whoever writes `/usr/bin/python3` in vfs takes over no script (decision 2); a host's tool; a word a policy denies the caller (decision 9); a runner's flag (part 9 decision 6).
- **What vfs prevents**: a run without the bit or `read` (decision 6); text the caller may not read reaching the program, and a first line longer than 253 bytes reaching it at all (decisions 2, 13, 15); a first line skipping the word's step (decision 9).
- **What vfs cannot prevent**: a script another caller wrote, and every file a Python script imports beside it, run with the runner's rights (spec 5 part 8 decision 22; part 9 decision 13).

## Left as it is

- **The shell's shapes of decision 13**, and `bash s.py`, which runs any text as the shell (spec 5 part 9); `python3 s.py` needs no bit (part 9 decision 7).
- **A body with a NUL byte or not UTF-8**: "cannot execute binary file", 126, whatever its first bytes (spec 5 part 8 decision 12); a stored module is part 12's.
- **A byte-order mark**: dropped before the first line is read; the program reads the file with it, and `jq` refuses it, "expected token", 3 (EXECUTED, the review's jq probe).

## Tests

Each is written and seen failing before its code, counts or states, and reads no clock.

In `tests/shell/test_first_line.py`, calling `read_stored_script` over a recording router double, with no program's files:

- `test_each_spelling_of_a_first_line_that_names_a_word`: with `served` holding `python3`, `python`, `perl`, `awk`, `jq` and `node`, each line answers its `WordScript`: `#!/usr/bin/env python3`, `#!/bin/python3`, `#! /usr/local/bin/python3` and `#!/work/bin/python3` (`python3`, none); `#!/usr/bin/python3 -u`, with a tab and trailing blanks (`python3`, `-u`); `#!/usr/bin/python3 -u -B` (`-u -B`); `#!/usr/bin/perl -w`, `#!/usr/bin/awk -f`, `#!/usr/bin/jq -f`, `#!/usr/bin/env node`, `#!/usr/bin/python`; behind a byte-order mark; a body of bytes. No text is returned.
- `test_a_first_line_naming_no_served_word_is_a_bad_interpreter`: `#!/usr/bin/python3.15`, `#!python3`, `#!/usr/bin/python3` followed by a carriage return (shown `\x0d`), `#!/usr/bin/ruby`, `#!/bin/sed -f` with `sed` not in `served`, and `#!/usr/bin/python3` with `served` empty, each `vfs.wrong_kind` with spec 5 part 8's row 3 words.
- `test_the_longest_first_line_taken_and_the_first_refused`: `#!/usr/bin/python3 ` followed by an argument making the line exactly 253 bytes answers its `WordScript`; the same at 254 bytes answers `vfs.wrong_kind` with "bad interpreter: the #! line is longer than 253 bytes"; a 254-byte argument of two-byte characters is counted in bytes; `#!/usr/bin/env -S python3 ` padded to 254 bytes answers the long-line words; `#!/bin/bash` at 300 bytes answers as built; `#!/usr/bin/python3 ` with a lone surrogate in its argument answers row 3.
- `test_env_with_an_option_or_a_second_word_is_refused_naming_the_fix`: `#!/usr/bin/env -S python3 -u`, `#!/usr/bin/env python3 -u` and `#!/usr/bin/env -i perl` each answer decision 3's words with the word in them.
- `test_the_shells_shapes_are_unchanged_beside_every_served_word`: spec 5 part 8's cases of decision 13 answer as built with all 31 words in `served`, and `bash FILE`'s reading with no `served` returns the text of a `#!/usr/bin/python3` file.

In `tests/programs/test_word_scripts.py`, through `exec` and `cli`, with part 6's doubles of `wasiverse.catalog` (every program installed) and `wasiverse.run_async`:

- `test_a_word_script_is_run_by_its_word_with_its_path_and_the_callers_words`: `#!/usr/bin/python3 -u` at `/work/s.py`, by `exec("/work/s.py", ["a b", "c"], cwd="/work", stdin=b"x")` and by the lines `./s.py 'a b' c`, `/work/s.py 'a b' c` and `s.py 'a b' c` on `PATH`: one call each, `program="python3"`, argv `["-u", "/work/s.py", "a b", "c"]`, part 9's row, `cwd="/work"`; `#!/usr/bin/env node` gives `program="node"`, argv `["/work/s.py", "a b", "c"]`. At `75c8eeb` the call is `run_async("python3", ["-u", "/work/s.py", "a b", "c"], ...)`: the double reads the program as the first argument and the words as `args`. No byte of the body is in the argv, the environment or `stdin`.
- `test_the_checks_before_the_kind_are_kept_in_their_order`: the system actor, `arguments=`, a depth at the budget, a policy denying the script's step, no `read` (127, 126), no bit and a body over `source_bytes`, each answered as built with the double called zero times, and the storage read zero times for the first four.
- `test_a_policy_denying_the_word_denies_a_script_that_names_it`: a recording policy is shown the script's `ExecStep`, the kernel's `ReadStep` and the word's `ExecStep` at `/bin/python3` with decision 8's argv, in that order, under one `exec` row. A policy denying `/bin/python3` to `alice` answers her `./s.py`, typed and called, with the double called zero times; `bob`'s runs.
- `test_a_word_script_counts_one_level_of_exec_depth`: inside the double, `current_exec_depth()` is 1; a call entered at `hop_budget - 1` runs.
- `test_a_word_script_takes_a_run_place_and_no_place_of_lines`: with `lines` of 1 held by a waiting line, a direct `exec` runs, `PLACES.acquire` called once.
- `test_a_word_scripts_refusals_are_part_6s`: `#!/usr/bin/python3 -Xhost-results` answers `vfs.invalid`, 2; `stdin` of 16 MiB and one byte answers 137; each with the double called zero times. The double raising `NotInstalled`, the name `75c8eeb` gives what `b79f2eb` called `ArtifactsMissing` (READ, `tests_wasiverse/public_api.txt:30`), answers `vfs.unavailable.program`, 126, at `/bin/python3`.
- `test_a_first_line_argument_of_help_reaches_the_program`: `#!/usr/bin/python3 --help` hands `['--help', '/work/s.py']` to the double, and part 7's manual is not answered.
- `test_a_word_script_through_a_session_passes_the_guard`: the kernel's read is the guard's read and leaves its stamp; the router `CallerFiles` holds is a `SessionRouter`; a run printing 140,000 characters is cut and saved.

In `tests/programs/test_word_script_runs.py`, through `exec` and `cli`, `alice` holding `read_write` at `/work` and the posture `none` at `/`:

- `test_a_perl_script_runs_by_its_first_line`, marked `programs("perl")`: `#!/usr/bin/perl -w` typed as `./s.pl x` prints `$0` `/work/s.pl`, `x` and the warning; `exit 3` answers 3, `success` true.
- `test_a_python_script_runs_by_its_first_line`, marked `programs("python")` and `slow`: `#!/usr/bin/env python3` prints `sys.argv` `['/work/s.py', 'a']`; with part 9 on `dev`, `from helpers import clean` reads `/work/helpers.py`; beneath the `exec` row, one `read` before the program's and part 9 decision 17's 7 at `/work`.
- `test_a_script_its_program_may_not_read_shows_no_text`, marked `programs("python")` and `slow`: a policy admits the kernel's read and denies a `ReadStep` with `READ_COLUMNS`; the run exits 2, standard error names the path and no line of the file, and the `Run` holds the kept refusal.
- `test_an_awk_script_runs_by_its_first_line`, marked `programs("awk")`: `#!/usr/bin/awk -f` with `{ n++ } END { print n }` over a three-line file prints 3.
- `test_a_jq_script_runs_by_its_first_line`, marked `programs("jq")`: `#!/usr/bin/jq -f` holding `.a + 1`, input `{"a": 41}` piped, prints 42.
- `test_a_node_script_runs_by_its_first_line`, marked `programs("js")`: `#!/usr/bin/env node` printing `process.argv.slice(2)`; landed by decision 17.

Rewritten, since the gate holds every program (part 2 decision 24): the cases `py`, `env_py` and `bom_py` of `tests/base/test_exec_scripts.py:416-422` name `ruby`; `tests/shell/test_lookup.py:578` stores, and `:613-622` asserts, `#!/usr/bin/ruby`.

## Scope

In: `src/vfs/shell/scripts.py` (`WordScript`, `EMPTY_WORDS`, `FIRST_LINE_BYTES`, `_LONG_LINE_DETAIL`, `served` on `read_stored_script`, `_check_shebang` and `_finish_script_text`, `_ENV_WORD_DETAIL`, the module docstring); `src/vfs/base.py` (`_exec_script_streams` reads with `served` and leaves its depth before `run_word`; `_run_word_streams`, and part 6's closure written as its call; the docstring of `exec`); `src/vfs/shell/host.py` (`run_stored_script_streams` passes `served` and answers a `WordScript` to the arm); the three test files named and the two rewritten; `documentation/reference/shell.md` and `documentation/reference/programs.md`. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and `scripts/docs.sh check`; its CI is the gate.

Out: what `node`, `bun` and `qjs` do with a file, part 11; what `python3` does with a script, part 9; a stored module, part 12; a host's tool or another shell word as an interpreter, row 3; `env -S` and a split argument, choices 3 and 5.

## What the docs must say

- `documentation/reference/shell.md`, on a stored script: the first line may name an installed wasiverse word by any directory, or by `env` and the word alone, with one option passed as one word; a policy on `/bin/<word>` binds that name alone, so to deny a program a policy denies each of its names, `/bin/python` and `/bin/python3`, `/bin/js`, `/bin/node`, `/bin/bun` and `/bin/qjs`; `env -S` and a second word are refused with the fix.
- `documentation/reference/programs.md`, "A script run by its first line": the argv, the directory, the budgets and place, the program's own read, and that a script over `source_bytes` runs by naming its word.
- The docstring of `exec` and the module docstring of `scripts.py`: a first line names the shell, a word, or nothing that runs.

## Earlier decisions this reverses

- **Spec 5 part 8 decision 12, row 3**: a line naming a served word now runs it (decisions 2, 3); every other line answers as row 3 says.
- **Spec 5 part 8 decision 13**: the shell's shapes stand; a served word is read by Linux's one-argument rule, and `env` with an option before it or a word after it answers decision 3's words.
- **Part 6 decision 6, in form alone**: the `run_word` `_exec_core` passes in the runtime is `self._run_word_streams` bound to the call's words, input, directory, environment, call, caller and guard; what it binds, refuses and answers is unchanged, and part 6's tests pass unchanged.
- **Spec 5 part 8 decisions 1, 20 and 26, for a word script alone**: after the kind come part 6's refusals, the word's step, a run's place and the run, not a place of `lines` and a machine; the text run is the program's read (decisions 7, 11, 14).

## Not checked

- Parts 6, 9 and 11 are not built, and wasiverse 222 was not at `b79f2eb`: no word script ran through `exec`. At `75c8eeb` 222 is built on the branch, not released, and READ only here. The start probe used a path provider, not parts 3 and 4's handle provider; Perl's count through the latter was not measured.
- `awk` is not built here and the JavaScript program was never built here: decision 12's lines for them are READ. At `75c8eeb` wasiverse's own checks build and run the JavaScript program (its specification 226's Landing notes), but no program file of it exists on the machine that read this. `jq` ran through `run_wasm` alone, since it is not at its pinned digest.
- What `awk` and `node` do with a byte-order mark was not run. wasiverse bounds no word of `argv` (EXECUTED, the review's long-word probe), which decision 2's bound answers.
- The Postgres leg was not run; the arm issues no statement but spec 5 part 8's read.
- The reading of 2026-12-18 at `75c8eeb` ran no probe; the start probe's and the long-word probe's results stand at `b79f2eb`. Every claim of this part about wasiverse was found at `75c8eeb`; only the call's spelling (`args`, the program first) and the exception's name (`NotInstalled`) changed, and no decision of this part rests on a fact that changed, so it adds no choice.

## Choices to confirm

1. **Which words a first line may name.** Taken: every served word, the wider side, since a second list drifts from `/bin` and the project is not released; narrowing it later refuses scripts that run (decision 1). The other side names only `python3`, `python`, `node`, `perl` and `awk`, a second list that leaves `jq -f` and `sed -f` scripts at 126.
2. **Whether `source_bytes` bounds a word script.** Taken: it does (decision 6), as the plan's seam keeps it. The other side reads a short first range and lets the program read any size, at a second read for every shell script and a change to spec 5 part 8 decision 11's order.
3. **`env -S`.** Taken: refused, naming the path form (decision 3). The other side parses `-S` as coreutils does, quoting and `${VAR}` included.
4. **A file changed between the two reads.** Taken: the program runs what it reads (decision 14), as on Linux. The other side pins the program's open to the kernel's version, `ESTALE` otherwise, which part 3's provider would have to support.
5. **The `#!` argument and the path's directories.** Taken: one word, as Linux passes it, and the directories ignored, as spec 5 reads `bash` (decision 2). The other sides split the argument, as macOS does, or honour only `/bin/<word>`, refusing scripts written for `/usr/bin/python3`.

## One line

A stored script with the bit whose `#!` line names an installed wasiverse word, by any directory, by `env` and the word alone, or with one option as Linux passes it, passes every check spec 5 gives a stored script and then runs as part 6's run of that word, with its full path and the caller's words, under a second policy step at `/bin/<word>`, one level of `exec` depth and one run place, the program reading the script itself as the caller.
