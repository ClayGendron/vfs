# A program runs inside vfs as its caller, within the line's budgets: the plan

A plan, written on 2026-12-16 and rewritten on 2026-12-22, after three things changed: wasiverse 0.1.0 was released, spec 5 was rebuilt so that `/bin` is entries of the root storage, and four rulings were made. It is a draft. Parts 2 to 6, 9, 10, 11 and 13 are built and parts 8, 12 and 14 are not, as "The parts" below has it. This text has not been reviewed as a whole; [the review](reviews/part-1-spec-review.md) read the plan of 2026-12-16, which git holds. It writes out spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "Programs run inside vfs". It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, tag `wasiverse-v0.1.0`, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe under [probes/release-0.1.0/](probes/release-0.1.0/), each beside its output.

Parts 2 to 6 and 8 to 13 were rewritten to this plan on 2026-12-22. Where a rewritten part and this plan differ, the part stands, since it was checked later and by more probes. Part 14 holds its text of 2026-12-18.

## The outcome wanted

An agent does numeric and tabular work inside the gate, over its own files, with no second place to run code.

```
$ cd /work
$ python3 report.py                # imports pandas, and helpers.py beside it
region
east    1200.0
west     950.0
$ echo '{"a": 41}' | jq '.a + 1'
42
$ node s.mjs                       # imports m.mjs beside it
42
$ ls /bin | grep -c .              # 111 shell words and 30 wasiverse words, every program downloaded
141
$ cat /bin/jq                      # jq's manual, as wasiverse ships it
```

- **Every file call is a verb call as the caller.** `pd.read_csv("sales.csv")` reads `/work/sales.csv` judged as the caller, with its policy step and its row of the call log. A write is refused if the file changed since the program read it.
- **Every run is bounded.** Work done, time, memory, output, file calls and standard input each have a ceiling, and each ceiling ends the run with its own status.
- **Python starts with every bundled package loaded.** One image of the interpreter is made once and every run is a fork of it.
- **One stored file imports the file beside it**, in Python, JavaScript, Perl and jq.

A prototype in one file over the tree as it stands printed the answers above (EXECUTED, `words_ride_the_shipped_catalogue`).

## Terms

- **wasiverse**: the project outside this repository that runs WebAssembly programs, a core dependency by ruling 73. Release 0.1.0 is on the package index.
- **A program**: one of the nine programs of wasiverse's catalogue (`python`, `js`, `perl`, `jq`, `awk`, `utils`, `sqlite3`, `rg`, `sed`), or a stored module.
- **A wasiverse word**: the name or an alias of a program, 31 in all, `python3`, `node` and `bun` among them. Thirty are served: `utils`, which runs any of its program's words by name, is not, since it would run a word whose own entry was closed (part 6).
- **A shell word**: a command vfs's own shell runs. 112 are in `/bin` today; `sed` is the one name that is also a wasiverse word.
- **A run**: one call of wasiverse for one `exec`. It ends in one `Completed`.
- **The provider**: the object vfs hands wasiverse as the file system of a run. It answers each file call by a verb as the caller.
- **The door**: wasiverse's tools, the way a program calls a host function by name. Here its functions are vfs verbs.
- **The program store**: the folder on the host where wasiverse keeps programs' files. `wasiverse download` fills it.
- **The Python image**: a wasiverse `Snapshot` of the `python` program taken after every bundled package was imported. A **fork** is one run started from it.

## The one idea: a program is a process whose only system calls are verbs as its caller

A program has no rights and no file system of its own. Everything it touches arrives at vfs as a verb, judged as the caller of `exec`, as a line's commands are.

| What the program does | What vfs does |
|---|---|
| opens and reads, asks for, or lists a path | one `read`, `stat` or `ls` as the caller |
| writes a file and closes it | one `write` as the caller, guarded by the version the run read |
| calls `search` through the door | one `search` as the caller |
| prints and exits | the `Run` of the `exec`: its two streams and its status |
| runs past a budget | the run ends with that budget's status |

