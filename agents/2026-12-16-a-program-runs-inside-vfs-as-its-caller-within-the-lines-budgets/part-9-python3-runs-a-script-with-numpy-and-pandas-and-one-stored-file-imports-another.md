# `python3` runs as a fork of one image with every package loaded, and one stored file imports another

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for wasiverse 0.1.0 and for the ruling that Python starts from one image with every bundled package loaded. It is part 9 of [the plan](plan.md). Nothing is built, and this text has not been reviewed; [the review](reviews/part-9-spec-review.md) read the text of 2026-12-16, which git holds. It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe under [probes/release-0.1.0/](probes/release-0.1.0/), each beside its output.

## The outcome wanted

A caller keeps a Python script in vfs and runs it, from a line or from Python, over its own files.

```
$ cd /work
$ cat report.py
import pandas as pd
from helpers import clean
clean(pd.read_csv("sales.csv")).groupby("region")["total"].sum().to_csv("out.csv")
$ python3 report.py
$ cat out.csv
region,total
east,1200.0
west,950.0
```

- **numpy, pandas, scikit-learn, matplotlib and the rest of the 90 bundled packages are there and already loaded.** Nothing is installed, and nothing can be.
- **`from helpers import clean` reads `/work/helpers.py` as the caller.**
- **Every file call is a verb judged as the caller**, and the run ends at its budgets (parts 3 to 6).
- **No run's memory reaches the next**, and nothing of the host reaches the program.

## Builds on

