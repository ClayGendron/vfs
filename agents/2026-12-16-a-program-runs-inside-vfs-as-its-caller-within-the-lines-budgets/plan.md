# A program runs inside vfs as its caller, within the line's budgets: the work in fourteen parts

A plan, written on 2026-12-16. It is a draft, and nothing it plans is built. It was reviewed once the same day, "Not yet" ([the review](reviews/part-1-spec-review.md)); this text answers every finding, the review's Disposition says how, and the review's Round 2 re-read it and ends "Fit to build"; the four write-ins of that round are in this text. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `e47f0f02`, which is spec 5's branch with its parts 2 to 12 and 17 built, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It writes out spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "Programs run inside vfs", as fourteen parts: this plan and thirteen specs, each a file of this directory written to [the template](../templates/spec.md). Its model is [spec 5's plan](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md). It fixes the cut, the words every part uses, the order, what each part owns and where two parts meet; it leaves every part's own decisions to that part. A line marked READ was read in the named file; a line marked EXECUTED was run, and [the probe](probes/part-1/part_1_what_a_run_costs_and_when_a_write_reaches_the_provider.py) that ran it is beside [its output](probes/part-1/part_1_what_a_run_costs_and_when_a_write_reaches_the_provider.txt); a line that names a review probe was run by the review, under `probes/part-1/review_*`.

The parts are written from four earlier sources, each read as evidence of intent and never of the present code:

- [The Python guest over wasi-python](../2026-11-25-the-python-guest-runs-over-wasi-python-as-the-caller/spec.md), [the JavaScript guest](../2026-11-25-the-javascript-guest-runs-over-the-same-door-as-the-python-guest/spec.md) and [the generic WebAssembly host](../2026-11-25-a-generic-wasm-host-runs-stored-programs-with-the-callers-verbs/spec.md), each written for wasi-python, which wasiverse replaced by ruling 73.
- [Spec 5's part 19](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-every-caller-may-run-them.md), whose decisions 18 to 21 state what spec 6 must hold.
- wasiverse's record of what an embedder needs, `context/research/2026-12-16-what-a-shell-embedder-needs-in-the-code.md`, and its specifications 222 to 226.

## The outcome wanted

An agent does numeric and tabular work inside the gate, over its own files, with no second place to run code.

```
$ cd /work
$ cat report.py
import pandas as pd
from helpers import clean
print(clean(pd.read_csv("sales.csv")).groupby("region")["total"].sum())
$ python3 report.py
region
east    1200
west     950
$ echo '{"a": 41}' | jq '.a + 1'
42
$ ./summarise.mjs data.json        # first line: #!/usr/bin/env node
3 records, total 42
$ ./resize.wasm in.png out.png     # a stored WebAssembly module with the executable bit
$ ls /bin | grep -c .              # 48 shell entries and 31 wasiverse words, every program installed
79
$ cat /bin/jq                       # jq's manual, as wasiverse ships it
```

The same from Python is `await fs.exec("/bin/python3", ["report.py"], cwd="/work", authority=alice)`.

- **Every file call is a verb call as the caller.** `pd.read_csv("sales.csv")` is one `read` of `/work/sales.csv` judged as `alice`, with its policy step and its row of the call log. A file `alice` cannot list is not there for the program. A write is refused if the file changed since the program read it.
- **Every run is bounded by the line's budgets.** Work done, time, memory, output, file calls and standard input each have a ceiling, and each ceiling that is reached ends the run with its own status.
- **One stored file imports the file beside it**, in Python (`from helpers import clean`) and in JavaScript, Perl and jq by each language's own rule.
- **Every wasiverse word is in `/bin`** with the manual wasiverse ships for it, where its files are installed, and a line types it as it types `grep`.
- **A program may call a verb directly**, such as `search`, through the door, and a program that needs an approval is stopped, asked about and continues.

## Terms

These words have one meaning in this plan and in every part. A part that needs another word defines it in its own Terms.

- **wasiverse**: the project outside this repository that runs WebAssembly programs (ruling 73). Its Python package is `wasiverse`; its catalogue is `crates/wasiverse-manifest/artifacts.toml`.
- **A program**: what wasiverse runs. It is one of the nine programs of wasiverse's catalogue (`python`, `js`, `perl`, `jq`, `awk`, `utils`, `sqlite3`, `rg`, `sed`), or a stored module. The shell's own commands are never called programs here, though the code names them `library_programs` and `PROGRAMS`; they are shell words.
- **A wasiverse word**: the name or an alias of a program in wasiverse's catalogue, 31 in all: 9 names and 22 aliases (READ, `artifacts.toml`). This is spec 5 part 19's term, unchanged.
- **A shell word, a shipped entry, a host's tool**: spec 5 part 19's terms, unchanged. A shipped entry is a shell word or a wasiverse word in `/bin`.
- **A stored module**: a file in a storage whose first bytes are the WebAssembly magic, the media type `application/wasm` (`src/vfs/models/media.py:64`, sniffed at `:105`).
- **A run**: one call of wasiverse for one call of `exec`. It starts one instance of one program and ends in one `Completed`.
- **The provider**: the object vfs hands wasiverse as the file system of a run. It answers each file call by a verb of the kernel, or of a session's guard, as the caller.
- **A file call**: one call wasiverse makes on the provider for the program: a `stat`, a listing, a read, a write, a `mkdir`, a removal or a rename.
- **The door**: wasiverse's Host Door, the one import through which a program calls a host function by name (`tools=` and `wasiverse.tools`; READ, `docs/wasiverse/security.md:10`). Three programs declare it: `python`, `js` and `perl` (`has_host_door`, `artifacts.toml:13`, `:61`, `:90`). In this work its functions are vfs verbs called as the caller.
- **The store**: the directories on the host machine where wasiverse keeps a program's files and their compiled form. `wasiverse.download` fills it, outside any verb call.
- **Installed**: a wasiverse word whose program's files are in the store, by wasiverse specification 224's decision 2.
- **The line's budgets**: the budgets a file system's `cli` runs a line under, `ShellBudgets` (`src/vfs/shell/budgets.py:62-81`), with the ceilings of a running line where one is running (`ActiveLineBudget`, `src/vfs/shell/host.py:229-235`).

## The one idea: a program is a process whose only system calls are verbs as its caller

A program has no rights of its own and no file system of its own. Everything it touches arrives at vfs as a verb, judged as the caller of `exec`, as a line's commands are.

| What the program does | What wasiverse calls | What vfs does |
|---|---|---|
| opens and reads a file | the provider's read | one `read` as the caller |
| asks whether a path exists | the provider's `stat` | one `stat` as the caller |
| lists a directory | the provider's listing | one listing as the caller |
| writes a file and closes it | the provider's write | one `write` as the caller, guarded by the version the run read |
| calls `search` through the door | a door function | one `search` as the caller |
| prints and exits | nothing | the `Run` of the `exec`: its two streams and its status |
| runs past a budget | wasiverse's own limit, or vfs's | the run ends with that budget's status |

Who runs what, extending spec 5's table:

| The path `exec` is given | What runs it | Whose authority the program has |
|---|---|---|
| `/bin/<wasiverse word>` | the kernel's catalogue, by one run of that program | the caller's, and nothing more |
| a stored file with the bit whose `#!` line names a wasiverse word | the kernel, by one run of that word with the file's path | the caller's |
| a stored module with the bit | the kernel, by one run of the module | the caller's |

A program lends its caller nothing, as a shell word lends nothing. So every caller may run a wasiverse word, by spec 5 part 19's decision 8.

## Rulings in force

| Ruling | What it says | The part that carries it |
|---|---|---|
| 73 (2026-12-06) | wasiverse is a core dependency of vfs. | 2 |
| 2026-12-15, spec 5 part 19 decision 1 | Every shell word and every wasiverse word is in `/bin` with no call of a host. | 6 and 7 |
| 2026-12-15, decision 2 | A wasiverse program's manual is a text wasiverse ships for each command word. | 7 |
| 2026-12-15, decision 3 | `sed` and `jq` come from wasiverse. | 8 |
| 2026-12-16 | Standard input is handed to a program as whole bytes, gathered before the run, up to a bound; it is not streamed. | 5 for the bound, 6 for the hand-over |
| 2026-12-16 | A stored file imports the file beside it: in Python by a switch (wasiverse 223), in JavaScript, Perl and jq by each language's own rules (wasiverse 226). | 9 for Python, 11 for JavaScript; Perl and jq need no vfs decision beyond part 6 |

Spec 5 part 19's decisions 18 to 21 bind this work as rulings do. A wasiverse word is listed by the part that runs it and not before (18). It is listed where its files are in the store, and no verb call fetches a file (19). Its manual is one text per word, pinned in wasiverse's release (20). `sed` is the shell's until wasiverse's is run, and is removed from the library by the part that lists wasiverse's; no commit leaves a line without `sed` (21).

Two rulings are still open and are taken as sides under "Choices to confirm": whether part 12 is in 0.1.0, and how 0.1.0 depends on wasiverse.

## What the tree holds today

READ on `claude/dreamy-clarke-8bngqn` at `e47f0f02`. Spec 5's parts 2 to 12 and 17 are built on it (its `git log`); parts 13 to 16, 18 and 19 are not.

- **`exec` routes by path in one function.** `_exec_core` (`src/vfs/base.py:3702-3843`) gates the arguments, resolves `cwd`, and then: a path beneath `/bin` or `/mcp` goes to the catalogue (`:3737-3821`, `answer_bin_exec` at `:3809`); a mount that serves `read` and does not declare or mask `exec` goes to the stored-file arm (`:3822-3839`); anything else is routed to the storage (`:3841`). The verb `exec` (`:3463`) and the line's entry `exec_streams` (`:3625`) both end in it; `exec_streams` is logged as `exec` by `@logged_as("exec")` (`src/vfs/call_log.py:732`) and named in `LINE_METHODS` (`src/vfs/ops.py:326`).
- **The catalogue serves a host's tools alone.** `answer_bin_exec` (`src/vfs/catalogue.py:703`) answers `not_found` for a name not in `catalogue.entries` (`:728`). No shipped kind of entry exists in `src/`: spec 5 part 19 is not built.
- **The stored-file arm.** `_exec_script_streams` (`src/vfs/base.py:3845-3886`) refuses the system actor (`line_refusal`, `:3861`), refuses `arguments=` (`:3865`), refuses a depth of `exec` at `hop_budget` (`:3868`; 16 by default, `src/vfs/base.py:575`), asks the policies through `_admit` (`:3872`), adds one to the depth with `exec_depth()` (`:3875`), and calls `run_stored_script_streams` (`src/vfs/shell/host.py:409`).
- **A stored module and a foreign `#!` answer 126 today.** The size is checked before the kind (`_check_bit_and_size`, `src/vfs/shell/scripts.py:122-130`) against `source_bytes`, 1 MiB by default (`crates/vfs-shell/src/syntax/mod.rs:109`), so a module over 1 MiB answers 137. A body holding a NUL byte answers `wrong_kind`, 126, "cannot execute binary file" (`scripts.py:182-187`). A `#!` line naming anything but `bash` or `sh` answers "bad interpreter", 126 (`scripts.py:209-247`). These are spec 5 part 8's decisions 11 to 13.
- **The shell's `Execute` request.** `ExecRunner` (`src/vfs/shell/host_components.py:400`) starts one `exec_streams` call for a command a line found on `PATH`. It gathers directly connected input only where `exec_takes_input` answers true (`:443-452`), and that answers true for every path outside `/bin` and `/mcp` (`src/vfs/base.py:3583-3622`). Gathered input is bounded by `DEFAULT_STDIN_BYTES`, 16 MiB (`host_components.py:50`, applied at `:464-470`).
- **A line's budgets and deadline.** `ShellBudgets` holds sixteen budgets (`src/vfs/shell/budgets.py:62-81`). Its defaults: `verb_calls` 10,000, `output_bytes` 16 MiB and `memory_bytes` 64 MiB (`crates/vfs-shell/src/machine/mod.rs:70-81`); `fuel` 20,000,000,000 and `module_memory_bytes` 256 MiB, which bound the shell's own WebAssembly machine (`crates/vfs-core/src/shell_binding.rs:35-39`); `deadline_ms` 30,000 and `lines` four for each core (`budgets.py:28`, `:33`; `src/vfs/offload.py:112`). A running line binds its ceilings, its fuel and its deadline in the context variable `_LINE_CEILINGS` (`host.py:241-247`), and a script run inside it takes the lower of each and the sooner deadline (`host.py:541-547`).
- **A session gives its authority and its guard.** `AsyncSession` keeps its authority (`src/vfs/session.py:135-144`), and its `exec` (`:733-752`) calls `_session_exec` (`src/vfs/base.py:3558-3581`), which hands the session's guard to the stored-file arm.
- **The policy step and the row.** The stored-file arm is one `ExecStep` (`src/vfs/steps.py:700`), judged by `_admit` (`src/vfs/base.py:4053`). A policy answers allow or deny and nothing else (`Decision`, `src/vfs/decisions.py:37-50`); a policy that asks is spec 3's second half. A verb a script calls is a row whose parent is the `exec` row (spec 5 part 8 decision 21).
- **The write guard is built.** `write` takes `if_vid`, `if_vids` and `if_absent` (`src/vfs/base.py:2076-2089`).
- **The shell knows the wasiverse words only as misses.** The library's programs are 38 names (`crates/vfs-shell/src/programs/mod.rs:159-170`). Of the 31 wasiverse words only `sed` is among them. The hint table answers `awk` (`src/vfs/shell/unavailable.py:26`), `ln` (`:34`), the other small words, `python3` (`:106`) and `perl` (`:108`), each with "command not found" and a hint.
- **vfs does not depend on wasiverse.** `pyproject.toml:35-43` lists no `wasiverse`, and the vfs environment cannot import it. vfs's extension already links wasmtime 51.0.1 for the shell's machine (`crates/vfs-core/Cargo.toml:24`); wasiverse links wasmtime 51.0 (its `Cargo.toml:26`).

## What wasiverse holds today, and what it does not

### Built on `wasiverse-build` at `b79f2eb`

READ in `tests_wasiverse/public_api.txt` and `python/wasiverse/_types.py`, or EXECUTED where marked. None of it is released: no wasiverse is on the package index.

- **`run` and `run_async`** run a catalogue program by `program=`, with `argv`, `env`, `stdin` as bytes, `mounts`, the Host Door (`tools=`, `gate=`), and the limits `fuel`, `deadline_s`, `memory_bytes`, `output_bytes`, `max_file_calls`, `max_open_files`, `max_tool_calls`. Defaults: 60 s, 1 GiB of memory, 16 MiB of output, 10,000 file calls, 1,000 door calls (`public_api.txt`, "defaults"). `run_wasm` runs a module, synchronously only.
- **A provider may be async under `run_async`**, mounted at `/`, read-only or writable; the word typed is the program's `argv[0]`, so `python3` and `node` dispatch; a cancel raises `CancelledError` and leaves nothing running (EXECUTED by wasiverse's record, its section 5).
- **Two provider shapes.** A path provider answers `stat`, `list` and `read(path)` with a whole body, and a writable one adds `write(path, data)`, `mkdir`, `remove`, `rmdir`, `rename` (`_types.py:121-136`). A handle provider answers `open`, `read_at(handle, offset, max_bytes)`, `write`, `close(handle, commit=)` and paging of a directory (`_types.py:139-170`).
- **`Completed`** carries `exit_code`, `stdout`, `stderr`, `trapped`, `fuel_used`, `truncated`, `files` (calls counted, faults, refused writes) and `tools`.
- **EXECUTED by this plan's probe**, on the built wheel:
  - The 118,592,564-byte Python module is loaded once in a process: `stats()["loaded"]` stayed 1 across eight runs, and `compiled` stayed 0, since a compiled form was already in the store's cache. The second and later runs of `print(n)` took about 0.06 s of wall time and the first 0.23 s from a warm disk. These clock readings are research and bind no test.
  - A provider is handed paths relative to its mount point: mounted at `/w`, it is asked for `/d.csv` when the program opens `/w/d.csv`.
  - `pd.read_csv` of a stored file made one provider read and no `stat`.
  - A provider that raises `FileNotFoundError` with no errno reaches the program as errno 29, an I/O error. wasiverse's record shows that one raised with `errno.ENOENT` reaches it as 44.
  - wasiverse's `deadline_s` bounds the program's own work and not a file call in flight. EXECUTED by the review's probe `review_whether_a_runs_deadline_bounds_a_slow_provider_call`: with `deadline_s=1` and a provider read of 3 s, the run ended at 3.37 s, "trapped deadline", after the read finished; with an outer `asyncio.wait_for` of 1.5 s it ended at 1.50 s and the read was cancelled in flight.
  - `open(path, "w")` then a write and a close reached the path provider as two writes, the first of 0 bytes and the second of the whole body. Both reached it during the run, and neither was taken back when the program then exited 3 or trapped out of fuel. `docs/wasiverse/security.md:20` says writable virtual mounts buffer changes until a clean exit; that did not hold for the path provider in this run.