## Rulings in force

| Ruling | What it says | Carried by |
|---|---|---|
| 73 (2026-12-06) | wasiverse is a core dependency. | 2 |
| 2026-12-15 | `sed` and `jq` come from wasiverse. A program's manual is the text wasiverse ships. | 6, 8 |
| 2026-12-16 | Standard input is whole bytes gathered before the run, up to a bound. A stored file imports the file beside it. | 5, 6, 9, 11 |
| 2026-12-18 | Everything a program calls passes the session its `exec` was made through and the public verbs, so a rewind treats a program as it treats a line. A session is not required. | 3, 4, 6, 13 |
| 2026-12-22 | Python starts from one image with every bundled package loaded, and forks of it are what run. | 9, 5 |
| 2026-12-22 | JavaScript has the `node` and `bun` programs' own APIs and installs no package. This ends the ruling of 2026-12-18 that part 11 waits for packages imported by name. | 11 |
| 2026-12-22 | There is one shared `/bin`. | 6 |
| 2026-12-22 | One application, or one cluster, embeds vfs over one database. Other applications call that application. vfs does not support two applications, one with Python and one without, over one database, and builds nothing for the case. | 2, 6 |

Spec 5's rulings on `/bin` bind this work too: an entry of `/bin` is a row of the root storage that only the system writes, and the posture and the grants decide who sees and runs it.

## What changed, and what it removes

### `/bin` is entries of the root storage, so a wasiverse word needs no face of its own

`shipped_catalogue()` holds a `ShippedWord` of a name, a path, a manual and its hash for each shell word (`src/vfs/catalogue.py:138`, `:207`). A start writes each manual as an entry of `/bin`, and `exec` of that entry checks the posture, the grants and the policies, answers `--help`, and calls `run_word` (`:672-696`).

Adding one `ShippedWord` for each wasiverse word, and sending those words to wasiverse at the one place `run_word` is called, gave `ls`, `cat`, `--help`, `which`, a pipe in a line and `search` with no other change (EXECUTED: `/bin` held 138 entries with six programs downloaded, and `search` for grouping a table by a column answered `/bin/awk`). **Part 7 is withdrawn, and part 6 absorbs what is left of it.**

### wasiverse 0.1.0 leaves the event loop free, so vfs needs no threads of its own

The earlier plan ran each program on a thread of a vfs pool, with a loop of its own, and sent each file call back across to the file system's loop. In 0.1.0 that is not needed:

- Each provider call ran on the caller's loop, in the caller's context (EXECUTED).
- Eight runs that each waited one second on a file shared two workers and ended in 1.01 s in all, so a waiting run holds no worker (EXECUTED).
- The longest gap of the loop was 3 ms for a Python run and 5 ms for eight at once (EXECUTED). A fork of the image is the exception, below.

**The pool, the per-thread loops and the hop are removed from parts 2, 5, 6, 12 and 13.**

### A run is still not bounded by wasiverse's own time limit alone

`timeout_s=1` over a file read of 3 s ended the run at 3.00 s. A deadline of 1 s around the call ended it at 1.00 s and cancelled the read (EXECUTED). So part 5 keeps vfs's own deadline around the run.

### Two WebAssembly engines in one process need one line of Rust

vfs's shell and wasiverse each hold a wasmtime engine, and each takes the process's handler for memory faults. wasiverse 0.1.0 refuses to run a program once another engine has taken its handler. If wasiverse's engine starts first and a line runs after it, every later program in that process is refused (EXECUTED, `which_engine_starts_first`). That is the natural order: a file system reads wasiverse's catalogue at its start, before its first line runs. The probe at `b79f2eb` passed because the check was not there yet.

With `config.signals_based_traps(false)` in the shell's engine (`crates/vfs-core/src/shell_binding.rs`), the shell takes no handler and every order works, after a memory fault in a program too. It cost a tight loop 4 to 5% and an ordinary line nothing measurable (EXECUTED). **Part 2 makes this change.**

## The Python image

