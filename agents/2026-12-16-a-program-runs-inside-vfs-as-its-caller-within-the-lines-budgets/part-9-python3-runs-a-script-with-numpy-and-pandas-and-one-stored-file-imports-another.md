# `python3` runs a stored script with numpy and pandas as its caller, and one stored file imports the file beside it

A draft, written on 2026-12-17, reviewed twice ([the review](reviews/part-9-spec-review.md)) and amended on 2026-12-17 to answer each reading, the second reading's fix text written in as given; nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 9 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), the part the 0.1.0 promise names first. It is written from [the Python guest](../2026-11-25-the-python-guest-runs-over-wasi-python-as-the-caller/spec.md), read as evidence of intent, and from wasiverse's specifications 222 and 223, reviewed and not built. A line marked READ was read in the named file. EXECUTED names a probe under [probes/part-9/](probes/part-9/), each beside its output, run in the vfs environment with the built wasiverse put on the path, through [a prototype of parts 3 and 4's provider](probes/part-9/part_9_prototype_caller_files.py) over vfs's verbs: [what a script's start costs](probes/part-9/part_9_what_a_scripts_start_costs_in_file_calls.py) (the start probe), [what each way of naming a program does](probes/part-9/part_9_what_each_way_of_naming_a_program_does.py) (the modes probe), [what a stored file can shadow and what survives a run](probes/part-9/part_9_what_a_stored_file_can_shadow_and_what_survives_a_run.py) (the shadow probe), and [a pandas job end to end as its caller](probes/part-9/part_9_a_pandas_job_end_to_end_as_its_caller.py) (the job probe); and the review's two, [what a folder script, a zip, a lazy import and matplotlib do](probes/part-9/review_what_a_folder_script_a_zip_a_lazy_import_and_matplotlib_do.py) (the attack probe, re-run for this amendment with the same output) and [where a pandas job meets part 5's defaults on each image](probes/part-9/review_where_a_pandas_job_meets_part_5s_defaults_on_each_image.py) (the defaults probe).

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
- **`from helpers import clean` reads `/work/helpers.py` as the caller**, from source, and a file beside a script never takes the name of the runtime's module, numpy's or pandas'.
- **Every file call is a verb judged as the caller**, a library's own writes included, and the run ends at the line's budgets (parts 3 to 6).
- **No run's memory reaches the next**, and nothing of the host reaches the program.

## Builds on

- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, fit to build: `run_word` and its refusals (decision 9), `PROGRAM_KEYWORDS` and `CLOSED_KEYWORDS` (11, 12), the words unchanged (13), `cwd` (14), the environment (15), input gathered whole (8), kept refusals as warnings (20). This part adds the `python` row and one refusal.
- **[Part 7](part-7-every-wasiverse-word-is-listed-in-bin-with-its-manual.md)**, fit to build: `python3 --help` prints the manual; `-h` is the program's (decision 10).
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, reviewed: `memory_bytes` 256 MiB and `fuel` 20,000,000,000 (decisions 5, 6), the input bound (12), `ENDS` (23).
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, reviewed: `store.check_python_set` over four files, `python-snapshot.wasm` among them (decision 15); one load a process (20, 21); the marker `programs("python")` (27).
- **Parts [3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) and [4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**, reviewed: each file call one verb as the caller, the errno table, a write committed at a close.
- **wasiverse at `b79f2eb`**: the guest reads its words as CPython does (READ, `recipes/reactor_bootstrap.py:255-345`); it runs isolated, with no `site` and no bytecode written (READ, `recipes/reactor_main.c:599-601`); `snapshot=True` runs `python-snapshot.wasm`, `False` the plain `python.wasm` (READ, `python/wasiverse/_runner.py:831`, `:854`); `-Xhost-results` among the leading words is refused with `ValueError` (READ, `python/wasiverse/_results.py:31-32`, `:45-52`).
- **wasiverse's specification 222**, through part 6: one `cwd`, entered by one counted `stat` but at `/` (decision 7).
- **wasiverse's specification 223**, reviewed twice, not built. Quoted in short: 1, "one switch, `local_imports`", off by default; 2, the folder is the script's, and "for `-c`, `-m`, standard input and a session it is the working directory", while "a script that is itself a folder or a zip is its own entry, first on the path"; 3, "the folder `/` is never added"; 5, "the folder comes last"; 6, "a name the runtime lacks can come from the folder", and a package with no `__init__.py` "gains the modules of a same-named folder"; 7, "stored code is loaded from source", but "a zip archive is one stored file and is read as CPython reads it"; 8, "nothing is written"; 9, "the host refuses the flag"; 11, "a miss costs one file call"; 12, turn the switch on "only where whoever names the program may trust its folder"; 13, only the Python program takes it. If the build changes the shape, decision 18 holds.

## What this part asks of wasiverse

1. **Specification 223 built, in the release part 2's decision 1 pins.** The built wheel has no `local_imports` (READ, `tests_wasiverse/public_api.txt:70`). While it is not met, decision 18 holds: the numpy and pandas half is built and the sibling import is not.
2. **223's host flag spelled with the prefix `-Xhost`, as the results flags are** (`_results.py:31-32`). vfs refuses that prefix in a caller's words (decision 6); a flag of another spelling would reach wasiverse's own `ValueError` and answer `vfs.internal`. While it is not known, decision 6's constant is written from the release's text.

wasiverse's repository is changed by its own work; this part edits nothing there.

## Terms

The plan's terms hold, and those of parts 2 to 7. This part adds four.

- **The Python program**: the catalogue program `python`, run by the words `python` and `python3`.
- **The folder**: the one directory 223 decision 2 adds last to the import path: a script's own folder, or the run's directory for `-c`, `-m` and standard input.
- **A sibling import**: an import that the folder serves.
- **The starting image**: the memory a Python instance starts from: `python-snapshot.wasm`, the plain `python.wasm`, or a `Snapshot` made by running code.

## The problem

Part 6 runs `python3` with no row of its own: a stored file cannot import the file beside it, which the promise names, and the starting image, the folder's place, the modes and the flags are wasiverse's defaults by accident. A script is code a caller wrote; with sibling imports on, an `import` runs a file from a folder others may write, and a library writes files the caller never asked for. At the reference deployment every one of a run's file calls is a verb call, about 1,500 runs a day of up to 50 calls, so the start of a script is paid on every run and must be counted.

## Decisions

### The row

1. **`PROGRAM_KEYWORDS["python"]` is `MappingProxyType({"local_imports": True, "snapshot": True})`, in `src/vfs/programs/words.py`.** It is the only row this part adds, and no other row names either key. Reason: the plan's row for this part; part 6 decision 12 leaves each program's keywords to one row, and a test holds them apart from `CLOSED_KEYWORDS`.
2. **`local_imports` is on for every run of the Python program, under either word and in every mode.** This departs from 223 decision 12's advice, to turn the switch on "only where whoever names the program may trust its folder"; decision 13 and the reference page carry that advice to the host. Reason: ruled 2026-12-16, a stored file imports the file beside it; 223 decision 13 makes the switch the Python program's alone, under any of its names. The switch also brings the source-only rule (decision 12), so turning it on narrows what runs.
3. **The starting image is wasiverse's `python-snapshot.wasm`, named as `snapshot=True`.** Not the plain binary: it is a 111 MB file outside part 2's check of four files, and it asked the provider for 8 more paths at start (EXECUTED). Not a package image: wasiverse refuses one before the run where `memory_bytes` is below its 71,172,096 bytes (EXECUTED), and part 6's row cannot hold a value made at the first run (choice 1). It is written although it is the default, so a changed default does not move vfs onto an unchecked file. Reason: part 2 decision 15 checks `python-snapshot.wasm` before every run of `python`, so the image that runs is the one checked.
4. **The row names nothing else.** No `import_path` (part 6 closes it), no `results`, `figures` or `determinism`, and no variable: the environment is part 6 decision 15's. Reason: `results=True` would send a `-c` program's last value to the host; `determinism` would fix every caller's clock and seed.

### What each way of naming the program does

5. **vfs reads no word of a Python run but decision 6's, and each mode is CPython's as wasiverse's start reads it** (EXECUTED, the modes probe, but for the folder). With 222 and 223 built, and beyond 222 decision 7's one `stat` of a directory other than `/`, which every mode pays:

    | The words | What runs | The folder | File calls before the program's own |
    |---|---|---|---|
    | `script [args]` | the stored file, read as the caller; `sys.argv` is `[script, *args]` | the script's folder, a relative name resolved against `cwd` | 6 verb calls (EXECUTED; decision 17) |
    | `folder [args]`, `file.zip [args]` | its `__main__.py` | the folder or zip itself, first (decision 11), and no folder last | the reads of `__main__.py`, and one `ls` of a folder (EXECUTED, the attack probe, A) |
    | `-c CODE [args]` | `CODE`; `sys.argv` `['-c', *args]` | `cwd` | none (EXECUTED) |
    | `-m MOD [args]` | the module, from the runtime or, failing that, the folder | `cwd` | one `stat` of the folder for a module the runtime lacks (223 decision 11) |
    | none, or `- [args]` | the program read from standard input | `cwd` | none |
    | `-V`, `--version` | prints the version, 0 | | none |
    | `--help` | the manual, by part 7 decision 10 | | none |
    | `-u`, `-I`, `-E`, `-s`, `-B`, `-X opt` before the mode | taken; only `-u` changes anything | | none |
    | any other option: `-h`, `-i`, `-O`, `-W`, `-q` | "unknown option", 2 | | none |

    No folder is added where it is `/` (223 decision 3), so `-c` at `/` imports nothing stored. Reason: the guest parses its own words (223 decision 2); a second parser in vfs could disagree.
6. **A word beginning `-Xhost` among the leading options of a Python run is refused before a place, `vfs.invalid`, 2, "exec args: options beginning -Xhost are reserved by the program runner".** The leading options are scanned as wasiverse scans them: from the first word, stopping at `-c`, `-m`, `-` or the first word not beginning `-`, with `-X` taking the next word as its value (`_results.py:45-52`). `PYTHON_HOST_FLAG_PREFIX: Final = "-Xhost"` is a constant of `words.py`. The check is one row of part 6 decision 9's table, after the `PYTHON_RUNTIME_DIR` row. For the `python` program it refuses the prefix. For every other program it refuses the two exact words wasiverse refuses, `-Xhost-results` and `-Xhost-results=figures`, found by the same scan, with the same answer: wasiverse makes its check for every program (READ, `_runner.py:959`; EXECUTED for `perl` by part 11's probe), so without the row `node -Xhost-results x.js` answered `vfs.internal`, and the prefix is not refused there because another program may give `-X` a meaning of its own. Widened to every program on 2026-12-17, from a fact part 11 found. For Python, `-c 1 -Xhost-results` is the program's word and runs, and so does `-X host-results`, an ignored `-X` value in the guest (`reactor_bootstrap.py:274-279`). This adds that one row to part 6 decision 9 and changes no other. Reason: wasiverse refuses its own flags with `ValueError` (READ, `_results.py:49`; 223 decision 9), which part 5 answers as `failed`, `vfs.internal`, a fault of vfs's; the caller's words are the caller's error, as part 6 decision 9 refuses `_PYTHON_` variables.
7. **A script is read as the caller, and needs no executable bit.** Each open of it is one `read` judged as the caller (part 3 decision 9). A script the caller cannot read gives the program's own answer, "can't open file … [Errno 44]", status 2 (EXECUTED), and the refusal is a warning of the `Run` (part 6 decision 20). Reason: `python3 s.py` names a file to read, as `bash s.sh` does; running a stored file by its own bit is part 10's.
8. **A program read from standard input is the gathered input, whole.** `echo 'print(1)' | python3` runs `print(1)`; input past 16 MiB answers 137 before the run (part 5 decision 12); `python3` with no input connected is handed `stdin=None` and exits 0 (EXECUTED). There is no interactive prompt: `-i` answers 2. Reason: ruled 2026-12-16, input is gathered whole; part 6 decision 8.

### Where code is found

9. **A run imports from the runtime's library, from a folder or zip named as the script, and from the folder, and from nowhere else.** The library is `/usr/local/lib/python315.zip`, which holds numpy and pandas; `PYTHONPATH`, `PYTHONSTARTUP`, `PYTHONUSERBASE`, a user `site` and `HOME` add nothing (EXECUTED; part 6's home probe); a program may still add a stored folder to `sys.path` itself, which is its own code's act. No run installs a package: `pip` and a writable library are left out (the plan). Reason: the import path is the one place a program's code comes from, and it is closed to everything but what the caller names.
10. **The folder comes last, so a file beside a script never takes the name of the runtime's module, numpy's or pandas'; a name the runtime lacks is looked for in the folder whenever code asks for it, at import or later.** A stored `random.py`, `json.py`, `numpy.py` or `pandas.py` beside a script is never imported by that name, and `-m json` runs the runtime's (EXECUTED, the stand-in; 223 decision 5). `import pandas` asks 13 names at import, `pyarrow`, `numexpr`, `bottleneck`, `fcntl`, `grp`, `pwd`, `nt`, `msvcrt`, `_decimal`, `_hashlib`, `_interpreters`, `_winapi` and `_wmi`, and a stored `pyarrow.py` is imported by it and breaks it (EXECUTED; 223 decision 6). pandas asks more when a reader needs an optional dependency, at the call: `fsspec` for an `s3://` path, `sqlalchemy` for `read_sql`, `fastparquet` for that engine (EXECUTED, the attack probe, C); any library may do the same. A stored folder named `mpl_toolkits`, the runtime's one package with no `__init__.py`, adds modules to it (223 decision 6). There is no fixed list: the reference page states the rule and gives these as examples. Reason: CPython puts the folder first, so its `numpy.py` replaces numpy (EXECUTED); last, a stored file can supply only what the runtime does not have, and which names a library asks is the library's, at any moment of the run.
11. **A script that is a folder or a zip is its own program, first on the path, and vfs runs it as CPython does.** `python3 /work/proj`, a folder holding `__main__.py`, puts `/work/proj` first, so a module inside it takes any name, numpy's and pandas' included (EXECUTED, the attack probe, A); `python3 /work/tool.zip` does the same with the zip (223 decision 2). vfs refuses neither and adds no check. Reason: whoever names a folder or a zip as the script names everything in it as the program, as a caller who runs `s.py` runs every line of it; refusing would need a `stat` before the place and refuse a layout CPython runs. Choice 3 gives the other side.
12. **Stored code in a folder is loaded from its source, and the guest writes no bytecode; a zip is read as CPython reads it, bytecode first.** With `local_imports` on, every folder but the runtime's, a folder script and its sub-packages included, is served by a finder that reads `.py` files alone (223 decision 7), so a `.pyc` planted in a `__pycache__` never runs and no extension name is asked; the guest writes no `__pycache__` (223 decision 8). A zip, run as a script or put on `sys.path` by a program, is one stored file read as CPython reads it: a `helpers.pyc` inside it runs in place of the `helpers.py` beside it (EXECUTED, the attack probe, B; 223 decision 7). Reason: under the stock finder a planted bytecode file ran in place of its source while every reader of the source saw other code (EXECUTED); in a folder, what a caller reads in `helpers.py` is what runs; in a zip, the bytecode is in the same stored file as its source, so whoever could plant it could change the source too.
13. **An imported file runs with the rights of the caller who started the run, whoever wrote it, by every route of decisions 10 to 12.** `alice` running `/shared/s.py` imported `bob`'s `/shared/helpers.py`, and its code read `alice`'s `/work/alice-only.txt`; `bob` running the same script was refused that read (EXECUTED, the job probe, 3 and 3b). This holds for `-c`, `-m` and standard input, whose folder is the working directory: `python3 -c 'import pandas'` typed in `/shared` imports a stored `/shared/pyarrow.py`, with no stored script named. vfs adds no check of who wrote an imported file, and cannot tell which names a library will ask. So every caller who may write a folder can run code as every caller who runs Python in it. Reason: a program has no rights of its own (the plan); an import is part 6's sourced file again; a check by writer would be a second rights model no verb has. 223 decision 12's advice passes to the host through the reference page: a host that shares a folder between callers gives each caller a folder only it may write to run in. Choice 2 gives the other side.

### What a run is and leaves

14. **Every run starts from a fresh instance of the starting image, and nothing of one run's memory reaches the next.** No module, variable, file handle or random state survives (EXECUTED: an attribute set on `pandas` was gone at the next run; `random` and `os.urandom` differed). No `Session` is opened (the plan's choice 9), so 223 decision 14's import-once rule never spans two calls. A file a run writes, a library's cache included (decision 15), is the caller's file and outlives the run, as any write does. Reason: one caller's run must leave nothing in memory another caller's run can read; a file is judged by the verbs.
15. **A library's own files are the caller's writes, and vfs names no cache folder.** `import matplotlib.pyplot` needs a writable folder. It asks to make `$HOME/.matplotlib` and keeps its font cache there across runs (EXECUTED, the attack probe, D1 to D4). Failing that, it tries `$TMPDIR`, `/tmp`, `/var/tmp`, `/usr/tmp` and the working directory, in order, by one test `write` and `delete` each. In the first it can write, it makes a folder `matplotlib-<random>`, writes its cache and a lock there, and deletes them all at the run's end: about nine changing verb calls on every run, four of them `delete`s that each leave a row in the trash (EXECUTED, [the review's round 2 probe](probes/part-9/review_r2_what_matplotlib_leaves_when_mkdir_and_delete_are_verbs.py), T1, T2 and W). Through a session that folder is the session's `TMPDIR`; in a line it is often the working directory. Only a caller who may write none of these gets exit 1. Each is a verb as the caller, refused where the caller may not write. The row hands no `MPLCONFIGDIR` (decision 4); `HOME` and `TMPDIR` are part 6 decision 15's: under `env=None`, `HOME=/`, so the cache is `/.matplotlib`, one folder for every caller who may write `/` and read by every later run that imports matplotlib as data. A caller keeps its cache its own by handing `HOME` or `MPLCONFIGDIR` naming a folder of its own; spec 5 part 18's caller's `HOME`, which part 6 adopts when it lands, makes that the default. Reason: a write from inside a program is the caller's act whoever's code asked for it (part 4); vfs cannot know each library's cache variable, and the environment is part 6's (choice 4).
16. **A traceback is the program's, passed unchanged, and names guest paths alone.** A stored file is named by its vfs path, a runtime module by `/usr/local/lib/python315.zip/...`, and the program by `/usr/local/bin/python.wasm`; no host path appeared in any output (EXECUTED, every probe). Reason: the caller's own paths are what a caller needs to fix a script.
17. **A script's start costs a counted number of file calls, pinned in a test.** A script that imports nothing costs 6 verb calls at `cwd` `/`, 2 `stat` and 4 `read` of the script, and 23 of wasiverse's file calls; at any other directory 7, the seventh 222 decision 7's `stat` of it. `-c` costs none at `/` and one elsewhere; `import numpy` adds none; `import pandas` adds 16 `stat` calls of `/usr`, `/etc` and zoneinfo paths, each asked as the caller, so a file stored there by whoever may write `/usr` or `/etc` is read by the run as data; `read_csv` adds three refused opens under `/sys/fs/cgroup` (EXECUTED, the start probe, with the prototype provider). With `local_imports`, each top-level name the runtime and the folder lack adds one `stat` of the folder, and the first miss one `ls` (223 decision 11); with the stand-in, `import pandas` went from 22 verb calls to 49. Reason: the plan's Cost rule; the plan's 50 file calls a run is a pandas script's start with the folder on.