- **Decided 2026-12-22**: Python starts from one snapshot with every package loaded, and forks of it are what run.
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**: the program store, and wasiverse's engine starting after a server's fork.
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, as the plan amends it: a program's memory is its own budget, 512 MiB.
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, as the plan amends it: the one call of `run_async`, the table of each program's keywords, the words, the directory and the environment.
- **Parts [3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) and [4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**: each file call one verb as the caller.
- **wasiverse 0.1.0**: `make_snapshot`, `Snapshot.save`, `Snapshot.load` and `Snapshot.check`; `run_async(snapshot=)`; `local_imports=`.

## Terms

- **The image**: the `Snapshot` of the `python` program taken once every bundled package is imported. It is 248,774,656 bytes of memory.
- **A fork**: one run started from the image, with its own copy of that memory.
- **The folder**: the one directory `local_imports` adds last to the import path: a script's own folder, or the run's directory for `-c`, `-m` and standard input. `/` is never added.
- **A loaded name**: a module already in memory in the image. The image holds 3,926 modules under 113 top-level names outside the standard library.

## The problem

With no image, `import pandas` costs 4,786 million instructions and about a second on every run, a quarter of a run's fuel, and each library an agent's script imports adds to it. The image pays that once.

An image is also a file that is run as every caller's Python, so where it comes from matters. A script is code a caller wrote, and with sibling imports on, an `import` runs a file from a folder others may write. What stored code can and cannot take the place of must be stated and held by tests.

## Decisions

### The image

1. **The image is `wasiverse.make_snapshot("python", packages=True, root=True)`.** `packages=True` imports every bundled package. `root=True` gives the making a private folder in which matplotlib keeps its font cache; without it the making fails (EXECUTED). No caller's file, variable or right is present when it is made.
2. **`vfs python-image <path>` makes it and saves it, and a host runs that when it builds its application, after the fill step.** The file is 98 MB. It downloads nothing: a program that is not downloaded is an error that names the fill step. Reason: making it took 8.3 s and loading it 1.1 s (EXECUTED), so it is made once an application and not once a process.
3. **A file system is given the file by the keyword `python_image`**, a path or `None`, and `vfs serve` and `vfs sh` by `--python-image` or `VFS_PYTHON_IMAGE`. Reason: the host names the file it built, and vfs guesses no folder.
4. **The image is loaded by the first `python3` run of a process, off the event loop, and kept.** File systems of one process that name one file share it. Runs that arrive meanwhile wait for the one load, each inside its own deadline; a run whose deadline passes answers 124, and the load goes on. Reason: a process that never runs Python holds no 237 MiB, and a server forks its workers before any run.
5. **With no file named, or with one another release made, the first run makes the image in memory.** It is kept for the process and written nowhere, and one `WARNING` on `vfs.programs` names the command of decision 2. Reason: Python works on a machine nobody prepared, at the cost of one slow first run a process.
6. **On POSIX, a file its group or others may write is not loaded**: it is treated as decision 5 treats a missing one, and the warning says why. Reason: a snapshot carries no signature (READ, wasiverse `docs/production.md:306`), and whoever writes it runs code with the rights of every caller of `python3`. The production page says the build alone writes it.

### A run is one fork

7. **Each `python3` run is one fork, handed as `snapshot=`, and it ends with the run.** No name, module, open file or random state reaches the next run or another caller's. `random`, numpy's generator, `uuid` and `os.urandom` each drew differently in two forks (EXECUTED). `hash()` of a string is the same in every run, as in wasiverse without an image. Reason: `python3 s.py` is a process wherever a caller has met it. The plan's choice 1 gives the other side.
8. **The Python row of part 6's table is `local_imports=True` and the image, and nothing else.** Part 6's table therefore takes a value made at the run, by an `async` function for each program that has a row.
9. **A run's memory is part 5's budget for a program, 512 MiB, of which the fork takes 237.** A budget below the image is refused by wasiverse with `ValueError`, so a host's figure under 256 MiB is refused when the file system is made. EXECUTED: at 256 MiB reading 100,000 rows of CSV failed inside pandas; at 512 MiB a job over 1,000,000 rows ended inside the default fuel.

### What each way of naming the program does

10. **vfs reads no word of a Python run but decision 11's.** The program reads its own words as CPython does:

    | The words | What runs | The folder |
    |---|---|---|
    | `script [args]` | the stored file, read as the caller; it needs no executable bit | the script's folder |
    | `folder [args]`, `file.zip [args]` | its `__main__.py` | the folder or zip itself, first |
    | `-c CODE [args]`, `-m MOD [args]` | the code, or the module | the run's directory |
    | none, or `-` | the program read from standard input, whole | the run's directory |

    There is no prompt: input is gathered before the run.
11. **A leading word beginning `-Xhost` is refused before the run**, `vfs.invalid`, 2, for `python`; for every other program the two exact words wasiverse refuses are. Reason: wasiverse keeps those flags for the embedder and raises `ValueError` for the ones it knows (EXECUTED), which would answer `vfs.internal`.

### What stored code can and cannot be imported

12. **A run imports from the image, from the runtime's library, then from the folder, and from nowhere else.** `PYTHONPATH`, `PYTHONSTARTUP` and `HOME` add nothing (EXECUTED).
13. **A stored file never takes a loaded name.** Stored `random.py`, `json.py`, `numpy.py`, `pandas.py` and `matplotlib.py` beside a script were never imported (EXECUTED). A stored `pyarrow.py`, which `import pandas` runs with no image, is not run at import (EXECUTED).
14. **A folder or a zip named as the script comes first on the path, but its modules cannot take a loaded name either.** A `numpy.py` inside such a project gave the bundled numpy (EXECUTED). This departs from CPython, where the project's own wins, and the reference page says so. Reason: the module is already in memory, and unloading it would break the packages that hold it.
15. **A name the runtime lacks is looked for in the folder whenever code asks for it.** `pd.read_csv("s3://...")` ran a stored `fsspec.py` (EXECUTED). There is no fixed list of such names.
16. **Stored code in a folder is read from its source.** A bytecode file planted beside it, or in `__pycache__`, was not run (EXECUTED), and the run writes none. A zip is read as CPython reads it, bytecode first.
17. **An imported file runs with the rights of the caller who started the run, whoever wrote it.** vfs adds no check of who wrote it. Reason: a program has no rights of its own, and an import is a sourced file. So a caller who may write a folder can run code as every caller who runs Python there, by a name a script imports or by one of decision 15's. The reference page says it in plain words, and says what a host does: give each caller a folder only it may write to run in.

### What a run leaves

18. **A library's own files are the caller's writes, and matplotlib now makes none.** Its font cache is in the image, so a plot wrote `p.png` and nothing else (EXECUTED). With no image each such run made and removed a folder, leaving rows in the trash.
19. **A traceback is the program's, unchanged, and names guest paths alone.**
20. **A run's start costs a counted number of file calls, pinned in a test.** In wasiverse's own calls (EXECUTED): `-c` none at `/` and one elsewhere; a script 7 at `/` and 8 elsewhere; `import pandas` none; a sibling import 6 more; each further name nobody has, 1. Part 3's provider turns these into verb calls, and the test pins its count.

## Cost

| What | Multiplier | Figure |
|---|---|---|
| Making the image | once an application | 8.3 s |
| Loading it, on a thread | once a process that runs Python | 1.1 s, and 237 MiB held; the event loop's longest gap was 2 ms, and 7 ms while the image was made (EXECUTED by a command, not kept as a probe) |
| Starting a fork | per run | about 0.55 s, 3.5 million instructions |
| Memory of a fork | per run alive | 237 MiB at the least, 512 MiB at the ceiling |
| The event loop | per run | held about 0.11 s while the image is copied: the plan's first ask of wasiverse |

A run that imports nothing pays for the image too: `print(1)` takes 0.55 s and 237 MiB, against 0.20 s and 40 MiB with none. That is the price of one image for every run, as ruled.

## Security

- **What a run reaches**: the caller's files, each call a verb judged as the caller, and the runtime's library.
- **What it cannot reach**: a host folder, a host function, the host's environment, a socket, a process.
- **What vfs prevents**: a stored file taking a loaded name, from a script, a folder or a zip (13, 14); planted bytecode in a folder (16); a caller turning on a runner's flag (11); one run's memory reaching another (7); an image others may write (6).
- **What vfs cannot prevent, and a caller must know**: any file in the folder a run imports from can run with the rights of whoever runs Python there (17).

## Tests

Each is written and seen failing before its code, and counts or states, never times.

- `tests/programs/test_python_image.py`, on doubles: `test_a_file_system_made_loads_no_image`; `test_the_first_run_loads_the_file_and_the_second_does_not`; `test_runs_at_once_share_one_load`; `test_a_deadline_during_the_load_answers_124_and_the_load_is_kept`; `test_no_file_makes_the_image_in_memory_and_logs_once`; `test_an_image_of_another_release_is_made_again`; `test_a_file_others_may_write_is_not_loaded`; `test_a_budget_under_the_image_is_refused_when_the_file_system_is_made`; `test_the_python_row_is_the_image_and_local_imports`; `test_a_host_flag_is_refused_before_the_run`.
- `tests/test_cli.py`: `test_python_image_saves_a_file_only_its_owner_can_write`, on a double.
- `tests/programs/test_python_runs.py`, marked `programs("python")` and `slow`, over one image made for the module: a CSV read, joined and written as the caller; a sibling import, from a script, `-c` and `-m`; a program read from standard input; each package of the plan's outcome imported with no file call; no stored file takes a loaded name, from a script, a folder and a zip; planted bytecode never runs; variables name no code; another caller's file runs with the starter's rights and reads nothing the starter may not; nothing survives from one run to the next, by two callers; a plot writes one file; a file the caller may not read is refused inside the program; the counts of decision 20; a traceback names no host path; a run ends at its fuel and at its memory.

## Scope

In: `src/vfs/programs/image.py`; the Python row and the refusal of decision 11 in `src/vfs/programs/words.py`; `python` and `python3` in the shipped catalogue; the keyword `python_image` of the file system; `vfs python-image` and `--python-image` in `src/vfs/cli.py` and `src/vfs/serve_options.py`; the tests named; `documentation/reference/programs.md` and the production page.

Out: `results` and `figures`, left out; the door, part 13; a `#!` line, part 10; an interpreter kept between calls, the plan's choice 1.

## Earlier decisions this reverses

The text of 2026-12-16, whose decision 3 started Python from wasiverse's own starting image and made no package image, whose decision 11 let a folder or a zip replace numpy, and whose decision 15 left matplotlib's cache to the caller's folders.

## Not checked

- The image was not run through part 3's handle provider, a session or a budget of vfs's.
- An image made on one machine and loaded on another was not run. The file holds the program's memory and no machine code, so it should not depend on the processor.
- Which of the 90 packages use memory only when called, and so take more than 237 MiB at a first call.
- Windows, where decision 6 makes no check.

## Choices to confirm

1. **What a process does with no image file.** The side taken: the first run makes one in memory (decision 5), so that Python works with no step of the host's. The other side refuses `python3` with a message naming the command, so that no caller ever waits 8 s and a forgotten build step is found at once.

## One line

`python3` runs each call as a fork of one image, made when the application is built, in which every bundled package is already loaded; a file beside a script is imported last, from source and as the caller, and can never take the place of a loaded module.
