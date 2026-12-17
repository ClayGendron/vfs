# `python3` runs a stored script with numpy and pandas as its caller, and one stored file imports the file beside it

A draft, written on 2026-12-17. It is not reviewed, and nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 9 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), the part the 0.1.0 promise names first. It is written from [the Python guest](../2026-11-25-the-python-guest-runs-over-wasi-python-as-the-caller/spec.md), read as evidence of intent, and from wasiverse's specifications 222 and 223, reviewed and not built. A line marked READ was read in the named file. EXECUTED names a probe under [probes/part-9/](probes/part-9/), each beside its output, run in the vfs environment with the built wasiverse put on the path, through [a prototype of parts 3 and 4's provider](probes/part-9/part_9_prototype_caller_files.py) over vfs's verbs: [what a script's start costs](probes/part-9/part_9_what_a_scripts_start_costs_in_file_calls.py) (the start probe), [what each way of naming a program does](probes/part-9/part_9_what_each_way_of_naming_a_program_does.py) (the modes probe), [what a stored file can shadow and what survives a run](probes/part-9/part_9_what_a_stored_file_can_shadow_and_what_survives_a_run.py) (the shadow probe), and [a pandas job end to end as its caller](probes/part-9/part_9_a_pandas_job_end_to_end_as_its_caller.py) (the job probe).

## The outcome wanted

A caller keeps a Python script in vfs and runs it, from a line or from Python, over its own files.

```
$ cd /work
$ cat report.py
import pandas as pd
from helpers import clean
df = clean(pd.read_csv("sales.csv"))
df.groupby("region")["total"].sum().to_csv("out.csv")
$ python3 report.py                    # one exec of /bin/python3; every file call a verb as the caller
$ cat out.csv
region,total
east,1200
$ python3 -c 'open("/private/x.csv")'   # a file the caller may not read
FileNotFoundError: [Errno 44] No such file or directory: '/private/x.csv'
```

The same from Python: `await fs.exec("/bin/python3", ["report.py"], cwd="/work", authority=alice)`.

- **numpy and pandas are there**, in the runtime wasiverse ships; nothing is installed.
- **`from helpers import clean` reads `/work/helpers.py` as the caller**, from source, and a stored file never takes the name of the runtime's module, numpy's or pandas'.
- **Every file call is a verb judged as the caller**, and the run ends at the line's budgets (parts 3 to 6).
- **No run leaves anything for the next**, and nothing of the host reaches the program.

## Builds on

- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, fit to build, not built: the arm `run_word` and its refusals (decision 9), `PYTHON_RUNTIME_DIR` (9), the one call and `PROGRAM_KEYWORDS`, empty until parts 9 and 11 each add a row, and `CLOSED_KEYWORDS` (11, 12), the words unchanged (13), the directory as `cwd` (14), the environment (15), connected input gathered whole (8), kept refusals as warnings (20). This part adds the `python` row and one refusal.
- **[Part 7](part-7-every-wasiverse-word-is-listed-in-bin-with-its-manual.md)**, fit to build, not built: `python3 --help` prints the manual and runs nothing; `-h` is the program's (decision 10).
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, reviewed, not built: `memory_bytes` 256 MiB and `fuel` 20,000,000,000 (decisions 5, 6), the input bound (12), `ENDS` (23); its memory probe measured a pandas `read_csv` at 96 MiB and 4.8 billion fuel.
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, reviewed, not built: `store.check_python_set` before each run of `python`, over `MANIFEST`, `SHA256SUMS`, `python-snapshot.wasm` and `python-stdlib.zip` (decision 15); the first run in a process loads the set once (20, 21); the marker `programs("python")`, `slow` (27).
- **Parts [3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) and [4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, reviewed, not built: an open is one `read` of a 1 MiB window, a `stat_path` one `stat` (part 3 decisions 8 to 15); the errno table (part 3 decision 19, part 4 decision 19); a write committed at a close, guarded by the version read (part 4).
- **wasiverse as built at `b79f2eb`**: the Python guest's start reads its words as CPython does (READ, `recipes/reactor_bootstrap.py:255-345`, ignored flags `:41`); it runs isolated, with `safe_path`, no `site` and no bytecode written (READ, `recipes/reactor_main.c:601`; EXECUTED, the modes probe); `snapshot=True`, the default, runs `python-snapshot.wasm` and `snapshot=False` the plain `python.wasm` (READ, `python/wasiverse/_runner.py:831`, `:854`); a caller's word `-Xhost-results` among the leading options is refused with `ValueError` (READ, `python/wasiverse/_results.py:31-32`, `:45-52`).
- **wasiverse's specification 222**, through part 6: decision 1, one absolute `cwd`; decision 6, a directory that cannot be entered is status 125. Without it a relative script name and the folder of `-c` resolve against `/` (EXECUTED, the modes probe, B).
- **wasiverse's specification 223, "A Python program imports the files beside it"**, reviewed twice, not built. Relied on, quoted in short: decision 1, "one switch, `local_imports`", off by default; 2, the folder is the script's, "for `-c`, `-m`, standard input and a session it is the working directory", fixed at the start; 3, "the folder `/` is never added"; 5, "the folder comes last"; 6, "a name the runtime lacks can come from the folder", 13 names for `import pandas`; 7, "with the switch on, stored code is loaded from source"; 8, "nothing is written"; 9, "the host refuses the flag as the first item of a caller's `argv`"; 11, "a miss costs one file call", one `stat` of the folder, the first also lists it; 13, only the Python program takes it, "under any of its names". What this part does if the build changes the shape is decision 16.
- **The order**: after part 6, with which `python3` is first served; before part 10, which runs a `#!` script by `python3`. It needs no other part of this work.

## What this part asks of wasiverse

1. **Specification 223 built, in the release part 2's decision 1 pins.** The built wheel has no `local_imports` (READ, `tests_wasiverse/public_api.txt:70`). While it is not met, decision 16 holds: the numpy and pandas half is built and the sibling import is not.
2. **223's host flag spelled with the prefix `-Xhost`, as the results flags are** (`_results.py:31-32`). vfs refuses that prefix in a caller's words (decision 6); a flag of another spelling would reach wasiverse's own `ValueError` and answer `vfs.internal`. While it is not known, decision 6's constant is written from the release's text.

wasiverse's repository is changed by its own work; this part edits nothing there.

## Terms

The plan's terms hold, and those of parts 2 to 7. This part adds four.

- **The Python program**: the catalogue program `python`, run by the words `python` and `python3`.
- **The folder**: the one directory 223 decision 2 adds last to the import path: a script's own folder, or the run's directory for `-c`, `-m` and standard input.
- **A sibling import**: an import that the folder serves.
- **The starting image**: the memory a Python instance starts from: wasiverse's `python-snapshot.wasm`, the plain `python.wasm`, or a `Snapshot` made by running code.

## What the code does today

EXECUTED, the modes probe, through the prototype provider at `/` as a named caller:

- **A script by path** runs with `sys.argv` the words after it and `__file__` its path; a relative name was read as `/s.py`. `sys.path` is `['/usr/local/lib/python315.zip']`; `sys.flags` shows `isolated`, `safe_path`, `no_site`, `dont_write_bytecode` and `ignore_environment`; `os.getcwd()` is `/`.
- **`-c`** made no provider call; **`-m json.tool`** ran the runtime's module over standard input; **`-m mod`** of a stored `/work/mod.py` answered "No module named mod", 1; **no words, or `-`**, ran the program read from standard input, `sys.argv` `['']` or `['-', 'p', 'q']`; **no words and no input** exited 0 having run nothing.
- **Flags**: `-V` printed the version; `-u`, `-I`, `-E`, `-s`, `-B` and `-X dev` were taken; `-i`, `-O`, `-W` and `-h` answered "unknown option", 2. `PYTHONPATH`, `PYTHONSTARTUP` and `PYTHONSAFEPATH` in `env` changed nothing.
- **Statuses**: `sys.exit(3)` 3, `sys.exit('a message')` 1 with the message; an absent script 2, "can't open file '/work/absent.py': [Errno 44]"; an uncaught exception 1.
- **Tracebacks** name `/work/bad.py` and `/usr/local/lib/python315.zip/pandas/...`; no output held a host path. Python's own messages name itself `/usr/local/bin/python.wasm`.
- **No process, no network**: `subprocess.run` answered errno 58, a connection failed in `_socket`; `/etc/passwd` was asked of the provider and answered 44.
- **A folder holding `__main__.py`** ran as a script and its `__pycache__` was read.

EXECUTED, the start, shadow and job probes:

- **No write-shaped call** reached the provider in any run that wrote no file.
- **A folder last on the path** (the script appending `/work` itself, the stand-in for `local_imports`): a stored `random.py`, `json.py`, `numpy.py` and `pandas.py` were not imported; a stored `pyarrow.py` was, by `import pandas`, which failed `AttributeError`. With the folder first, as CPython places it, all four were imported. Under the stock finder a bytecode file planted beside `helpers.py` ran in its place.
- **Nothing survived a run**: an attribute set on `pandas` in one run was absent in the next; `random.random()` and `os.urandom` differed; `hash('a')` was equal in every run.
- **The starting image**: `snapshot=False` asked 8 more paths of the provider at start than `snapshot=True`, among them `pyvenv.cfg`. An image made by `make_package_snapshot(("numpy", "pandas"), root=False)` held 71,172,096 bytes, named no mount and no environment, and ran four runs at once; under `memory_bytes` of 64 MiB `run_async` raised `SnapshotMismatch`, "snapshot image size 71172096 exceeds memory limit 67108864", before the run.

## The problem

Part 6 runs `python3` with no row of its own: a stored file cannot import the file beside it, which the promise names, and the starting image, the folder's place, the modes and the flags are each wasiverse's default by accident rather than vfs's decision. A script is code a caller wrote; with sibling imports on, an `import` runs a file from a folder others may write. At the reference deployment every one of a run's file calls is a verb call, about 1,500 runs a day of up to 50 calls, so the start of a script is paid on every run and must be counted.

## Decisions

### The row

1. **`PROGRAM_KEYWORDS["python"]` is `MappingProxyType({"local_imports": True, "snapshot": True})`, in `src/vfs/programs/words.py`.** It is the only row this part adds, and no other row names either key. Reason: the plan's row for this part; part 6 decision 12 leaves each program's keywords to one row, and a test holds them apart from `CLOSED_KEYWORDS`.
2. **`local_imports` is on for every run of the Python program, under either word and in every mode.** Reason: ruled 2026-12-16, a stored file imports the file beside it; 223 decision 1 leaves it off unless the embedder turns it on, and decision 13 makes it the Python program's alone, under any of its names. The switch is also what brings the source-only rule (decision 11), so turning it on narrows what runs.
3. **The starting image is wasiverse's `python-snapshot.wasm`, named as `snapshot=True`.** Not the plain binary: it is a 111 MB file part 2's check does not cover, and it asked the provider for 8 more paths at start (EXECUTED). Not a package image: wasiverse refuses one before the run where `memory_bytes` is below its 71,172,096 bytes (EXECUTED), and part 6's row cannot read a run's figure (choice 1). The keyword is written although it is the default, so a release that changes wasiverse's default does not move vfs onto a file it does not check. Reason: part 2 decision 15 checks `python-snapshot.wasm` before every run of `python`, so the image that runs is the one checked.
4. **The row names nothing else.** No `import_path` (part 6 closes it), no `results`, `figures` or `determinism`. A run of `python3` is handed exactly part 6's keywords, the budget's, and these two. Reason: `results=True` would send a `-c` program's last value to the host instead of printing it; `determinism` would fix the clock and the seed for every caller.

### What each way of naming the program does

5. **vfs reads no word of a Python run but decision 6's, and each mode is CPython's as wasiverse's start reads it.** With 222 and 223 built:

    | The words | What runs | The folder | File calls before the program's own |
    |---|---|---|---|
    | `script [args]` | the stored file, read as the caller; `sys.argv` is `[script, *args]` | the script's folder, a relative name resolved against `cwd` | 6 verb calls (EXECUTED; decision 15) |
    | `-c CODE [args]` | `CODE`; `sys.argv` `['-c', *args]` | `cwd` | none (EXECUTED) |
    | `-m MOD [args]` | the module, from the runtime or, failing that, the folder | `cwd` | one `stat` of the folder for a module the runtime lacks (223 decision 11) |
    | none, or `- [args]` | the program read from standard input | `cwd` | none |
    | `-V`, `--version` | prints the version, 0 | | none |
    | `--help` | the manual, by part 7 decision 10 | | none |
    | `-u`, `-I`, `-E`, `-s`, `-B`, `-X opt` before the mode | taken; only `-u` changes anything | | none |
    | any other option: `-h`, `-i`, `-O`, `-W`, `-q` | "unknown option", 2 | | none |

    No folder is added where it is `/` (223 decision 3), so `-c` at `/` imports nothing stored. Reason: 223 decision 2 has the guest, which parses its own words, choose the folder; a second parser in vfs could disagree with it.
6. **A word beginning `-Xhost` among the leading options of a Python run is refused before a place, `vfs.invalid`, 2, "exec args: options beginning -Xhost are reserved by the program runner".** The leading options are scanned as wasiverse scans them: from the first word, stopping at `-c`, `-m`, `-` or the first word not beginning `-`, with `-X` taking the next word as its value (`_results.py:45-52`). `PYTHON_HOST_FLAG_PREFIX: Final = "-Xhost"` is a constant of `words.py`. The check is one row of part 6 decision 9's table, after the `PYTHON_RUNTIME_DIR` row, for the `python` program alone; `-c 1 -Xhost-results` is the program's word and runs, and so does `-X host-results`, which wasiverse passes to the guest as an ignored `-X` value. This amends part 6 decision 9 by that one row. Reason: wasiverse refuses its own flags with `ValueError` (READ, `_results.py:49`; 223 decision 9), which part 5 answers as `failed`, `vfs.internal`, a fault of vfs's; the caller's words are the caller's error, as part 6 decision 9 refuses `_PYTHON_` variables for the same reason. The plan gives this part what the program does with its own flags.
7. **A script is read as the caller, and needs no executable bit.** Each open of it is one `read` judged as the caller (part 3 decision 9). A script the caller cannot read gives the program's own answer, "can't open file … [Errno 44]", status 2 (EXECUTED), and the refusal is a warning of the `Run` (part 6 decision 20). Reason: `python3 s.py` names a file to read, as `bash s.sh` does; running a stored file by its own bit is part 10's.
8. **A program read from standard input is the gathered input, whole.** `echo 'print(1)' | python3` runs `print(1)`; input past 16 MiB answers 137 before the run (part 5 decision 12); `python3` with no input connected is handed `stdin=None`, reads nothing and exits 0 (EXECUTED). There is no interactive prompt: `-i` answers 2. Reason: ruled 2026-12-16, input is gathered whole; part 6 decision 8.

### Where code is found

9. **A run imports from the runtime's library and then from the folder, and from nowhere else.** The library is `/usr/local/lib/python315.zip`, which holds numpy and pandas; `PYTHONPATH`, `PYTHONSTARTUP`, a user `site` and `HOME` add nothing (EXECUTED; part 6's home probe). No run installs a package: `pip` and a writable library are left out (the plan). Reason: the import path is the one place a program's code comes from, and it is closed to everything but the caller's own folder.
10. **The folder comes last, so a stored file never takes the name of the runtime's module, numpy's or pandas'.** A stored `random.py`, `json.py`, `numpy.py` or `pandas.py` is never imported by that name, and `-m json` runs the runtime's; a caller that wants its own file imported under such a name renames it (EXECUTED, the stand-in; 223 decision 5). A top-level name the runtime lacks is looked for in the folder: `import pandas` looks for 13, `pyarrow`, `numexpr`, `bottleneck`, `fcntl`, `grp`, `pwd`, `nt`, `msvcrt`, `_decimal`, `_hashlib`, `_interpreters`, `_winapi` and `_wmi`, and a stored `pyarrow.py` is imported by it and breaks it (EXECUTED; 223 decision 6). The reference page lists the 13 as names not to give a stored file beside a script that imports pandas. Reason: CPython puts the folder first, so its `numpy.py` replaces numpy (EXECUTED); last, a stored file can supply only what the runtime does not have.
11. **Stored code is loaded from its source, and a run writes no bytecode.** With `local_imports` on, every folder but the runtime's is served by a finder that reads `.py` files alone (223 decision 7), so a `.pyc` planted beside a module never runs and no extension name is asked; the guest writes no `__pycache__` (223 decision 8; EXECUTED: no write-shaped call in any run). Reason: under the stock finder a planted bytecode file with a matching header ran in place of its source while every reader of the source saw other code (EXECUTED); with it, what a caller reads in `helpers.py` is what runs.
12. **An imported file runs with the rights of the caller who started the run, whoever wrote it.** `alice` running `/shared/s.py` imported `bob`'s `/shared/helpers.py`, and its code read `alice`'s `/work/alice-only.txt`; `bob` running the same script was refused that read (EXECUTED, the job probe, 3 and 3b). vfs adds no check of who wrote an imported file. So every caller who may write a folder can run code as every caller who runs a script in it, whether by a module the script names or by one of decision 10's names a runtime package looks for. Reason: a program has no rights of its own (the plan's one idea); an import is the same act as part 6's sourced file, whose writer is trusted by whoever sources it (part 6, Security); a check by writer would be a second rights model no verb has. Choice 2 gives the other side.