### If wasiverse's build changes

18. **If the pinned release does not hold 223, this part lands without its sibling half; a rename changes one key.** The row is then `{"snapshot": True}`, decision 12's tests and every test of a sibling import are not written, and a stored script's `import helpers` answers `ModuleNotFoundError`, 1; they land with the commit that moves part 2's pin to a release that holds 223. Until then a folder script's `__pycache__` and a folder a program adds to `sys.path` are read with their bytecode (223 decision 12), and the reference page says so. A switch of another name changes the row's key alone. A release whose switch does not bring the source-only finder does not get the switch turned on: `test_a_planted_bytecode_file_never_runs` fails on it, so no pin reaches it. A host flag not beginning `-Xhost` changes `PYTHON_HOST_FLAG_PREFIX` alone. Reason: part 2 decision 14's rule, one place for each change of shape; the plan says the numpy and pandas half stands without 223.

## Cost

The multiplier is the verb call, about 150,000 a day and 20 a second at peak, with the plan's assumptions of 1,500 runs a day; this part takes the *assumption* that every run is a Python script, the costliest case.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| A script's start | per run | 6 verb calls at `/`, 7 elsewhere; 23 file calls (EXECUTED; 222 decision 7) | 9,000 to 10,500 verb calls a day |
| `import pandas`, default image | per run that imports it | 16 more `stat` calls, each `vfs.not_found` | 22 verb calls a run; 33,000 a day |
| Each name the runtime lacks | per miss | one `stat` of the folder (223 decision 11) | `import pandas`: 49 verb calls a run with the stand-in; 73,500 a day, inside the plan's 75,000 |
| A library's cache | per run that imports matplotlib | with a usable `$HOME`, a `mkdir`, two `write` and a `delete` at the first run; without one, a refused `mkdir`, two `mkdir`, three `write` and four `delete` on every run (EXECUTED) | in proportion to the runs that plot; four trashed rows a run without a usable `$HOME` |
| Decision 6's scan | per run of `python` | the leading words, once | in proportion to the words |
| Fuel of the start | per run | `print` 38 to 58 million; `import pandas` 4,787,172,798 (EXECUTED) | about a quarter of part 5's 20,000,000,000 |
| A pandas job, `read_csv`, a merge, a two-key `groupby`, `to_csv` | per run | 10,000 rows: 4.9 billion fuel, 96 MiB, 29 verb calls; 300,000 rows: 7.6 billion, 128 MiB, 37; 1,000,000 rows (28.2 MB): 14.0 billion, 55 (EXECUTED; the defaults probe) | inside part 5's defaults; fuel ends it near 1.65 million rows, by the slope, not run |
| Memory | per place | least that ran: `print` 48 MiB, the jobs 96 to 128 MiB (EXECUTED) | 16 places × 128 MiB = 2 GiB, under part 5's 9.4 GiB sum of ceilings |
| The first run in a process | per process | part 2's verification and one load (part 2, EXECUTED there) | 197,205,324 bytes hashed once a process |