Measured on wasiverse 0.1.0 with its 90 bundled packages (EXECUTED, `what_a_fork_of_the_python_image_costs`; the clock readings are research and bind no test):

| | No image | numpy and pandas loaded | Every package loaded |
|---|---|---|---|
| Making it, once | none | 1.3 s | 8.3 s |
| The file, and loading it | none | 22 MB, 0.27 s | 98 MB, 1.09 s |
| Starting `print(1)` | 0.20 s | 0.31 s | 0.55 s |
| Starting `import pandas` | 1.12 s | 0.29 s | 0.62 s |
| Instructions for `import pandas` | 4,786 million | 2.9 million | 3.5 million |
| Memory of one run, the program's own | 40 MiB, 68 with pandas | 68 MiB | 237 MiB |
| Memory one live run adds to the host | 15 MiB | not measured | 475 to 490 MiB, about 750 at the 512 MiB limit |
| Longest gap of the event loop, one run and eight | 3 ms, 5 ms | 31 ms, 100 ms | 113 ms, 503 ms |

What follows, decided in part 9 unless another part is named:

- **Every `python3` run is one fork of the every-package image, and the fork ends with the run.** Nothing of one run's memory reaches the next. This is choice 1.
- **The image is made when the application is built, by one command, and saved in a file.** A process loads it once. Where the file is absent, the first `python3` run makes it.
- **A program's memory is a budget of its own, 512 MiB by default** (part 5). At the shell's 256 MiB a fork has 19 MiB to work in, and reading 100,000 rows of CSV failed with "out of memory"; at 512 MiB 300,000 rows ran, at a peak of 284 MiB (EXECUTED).
- **A stored file can no longer stand in for a missing optional dependency of pandas at import.** A stored `pyarrow.py` ran inside `import pandas` with no image and did not run with one (EXECUTED).
- **The gap of the loop is wasiverse's to close.** The image is copied for each run while Python's interpreter lock is held (READ, wasiverse `crates/wasiverse-py/src/front.rs:684-687`, `crates/wasiverse-core/src/snapshot.rs:125`), so a thread of vfs's own does not help (EXECUTED). It is the first ask below.
- **Nearly all of a start is setup, not Python** (EXECUTED, `where_a_python_start_spends_its_time`). `print(1)` is 0.6 ms as a turn of an open session, 191 ms as a run with no image and 497 ms as a fork of the every-package image. Almost all of the 191 ms is the check of the program's files, 203 MB read and hashed on every run. The other 306 ms is the image copied whole three times: 182,214 page faults, where one copy makes 60,737. A `print(1)` changes 245 of the image's 60,736 pages, 1.0 MiB, and a small pandas job 4.7 MiB. Asks 1 and 2 below remove both costs, and with them most of what a fork holds: 237 MiB of its own, and a second copy of the image that wasiverse keeps until the run ends, so about 475 MiB of the host's memory for one idle fork.

## Measured again on wasiverse 0.1.1

wasiverse 0.1.1 came out on 2026-12-22, and the pin moved to it the same day. Its programs are those of 0.1.0, file for file: the catalogue's release is still `wasiverse-v0.1.0`, so a store and a compiled cache filled for 0.1.0 pass `wasiverse verify --all --cache` unchanged and nothing is downloaded again (EXECUTED). An image saved by 0.1.0 loads, passes its check and runs (EXECUTED). What changed is the library: a process checks a program's files once and again only when a file's identity, size or times change, and a start from an image copies it once, off the interpreter lock. The same probes, on the same machine (EXECUTED, `probes/release-0.1.1/`; the clock readings are research and bind no test):