### Specified, reviewed and not built: wasiverse's specifications 222 to 226

Each was reviewed twice in wasiverse and says it lands (READ, each one's status line). vfs relies on the decisions below. Each vfs part that rests on one quotes the decisions it relies on in its Builds on, as the template requires.

| wasiverse spec | Decisions relied on, in short | The vfs part | If the build changes the shape |
|---|---|---|---|
| 222, a call names its working directory | 1: one keyword `cwd`, an absolute guest path, `None` does nothing. 3: a `cwd` nothing serves is `ValueError` before any file call; `/` is always accepted. 5: a `PWD` key in `env=` is `ValueError`. 6: a directory that cannot be entered ends the run with one line on standard error and status 125. 7: entering costs one `stat`, counted against `max_file_calls`. 14: a provider never learns the directory; every path it receives is absolute. | 6, and 9, 10, 11 through it | Part 6 cannot be built: without `cwd`, a relative name in any program resolves against `/` (wasiverse's record, section 1, EXECUTED). A different spelling changes part 6's one call site and nothing else. |
| 223, a Python program imports the files beside it | 1: one switch `local_imports`, off by default. 2: the folder is the script's, or the working directory for `-c`, `-m` and standard input. 3: `/` is never added. 5: the folder comes last on the path. 7: with the switch on, stored code is loaded from source only. 9: the host's flag is refused as the first word of a caller's `argv`. 11: an import missing from the runtime costs one `stat` of the folder. 13: only the Python program takes it. | 9 | Part 9 loses the import of a sibling file, which the promise names; its numpy and pandas half stands, since that is built. |
| 224, the catalogue and a manual for every name | 1: `catalog()` returns `Program` values with `name`, `aliases`, `exec_model`, `has_host_door` and `installed`. 2: `installed` means a default run finds its files, checked by presence alone, with no hash, no network and no compile. 3: the catalogue is parsed once in a process. 4: `manual(name)` returns a `str`, and an unknown name is `ValueError`. 5: 31 names, 27 texts. 8: each manual is pinned by digest in the release. 9: seven sections, at most 8,192 bytes. 12: a manual names no embedder. | 2, 7, 8 | Part 7 lists no word until a manual ships (spec 5 part 19 decision 20). Part 2 reads presence another way and states it. |
| 225, a stored module runs async | 1: `run_wasm_async`, `run_wasm`'s arguments with `executor`. 3: providers may be async. 4: reading and compiling the module run on the executor. 5: a cancel during the compile waits for it and leaves nothing. 6: a sync call refuses an async provider. 8: compiled modules are cached in memory by bytes and engine class, shared by both entries. | 12 | Part 12 waits; nothing else in this work waits on part 12. |
| 226, every interpreter loads the files beside its program | 1: each language's own rule, and no search path wasiverse adds. 2: in JavaScript a relative name resolves from the importing file. 3: a bare name is refused with no file call. 4: a name matching two files is refused. 5: an imported `.json` is parsed, never compiled. 7 and 8: Perl by its own forms, and never a `.pmc`. 9: jq by the `search` key and `-L`. 11: `PERL5LIB`, `PERLLIB`, `PERL5OPT` and `HOME` can name code. | 11; 6 for decision 11 | Part 11's import of a sibling waits; its decision 2 was READ in wasiverse and never run, since the JavaScript program has not been built (its criterion 1 is the first run). |

### Not in wasiverse at all

- A JavaScript program built in this environment: its build needs `sqlite.org`, which is not reachable here. Everything said of JavaScript is READ.
- A store directory for each call: catalogue programs are found through one location for the process (wasiverse's record, section 7).
- A bound on compiling a stored module (wasiverse's record, section 7; 225's scope).
- A way to suspend a run and resume it in another process, other than a Python `Session`'s checkpoint. Part 14 decides what it uses.

## The fourteen parts

| Part | What is true when it is done | Written from |
|---|---|---|
| 1 | This plan. | the ten specs; spec 5's plan; wasiverse's record |
| [2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md) | vfs depends on wasiverse. A program's files are found in a local store, and no verb call downloads anything. | ruling 73; spec 5 part 19 decision 19; wasiverse 224 |
| [3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) | A program reads the caller's files. Each open, read, stat and listing is a verb call judged as the caller. | the Python guest's decisions 4 to 7 and 11; built wasiverse |
| [4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md) | A program writes the caller's files. A write is refused if the file changed since the program read it. | the Python guest's decision 7; built wasiverse; this plan's probe |
| [5](part-5-a-run-is-bounded-by-the-lines-budgets.md) | A run is bounded by the line's budgets: work done, time, memory, output, file calls, and 16 MiB of standard input. | the generic host's budgets; spec 5 part 8 decision 20; built wasiverse |
| [6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md) | `exec` of a wasiverse word runs it for any caller, with its words, input, directory and exit status. A line can type the word. | spec 5 part 19 decisions 8, 14 and 18; spec 5 part 9; wasiverse 222 |
| [7](part-7-every-wasiverse-word-is-listed-in-bin-with-its-manual.md) | Every wasiverse word is listed in `/bin` with its manual. `ls`, `cat`, `--help` and `search` all find it. | spec 5 part 19 decisions 6, 7, 18 to 20 and 22; wasiverse 224 |
| [8](part-8-each-name-has-one-home-and-sed-leaves-the-shell.md) | Each name has one home. `sed` leaves the shell, and `jq`, `awk`, `rg` and the sixteen small words are settled name by name. | spec 5 part 19 decision 21; the `jq` spec of 2026-12-06, retired; wasiverse 224 |
| [9](part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md) | `python3` runs a script with numpy and pandas, and one stored file imports another. | the Python guest; wasiverse 222 and 223 |
| [10](part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md) | A script whose first line names `python3`, `node`, `perl` or `awk` runs by that word. | spec 5 part 8 decisions 12 and 13; wasiverse 222 |
| [11](part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md) | `node` runs a JavaScript program, and one stored file imports another. | the JavaScript guest; wasiverse 222 and 226 |
| [12](part-12-exec-of-a-stored-webassembly-module-runs-it.md) | `exec` of a stored WebAssembly module runs it. | the generic host; spec 5 part 8 decisions 11 and 12; wasiverse 225 |
| [13](part-13-a-program-calls-a-verb-directly-through-the-door.md) | A program calls a verb directly, such as `search`, without going through a file. | the Python guest's decision 8; spec 5 part 7; built wasiverse |
| [14](part-14-a-program-that-needs-an-approval-is-stopped-asked-about-and-continues.md) | A program that needs an approval is stopped, asked about, and continues. | the ten specs, spec 3's fold of "a guest that asks"; built wasiverse |

Parts 2 to 7, 9 and 11 are the core: the 0.1.0 promise is false without any of them. Parts 8, 10, 12, 13 and 14 are the full size.

## The order, and what waits on what

### Inside this work

- **Part 2 is first.** Every other part runs a program, and none can until vfs imports wasiverse, knows what is installed, and the suite has a store to test against.
- **Part 3 follows 2.** Part 4 follows 3, since the write half belongs to the provider part 3 makes.
- **Part 5 follows 3.** It sets the limits and the deadline of a run and how a file call is counted, and part 3's provider charges what part 5 names. Part 5 can be written beside part 4.
- **Part 6 follows 3, 4 and 5.** It is the first part a caller can see: the first `exec` of a word. It serves the 30 wasiverse words whose names the shell does not hold; `sed`, the one name both hold (EXECUTED by the review's probe: of the 31 words only `sed` is in `library_programs()`), stays the shell's until part 8.
- **Part 7 follows 6, and both reach `dev` together.** Part 6 makes `stat` and `exec` of a word's path answer, which is all a line's lookup needs (spec 5 part 9 decision 6); part 7 makes every other face answer, for the same 30 names. A commit on the work branch between them answers `stat /bin/jq` and leaves `jq` out of `ls /bin`; no such commit reaches `dev`.
- **Part 8 follows 7.** It moves `sed` to wasiverse and removes the library's `sed` in one commit, so no commit gives `/bin/sed` two homes and no line is without `sed` (spec 5 part 19 decision 21).
- **Parts 9 and 11 follow 6.** They do not depend on each other or on 7.
- **Part 10 follows 6**, and runs a script by each of the four words once parts 9 and 11 hold `python3` and `node`.
- **Part 12 follows 3, 4, 5 and 6.** It runs no catalogue program, but it reads part 6's conversion of a `Completed` to a `Run` and its rule for the environment and the directory.
- **Part 13 follows 6.** Part 14 follows 13.

### On spec 5

- **Built on the branch and relied on**: part 2 (the root's names and the media type), part 4 (the catalogue), part 5 (the selection of `exec` for a path the kernel serves), part 7 (verbs carried as the caller, the model for the door), part 8 (the stored-file arm and its kind table), part 9 (`Lookup`, `Execute`, the 16 MiB bound) and part 10 (`exec` listed at `/mcp/verbs`).
- **Not built and waited on**: part 19, whose shipped kind of entry parts 6 and 7 add a second kind to. Part 6 cannot be built before it. Part 15, `search` over manuals, is waited on by part 7's `search` alone; whichever lands second ranks what the catalogue holds then, as part 19's decision 22 says, and pins it in its test.

### On spec 3

- Part 14 waits on spec 3's second half: a policy that asks, the stored job and its resume. Nothing else in this work waits on spec 3. The ten specs place "a guest that asks from inside a run" in spec 6 so that spec 3 waits on nothing of wasiverse.

### On wasiverse

- **A release on the package index holding 222 and 224** is waited on by the build of parts 2 and 6, and so by every part after them. Part 7 also needs 224.
- **223** is waited on by part 9's sibling import. **225** by part 12. **226**, and a first build of the JavaScript program, by part 11.
- **Parts 3, 4, 5 and 13 rest on what wasiverse has built today.** Every part is specified now, quoting the decisions it relies on, and is built once vfs can install a release (choice 2).

## What each part owns

A name is made by one part and read by the others. The package `src/vfs/programs/` is new. Each module is made by one part; a later part adds to it only where this table says so (parts 4, 9, 11, 12, 13 and 14), and never changes what the making part decided.

| Part | Names it makes | What it changes that exists |
|---|---|---|
| 2 | `wasiverse` as a core dependency in `pyproject.toml`, at the pin choice 2 takes; `src/vfs/programs/store.py`: what is installed, read once when a file system is made, and how the host names the store; the answer, with its kind and status, to a word read as installed whose files are gone at its run; the step that loads a program before its first run, if it decides one; **the test store**: the marker and the `tests/conftest.py` hook that deselect a test whose program's files are absent (no test is skipped by hand), the CI step that fills and caches the store for the Tests job, the unit tier covers `src/vfs/programs/` with no Python set: the provider's two halves and `limits.py` are tested by direct calls with no program, and the smallest programs run end to end are `utils` and `jq` for reads and `awk` for a write; a test that needs `perl` or `python` is marked so the hook deselects it where those files are absent, and the gate's machine holds every program's files, and what `scripts/ci.sh` asks of the machine it runs on | the wheel's budget check, `tests/conftest.py`, the Tests workflow and the docs' install page; the extension's wasmtime is left as it is |
| 3 | `src/vfs/programs/provider.py`: the provider, its read half (`stat`, listing, read), the mount it is given, the table from a vfs error kind to an errno, and the protocol, path or handle, that both halves use | nothing of the kernel: the provider calls the public verbs through the router it is handed, the kernel or a session's guard |
| 4 | the provider's write half (write, `mkdir`, removal, rename); the record of the version each path was read at in a run; the rule for the write of 0 bytes that `open(path, "w")` sends first; the write rows of part 3's errno table; what a read by the run of a path the run itself changed answers | one additive change outside `src/vfs/programs/`: the keywords `if_vid` and `if_dest_vid`, default `None`, on the session guard's `write`, `delete`, `move` and `copy` (`src/vfs/session_guard.py`) and the guard's signature drift test in `tests/test_params.py`, so that a write through a session carries the version the run read; nothing else |
| 5 | `src/vfs/programs/limits.py`: each wasiverse limit as a figure drawn from the line's budgets; the count of runs alive at once and the memory budget, with their product; the table from each end of a run (a trap, a limit, a deadline, a cancel) to a kind and a status; the one count a file call draws on; the bound on input, `DEFAULT_STDIN_BYTES` gathered by a line (`src/vfs/shell/host_components.py:50`) and the same for `stdin=` handed to `exec` directly; **vfs's own deadline over a run**: one outer deadline around the call of wasiverse, at the line's deadline or the sooner inside a line, since wasiverse's `deadline_s` does not bound a file call in flight; whether a file call in flight at the deadline is let finish, shielded, or cancelled; which verbs a provider calls are cancel-safe; and a test that counts the rows a run ended at its deadline leaves | nothing outside `src/vfs/programs/` |
| 6 | the wasiverse kind of shipped entry in the catalogue, for each word whose name the shell does not hold; `stat` and `exec` of `/bin/<word>`; whether connected input is gathered for a word; the name check of `add_tool`, which refuses each name it serves; `src/vfs/programs/words.py`, the one call site of `run_async` and the table of per-program keywords it reads, empty for every program until a part adds a row; what environment, directory and words a run is handed; how a `Completed` becomes a `Run`; **the closure of a run**: no `Grant` of a host directory, no `host=`, no `gate=` and no `tools=` but part 13's, nothing of the host process's environment, and a test that counts the keywords of the one call; **the system actor**: whether it is refused, as `line_refusal` refuses it (`src/vfs/shell/host.py:454-455`, `src/vfs/base.py:3861`), or run with its rights stated | `answer_bin_exec`'s selection (`src/vfs/catalogue.py:703`) and `answer_bin_takes_stdin` (`:667-700`), which answers false today for any name outside `catalogue.entries`; spec 5 part 19's shipped kind, which gains a second kind; `src/vfs/shell/unavailable.py`, which each name it serves leaves, as that file's docstring asks |
| 7 | every face of a wasiverse word but `stat` and `exec`: its row in `ls`, `tree`, a scoped `glob` and `grep`; `read` as the manual `wasiverse.manual` returns; `--help` as the first word; `which`, `type -a` and `type -P` | the catalogue's listing and read paths; spec 5 part 15's answerers, which gain the manuals |
| 8 | the table of the 31 names, each with its home and its reason, which answers for those names the ten specs' choice for spec 8 of whether a program is a builtin or comes from wasiverse; the list of differences between the library's `sed` and wasiverse's | the shell crate's `sed`, removed in the commit that serves wasiverse's at `/bin/sed`; the name check of `add_tool`, where `sed` moves from the shell's names to wasiverse's; the shell's case corpus for `sed` |
| 9 | the row of part 6's table for `python`: `local_imports`, the starting image, and what `-c`, `-m` and standard input do | part 6's table, and one row of part 6 decision 9's refusals, for the runner's host flags in a caller's words |
| 10 | the reading of a `#!` line that names a wasiverse word, and how such a script is run | spec 5 part 8's decision 12, row 3, and decision 13; `_check_shebang` (`src/vfs/shell/scripts.py:209`); part 6 decision 6's closure, as a method; spec 5 part 8 decisions 1, 20 and 26 for a word script; `run_stored_script_streams`' answer |
| 11 | the row of part 6's table for `js`, which may be empty, and what `node`, `bun` and `qjs` each run | part 6's table alone |
| 12 | the kernel's arm for a stored module: the one call site of `run_wasm_async`, the bound on a module's size, and the order of the checks | spec 5 part 8's decisions 8, 11 and 12, last row, and 1 and 20 for a module; `SCRIPT_TEXT_COLUMNS`, `read_stored_script`, `_check_bit_and_size` and `_check_bytes_row` (`src/vfs/shell/scripts.py`); `ShellBudgets` and `HOST_BUDGETS` (`src/vfs/shell/budgets.py`); `run_stored_script_streams`' answer; part 5 decisions 18 and 23 at its call site; part 6's conversion of an end, as `streams_of` in `words.py`; the kernel's `_module_salt` (`src/vfs/base.py`) |
| 13 | `src/vfs/programs/door.py`: the set of verbs a program may call through the door, each as a wasiverse tool called as the caller, and what each answers | part 6's `run_word` (decision 10: `Door` made beside `CallerFiles`, and `_DOOR` set in the run's coroutine), its one call (decision 11: `**door_keywords(...)`), its decision 20 (the door's faults counted in the one warning) and its test `test_the_one_call_is_closed` (for a run without the ask); part 5's `RunBudget.keywords` and its `tool_calls` row |
| 14 | `src/vfs/programs/stops.py`: the run job's kind, `RunningRun`, the place and the approved places; what a door call or a file call that a policy asks about does to a run, and how the run continues | part 3's provider (the branch that reads an interrupted answer and sets `Stop.asked`, three rows of `ERRNO_OF`); part 4's write half (it sets the running run's `changed`); part 5's `Stop.asked`, its row of `ENDS`, and `charge`'s `ECANCELED` after a stop; part 6's `run_word` (the running run set around a run, the interrupted `Run`); part 13's `Door._call` (the same branch, and the answer after a stop); `_admit`'s branch for an approved place; `decisions.outside` and its call in `_exec_core` where the job spec's third landing does not carry them; the job spec's decisions 8, 20, 22, 37 and 40 once built, by the amendments part 14 names |

### Where two parts meet

- **Part 3 and part 4: reads and writes.** Part 3 makes the provider and chooses its protocol; part 4 adds the write half to that object and decides nothing about a read of a path the run did not change. For a path the run itself changed, part 4 decides what a read answers, and names each decision of part 3 it amends by number, as an amendment. A write through a session is guarded by the version the run read, passed to the session guard, and never by the session's stamp alone, since any other call of the session moves the stamp (EXECUTED by the review of part 4, `probes/part-4/review_whether_a_program_can_lose_an_update_through_the_guard_and_the_record`). The choice part 3 makes must let part 4 keep the version a path was read at from the read to the write, and must not make the probe's write of 0 bytes a version of its own. The errno table is one table: part 3 makes it with the read rows, part 4 adds the write rows.
- **Part 5 and parts 3, 4 and 6: who charges and who answers.** Part 5 owns every figure and every status: how many file calls a run may make, what one draws on, the run's deadline, and what a caller is answered when any budget or the deadline runs out. Parts 3 and 4 charge each file call to the count part 5 names and refuse the call that would pass it with the errno part 5's table names. Part 6 hands the limits part 5 computes to its one call site and reads the end of a run through part 5's table. No other part names a budget's figure. Part 5 makes the outer deadline as one function of `limits.py` that takes the awaitable of a run and returns its end; part 6 wraps its call of `run_async` in it and part 12 its call of `run_wasm_async`, and neither decides a figure or a status of the deadline. Part 5's test drives that function over a run started directly with part 3's and part 4's provider, since no `exec` of a word exists before part 6. A run never runs on the file system's event loop: part 6's call site runs each run on a thread of a pool of its own, `vfs-programs`, inside an event loop of that thread, and wraps the provider so that each of its calls runs on the file system's loop ([part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md), decision 21, names the rule and its evidence). Parts 3 and 4 write the provider as plain coroutines of the file system's loop and test it there; part 5 gives the pool's width, the count of runs alive at once, and its deadline function cancels a run across the two loops.
- **Part 6 and part 7: running against listing.** Spec 5 part 19's decision 18 says a word is listed by the part that runs it and not before. Part 6 runs a word and answers `stat` of its path; part 7 answers every other face. The two reach `dev` together, so no commit of `dev` runs a word it does not list, or lists one it cannot run. Part 6 hands every word to the program as it is, `--help` included; part 7 decides whether `--help` as the first word prints wasiverse's manual instead.
- **Parts 6 and 7 against part 8: one home for each name.** Parts 6 and 7 serve, by one rule, every installed wasiverse word whose name the shell does not hold. Part 8 settles each name both hold, which is `sed` alone today, and moves it in one commit. For every other name, part 8's table records its home and what it does in vfs as wasiverse ships it (`ln`, where vfs keeps no links, `src/vfs/shell/unavailable.py:34`; `less`, a pager; `yes`, which never ends, ended by the run's budgets); it takes no served word out of `/bin`. Spec 8 decides only names wasiverse does not ship.
- **Part 6 and parts 9 and 11: general against particular.** Part 6 decides everything every word shares: the entry, the words, `argv[0]`, the environment, the directory, standard input, the status and the `Run`. Parts 9 and 11 each add one row to part 6's table of per-program keywords and decide what their program does with a script, a module beside it and its own flags. Neither changes part 6's call site.
- **Part 10 and spec 5 part 8.** Part 8's decision 12 answers 126 for a `#!` that names anything but the shell, and its decision 13 fixes the shape that names the shell. Part 10 amends both for a line that names an installed wasiverse word, and keeps every check part 8 makes before the kind: the system's refusal, the policies, the read, the bit and the size.
- **Part 12 and spec 5 part 8.** Part 8 answers a module 126 by its decision 12 and checks the size before the kind by its decision 11, so a module over 1 MiB answers 137. Part 12 reads the kind first for a module and bounds a module by a budget of its own; `source_bytes` stays the bound of a text.
- **Parts 13 and 14, spec 5 part 7 and spec 3.** Spec 5 part 7's context hands a host's tool the verbs as the caller, and those calls are host code, filed and not guarded through a session. A door call is the program's, and is held as a program's file calls are (choice 6). Part 13 decides whether it reuses part 7's projection of the verbs. Part 14 is the "guest that asks" of spec 3's fold: it decides how the run is stopped and continued, and spec 3 decides how a step is asked and answered.

## Cost at the reference deployment

The multiplier is the verb call: about 150,000 a day, about 20 a second at peak. A run of a program is one verb call, `exec`, and each of its file calls and door calls is one more, each with a policy step and a call-log row. No public figure gives the share of verb calls that are runs, so the figures below rest on two *assumptions*: one verb call in a hundred is a run of a word other than `sed`, and a run makes 50 file calls, the top of the 9 to 51 that a Python start measures (wasiverse's probe `p2`; 223 decision 11).

| What | Arithmetic | Figure |
|---|---|---|
| Runs | 150,000 × 1% | 1,500 a day; 0.2 a second at peak |
| File calls added | 1,500 × 50 | 75,000 verb calls, policy steps and rows a day, half again the day's 150,000 |
| File calls at peak | 0.2 × 50 | 10 a second beside the 20 of every other caller |
| `sed` runs, part 8 | 150,000 × 0.65, at most: a measured log's count of `sed` a line, were every verb call a line | 97,500 a day; 13 a second at peak; about 6 file calls each for a 4 KB file, 78 a second at peak beside the 10 of other runs |
| Memory, worst case | 4 places of `lines` a core (`src/vfs/shell/budgets.py:28`) × 16 cores, an *assumption* × 1 GiB, wasiverse's default | 64 GiB, if every place holds a run at its ceiling |

The second row is why a run's start is counted and pinned. The `sed` row, added on 2026-12-17 from [part 8](part-8-each-name-has-one-home-and-sed-leaves-the-shell.md)'s measurement, is an upper bound on one word and is 65 times the Runs row: once `sed` leaves the shell each `sed` is a run, and part 8 prices it. The last row is why part 5 states its count and its memory budget as a product. Every part states its own cost against these rules, and a part that breaks one is not fit to build.

- **A program's files are loaded once in a process, never once a call.** The Python module is 118,592,564 bytes (`artifacts.toml:24`). EXECUTED: it was loaded once across eight runs in one process and compiled at no run. A stored module is compiled once for each stored path and body in a process and kept in memory (225 decision 8; part 12 decision 22 keys the compile by the path). Part 2 decides where the compiled cache is and whether a file system loads a program before the first caller's run pays for it.
- **No verb call downloads anything.** A word whose files are absent is not listed and not found (spec 5 part 19 decision 19).
- **Runs alive at once are bounded by a stated count.** A run takes one place of its own, whether a line or a direct call started it, and a line's place of `lines` is held beside it: a place of `lines` bounds lines, which wait on verbs, and a run's place bounds CPU and memory, which `lines` does not (amended after the review of part 5; the count is never above the 16 instances wasiverse's pooled engine holds, past which a run raises, EXECUTED by that review). Part 5 decides the count and the memory budget and states their product; neither is a cap on callers. One place does not bound the CPU of a stored module's first compile: wasiverse compiles a module on every core, about 8.4 CPU seconds a MiB on 3.3 of 4 cores (EXECUTED by the review of part 12), so part 12 states what the places compile together and asks wasiverse for a compile on one thread.
- **A run's start costs a counted number of file calls.** wasiverse's record counted 9 provider calls for `python /work/s.py` before the script's own work, 34 for importing five stored modules from source, and one `stat` for each import the runtime lacks, which took `import pandas` from 25 calls to 51 with `local_imports` on. Part 3 counts the calls of a read, part 9 the calls of a script's start, and each pins its count in a test.
- **A read costs what it returns, never the corpus.** A path provider's `list` returns a whole directory and its `read` a whole body (`_types.py:121-136`); a handle provider pages a directory and reads in ranges (`:139-170`). Part 3 chooses the protocol so that a listing costs one paged `ls` a page and a read what the program reads, or states the memory of a whole body at the deployment's largest file and directory.
- **No lock and no transaction is held across a run, and the run's answer is returned at vfs's deadline.** wasiverse's `deadline_s` does not bound a file call in flight, so part 5 puts vfs's own deadline around the run, answers the caller at that deadline whichever side it takes, and, if it lets a file call in flight finish shielded, states the bound on how long that call may run after the answer and counts its row in the test of what a run ended at its deadline leaves. Each file call is its own verb call and commits on its own; a write never waits for the run's end, and a read never waits on a writer.
- **A program's writes ride the write multiplier.** Each write at a close is one `write`, one bounded statement, under the guard of the version read. A program that writes 10,000 files makes 10,000 single writes; that is in proportion and is not the batch path. Part 4 states it.
- **Nothing is added to an index pass, a rebuild or a listing's statements.** A wasiverse word is no row of any storage. Its manual is in the process: 27 texts of at most 8,192 bytes, at most 221,184 bytes (224 decisions 5 and 9). Whether a word is installed is read when a file system is made, never per verb call.
- **Tests count, never time.** A part pins file calls, verb calls, rows, loads and compiles by count; the clock readings above are research.

## What is left out, and where it goes

- **A program kept alive across calls**, such as a Python `Session` bound to a vfs session: not in this work. A run is one call (choice 9).
- **Networking, processes and threads inside a program**: wasiverse refuses them (`docs/wasiverse/security.md:9`, `docs/wasiverse/guests.md:28`), and vfs adds none.
- **A `node_modules` search and a package layout for JavaScript**, and installing a Python package into the store: wasiverse 226's scope leaves them out, and so does this work.
- **A WebAssembly component**, as opposed to a core module: wasiverse runs core modules; `media.WASM` names only those (`src/vfs/models/media.py:114`).
- **A manual for a stored module**: wasiverse 224's scope leaves it out; a module is a file and `cat` prints its bytes.
- **The policy that asks, the stored job and the preview**: spec 3's second half. Part 14 uses them.
- **Release, news and licence work in wasiverse**: left out by wasiverse's own ruling of 2026-12-16.

## Choices to confirm

Each is put once, with the side this plan takes, the additive or the cheaper to reverse.

1. **Whether part 12, a stored WebAssembly module, is in 0.1.0.** The side taken: it is, built last, because the promise of the ten specs names "a stored WebAssembly program" and its vfs side is one arm of the kernel. Nothing waits on it, so if wasiverse 225 is not released when 0.1.0 is cut, part 12 moves to 0.2 and spec 5 part 8 keeps answering 126. The other side moves it to 0.2 now and rewords the promise.
2. **How 0.1.0 depends on wasiverse.** The side taken: an exact pin of a wasiverse release on the package index, as a core dependency in `pyproject.toml`; a program's files are fetched by an explicit step of the host, outside any verb call; and no part merges to `dev` before `dev` can install that release. A work branch may prove a part against a wheel built from wasiverse's tag. The other sides: a dependency on a git tag, which the package index refuses in a published wheel's metadata; vendoring wasiverse, which ruling 73 does not ask for; or an optional extra, which ruling 73 rules out.
3. **What hosts JavaScript if wasiverse's JavaScript program cannot be built.** The side taken: no second host is specified; part 11 waits for that program's first build, which wasiverse 226's criterion 1 is. The ten specs say the JavaScript program ships whatever this choice is, so this is the largest risk of the work. The other side specifies a second host now, which no study supports.
4. **Whether every file call is one verb call, one policy step and one row of the call log.** The side taken: it is, as a stored script's verbs are (spec 5 part 8 decision 21), so a policy can deny one read. The other side leaves one row for a run with counts of its file calls, which is cheaper and judges nothing finer than the run.
5. **What a file call is counted against.** The side taken, for part 5: one count, the line's `verb_calls`, handed to wasiverse as `max_file_calls`, so a program and a line end on the same figure. The other side keeps wasiverse's own count apart, at its default of 10,000 a run.
6. **Whether a program's calls through a session pass the session's guard.** The side taken: they do, as a stored script's and a shell word's do (spec 5 part 8 decision 27, part 19 decision 14), since a program is code an agent wrote, not host code; so a program's reads are remembered and its changes held to what the session was shown. The door's calls follow the same rule. The other side files them under the turn and holds nothing, as a host's tool's calls are.
7. **What `--help` as the first word of a wasiverse word prints.** The side taken, for part 7: wasiverse's manual, as `cat /bin/<word>` prints, since the sixteen small words print no help of their own (wasiverse's record, section 3). The other side hands it to the program, so `python3 --help` prints CPython's help and `rev --help` an error.
8. **Where part 6 ends and part 7 begins.** The side taken: part 6 makes `stat` and `exec` answer and part 7 every other face, and the two reach `dev` together. The other side merges them into one part, which the table approved for this work does not allow.
9. **Whether a run keeps anything between calls.** The side taken: no; every `exec` is a new instance with nothing of the last, as a new process is. The other side keeps a Python `Session` for each vfs session, which makes a later call depend on an earlier one and keeps an instance's memory alive between calls.

## Not checked

- No part is written.
- vfs was probed by the review on this branch (its probes under `probes/part-1/review_*`); the plan's own vfs facts are READ.
- wasiverse was read at `b79f2eb` and run once, by this plan's probe, against the Python program alone. Perl, jq and the utilities were not run by this plan. The JavaScript program has never been built here.
- The compile of the Python module into the store's cache was not measured: the cache was full when the probe ran. What a host that has never compiled it pays is not known.
- The memory a Python instance uses with pandas imported was not measured, so the count of runs at once times their memory is not yet a figure.
- Whether a writable path provider's writes are ever taken back, as `docs/wasiverse/security.md:20` says, was not checked beyond the three runs of the probe, which showed none taken back; the handle provider's `commit=` was not run.
- Two copies of wasmtime 51 did run in one process: a vfs line, a wasiverse run trapped out of fuel, a vfs line again, and `pd.read_csv` over a provider whose read is one vfs `read` as a named caller (EXECUTED by the review's probe `review_whether_both_wasmtimes_run_in_one_process`, with wasiverse put on the path and not installed). Nothing beyond that was run.
- The share of verb calls that are runs of a program, and the number of file calls a typical run makes, are not known.
- wasiverse's specifications 222 to 226 were read as reviewed; their builds may differ, and the table above says what each vfs part does then.

## One line

A program that wasiverse runs, a catalogue word or a stored module, is a process whose only system calls are vfs verbs judged as its caller and bounded by the line's budgets; it is listed in `/bin` where its files are installed, and the work is fourteen parts, of which the dependency and the store come first.