- **A read never waits on a run, and no lock or transaction is held across one**: every import and read is part 3's verb, a write part 4's single commit; nothing is added to a write, an index pass or a rebuild.
- **No designed cap.** No size of script, module or data is refused; the line's budgets bound a run.

## Security

A script and every file it imports are code a caller wrote, run as the caller who started the run.

- **What it reaches, as whom**: the caller's files at `/` through part 3's provider, each call a verb as the caller, judged by its rights, every policy and a session's guard; the runtime's read-only library.
- **What it cannot reach**: a host directory, a host function, the host's environment (part 6 decision 12); a process, a socket (EXECUTED); the import path beyond decision 9's.
- **What vfs prevents**: a file beside a script replacing the runtime, numpy or pandas (decision 10); a planted bytecode file in a folder running, once the pin holds 223 (decisions 12 and 18); a caller turning on a runner's flag (decision 6); one run's memory reaching the next (decision 14).
- **What vfs cannot prevent, and a caller must know**: any file in the folder a run imports from runs with the rights of whoever runs Python there, whoever wrote it (decision 13). A writer of that folder can plant a module a script names, or any name a library asks for at import or later, `pyarrow` and `fsspec` among them; with `-c`, `-m` or standard input the folder is the working directory, so no script need be named. A folder or zip named as the script comes first and its modules take any name, and a zip's bytecode runs (decisions 11, 12). A library writes its own files as the caller: under `HOME=/` matplotlib's font cache is one file for every caller who may write `/`, data a planted copy can make wrong, and without a usable `HOME` it makes and deletes a cache folder in `$TMPDIR` or the working directory on every run (decision 15). The host's answer is a folder only the caller may write, to run in and to name as `HOME`.
- **Between runs**: nothing in memory survives (decision 14). `hash()` of a string is the same in every run because wasiverse fixes the seed at 0 in its image (READ, `reactor_main.c:602-605`); data shaped to collide slows a run, which its fuel and deadline end.