| | 0.1.0 | 0.1.1 |
|---|---|---|
| `print(1)`, no image | 191 ms | 12 ms |
| `print(1)`, a fork of the every-package image | 497 ms, 182,214 page faults | 116 ms, 60,743 page faults |
| Bytes read from the program's files by one run | 202,815,789 | 5,685 |
| Longest gap of the event loop, one fork and eight | 113 ms, 503 ms | 3 ms, 6 ms |
| Eight forks at once | 1.60 s | 0.29 s |
| Memory one live fork adds to the host | 475 MiB | 238 MiB |
| The same, the fork holding 250 MiB more | 725 MiB | 487 MiB |
| Through `exec`, a later `python3 -c 'print(1)'` | 592 ms | 129 ms |
| Through `exec`, a later `perl`, `node`, `jq` | 55, 31, 21 ms | 18, 22, 15 ms |
| Through `exec`, four `python3` at once, and the loop's longest gap | 1,015 ms, 130 ms | 230 ms, 8 ms |

What follows:

- **Ask 2 is met, and ask 1 half met.** No run reads the program's files again. A fork still copies the image once, 124 ms for the copy alone, where mapping it copy-on-write took 0.3 ms; wasiverse's roadmap names that for 0.1.2. A live fork now holds one copy and not two.
- **The memory figures of part 5 and part 9 changed, and nothing else did.** A live fork holds what the run itself holds, from about 240 MiB to its limit, where it held from 475 to about 750. The production page, the docstring of `PROGRAM_RUNS` and one test's docstring say so. The default of four runs at once was set by the old figure and is not changed here: four now hold 2 GiB at their limits where they held 3.
- **A program's files are no longer checked on every run.** Part 2 recorded that they were. On Linux and macOS a file changed with its identity, size and times kept is not noticed until the process starts again, as wasiverse's security page says; the store was already trusted.
- **Every test of the programs passes but three, which read the store's folder from the library's version.** The folder is named for the catalogue's release, which 0.1.1 shows to be another thing. The tests now ask wasiverse's command for it, since the library has no name for it; that is ask 9.
- **The other asks stand as they were**, since the programs did not change: `wasiverse download` still fails with `UnknownIssuer` behind a proxy whose certificate the machine trusts (EXECUTED), and each harm a test holds, of SQLite, of `node`'s write flags and of a refused save that exits 0, is still held by its test.

## The parts

| Part | What is true when it is done | State of its text |
|---|---|---|
| 1 | This plan. | rewritten 2026-12-22 |
| [2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md) | vfs depends on wasiverse 0.1.0, both engines run in one process, a program's files are found in a local store, and no verb call downloads anything. | built 2026-12-22; its code was reviewed in two rounds and lands |
| [3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) | A program reads the caller's files, each file call a verb judged as the caller. | built 2026-12-22; its code was reviewed in two rounds and lands |
| [4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md) | A program writes the caller's files. A write is refused if the file changed since the program read it. | built 2026-12-22; its code was reviewed in two rounds and lands |
| [5](part-5-a-run-is-bounded-by-the-lines-budgets.md) | A run is bounded: work, time, memory, output, file calls and input. | built 2026-12-22; its code was reviewed in two rounds and lands |
| [6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md) | Every downloaded program's words are entries of `/bin`, and `exec` of one runs it. | built 2026-12-22; it absorbs part 7; its code was reviewed in two rounds and lands |
| [7](part-7-every-wasiverse-word-is-listed-in-bin-with-its-manual.md) | Withdrawn on 2026-12-22. Its outcome is met by spec 5 as built and part 6. | kept as a record |
| [8](part-8-each-name-has-one-home-and-sed-leaves-the-shell.md) | Each name has one home, and `sed` leaves the shell. | rewritten 2026-12-22, reviewed twice; it waits on a ruling, its choice 1 |
| [9](part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md) | `python3` runs as a fork of the image, and one stored file imports another. | built 2026-12-22; its code was reviewed in two rounds and lands |
| [10](part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md) | A script whose first line names `python3`, `node`, `perl` or `awk` runs by that word. | built 2026-12-22; its code was reviewed in one round, which found it to land, and the round's three Low findings were closed |
| [11](part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md) | `node` and `bun` run a JavaScript program, and one stored file imports another. | built 2026-12-22; its code was reviewed in two rounds, and the second round's two findings were closed after it |
| [12](part-12-exec-of-a-stored-webassembly-module-runs-it.md) | `exec` of a stored WebAssembly module runs it, where the application allows it. | rewritten 2026-12-22, reviewed twice |
| [13](part-13-a-program-calls-a-verb-directly-through-the-door.md) | A program calls a verb directly, such as `search`. | built 2026-12-22; its code was reviewed in two rounds and lands |
| [14](part-14-a-program-that-needs-an-approval-is-stopped-asked-about-and-continues.md) | A program that needs an approval is stopped, asked about, and continues. | 2026-12-18 |