### What a run is and leaves

13. **Every run starts from a fresh instance of the starting image, and nothing of one run reaches the next.** No module, variable, file handle or random state survives (EXECUTED: an attribute set on `pandas` was gone at the next run; `random` and `os.urandom` differed). No `Session` is opened (the plan's choice 9), so 223 decision 14's import-once rule never spans two calls. Reason: one caller's run must leave nothing another caller's run can read.
14. **A traceback is the program's, passed unchanged, and names guest paths alone.** A stored file is named by its vfs path, a runtime module by `/usr/local/lib/python315.zip/...`, and the program by `/usr/local/bin/python.wasm`; no host path appeared in any output (EXECUTED). vfs rewrites nothing on standard error. Reason: wasiverse serves the runtime at guest paths (part 3 decision 25), and the caller's own paths are what a caller needs to fix a script.
15. **A script's start costs a counted number of file calls, pinned in a test.** A stored script that imports nothing costs 6 verb calls, 2 `stat` and 4 `read` of the script, and 23 of wasiverse's file calls; `-c` costs none; `import numpy` adds none; `import pandas` adds 16 `stat` calls of paths no caller stores, each `vfs.not_found`; `read_csv` adds three refused opens under `/sys/fs/cgroup` (EXECUTED, the start probe, with the prototype provider). With `local_imports`, each import of a top-level name the runtime and the folder lack adds one `stat` of the folder, and the first miss one `ls` (223 decision 11); with the stand-in, `import pandas` went from 22 verb calls to 49. `test_a_scripts_start_costs_six_verb_calls` pins the first count on the release, and `test_each_import_the_runtime_lacks_costs_one_stat_of_the_folder` the last. Reason: the plan's Cost rule; the plan's 50 file calls a run is a pandas script's start with the folder on.

### If wasiverse's build changes

16. **If the pinned release does not hold 223, this part lands without its sibling half; a rename changes one key.** The row is then `{"snapshot": True}`, decision 11's tests and every test of a sibling import are not written, and a stored script's `import helpers` answers `ModuleNotFoundError`, 1; they land with the commit that moves part 2's pin to a release that holds 223. A switch of another name changes the row's key alone. A release whose switch does not bring decision 7's source-only finder does not get the switch turned on: `test_a_planted_bytecode_file_never_runs` fails on it, so no pin reaches it. A host flag not beginning `-Xhost` changes `PYTHON_HOST_FLAG_PREFIX` alone. Reason: part 2 decision 14's rule, one place for each change of shape; the plan says the numpy and pandas half stands without 223.

## Cost

The multiplier is the verb call, about 150,000 a day and 20 a second at peak, with the plan's assumptions of 1,500 runs a day; this part takes the *assumption* that every run is a Python script, the costliest case.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| A script's start | per run | 6 verb calls, 23 file calls (EXECUTED) | 9,000 verb calls a day |
| `import pandas`, default image | per run that imports it | 16 more `stat` calls, each `vfs.not_found` | 22 verb calls a run; 33,000 a day |
| Each import the runtime lacks | per miss | one `stat` of the folder (223 decision 11) | `import pandas`: 49 verb calls a run with the stand-in; 73,500 a day, the plan's 75,000 |
| Decision 6's scan | per run of `python` | the leading words, once | in proportion to the words |
| Fuel of the start | per run | `print` 38 to 58 million; `import pandas` 4,787,172,798 (EXECUTED) | about a quarter of part 5's 20,000,000,000 |
| A pandas job, `read_csv`, a merge, a two-key `groupby`, `to_csv` | per run | 10,000 rows (282 KB): 4.9 billion fuel, 96 MiB, 29 verb calls; 100,000 rows (2.8 MB): 5.7 billion, 96 MiB, 31; 300,000 rows (8.5 MB): 7.6 billion, 128 MiB, 37 (EXECUTED) | inside part 5's defaults; fuel ends such a job near 1.5 million rows, extrapolated, not run |
| Memory | per place | least that ran: `print` 48 MiB, the jobs 96 to 128 MiB (EXECUTED) | 16 places × 128 MiB = 2 GiB, under part 5's 9.4 GiB sum of ceilings |
| The first run in a process | per process | part 2's verification and one load (part 2, EXECUTED there) | 197,205,324 bytes hashed once a process |

- **A read never waits on a run.** Every import and every data read is part 3's verb, on the file system's loop, committing nothing; a write is part 4's single commit.
- **No lock and no transaction is held across a run**, and nothing is added to a write, an index pass or a rebuild.
- **No designed cap.** No size of script, module or data is refused; the line's budgets bound a run.

## Security

A script and every file it imports are code a caller wrote, run as the caller who started the run.

- **What it reaches, as whom**: the caller's files at `/` through part 3's provider, each call a verb as the caller, judged by its rights, every policy and a session's guard; the runtime's read-only library at `/usr/local/lib` (part 6 decision 9 refuses it as a directory). A program sends no authority.
- **What it cannot reach**: a host directory, a host function, the host's environment (part 6 decision 12); a process, a socket (EXECUTED); the import path beyond the runtime and the folder (decision 9).
- **Code it did not write**: an imported file runs with the starter's rights (decision 12). The folder last keeps a stored file from replacing the runtime or numpy (decision 10); source only keeps a planted bytecode file from running (decision 11). What stays: a writer of a shared folder can plant a module the script names, or one of the 13 names `import pandas` asks for, and it runs as whoever runs a script there. A host that shares folders between callers and wants runs kept apart gives each caller a folder only it may write.
- **The runner's own flags**: a caller cannot turn on a host flag (decision 6).
- **Between runs**: nothing survives (decision 13). `hash()` of a string is the same in every run (EXECUTED); it carries no caller's data.

## Left as it is

- **The modes, flags and messages of the Python program**: wasiverse's, passed as they are (decision 5).
- **`python3 --help`**: part 7. **A `#!` line naming `python3`**: part 10.
- **A package image**: not made (decision 3, choice 1).

## Tests

Each is seen failing before its code, counts or states, and reads no clock. In `tests/programs/test_python.py`, with no program's files, part 6's doubles of `wasiverse.catalog` and `wasiverse.run_async`:

- `test_the_python_row_turns_on_local_imports_and_names_the_starting_image`: `PROGRAM_KEYWORDS["python"]` equals `{"local_imports": True, "snapshot": True}`, cannot be assigned to, and is disjoint from `CLOSED_KEYWORDS`; no other row names either key.
- `test_a_python_run_is_handed_the_row_under_either_word`: `exec` of `/bin/python3` and of `/bin/python` hands the double exactly part 6's keywords, the budget's, `local_imports=True` and `snapshot=True`; `exec` of `/bin/perl` hands neither.
- `test_every_way_of_naming_a_program_reaches_wasiverse_unchanged`: a script with words, `-c`, `-m`, `-`, no words with `stdin=b"print(1)"`, `-V` and `-u -X dev -c`: the double sees each `argv` and `stdin` as given.
- `test_a_host_flag_among_the_leading_options_is_refused_before_a_place`: `["-Xhost-results", "-c", "1"]`, `["-u", "-Xhost-results=figures", "-c", "1"]` and `["-X", "dev", "-Xhost-local"]` answer `vfs.invalid`, 2, with `PLACES.acquire` and the double each called zero times; `["-c", "1", "-Xhost-results"]`, `["-X", "host-results", "-c", "1"]` and `perl -Xhost-results` reach the double once each.

In `tests/programs/test_python_runs.py`, marked `programs("python")` and `slow`, through `exec` and `cli`, `alice` granted `read_write` at `/work`, `bob` at `/shared` with her, the posture `none` at `/`:

- `test_a_script_reads_a_csv_with_pandas_and_writes_a_result_as_its_caller`: `cd /work; python3 report.py` typed in a line and `exec("/bin/python3", ["report.py"], cwd="/work")` each print the totals, store `/work/out.csv`, and leave one `exec` row with a `read` of `sales.csv` and a `write` of `out.csv` beneath it.
- `test_a_stored_file_imports_the_file_beside_it`: the script's `from helpers import clean`; a package with a relative import; `python3 -m helpers` and `python3 -c "import helpers"` with `cwd="/work"`; `helpers.__file__` is `/work/helpers.py`; `-c "import helpers"` with `cwd="/"` answers `ModuleNotFoundError`, 1.
- `test_a_file_the_caller_may_not_read_is_refused_inside_the_program`: a script opening `/private/x.csv` exits 1 with `FileNotFoundError` errno 44, its output holds nothing of the file, and the `Run` holds the kept refusal.
- `test_a_run_is_ended_by_its_budget`: under `shell_budgets` of `fuel` 1,000,000,000 the pandas script answers 137, the fuel line; under `verb_calls` 10, 137, the verb-calls line; under `module_memory_bytes` 48 MiB it exits 1 by itself.
- `test_a_scripts_start_costs_six_verb_calls`: a script of `print(1)`: 6 verb calls beneath the `exec` row, 2 `stat` and 4 `read`, and a spy on the provider's methods counting 23 calls; `-c "print(1)"`: zero of each.
- `test_each_import_the_runtime_lacks_costs_one_stat_of_the_folder`: a script importing `helpers` and one importing `helpers` and 20 absent names inside `try`: the second makes exactly 20 more `stat` calls of `/work`, and no other call.
- `test_a_stored_file_never_shadows_the_runtime_or_numpy`: stored `random.py`, `json.py`, `numpy.py` and `pandas.py` beside a script importing all four: each `__file__` is under `/usr/local/lib/python315.zip`; `python3 -m json` with `cwd="/work"` runs the runtime's.
- `test_a_planted_bytecode_file_never_runs`: a `.pyc` made by the guest with `helpers.py`'s header, stored at `/work/__pycache__/helpers.cpython-315.pyc`: the source's result is printed, no file call names a path holding `__pycache__` or ending `.so`, and the run made no `write`, `mkdir`, `delete` or `move`.
- `test_another_callers_file_runs_with_the_rights_of_who_started_the_run`: the job probe's cases 3 and 3b.
- `test_nothing_survives_from_one_run_to_the_next`: the shadow probe's case 5, by `alice` and then `bob`.
- `test_a_traceback_names_no_host_path`: a `ZeroDivisionError` in a stored script and a `FileNotFoundError` inside pandas: standard error names `/work/` and `/usr/local/lib/python315.zip/`, and no part of `wasiverse.artifact_dir()`, the program store's path or the working directory of the test process.

Part 5's `test_pandas_reads_a_csv_within_the_default_budget` holds the memory and fuel of a job under the defaults.

## Scope

In: `src/vfs/programs/words.py` (the `python` row of `PROGRAM_KEYWORDS`, `PYTHON_HOST_FLAG_PREFIX`, decision 6's row of `run_word`'s refusals); `tests/programs/test_python.py` and `tests/programs/test_python_runs.py`; `documentation/reference/programs.md`. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and `scripts/docs.sh check`; its CI is the gate. It waits on part 6 and on a release holding 223 for its sibling half (decision 16).

Out:

- `--help`: part 7. A `#!` line: part 10. The door, `results` and `figures`: part 13 and left out.
- A package image, and a row that reads a run's budget: choice 1.
- `node`'s row: part 11.

## What the docs must say

- `documentation/reference/programs.md` gains "Python": the words; the modes and flags of decision 5; that numpy and pandas are in the runtime and nothing is installed; the folder, last, served from source and never written to; the 13 names; that an imported file runs with the rights of the caller who runs the script, so a shared folder trusts every writer; that no run keeps anything; what a start costs in verb calls and that `import pandas` spends about a quarter of the default fuel.
- The glossary's "Wasiverse word" keeps `python3` as an example.

## Not checked

- 222 and 223 are not built: `cwd=`, `local_imports`, the source-only finder, the folder for `-c` and `-m`, and the flag of 223 decision 9 were never run. The stand-in appended the folder from the script, so its counts are the stock finder's, which reads `__pycache__` and the source-only finder does not.
- Part 6 is not built: no run went through `exec` or a line; the prototype provider ran on the file system's loop, with no thread hop and no session.
- The exact counts of decision 15 were measured on the prototype, not on parts 3 and 4's provider; the release's are the test's.
- The compile of `python-snapshot.wasm` into an empty cache was not run; the cache was warm.
- Postgres was not run; the store was SQLite in memory.
- The 1.5 million rows at which fuel ends a job is extrapolated from three sizes.

## Choices to confirm

1. **The starting image.** The side taken: wasiverse's `python-snapshot.wasm` (decision 3). The other side makes one package image a process, `make_package_snapshot(("numpy", "pandas"), root=False)` at the first run of `python`, with no mount, caller or environment, as the Python guest's decision 13 did. Measured: `import pandas` from 4,787,172,798 fuel to 4,695,225, its verb calls from 22 to 6 and, with the folder on, from 49 to 6, since pandas then asks the folder for nothing (EXECUTED); the 10,000-row job from 4.9 billion fuel to 0.14 billion and 29 verb calls to 13; at a cost of about 4.6 billion fuel and 71,172,096 bytes held once a process. It needs what this part cannot change: wasiverse refuses the image where `memory_bytes` is below its size (EXECUTED), so the row must read the run's `memory_bytes` and fall back to `snapshot=True` below it, which part 6's static table cannot; part 6's call site would pass the budget to a function of this part.
2. **An import of a file another caller wrote.** The side taken: it runs with the starter's rights, as a sourced file does (decision 12). The other side refuses an import of a file whose last writer is not the caller, which no verb answers today and which also refuses a team's shared helper.
3. **What is refused of the runner's flags.** The side taken: any leading word beginning `-Xhost` (decision 6). The other side refuses the exact spellings of the release, narrower and changed with each new flag.

## One line

`python3` runs a stored script, `-c`, `-m` or standard input on wasiverse's checked starting image with `local_imports` on, so numpy and pandas come from the runtime, the file beside a script is imported from its source after the runtime's names and with the rights of the caller who started the run, a caller cannot pass the runner's flags, no run leaves anything for the next, and a script's start costs 6 verb calls, pinned in a test.