## Left as it is

- **The modes, flags and messages of the Python program**: wasiverse's, passed as they are (decision 5).
- **`HOME`, `TMPDIR` and every variable**: part 6 decision 15's (decision 15).
- **`python3 --help`**: part 7. **A `#!` line naming `python3`**: part 10.
- **A package image**: not made (decision 3, choice 1).

## Tests

Each is seen failing before its code, counts or states, and reads no clock. In `tests/programs/test_python.py`, with no program's files, part 6's doubles of `wasiverse.catalog` and `wasiverse.run_async`:

- `test_the_python_row_turns_on_local_imports_and_names_the_starting_image`: `PROGRAM_KEYWORDS["python"]` equals `{"local_imports": True, "snapshot": True}`, cannot be assigned to, and is disjoint from `CLOSED_KEYWORDS`; no other row names either key.
- `test_a_python_run_is_handed_the_row_under_either_word`: `exec` of `/bin/python3` and of `/bin/python` hands the double exactly part 6's keywords, the budget's, `local_imports=True` and `snapshot=True`, and no `MPLCONFIGDIR` in `env`; `exec` of `/bin/perl` hands neither key.
- `test_every_way_of_naming_a_program_reaches_wasiverse_unchanged`: a script with words, a folder, a zip, `-c`, `-m`, `-`, no words with `stdin=b"print(1)"`, `-V` and `-u -X dev -c`: the double sees each `argv` and `stdin` as given.
- `test_a_host_flag_among_the_leading_options_is_refused_before_a_place`: `["-Xhost-results", "-c", "1"]`, `["-u", "-Xhost-results=figures", "-c", "1"]` and `["-X", "dev", "-Xhost-local"]` answer `vfs.invalid`, 2, with `PLACES.acquire` and the double each called zero times; so do `perl` and `node` with `["-Xhost-results", "x"]`, while `perl` with `["-Xhost-local", "x"]` reaches the program; `["-c", "1", "-Xhost-results"]`, `["-X", "host-results", "-c", "1"]` and `perl -Xhost-results` reach the double once each.