Parts 2 to 6, 9 and 11 are the core: the 0.1.0 promise is false without any of them. Parts 8, 10, 12, 13 and 14 are the full size.

## The order, and what waits on what

1. **Spec 5 lands first**, by pull request 142 and then its follow-up, 143. Part 6 adds to the catalogue they build.
2. **Part 2.** It can be built now on a branch from spec 5's head: the release it waited for is on the package index.
3. **Parts 3, 4 and 5**, in that order; 5 can be written beside 4.
4. **Part 6**, the first a caller can see. It serves 23 words of six programs: every wasiverse word but `utils`, which is never served, `sed`, Python's two and JavaScript's four.
5. **Parts 9 and 11**, side by side. Part 9 adds `python` and `python3`, and part 11 adds `node`, `bun`, `js` and `qjs`. Part 11 has no code of its own, so it is tests and pages.
6. **Parts 8, 10, 12 and 13**, in any order. **Part 14** follows 13 and waits on spec 3's second half: a policy that asks, the stored job and its resume.

Nothing in this work waits on wasiverse any longer.

## What changes in each part

The numbers are the decisions of each part's text of 2026-12-18.

| Part | What changes |
|---|---|
| All | wasiverse's names as released: `deadline_s` is `timeout_s`, `fuel` is `max_fuel`, `memory_bytes` is `max_memory_bytes`, `output_bytes` is `max_output_bytes`, `max_tool_calls` is `max_tool_requests`, `host` is `on_host_call`, `NotInstalled` is `NotDownloaded`, `installed` is `downloaded`, `trapped` is `stopped`, `WASIVERSE_ARTIFACTS` is `WASIVERSE_STORE`. |
| 3 | Decision 4, the caller's context, holds with no hop. A `FileNotFoundError` with no number now reaches the program as a missing file. The rest stands. |
| 4 | Stands. `open(path, "w")` still sends a write of 0 bytes before the body (EXECUTED), so the rule for it is still needed. |
| 5 | 6: a program's memory is its own budget, `program_memory_bytes`, 512 MiB, and the shell's `module_memory_bytes` is the shell's alone. 13: the count of runs alive at once stays, at 4, and its reason is memory: the count times that budget and the second copy of the image a run holds; wasiverse sets no count unless pooling is asked for, which vfs does not ask. 15 and 18: one loop, so the deadline cancels the run's task directly. 18 and 23: no `PoolExhausted`. |
| 6 | 1 to 6 and 21 are replaced: a wasiverse word is a `ShippedWord` that names its program, added to the shipped catalogue where the program is downloaded, and the posture and the grants at the entry decide who runs it, as for a shell word. 8 is met by the tree. 9 loses its last row. 10, 17 and 18 lose the pool, the loops and `LoopHop`. 11: the one call stands, on the file system's loop. It gains from part 7 the manual, `wasiverse.manual(word)`, as the entry's text. |
| 7 | Withdrawn. |
| 8 | 4 and 5: `sed` becomes a `ShippedWord` that names a program, so `/bin` holds 141 entries before and after. |
| 10 | 1: the words a `#!` line may name are the catalogue's entries that name a program. |
| 11 | 1: the row stays empty. 12 and 19 to 23 are replaced: the release holds the program and the import of a sibling file, so nothing waits. A package named by its bare name answers the program's own "Cannot find module", status 1 (EXECUTED), and the pages say no package can be installed. |
| 12 | Rewritten on 2026-12-22. The compile runs on a worker of wasiverse's, and no deadline or cancel ends it. So a stored module runs only where the application sets `stored_module_bytes` (its default is 0), one module at a time, and its file is judged before the compile by four constants: its bytes, its functions, the cost of one function, and the bytes of its types, tables, globals and elements. |
| 13 | 16: a tool runs on the file system's loop. |
| 14 | Stands. |

