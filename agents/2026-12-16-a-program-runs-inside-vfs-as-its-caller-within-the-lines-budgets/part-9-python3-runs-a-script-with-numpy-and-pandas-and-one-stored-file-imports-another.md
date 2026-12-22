# `python3` runs as a fork of one image with every package loaded, and one stored file imports another

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for wasiverse 0.1.0 and for the ruling that Python starts from one image with every bundled package loaded. It is part 9 of [the plan](plan.md). It was built on 2026-12-22. It was reviewed twice on 2026-12-22 and amended for every finding of [the review](reviews/part-9-spec-review.md), whose standing verdict is "Fit to build". It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe under [probes/release-0.1.0/](probes/release-0.1.0/), each beside its output. Where no probe is named it is `what_a_script_can_import_in_a_fork`.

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
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**: `shared_wasiverse()`, the process's one `Wasiverse`, through which vfs makes every call; `files_gone(word, error)`; the marker `programs(*names)`; the rule that wasiverse's engine starts after a server's fork.
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**: `within`, which takes a place, awaits `start` inside the run's deadline and answers a `RunEnd`; `RunRefused(error)`, raised inside `start`, and its end `refused` (decision 25); a program's memory as its own budget, `program_memory_bytes`, 512 MiB, set by the host alone; `program_runs`, 4.
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**: `run_program`, with its one call of `run_async` inside `start`; `PROGRAM_KEYWORDS` and `program_keywords`; `served_words` and `UNSERVED_PROGRAMS`; `start_environment`.
- **Parts [3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) and [4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**: each file call one verb as the caller.
- **wasiverse 0.1.0**: `Wasiverse.make_snapshot`, `Snapshot.save`, `Snapshot.load` and `Snapshot.check`; `run_async(snapshot=)`; `local_imports=`.

## Terms

- **The image**: the `Snapshot` of the `python` program taken once every bundled package is imported. It is 248,774,656 bytes of memory, 237 MiB.
- **A fork**: one run started from the image, with its own copy of that memory.
- **The image's thread**: the one thread, `vfs-python-image`, that loads or makes the image and then ends.
- **The folder**: the one directory `local_imports` adds last to the import path: a script's own folder, or the run's directory for `-c`, `-m` and standard input. `/` is never added.
- **A loaded name**: a module already in memory in the image. The image holds 3,926 modules under 113 top-level names outside the standard library.

## The problem

With no image, `import pandas` costs 4,786 million instructions and about a second on every run, a quarter of a run's fuel, and each library an agent's script imports adds to it. The image pays that once.

An image is also a file that is run as every caller's Python, so where it comes from matters. A script is code a caller wrote, and with sibling imports on, an `import` runs a file from a folder others may write. What stored code can and cannot take the place of must be stated and held by tests.

## Decisions

### The image

1. **The image is `shared_wasiverse().make_snapshot("python", packages=True, root=True)`.** `packages=True` imports every bundled package. `root=True` gives the making a private folder in which matplotlib keeps its font cache; without it the making fails (EXECUTED, `which_image_files_are_refused_and_how_a_making_fails`). No caller's file, variable or right is present when it is made. It runs under wasiverse's own limits for a making, 600 s and 1 GiB (READ, wasiverse `docs/python.md:274`), and under no figure of part 5's.
2. **`vfs python-image <path>` makes it and saves it, and a host runs that when it builds its application, after the fill step.** The file is 98 MB. Reason: making it took 8 to 13 s and loading it 1.1 to 1.3 s (EXECUTED, `what_a_fork_of_the_python_image_costs` and `what_the_images_one_load_costs_and_who_can_share_it`), so it is made once an application and not once a process.
   - **It is run as the user the application runs as.** wasiverse loads an image only for the user who owns the file, so one made by root and read by a service's user is refused (EXECUTED, `which_image_files_are_refused_and_how_a_making_fails`). The production page says so, beside the same rule for the compiled cache.
   - **It prints the path and exits `EX_OK`.** A file already there is replaced whole, a missing parent folder is made, and the file's mode is 0600: `Snapshot.save` does all three (EXECUTED, the same probe).
   - **Any failure prints one line on standard error and exits `EX_CONFIG`.** Python not downloaded is one, and its line names the fill step. A folder others may write is another, since the save refuses it (EXECUTED, the same probe). No path, or a blank one, is `EX_USAGE`. The codes are those of `src/vfs/command_line.py:37-43`.
   - **It opens no database and downloads nothing.**
3. **A file system is given the file by the keyword `python_image`**, a path or `None`, and `vfs serve` and `vfs sh` by `--python-image` or `VFS_PYTHON_IMAGE`. The path is made absolute when the file system is made, without following a symbolic link, and nothing is read then. An empty path is `ValueError` and a value that is no path is `TypeError`. Reason: the host names the file it built, and vfs guesses no folder.
4. **The image is loaded by the first `python3` run of a process, off the event loop, and kept.** A process that never runs Python holds no 237 MiB, and a server forks its workers before any run. `src/vfs/programs/image.py` holds `async def python_image(path: str | None) -> Snapshot`:
   - **The thread.** The load or the making runs on the image's thread, a daemon, made for that one load. It is never a worker of `offload_pool`, which serves grep and search, nor of `shell_pool`, which serves lines (`src/vfs/offload.py:162`, `:193`). Reason: a making of 8 s or more would take that worker from every caller.
   - **The sharing.** Under a `threading.Lock` the module keeps one `concurrent.futures.Future` for each path, `None` being the image made in memory. File systems of one process that name one file share it, and so do the loops of synchronous file systems, each of which has its own (`src/vfs/sync.py:1036`).
   - **The wait.** Each run awaits `asyncio.wrap_future(future)` on its own loop. The future is marked running before any run can see it, so a cancelled wait cancels neither the load nor another wait. Two loops shared one load after a third had timed out on it and closed, and a failed load reached each waiter once (EXECUTED, `what_the_images_one_load_costs_and_who_can_share_it`). `asyncio.shield` is not used, since the wait it leaves behind would call into a closed loop.
   - **The place.** The wait is inside part 5's `start`, so the run's deadline bounds it, and a run whose deadline passes answers 124 and gives its place back while the load goes on. A waiting run holds a place and no memory of a program's. The price: while the first load of a process lasts, four waiting Python runs hold every place, and a `jq` behind them waits too. That is about 1.5 s once a process with a file, and 8 to 13 s without one, both under a line's 30 s. `timeout_s` was drawn before the wait, so after a long one part 5's own deadline ends the run and not wasiverse's; both answer 124. Reason: one function bounds a run and its wait, and a run cannot lose its turn after the load.
   - **The failure.** A failure is handed to every run then waiting and is not kept, so the next run tries again. A thread that cannot start is such a failure: the future is put in the table only once its thread runs, since one that nothing settles would hold every later run to its deadline (EXECUTED). `NotDownloaded` is part 5's end `files_gone`. Any other failure logs one `WARNING`, for the load and not for each run, on the module's logger, `vfs.programs.image`, with wasiverse's message. The Python row then raises part 5's `RunRefused` with a `vfs.unavailable` error at the word's path, made with `retryable=True`, 126, and the caller's line is "python3: Unavailable: its image could not be made; the host's log holds the cause". Reason: that kind says "retry shortly", which is what the next run does, where `vfs.unavailable.program` says that files are missing.
   - **After a fork** the child's table is empty, by `os.register_at_fork`, as `src/vfs/offload.py:831` does for its pools. Reason: a load in progress in the parent would never end in the child.
5. **The load is `Snapshot.load` and then `Snapshot.check()`, both on the image's thread. With no file named, or where either raises `ValueError`, of which `SnapshotMismatch` is one, or `OSError`, the image is made in memory.** It is kept for the process and written nowhere, and one `WARNING` on `vfs.programs.image` gives wasiverse's message, where there is one, and names the command of decision 2. An image made from another program is refused in the same way, by its `origin.program`, since `check()` compares an image with the program that made it and takes one of `js` (EXECUTED). An image made because a file was refused is the one kept under `None`, so a process makes at most one. Reason: Python works on a machine nobody prepared, at the cost of one slow first run a process. The check is needed because an image another release made loads without a word and is refused only by the check, or by the run (EXECUTED, `which_image_files_are_refused_and_how_a_making_fails`).
6. **vfs makes no check of the file's owner or mode.** `Snapshot.load` refuses a file that is not the running user's own, that its group or others may write, that is a symbolic link or has a second hard link, whose folder others may write, that is cut short, or that is not there, each as `SnapshotMismatch` (EXECUTED, the same probe), and decision 5 follows. Reason: a snapshot carries no signature (READ, wasiverse `docs/production.md`, "What Remains Yours"), and whoever writes it runs code with the rights of every caller of `python3`. wasiverse makes that check already, so a second one in vfs would be a copy. An image the host made in another way, such as one of fewer packages, is taken: the host chose it, and decision 13 then holds for the names it loaded.

### A run is one fork

7. **Each `python3` run is one fork, handed as `snapshot=`, and it ends with the run.** No name, module, open file or random state reaches the next run or another caller's. `random`, numpy's two generators, `uuid`, `os.urandom` and the names of temporary files each differed in two forks (EXECUTED). `hash()` of a string is the same in every run, as in wasiverse without an image. Reason: `python3 s.py` is a process wherever a caller has met it. The plan's choice 1 gives the other side.
8. **The Python row of `PROGRAM_KEYWORDS` answers `local_imports=True` and `snapshot=`, and nothing else.** A row must know the word's path, the file system's image and the run's memory, so this part widens part 6's call to `program_keywords(program, *, path, python_image, memory_bytes)`. `run_program` gains `python_image: str | None`, which the file system hands it, and its other arguments stay part 6's. In `start` the row awaits decision 4's function, makes the check of decision 9, and only then is `run_async` called.
    - **`python` leaves `UNSERVED_PROGRAMS`**, so `served_words(downloaded)` answers `python` and `python3` where the program is downloaded. With every program downloaded `/bin` then holds 137 entries, and 141 once part 11 lands too. Both words leave the shell's hint table (part 6, decision 18).
    - **To close Python, a host closes `/bin/python` and `/bin/python3`.** This part adds that row to the table of words closed together in part 6's Security, which the production page gives.
9. **A run's memory is part 5's budget for a program, 512 MiB, of which the fork takes 237.** The process holds a second copy of the image for each run until it ends, which no budget counts. So a run costs the host about 475 MiB before its first line and about 750 at the ceiling (EXECUTED, `what_a_live_run_holds_of_the_hosts_memory`: 475 to 483 a run idle, 725 with 250 more held). At 256 MiB reading 100,000 rows of CSV failed inside pandas (EXECUTED, `what_a_fork_of_the_python_image_costs`), and at 512 MiB a job over 1,000,000 rows ended inside the default fuel (EXECUTED).
   - **A budget below the image refuses the run and not the file system.** Where the image's `origin.memory_bytes` is more than `program_memory_bytes`, the row raises part 5's `RunRefused`, nothing runs and the answer is `vfs.budget_exhausted`, 137, with that budget in the data. The caller's line is "python3: Budget exhausted: its image needs 248774656 bytes, more than its program_memory_bytes budget of N". It is known only once the image is loaded, so it is asked in `start`. Reason: a smaller budget is right for every other program, and a host with no Python must be able to set one. wasiverse raises `ValueError` there (EXECUTED, `what_a_fork_of_the_python_image_costs`), which would answer `vfs.internal`. The kind is the one a program gets when it outgrows the same budget. `vfs.invalid` would tell the caller to mend a call that only the host can mend.

### What each way of naming the program does

10. **vfs reads no word of a Python run but decision 11's, and no `--help` but a leading one, which is part 6's.** The program reads its own words, and each way of naming the code is CPython's:

    | The words | What runs | The folder |
    |---|---|---|
    | `script [args]` | the stored file, read as the caller; it needs no executable bit | the script's folder |
    | `folder [args]`, `file.zip [args]` | its `__main__.py` | the folder or zip itself, first |
    | `-c CODE [args]`, `-m MOD [args]` | the code, or the module | the run's directory |
    | none, or `-` | the program read from standard input, whole | the run's directory |

    There is no prompt: input is gathered before the run.

    **Where the folder is `/`, nothing is added, which is wasiverse's rule.** A script at `/`, or `-c`, `-m` and standard input run in `/`, imports no stored file (EXECUTED). `/` is where `vfs sh` starts (`src/vfs/cli.py:74`), so the reference page says it early.

    **The program takes fewer flags than CPython**: `-u`, `-B`, `-E`, `-s`, `-I`, `-V`, `--version` and `-X`, each a word of its own. `-X dev` changes nothing. `-I` sets its flag and still imports from the folder. Every other flag tried, `-O`, `-W`, `-S`, `-P`, `-q`, `-i`, `-h` and the joined `-Bu` among them, is "unknown option", status 2. It is the same with no image (EXECUTED, `what_python_takes_of_its_own_words_and_directory`). The reference page lists them.
11. **Two calls of `python` are refused before the run and before a place is asked for, each `vfs.invalid`, 2.** `python_refusal(face, words, cwd) -> ResultError | None`, in `src/vfs/programs/words.py`, is asked beside part 6's own refusals. Both are for `python` alone.
    - **A word beginning `-Xhost`, before the code is named**: "flags beginning -Xhost belong to the program runner". The words are read as wasiverse reads them: up to the first that is `-c`, `-m`, `-` or does not begin with `-`, and the word after a bare `-X` is skipped. Reason: wasiverse keeps such flags for its caller and raises `ValueError` for those it knows, behind other flags too (EXECUTED, `what_python_takes_of_its_own_words_and_directory`). For any other program they are ordinary words: `rev` looked for a file of that name (EXECUTED; READ, wasiverse `crates/wasiverse/src/lower.rs:259-282`).
    - **A working directory that is `/usr/local/lib` or beneath it**: "python cannot run in /usr/local/lib, where its own library is; start it from another directory". Reason: wasiverse serves Python's library there and raises `ValueError` for such a directory (EXECUTED, the same probe; READ, `crates/wasiverse/src/program.rs:471-493`). `/usr/local` is free, and so is that directory for every other program (EXECUTED). A caller's own files there cannot be seen by a Python run, and a script stored there is "can't open file", status 2 (EXECUTED). The reference page says so.

### What stored code can and cannot be imported

12. **A run imports from the image, from the runtime's library, then from the folder, and from nowhere else.** `PYTHONPATH`, `PYTHONSTARTUP` and `HOME` add nothing (EXECUTED).
13. **A stored file never takes a loaded name.** Stored `random.py`, `json.py`, `numpy.py`, `pandas.py` and `matplotlib.py` beside a script were never imported (EXECUTED). A stored `pyarrow.py`, which `import pandas` runs with no image, is not run at import (EXECUTED, `what_a_fork_of_the_python_image_costs`).
14. **A folder or a zip named as the script comes first on the path, but its modules cannot take a loaded name either.** A `numpy.py` inside such a project gave the bundled numpy (EXECUTED). This departs from CPython, where the project's own wins, and the reference page says so. Reason: the module is already in memory, and unloading it would break the packages that hold it.
15. **A name the runtime lacks is looked for in the folder whenever code asks for it.** `pd.read_csv("s3://...")` ran a stored `fsspec.py` (EXECUTED). There is no fixed list of such names.
16. **Stored code in a folder is read from its source.** Bytecode the guest itself had compiled, marked never to be checked against its source, was not run from `__pycache__` or from beside the source, in a script's folder and in a folder named as the script, nor alone with no source (EXECUTED). The run writes none. A zip is read as CPython reads it, bytecode first: its planted file ran (EXECUTED).
17. **An imported file runs with the rights of the caller who started the run, whoever wrote it.** vfs adds no check of who wrote it. Reason: a program has no rights of its own, and an import is a sourced file. So a caller who may write a folder can run code as every caller who runs Python there, by a name a script imports or by one of decision 15's. The reference page says it in plain words, and says what a host does: give each caller a folder only it may write to run in.

### What a run leaves

18. **A library's own files are the caller's writes, and matplotlib now makes none.** Its font cache is in the image, so a plot wrote `p.png` and nothing else (EXECUTED). With no image each such run made and removed a folder, leaving rows in the trash. What a package reads from its settings as it is imported was read when the image was made, so a caller's `matplotlibrc` has no effect; a script sets `matplotlib.rcParams` itself. The reference page says so.
19. **A traceback is the program's, unchanged, and names guest paths alone**, a script by the words it was named with: `python3 s.py` in `/work` gives `File "s.py"`.
20. **A run's start costs a counted number of verb calls, pinned in a test.** Through a sketch of part 3's provider (EXECUTED, `how_many_verb_calls_a_python_start_makes`):

    | The run | Verb calls | Which |
    |---|---|---|
    | `-c`, or standard input, at `/`; elsewhere | 0; 1 | the `stat` of the run's directory |
    | a script at `/`; elsewhere | 7; 8 | 3 `stat` and 4 `read` of the script, and the directory's `stat` |
    | a folder as the script, in `/work` | 7 | 5 `stat`, 1 `ls`, 1 `read` |
    | `import pandas`, in any of them | 0 more | it is loaded |
    | the first sibling | 6 more | 4 `stat`, 1 `ls`, 1 `read` |
    | each further sibling of that folder | 3 more | 2 `stat`, 1 `read` |
    | the first name nobody has; each further one | 4 more; 1 more | the folder's `stat`, and once its `ls` |

    A folder is listed whole, one `ls` for each 256 names, so the first sibling in a folder of 10,000 files costs 40 `ls`.

21. **vfs mends nothing of a stored SQLite database, and the page says what a script must do.** The harm is that of decision 12 of [part 11](part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md), and it is there for Python's `sqlite3` module and for `to_sql` and `read_sql` of pandas (EXECUTED). `documentation/reference/programs.md` has one full account, "A Stored Database" under "Files", for `sqlite3`, `bun:sqlite` and Python, and "Python and a Stored Database" gives the connection the script opens, runs the two pragmas on and hands to pandas.
    - **The two pragmas**, `journal_mode=memory` and `cache_spill=off`, keep a refused save from erasing the other caller's at the next open. The second is needed for `os._exit` alone: a script that ended in `SystemExit` or an exception left the stored bytes as they were with neither (EXECUTED).
    - **The lock.** Python's SQLite locks a database with a folder beside it, `t.db.lock`. A run stopped inside a transaction leaves it, and every later `connect` of Python then ends in "database is locked", until `rmdir`. The word `sqlite3` neither makes nor heeds it (EXECUTED).
    - **A reader** who may only read the folder cannot make that lock. `file:t.db?immutable=1` with `uri=True` reads there, and past a lock that was left, and writes nothing (EXECUTED). It reads no journal, so it does not repair a database that a program left in the middle of a transaction (EXECUTED).
    - Reason: SQLite is built into the programs, so the cure is wasiverse's, and the plan asks for it.

## Cost

| What | Multiplier | Figure |
|---|---|---|
| Making the image | once an application | 8 to 13 s |
| Loading it, on its thread | once a process that runs Python | 1.1 to 1.3 s, and 237 MiB held; the event loop's longest gap was 2 ms (EXECUTED, `what_the_images_one_load_costs_and_who_can_share_it`, as are the next two rows) |
| Checking it, on its thread | once a process that runs Python | 0.3 s, and one gap of the loop of 0.13 s, since the check copies the image too |
| Making it in the process, where no file serves | once a process that runs Python | 13 s beside other work, and a longest gap of 7 ms; about 610 MiB more at its peak, and about 255 held after, the image included |
| Starting a fork | per run | about 0.55 s, 3.5 million instructions |
| Memory of a fork, in the host | per run alive | about 475 MiB at the least, about 750 at the ceiling; at part 5's 4 places, 1.9 GiB and 3 |
| The event loop | per run | held about 0.11 s a start, and up to 0.5 s where eight start at once: the plan's first ask of wasiverse |

A run that imports nothing pays for the image too: `print(1)` takes 0.55 s and about 475 MiB of the host, against 0.20 s and about 15 MiB with none. That is the price of one image for every run, as ruled. The figures are 0.1.0's: the plan's first ask would remove the second copy and most of the first, and they are measured again on the release that holds it.

`Snapshot.check()` uses the engine of wasiverse's functions and not that of `shared_wasiverse()`. Where the host trusts a copied cache those are two, and part 2 gives the second one's cost.

## Security

- **What a run reaches**: the caller's files, each call a verb judged as the caller, and the runtime's library.
- **What it cannot reach**: a host folder, a host function, the host's environment, a socket, a process.
- **What vfs prevents**: a stored file taking a loaded name, from a script, a folder or a zip (13, 14); planted bytecode in a folder (16); a caller turning on a runner's flag (11); one run's memory reaching another (7). **What wasiverse prevents**: an image another user made or may write (6).
- **What vfs cannot prevent, and a caller must know**: any file in the folder a run imports from can run with the rights of whoever runs Python there (17).

## Tests

Each is written and seen failing before its code, and counts or states, never times.

- `tests/programs/test_python_image.py`, on doubles of the object `shared_wasiverse` answers and of `Snapshot`, unless a case says otherwise:
  - The load: `test_a_file_system_made_loads_no_image`; `test_the_first_run_loads_the_file_and_the_second_does_not`; `test_runs_at_once_share_one_load`; `test_two_loops_share_one_load`; `test_the_image_is_loaded_on_a_thread_of_its_own`, by the thread's name and its being a daemon; `test_a_forked_child_starts_with_no_load`, not on Windows.
  - The wait: `test_a_deadline_during_the_load_answers_124_gives_the_place_back_and_keeps_the_load`, where the load waits on an event the test sets after the answer; `test_the_image_is_awaited_before_the_program_is_called`.
  - The file: `test_no_file_makes_the_image_in_memory_and_logs_once`; `test_an_image_refused_at_the_load_is_made_again`, for a `SnapshotMismatch` and for a plain `ValueError`, and `test_an_image_refused_at_the_check_is_made_again`, and `test_an_image_of_another_program_is_made_again`, each with its one warning; `test_a_file_others_may_write_is_not_loaded`, against wasiverse's own `load`, over a small file of mode 0664, whose warning says that the mode is the reason.
  - The failures: `test_a_failed_making_answers_126_and_the_next_run_tries_again`, with one warning, no text of wasiverse's in the answer and `retryable` true; `test_a_making_that_panics_is_not_kept`; `test_a_thread_that_cannot_start_is_not_kept`, 126 with one record and then 0; `test_a_making_with_no_program_answers_as_files_gone`; `test_a_budget_under_the_image_refuses_python_and_runs_jq`, 137 and the budget's name, with `jq` on a double.
  - The words: `test_the_python_row_is_the_image_and_local_imports`; `test_a_host_flag_is_refused_before_the_run`, with `-Xhost-results`, `-B -Xhost-results` and `-Xhost-other` refused, `-c pass -Xhost-results`, `s.py -Xhost-results` and `-X host-results` not, and `rev -Xhost-results` run; `test_python_in_its_own_librarys_folder_is_refused_and_rev_is_not`, for `/usr/local/lib`, a folder beneath it and `/usr/local`, by `exec` and in a line, with no place taken.
- `tests/programs/test_words.py`, part 6's: `test_the_served_words_are_23_and_the_words_of_unserved_programs_are_not_listed` becomes 25 words and 137 entries of `/bin`, with `python` out of `UNSERVED_PROGRAMS`.
- `tests/test_cli.py`, on doubles, which count that no database is opened: `test_python_image_prints_the_path_and_exits_0`; `test_python_image_that_fails_prints_one_line_and_exits_78`, for a program not downloaded, a failed making and a save refused; `test_python_image_with_no_path_is_a_usage_error`; `test_serve_and_sh_take_the_image_by_flag_and_variable`.
- `tests/programs/test_python_runs.py`, marked `programs("python")` and `slow`, through `exec` and `cli`:
  - Outcome: `test_a_csv_is_read_joined_and_written_as_the_caller`; `test_each_package_of_the_outcome_is_imported_with_no_file_call`; `test_pandas_reads_100000_rows_within_the_default_budget`; `test_a_plot_writes_one_file`.
  - Naming the code: `test_a_sibling_is_imported_by_a_script_c_m_and_standard_input`; `test_nothing_beside_a_script_at_the_root_is_imported`; `test_an_unknown_flag_is_status_2_and_isolated_still_imports_a_sibling`, on `-O` and `-I`.
  - Stored code: `test_no_stored_file_takes_a_loaded_name`, from a script, a folder and a zip; `test_planted_bytecode_never_runs_from_a_folder`, compiled by a `python3 -c` run of the guest; `test_variables_name_no_code`; `test_an_imported_file_runs_with_the_starters_rights`, for a file another caller wrote, which reads nothing the starter may not; `test_a_file_the_caller_may_not_read_is_refused_inside_the_program`.
  - A stored database: `test_a_refused_to_sql_leaves_no_journal_to_undo_the_other_callers_save`; `test_without_the_pragmas_read_sql_erases_another_callers_save`, which holds the harm as it stands; `test_a_script_that_quits_in_a_large_transaction_leaves_the_database_whole`; `test_a_script_stopped_in_a_transaction_leaves_a_lock_that_rmdir_takes_away`; `test_a_database_in_a_folder_the_caller_may_only_read_is_read_as_unchanging`.
  - One run and the next: `test_nothing_survives_from_one_run_to_the_next`, by two callers, with a name, a module and a draw of `random` and of `numpy.random`.
  - Ends: `test_a_python_run_ends_at_its_fuel_and_at_its_memory`; `test_a_traceback_names_no_host_path`.
  - `test_a_python_start_makes_the_verb_calls_of_the_table`: 1 for `-c`, 8 for a script, 8 for one that imports pandas, 14 with one sibling, 17 with two and 12 with a name nobody has, each in `/work`; 0 and 7 at `/`.
  - Where part 10 lands first, this part writes that part's `test_a_python_script_runs_by_its_first_line`, in `tests/programs/test_word_script_runs.py`.

**The image is made once for a test run.** A session fixture in `tests/programs/conftest.py` keeps it in the run's shared temporary folder, the parent of each worker's own. The first worker to create a lock file there exclusively makes it and saves it; each other worker that needs it waits for the saved file, or for a file that says the making failed, and loads it. Each has the suite's own time limit. Reason: the suite runs `-n auto --dist worksteal` (`pyproject.toml:169`), which spreads one module over the workers, and each making is 8 to 13 s and about 610 MiB.

## Scope

In: `src/vfs/programs/image.py`; the Python row, the wider `program_keywords`, `run_program`'s new keyword, `python_refusal` and `UNSERVED_PROGRAMS` in `src/vfs/programs/words.py`; the two hints of `src/vfs/shell/unavailable.py`; the keyword `python_image` in `src/vfs/base.py`, `src/vfs/sync.py` and `src/vfs/url.py`; `vfs python-image` and `--python-image` in `src/vfs/cli.py`, `src/vfs/serve_options.py`, `src/vfs/command_line.py` and `src/vfs/mcp/command.py`; the tests named; the docs below.

The docs:

- `documentation/reference/programs.md`: the ways of naming the code, the rule at `/`, the flags, `/usr/local/lib`, what a stored file can and cannot take the place of, that a caller's `matplotlibrc` has no effect, the warning of decision 17, and what decision 21 says of a stored database.
- `documentation/how-to/take-vfs-to-production.md`: the command, the user who runs it, that a new release needs a new image, that an image made again needs a restart, the two words that close Python, and the memory to plan for: 237 MiB a process, and about 750 for each place of `program_runs`. A host with `program_memory_bytes` near the image's size gets a Python that fails on small tables.

Out: `results` and `figures`, left out; the door, part 13; a `#!` line, part 10; an interpreter kept between calls, the plan's choice 1.

## Earlier decisions this reverses

The text of 2026-12-16, whose decision 3 started Python from wasiverse's own starting image and made no package image, whose decision 11 let a folder or a zip replace numpy, and whose decision 15 left matplotlib's cache to the caller's folders. Of the text of 2026-12-22 before its review: a budget under the image refused when the file system is made, vfs's own check of the file's mode, and a refusal of `-Xhost` words for every program.

## Not checked

- The image was run through a sketch of part 3's provider, and not through a session, part 4's writes or a budget of vfs's.
- Every program waiting behind a load, as decision 4 allows, was reasoned and not run.
- An image made on one machine and loaded on another was not run. The file holds the program's memory and no machine code, so it should not depend on the processor.
- Which of the 90 packages use memory only when called, and so take more than 237 MiB at a first call.
- macOS and Windows. What `Snapshot.load` refuses was run on Linux alone, as root.

## Choices to confirm

1. **What a process does with no image file.** The side taken: the first run makes one in memory (decision 5), so that Python works with no step of the host's. The other side refuses `python3` with a message naming the command, so that no caller ever waits 8 s or more and a forgotten build step is found at once.

## One line

`python3` runs each call as a fork of one image, made when the application is built, in which every bundled package is already loaded; a file beside a script is imported last, from source and as the caller, and can never take the place of a loaded module.

## Built

Built on 2026-12-22. Departures: a script that asks for more than its memory meets Python's own `MemoryError`, and the run then ends by itself with status 1 and no error, not at the budget with 137 (EXECUTED on the build, 100 MiB asked for under a budget of 300 MiB). `test_a_python_run_ends_at_its_fuel_and_at_its_memory` holds both ends.

A file that was refused is remembered as refused for the life of the process, so it is read once and warned of once. The failure of a making, or of a load for any other reason, is what is not kept (decisions 4 and 5).

The path of an image is made absolute and its links are not followed, since a link followed there would hide it from wasiverse's refusal of one (decisions 3 and 6). `test_a_symbolic_link_is_handed_over_as_one` holds it.

Where no file is named, the warning is logged once the image has been made, so a making that fails logs one line and not two (decision 5).

`python_refusal` takes the word's path first, as `input_refusal` does (decision 11). The type of a row of `PROGRAM_KEYWORDS` is the protocol `ProgramRow`: a row takes `path`, `python_image` and `memory_bytes` by name (decision 8).

The doubles of an image, of a load and of a making are in `tests/support/programs.py`, and the fixture `double` puts them in place with no image held. The fixture `python_image` in `tests/programs/conftest.py` is the path of the one real image of a test run, and lets go of the memory the process holds of it as a module ends.

Amended on 2026-12-22 for [the code review](code-reviews/part-9-code-review.md). The future of a load is kept once its thread runs, and a thread that cannot start is logged and tried again (decision 4). An image made from another program is refused and one is made in its place (decision 5). The page has decision 21, and the production page says that an image made again needs a restart, since a file is read once a process.

The race that the tests of a stored database share, another caller's save in front of the program's own, is `saved_first` in `tests/support/stored_databases.py`, beside the two pragmas. The tests of JavaScript use the same.