In `tests/programs/test_python_runs.py`, marked `programs("python")` and `slow`, through `exec` and `cli`, `alice` granted `read_write` at `/work`, `bob` at `/shared` with her, the posture `none` at `/`:

- `test_a_script_reads_a_csv_with_pandas_and_writes_a_result_as_its_caller`: `cd /work; python3 report.py` typed in a line and `exec("/bin/python3", ["report.py"], cwd="/work")` each print the totals, store `/work/out.csv`, and leave one `exec` row with a `read` of `sales.csv` and a `write` of `out.csv` beneath it.
- `test_a_stored_file_imports_the_file_beside_it`: the script's `from helpers import clean`; a package with a relative import; `python3 -m helpers` and `python3 -c "import helpers"` with `cwd="/work"`; `helpers.__file__` is `/work/helpers.py`; `-c "import helpers"` with `cwd="/"` answers `ModuleNotFoundError`, 1.
- `test_a_program_read_from_standard_input_runs`: `echo 'print(1)' | python3` typed in a line prints `1`; `python3` with no input exits 0.
- `test_the_import_path_is_the_runtimes_and_the_folder_alone`: a script run with `env` naming `PYTHONPATH=/work/lib`, `PYTHONSTARTUP=/work/start.py`, `PYTHONUSERBASE=/work/u` and `HOME=/work`, each file stored with a `print`: `sys.path` is the runtime's zip and `/work`, nothing stored is printed, and no file call names a path under `/work/lib`, `/work/u` or `/work/start.py`.
- `test_a_file_the_caller_may_not_read_is_refused_inside_the_program`: a script opening `/private/x.csv` exits 1 with `FileNotFoundError` errno 44, its output holds nothing of the file, and the `Run` holds the kept refusal.
- `test_a_run_is_ended_by_its_budget`: under `shell_budgets` of `fuel` 1,000,000,000 the pandas script answers 137, the fuel line; under `verb_calls` 10, 137, the verb-calls line; under `module_memory_bytes` 48 MiB, `python3 -c 'b = bytearray(64 << 20)'` exits 1 with `MemoryError`.
- `test_a_scripts_start_costs_a_counted_number_of_verb_calls`: a script of `print(1)` at `cwd="/"`: 6 verb calls beneath the `exec` row, 2 `stat` and 4 `read`, and a spy on the provider's methods counting 23 calls; at `cwd="/work"`: 7, 3 `stat`; `-c "print(1)"`: 0 at `/`, 1 at `/work`.
- `test_each_name_the_runtime_lacks_costs_one_stat_of_the_folder`: a script importing `helpers` and one importing `helpers` and 20 absent names inside `try`: the second makes exactly 20 more `stat` calls of `/work`, and no other call; a script calling `pd.read_csv("s3://b/x.csv")` beside a stored `fsspec.py` prints that file's line.
- `test_a_file_beside_a_script_never_shadows_the_runtime_or_numpy`: stored `random.py`, `json.py`, `numpy.py` and `pandas.py` beside a script importing all four: each `__file__` is under `/usr/local/lib/python315.zip`; `python3 -m json` with `cwd="/work"` runs the runtime's.
- `test_a_folder_or_zip_script_comes_first`: `python3 /work/proj`, a folder holding `__main__.py` and `numpy.py`, imports `/work/proj/numpy.py` as `numpy`; `python3 /work/tool.zip` holding `helpers.py` and `helpers.pyc` runs the bytecode.
- `test_a_planted_bytecode_file_never_runs`: a `.pyc` made by the guest with the source's header, planted in four places, the `__pycache__` beside the script, in a sub-package, of a folder script, and of a folder the program adds to `sys.path`: each run prints the source's result, no file call names a path holding `__pycache__` or ending `.so`, and the run made no `write`, `mkdir`, `delete` or `move`.
- `test_a_library_writes_its_cache_as_the_caller`: with `env` `HOME=/work`, `import matplotlib.pyplot` makes `/work/.matplotlib` and leaves `fontlist-v3.11.0.json` in it, each change a row beneath the `exec` row; with `HOME=/` and `TMPDIR=/work/tmp`, at `cwd="/work"`, it exits 0, its rows hold two `mkdir` and four `delete` under `/work/tmp/matplotlib-`, and no path remains under `/work/tmp`; with `env=None` at `cwd="/"`, no session and the posture `none` at `/`, it exits 1.
- `test_another_callers_file_runs_with_the_rights_of_who_started_the_run`: the job probe's cases 3 and 3b, and `python3 -c 'import pandas'` by `alice` at `cwd="/shared"` beside `bob`'s stored `pyarrow.py`, which prints its line.
- `test_nothing_survives_from_one_run_to_the_next`: the shadow probe's case 5, by `alice` and then `bob`.
- `test_a_traceback_names_no_host_path`: a `ZeroDivisionError` in a stored script and a `FileNotFoundError` inside pandas: standard error names `/work/` and `/usr/local/lib/python315.zip/`, and no part of `wasiverse.artifact_dir()`, the program store's path or the working directory of the test process.