## Cost at the reference deployment

The multiplier is the verb call: about 150,000 a day, about 20 a second at peak. Two *assumptions*: one verb call in a hundred is a run of a program other than `sed`, and a run makes 50 file calls.

| What | Arithmetic | Figure |
|---|---|---|
| Runs | 150,000 × 1% | 1,500 a day, 0.2 a second at peak |
| File calls | 1,500 × 50 | 75,000 a day; the pandas example makes 18 from the image and 57 without it (EXECUTED) |
| `sed`, part 8 | 150,000 × 0.65 at most | 97,500 runs a day at most |
| Bytes hashed | 203 MB for Python once a process, since 0.1.1 checks a file again only where it changed (EXECUTED) | under 0.2 s a process; a run reads 5,685 bytes of the files |
| The loop, held by a fork | 0.2 a second × 3 ms (EXECUTED on 0.1.1) | 0.06% of the peak hour |
| Memory of runs | 4 at once (part 5's `program_runs`) × (512 MiB at the limit + about 330 MiB that vfs holds beside a run at worst) + 237 MiB for the image itself | about 3.5 GiB at the ceiling; four idle forks hold about 0.9 GiB and the image (EXECUTED on 0.1.1, `what_a_live_run_holds_of_the_hosts_memory`) |

- **No verb call downloads anything.**
- **No lock and no transaction is held across a run.** Each file call commits on its own.
- **Nothing is added to an index pass, a rebuild or a listing.** The 30 words are at most 30 small rows of `/bin`, written once.
- **Tests count, never time.**

## What vfs asks of wasiverse

None of these blocks a part. wasiverse is changed by its own work. Version 0.1.1 met ask 2 and half of ask 1, and "Measured again on wasiverse 0.1.1" above has the figures; the others stand.

1. **Map a snapshot copy-on-write into each new instance, as a start with no snapshot already maps Python's own starting memory, so that no start copies it.** Today each start copies the image three times, the first under the interpreter lock: one fork of the every-package image held the event loop for 113 ms and eight for up to 503 ms (EXECUTED). Mapping the image and writing the pages a `print(1)` changes took 0.4 ms outside wasiverse (EXECUTED). A second copy of the image also stays until the run ends, which doubles what a live fork holds of the host's memory.
2. **Check a program's files once for each path and stat stamp in a process**, so a Python run does not read and hash 203 MB each time. The price is that a file altered with its size and times kept is not noticed until the process restarts.
3. **Let the downloader trust the machine's certificates.** `wasiverse download` failed with `UnknownIssuer` behind a proxy whose certificate the machine trusts; files fetched by other means and handed to `from_dir=` worked (EXECUTED).
4. **Let a program open any name its provider serves.** wasiverse refuses a name with a colon or a backslash, a Windows device name such as `aux.py`, and a name ending in a dot or a space, before the provider is asked. A program lists `/work/10:30.log` and cannot open it, and `du` of its folder ends with no total (EXECUTED, part 3).
5. **Let `rg` see that its standard input is connected.** `cat log | rg x` searches the working directory and not the pipe; `rg x -` reads it (EXECUTED, part 6).
6. **Four of JavaScript, none blocking** (EXECUTED, part 11): a compiled decoder and encoder of UTF-8, since `readFileSync(p, "utf8")` costs about 4,800 million of fuel a MiB; a `#!` line skipped in a CommonJS file as it is in an ES module; a status of 13 where a top-level `await` never settles; and an error for a refused `close`, which `writeFileSync` now drops, so that a save refused at the close exits 0. The `bun` manual also says every file is read as TypeScript, which is true only of `.ts`, `.tsx` and `.jsx` files.
7. **Three of a stored module, none blocking while modules are off by default** (EXECUTED, part 12): a size for the compiled cache that its caller sets, counted in what the compiled code holds; a compile that ends with its deadline or a cancel, or runs apart from the workers other programs need; and a bound on the whole file, its types, globals and elements as well as its functions. Until the last two exist, a host that turns stored modules on trusts its writers with gigabytes of memory.
8. **Four more, found by the reviews of parts 6, 9 and 11** (EXECUTED): SQLite built with `journal_mode=memory` and `cache_spill=off` as its defaults, for the word `sqlite3`, `bun:sqlite` and the `sqlite3` module of Python, which pandas uses, since over a store that saves a file whole a journal left by a refused save erases another caller's save at the next open, and the first setting alone stores a corrupt database for a program that ends inside a large transaction; the third argument of `writeFileSync`, `writeFile` and `copyFileSync` heeded, since `{ flag: "a" }`, `{ flag: "wx" }` and `COPYFILE_EXCL` replace the file today and an encoding is not applied; Perl able to open `/dev/null` to write; and a lock of Python's SQLite that ends with its run and that a reader does not need, since the folder `t.db.lock` is left by a run stopped inside a transaction, after which no Python run opens the database, and cannot be made by a caller who may only read.
9. **A name in the library for the catalogue's release, or for the folder a store keeps a program in** (EXECUTED, on 0.1.1). The store's folder is named for the release the programs came from, `wasiverse-v0.1.0` under the library 0.1.1, and only the command's `catalog --json` says it. A test that builds a store by hand asks the command.

## What is left out, and where it goes

- **A Python interpreter kept alive between calls**: choice 1.
- **Installing a package**, for Python or JavaScript: ruled out on 2026-12-22.
- **A mix of processes with and without a program over one database**: ruled out on 2026-12-22. Spec 5's rule already answers it: an entry a process cannot run answers 126.
- **Networking, processes and threads inside a program**: wasiverse refuses them.
- **The policy that asks, the stored job and the preview**: spec 3's second half.
- **Five pieces of work the code reviews and probes found and did not do**, each a specification of its own, written on 2026-12-22 and not reviewed: [`vfs sh` shows the warnings of a line](../2026-12-22-vfs-sh-shows-the-warnings-of-a-line/spec.md); [a stored SQLite database keeps another caller's save and is never stored half-changed](../2026-12-22-a-stored-sqlite-database-keeps-another-callers-save-and-is-never-stored-half-changed/spec.md), the cure inside vfs of choice 8; [the extension builds on Windows](../2026-12-22-the-extension-builds-on-windows/spec.md); and [a pattern `grep` cannot read is refused as invalid input](../2026-12-22-a-pattern-grep-cannot-read-is-refused-as-invalid-input/spec.md), a fault that predates this work; and [a file system carried across a fork is refused, and never hangs](../2026-12-22-a-file-system-carried-across-a-fork-is-refused-and-never-hangs/spec.md), which the base shows too.

## Choices to confirm

1. **What "a fork for every session" means: whether Python remembers between calls.** The side taken: each `python3` run is a fork of its own, so a variable set in one call is gone in the next, as in any shell, and files carry the work across. The other side keeps one live fork for each vfs session, so that names and loaded tables last from call to call. It is quicker between turns, a few milliseconds against half a second. Its costs, all EXECUTED: 247 MiB for each session held open, so 1,000 callers would hold about 240 GiB; a call that reaches its time limit ends the session and everything in it; and a turn takes a string of code, not a script with arguments and input. A rewind also could not take back what the interpreter remembers. It can be added later as a tool of its own, beside `python3`, without changing `python3`.
2. **Whether part 12, a stored WebAssembly module, is in 0.1.0.** The side taken: it is, built last and off unless the application turns it on. Nothing waits on it, so it can move to 0.2 at no cost. Its two reviews each found a shape of module that costs gigabytes to compile inside the bounds of the round before, and wasiverse 0.1.0 cannot hold a compile to a budget, so the other side, to hold the part until wasiverse can, has the evidence with it.
3. **Whether every file call is one policy step and one row of the call log.** The side taken: it is, as a stored script's verbs are, so a policy can deny one read. The other side writes one row a run with its counts.
4. **Whether `sed` leaves the shell, part 8.** The ruling of 2026-12-15 is that it does. Part 8's review, with the release at hand, found that 51 of 142 forms then answer otherwise, seven of them wrongly with status 0, that `sed` in a loop of 400 turns takes 21 s where it took 59 ms, and that an edit in place needs the right to write in the folder. For the move: 2,734 lines of Rust go, macOS's `sed -i ''` works, and a stored script can name `sed` on its first line. The part is not built until this is ruled again; its choice 1 sets out both sides, and part 6 keeps the shell's `sed` until then.
5. **What becomes of the temporary file of a save by rename, part 4.** The side taken: it is deleted, so it stands in the trash with the folder's rights, and a reader of the folder can read there the new text of a file closed to them. The other side has vfs destroy that one file, which only the system actor may do today.
6. **Whether `utils` is served, part 6.** The side taken: it is not, since `utils <word>` would run a word whose own entry a posture, a grant or a policy closed.
7. **Whether a missing file whose name begins with a dot leaves a warning, part 6.** The side taken: it does, but for a dot name in the caller's home itself (`/` for a caller with none), as a miss beneath `/dev`, `/etc`, `/proc` and `/sys` leaves none. The first build left out a dot name in every folder. The code review measured what that hid: a `.env` closed to the caller is told as one that is not there, so `perl` read nothing, exited 0 and left no warning. It also recorded every dot name missed over 23 lines of `rg`, `sqlite3`, `jq`, `awk`, `perl`, `rev`, `du`, `diff` and `less`: the one name no line had asked for was `.sqliterc` in `HOME`, so the narrow rule brings back no warning of a search (EXECUTED, part 6's code review, M1). The other side shows that one too, and every run of `sqlite3` carries a warning. A refused change and a `permission_denied` are kept either way.
8. **Whether vfs cures the harm of a SQLite journal itself, part 11.** A stored SQLite database can lose another caller's save, or be stored corrupt, unless every program that writes it runs two pragmas first. The side taken: the page warns of it first and gives the pragmas, three tests hold what it says, and the cure is asked of wasiverse's build of SQLite. The other side is a rule of `CallerFiles` in two halves, neither built: a file named `X-journal` that a run makes while it holds `X` open to write is held in memory and never stored, and `X` is not saved at a close while that journal still stands. It teaches vfs one file format's habit, it does not cover `journal_mode=wal` or a journal stored before it, and the first half alone stores a corrupt database.

Settled since 2026-12-18: how vfs depends on wasiverse (an exact pin of the release), what hosts JavaScript (wasiverse's program, which runs), where a run's work runs (on threads of its file system's own since 2026-12-23, part 5 decision 15, awaited on the file system's loop), whether a program's files are checked again on every run (they were on 0.1.0; from 0.1.1 a process checks them once, and again when a file's identity, size or times change), where the program store is named (wasiverse's own setting, one for the process), and what vfs calls wasiverse through (one `Wasiverse` for the process, part 2 decision 7).

## Not checked

- The prototype used a path provider, no session, no budget and one caller, on SQLite in memory. The handle provider of part 3 and the write guard of part 4 were not run on 0.1.0.
- `perl`, `sqlite3` and `rg` were run once each on one trivial program, outside vfs.
- Everything ran on Linux x86_64 with Python 3.13. macOS and Windows were not run; the change to the shell's engine is the one most worth running there.
- The parts not revised were read by their decisions' headings and choices, not line by line, so the table above may miss an amendment.
- The share of verb calls that are runs of a program is not known.

## One line

A program that wasiverse runs is a process whose only system calls are vfs verbs judged as its caller and bounded by the line's budgets; its word is one more shipped entry of `/bin`, and Python starts as a fork of one image with every bundled package loaded.