The fifteen run about 35 programs, 15 importing pandas at about 1.5 s of one core each; all are `slow`. Part 5's `test_pandas_reads_a_csv_within_the_default_budget` holds the memory and fuel of a job under the defaults.

## Scope

In: `src/vfs/programs/words.py` (the `python` row of `PROGRAM_KEYWORDS`, `PYTHON_HOST_FLAG_PREFIX`, decision 6's row of `run_word`'s refusals); `tests/programs/test_python.py` and `tests/programs/test_python_runs.py`; `documentation/reference/programs.md`. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and `scripts/docs.sh check`; its CI is the gate. It waits on part 6 and on a release holding 223 for its sibling half (decision 18).

Out: `--help`, part 7; a `#!` line, part 10; the door, `results` and `figures`, part 13 and left out; a package image, choice 1; a cache variable, choice 4; `node`'s row, part 11.

## What the docs must say

`documentation/reference/programs.md` gains "Python":

- The words; the modes and flags of decision 5; that numpy and pandas are in the runtime and nothing is installed.
- The folder: last, served from source, never written to by the guest; that any name the runtime lacks is looked for there whenever code asks for it, with `pyarrow`, `fsspec`, `sqlalchemy`, `fastparquet` and `mpl_toolkits` as examples, not a list; that with `-c`, `-m` and standard input it is the working directory.
- That a folder or a zip named as the script comes first, its modules take any name, and a zip's bytecode runs.
- In plain words: every file in the folder a run imports from runs with the rights of the caller who runs Python there, whoever wrote it; vfs cannot prevent it; run only in a folder whose writers are trusted, and a host that shares folders gives each caller one only it may write.
- That a library writes its own files as the caller: matplotlib keeps its cache in `$HOME/.matplotlib`. Where it cannot, it makes and removes a cache folder on every run in `$TMPDIR` or the working directory, which leaves rows in the trash. `HOME` is `/` unless the call names one, and a caller hands `HOME` or `MPLCONFIGDIR` naming its own folder to keep one cache of its own.
- That no run keeps memory; a start's cost in verb calls; that `import pandas` spends a quarter of the default fuel.
- Until the pin holds 223, that a folder script's `__pycache__` is read with its bytecode (decision 18).

## Not checked

- 222 and 223 are not built: `cwd=`, `local_imports`, the source-only finder, the folder for `-c` and `-m`, and the flag of 223 decision 9 were never run. The stand-in appended the folder from the script, so its counts are the stock finder's, which reads `__pycache__` and the source-only finder does not. The seventh call of decision 17 is read from 222 decision 7, not run.
- Part 6 is not built: no run went through `exec` or a line; the prototype provider ran with no thread hop and no session, and refuses every `mkdir`, removal and rename; matplotlib's temporary-folder path was run only by the review's round 2 probe, which made `mkdir` and `delete` vfs verbs as the caller.
- The exact counts of decision 17 were measured on the prototype, not on parts 3 and 4's provider; the release's are the test's.
- Postgres was not run. The 1.65 million rows is by the slope of two sizes.

## Choices to confirm

1. **The starting image.** The side taken: wasiverse's `python-snapshot.wasm` (decision 3). The other side makes one package image a process, `make_package_snapshot(("numpy", "pandas"), root=False)` at the first run of `python`. Measured: `import pandas` from 4,787,172,798 fuel to 4,695,225, its verb calls from 22 to 6 and, with the folder on, from 49 to 6, since pandas then asks the folder for nothing at import (EXECUTED); 1,000,000 rows from 14.0 to 9.2 billion fuel, so a job runs past about 1.65 million rows on the default fuel (EXECUTED, the defaults probe); at a cost of about 4.6 billion fuel and 71,172,096 bytes held once a process. Where `memory_bytes` is below the image, wasiverse refuses it (EXECUTED): a fall-back to `snapshot=True` is one answer, 137 before the run another. Either needs a value made at the first run, which part 6's static table cannot hold and the plan keeps out of part 6's call site.
2. **An import of a file another caller wrote.** The side taken: it runs with the starter's rights, as a sourced file does (decision 13). The other side refuses an import of a file whose last writer is not the caller, which no verb answers today and which also refuses a team's shared helper.
3. **A folder or zip named as the script.** The side taken: run as CPython does, first on the path (decision 11). The other side refuses both, at the cost of a `stat` before the place and a layout CPython runs.
4. **A library's cache.** The side taken: vfs names no cache folder (decision 15). The other side hands `MPLCONFIGDIR` as the session's `TMPDIR` where the call names none, which changes part 6 decision 15, not this part's row.
5. **What is refused of the runner's flags.** The side taken: any leading word beginning `-Xhost` (decision 6). The other side refuses the exact spellings of the release, narrower and changed with each new flag.

## One line

`python3` runs a stored script, a folder, a zip, `-c`, `-m` or standard input on the checked starting image with `local_imports` on: numpy and pandas come from the runtime, a file beside a script is imported from source after the runtime's names, every imported file and every library's write runs as the caller who started the run, whoever wrote it, and a script's start costs 6 verb calls at `/` and 7 elsewhere, pinned in a test.
