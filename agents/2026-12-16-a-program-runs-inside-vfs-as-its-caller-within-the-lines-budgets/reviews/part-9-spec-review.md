# Spec review: `python3` runs as a fork of one image with every package loaded, and one stored file imports another

Round 1 of at most 2, 2026-12-22, by a fresh reading that had no part in the text. The text read is [part 9](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md) at `9b34c84e`, judged against [the plan](../plan.md) and [part 2](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md). Parts 3 to 6 still held their text of 2026-12-18, so only the plan's amendments to them were used. No summary, reasoning or expected verdict was offered. This file replaces the review of the text of 2026-12-16, which git holds and which was not read. The box was 45 minutes and every step was reached inside it. The probes were run on wasiverse 0.1.0 at `08726512` with the saved every-package image, Linux x86_64, Python 3.13, outside the repository: the memory of a live run; loading a stale, foreign-owned, group-writable, hard-linked, linked, truncated and missing image; every interpreter flag tried with and without the image; bytecode compiled by the guest planted in a folder, a folder script and a zip; twenty ways of importing a sibling; and the image made in memory. Labels: EXECUTED means it was run for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **Is anything stated about 0.1.0's snapshots, forks, costs or API false?** Yes, two statements, and two claims rest on evidence that does not show them. A live run holds 489 MiB before it does anything, not 237 (EXECUTED, H2). The program does not read its words as CPython does (EXECUTED, M1). The bytecode probe planted a file of the wrong Python version (READ, L1), and no saved probe prints numpy's generator (READ, L2); both claims are true when run properly (EXECUTED). These figures held: 248,774,656 bytes, 98 MB, a load of 1.1 s, a making of 8 to 10 s, a start of 0.5 s, 3,926 modules under 113 names, the same `hash()` with and without the image, `ValueError` below the image's size, `ValueError` for the runner's flags, and gaps of 3 ms and 7 ms while loading and making (EXECUTED).
2. **Is the life of the image fully decided?** No. Where the file lives and who names it are decided. How a stale file is noticed, which files wasiverse itself refuses, and what follows a refusal are not (H3). What happens when two runs need the image at once is decided in outline, one shared load, and not where it matters: which thread, across which event loops, holding a place or not, and after a failure (H1).
3. **Is the import of a sibling decided well enough to build and test?** Yes, but for one case. A script's folder, a folder below the run's directory, a package, a package with no `__init__.py`, `-m`, `-c` and standard input each imported as decision 10 says, and a helper the caller may not read raised `PermissionError` in the program (EXECUTED). The case left out of the decisions is `/`, where nothing beside a script is found (L3).
4. **Does anything hold the event loop, a lock or memory in a way the reference deployment would refuse?** No lock and no transaction is held. The loop is held about 0.1 s a start, which the plan names, costs and asks wasiverse to end; that is a note here. Memory is held at about twice the stated figure (H2). The one new risk is the pool that loads or makes the image: on `offload_pool` it would take a worker that searches use for 8 to 10 s (H1).
5. **Is anything the build would have to invent left undecided?** Yes: H1, H3, M2 and M4.

## Decisions, one line each

- 1, the image: holds. `packages=True, root=True` made it (EXECUTED).
- 2, the command: the reason holds; what it answers is not decided (M4), and it does not say which user must run it (H3).
- 3, `python_image`: holds; `shell_budgets` and its neighbours are the precedent (READ, `src/vfs/base.py:647-671`).
- 4, one load on first use: right in outline, undecided in its working parts (H1).
- 5, made in memory when absent or stale: the side is settled by "Choices to confirm"; how stale is noticed is not said (H3).
- 6, a file others may write: true, and already wasiverse's own check, which refuses more than this names (H3).
- 7, one run is one fork: holds. Two forks drew different numbers from `random`, `numpy.random`, `default_rng`, `uuid1`, `tempfile`, `sympy` and `faker` (EXECUTED).
- 8, the Python row: right; the `async` value has no name, no arguments and no place in part 6's order (H1).
- 9, 512 MiB: the program's figure holds, the host's does not (H2); the floor binds hosts with no Python and leaves a lowered line undecided (M2).
- 10, the ways of naming the program: the table holds (EXECUTED); the sentence above it is false (M1).
- 11, `-Xhost`: holds. `-Xhost-results` and `-Xhost-local-imports` raise `ValueError`; `-X host-results` as two words, `-IXhost-results` and `-B -Xhost-local-imports` turn nothing on (EXECUTED).
- 12, where imports come from: holds.
- 13, no stored file takes a loaded name: holds, for `tabulate.py` too (EXECUTED).
- 14, a folder or a zip: holds, and names its departure from CPython.
- 15, a name the runtime lacks: holds.
- 16, source only: holds with bytecode the guest compiled (EXECUTED); a zip ran its planted `.pyc`, as the text says (EXECUTED). The cited evidence is not evidence (L1).
- 17, an import runs with the starter's rights: follows from the plan's one idea; honest about the cost.
- 18 and 19, matplotlib and tracebacks: hold on the saved probe (READ).
- 20, the count of file calls: wasiverse's counts match the saved probe (READ); the count the test pins is not given (M3).

## Acceptance criteria, countable as written

- `tests/programs/test_python_image.py`: ten named tests, each a state or a count. Missing: a refused file for each cause, a failed making, two event loops, and the thread the load runs on (H1, H3).
- `tests/test_cli.py`: one named test. The failures of the command have none (M4).
- `tests/programs/test_python_runs.py`: behaviours in prose, no node names, and an image for each worker of the suite (M3).
- No criterion reads a clock.

## The diagram and the scope

- The diagram: none. The template for work under `agents/` asks for none, so this is a note.
- The scope: one landing. One new module, one row, one keyword, one command, two pages and three test files.
- Dependencies: parts 2 to 6, all named, none built, and built first by the plan's order. Decision 8 changes a table part 6 owns, and part 6's text must carry the same shape (H1).

## Scale and the production posture

- Per run: one fork, 489 MiB idle and about 750 MiB at the program's ceiling (EXECUTED for the first, INFERRED for the second), bounded by part 5's count of places. The figure is wrong in the text (H2).
- Per process: 241 MiB for a loaded image; making it in the process peaked about 570 MiB above where it began and left the process at 386 to 413 MiB (EXECUTED, L4).
- Per import of a sibling: one listing of the folder and a few calls, bounded by part 3's listing and part 5's count of file calls.
- No statement, bind list or lock is added. No designed cap on the corpus.

## Constitution and CLAUDE.md checks

- Article 1: the work composes the Entry (`/bin/python3`, a script) and adds no sixth primitive. The image is a host's file, never an object of the namespace.
- Article 2: every end must be a classified answer. H1 and H3 name the ends that have none and would surface as an unclassified `ValueError`.
- numpy enters the guest alone, never `src/`.
- Counts and never clocks: met.

## Premortem

- A container is built as root and the service runs as another user. Every process refuses the prepared file and makes its own image, 8 to 10 s inside a caller's 30 s line, for ever. H3.
- A host sizes its machine by 512 MiB a run and eight runs take 6 GiB. The kernel ends the process. H2.
- Two synchronous file systems in one process meet at the first run. The second awaits a future of the first's loop and raises. H1.

## Findings, most severe first

### H1. How the one load is run, shared, bounded and failed is left to the build

[Decisions 4, 5 and 8](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md#the-image) say "off the event loop", "wait for the one load" and "an `async` function". Five choices under those words are open, and each has a wrong side.

- **The thread.** `offload_pool` serves grep and search and `shell_pool` serves lines (READ, `src/vfs/offload.py:162-208`). A making of 8 to 10 s on either takes a worker from every caller.
- **The loops.** The image is shared by the file systems of a process, and each synchronous `VirtualFileSystem` has an event loop of its own (READ, `src/vfs/sync.py:1036`). A task, lock or future of `asyncio` belongs to one loop, so it cannot be what the waiters share.
- **The places.** Nothing says whether a run waiting for the load holds one of part 5's places. If it does, a burst of first Python runs stops every `jq` for the length of a making.
- **The failure.** Making can raise `NotDownloaded`, `SnapshotFailed` or run out of memory. The text gives no answer, no status, and no rule for whether the next run tries again or is told the kept failure.
- **The making's own limits.** `make_snapshot` runs under wasiverse's defaults, 600 s and 1 GiB of memory, outside part 5's figures (READ, wasiverse `docs/python.md:274`). The text does not say so.

Fix text, to replace decision 4's second and third sentences: "The load or the making runs on one thread made for it, `vfs-python-image`, never on `offload_pool` or `shell_pool`. `src/vfs/programs/image.py` keeps, under a `threading.Lock`, one `concurrent.futures.Future` for each resolved path, `None` being the image made in memory; every waiter, on whatever loop, awaits `asyncio.shield(asyncio.wrap_future(future))` inside its own deadline. The wait comes before the run asks for a place of part 5, so a waiting run holds none. A failure is handed to every run then waiting and is not kept: the next run tries again. `NotDownloaded` answers as part 2's decision 12; any other failure answers `vfs.unavailable.program`, 126, and logs one `WARNING` on `vfs.programs` with wasiverse's message. The making is given wasiverse's own limits, 600 s and 1 GiB." Decision 8 gains the name: "`async def python_image(path: str | None) -> Snapshot`", and part 6 the point in its order at which it is awaited. Tests to add: `test_two_loops_share_one_load`, `test_a_run_waiting_for_the_image_holds_no_place`, `test_a_failed_making_answers_126_and_the_next_run_tries_again`, `test_the_image_is_loaded_on_a_thread_of_its_own`. Another choice on any of the five closes the finding as well, provided it is written.

### H2. A live run holds 489 MiB before it does anything, twice what the text states

[Decision 9, the Cost table and the paragraph under it](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md#cost) put a run at "237 MiB at the least, 512 MiB at the ceiling". One `python3 -c` waiting on a file raised the process's private memory from 263 to 752 MiB, and it stayed there for the three seconds measured; two raised resident memory by 1,018 MiB. With no image the same run added 24 MiB. `peak_memory_bytes` reported 237 throughout (EXECUTED). The cause is that a run keeps a whole copy of the image of its own beside the program's memory until it ends (READ, wasiverse `crates/wasiverse/src/lower.rs:1065`, `crates/wasiverse-core/src/step.rs:891`). The 247 MiB the saved probe prints is an open session's, which `run_async` is not. So a run at the program's ceiling holds about 750 MiB, and eight hold about 6 GiB beside the loaded image, not 4 (INFERRED from the two parts). Part 5's count of places is justified by memory, and it would be set on the wrong product.

Fix text. Decision 9: "A run's memory is part 5's budget for a program, 512 MiB, of which the fork takes 237. The process holds a second copy of the image for each run until it ends, 237 MiB that no budget counts, so a run costs the host 489 MiB at the least and about 750 at the ceiling." Cost table: "489 MiB at the least, about 750 MiB at the ceiling". Last sentence of the paragraph: "`print(1)` takes 0.55 s and 489 MiB of the host, against 0.20 s and about 25 MiB with none." The plan's rows "Memory of one run" and "Memory of runs", and part 5's product for the places, carry the same correction. The measurement is saved under `probes/release-0.1.0/`.

### H3. Which files are refused, how a stale one is noticed, and who must own the file are not decided

[Decisions 2, 5 and 6](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md#the-image) name two unusable files: one another release made, and one its group or others may write.

- **A stale file loads.** `Snapshot.load` accepted an image whose library digest was another release's. Only `Snapshot.check()` or the run itself raised `SnapshotMismatch` (EXECUTED). No decision calls `check()`, which only "Builds on" names. Built as written, every Python run raises a `ValueError` that no decision classifies.
- **wasiverse refuses more than decision 6.** It refused a file owned by another user, one with two hard links, one reached through a symbolic link, one in a folder others may write, and a truncated one, each as `SnapshotMismatch` (EXECUTED). It also makes decision 6's own check, so a second one in vfs is a duplicate. What follows any of these is not said.
- **The owner is the common case.** A container is usually built as root and run as another user. The file is saved with mode 0600, so that user cannot open it, and at 0644 wasiverse refuses it as not its owner's (EXECUTED). Each process of an application that did the build step then takes the slow path. Decision 2 says only "a host runs that when it builds its application".

Fix text. Decision 2 gains: "It is run as the user the application runs as, since wasiverse loads a snapshot only for the user who owns it; the production page says so." Decision 5 becomes: "The load is `Snapshot.load` and then `Snapshot.check()`, both on the image's thread. With no file named, or where either raises `SnapshotMismatch` or `OSError`, the run makes the image in memory. It is kept for the process and written nowhere, and one `WARNING` on `vfs.programs` gives wasiverse's message and names the command of decision 2." Decision 6 becomes: "vfs makes no check of the file's owner or mode. `Snapshot.load` refuses a file that is not the running user's own, that its group or others may write, that is a link or has a second hard link, or whose folder others may write, and decision 5 follows." The test on doubles becomes one case for a refusal at the load and one for a refusal at the check, and `test_a_file_others_may_write_is_not_loaded` runs against wasiverse's own `load`.

### M1. "The program reads its own words as CPython does" is false

[Decision 10](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md#what-each-way-of-naming-the-program-does). `-O`, `-OO`, `-W`, `-S`, `-P`, `-b`, `-q`, `-v`, `-i`, `-h`, `--help` and joined flags such as `-Bu` each ended with "unknown option", status 2. `-X dev` was taken and did nothing. `-I` set its flag and still imported from the folder. It was the same with no image (EXECUTED). A reference page written from the sentence would be wrong, and a caller who types `-I` to keep stored code out would be misled. It closes when the sentence reads: "The program reads its own words, and it takes fewer than CPython: `-c`, `-m`, `-`, `-V`, `--version`, `-u`, `-B`, `-E`, `-s`, `-I` and `-X`, each its own word. `-X` changes nothing, and `-I` does not take the folder off the path. Any other flag is 'unknown option', status 2. The reference page lists them." One test holds `-O` at status 2 and `-I` with a helper beside it.

### M2. The floor of 256 MiB binds hosts with no Python, and a line that lowers the budget is not decided

[Decision 9](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md#a-run-is-one-fork). A host that downloads `jq` and `awk` alone and sets 64 MiB a program is refused when its file system is made, because of a program it does not have. vfs cannot tell at that point, since [part 2](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md) reads the store at the start and never when the file system is made. And a `cli` call may lower a line's budgets (READ, `src/vfs/shell/budgets.py:44`); if `program_memory_bytes` is one of them, a line at 200 MiB that types `python3` meets wasiverse's `ValueError`, with no answer decided. It closes when the text says: "The check is made at the run and not when the file system is made: a `python3` run whose budget is below the image's `origin.memory_bytes` is refused before it asks for a place, `vfs.invalid`, 2, with a message naming both figures. A smaller budget is right for every other program." The test `test_a_budget_under_the_image_is_refused_when_the_file_system_is_made` becomes `test_a_budget_under_the_image_refuses_python_and_runs_jq`.

### M3. The tests that run Python have no names, no count, and one image for each worker

[Tests](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md#tests) and decision 20. `tests/programs/test_python_runs.py` is a list in prose; the template asks for each behaviour by file and node. Decision 20 leaves its number to the test ("the test pins its count"), so any count passes. And "one image made for the module" is one for each worker process: the suite runs `-n auto --dist worksteal` (READ, `pyproject.toml:169`), which spreads a module's tests over the workers. Four workers would each make an image at about 570 MiB and 8 to 10 s, and then hold 241 MiB and 489 MiB a run. `AGENTS.md` records test workers killed for memory already. It closes with a node name for each behaviour; with a figure in verb calls for `-c`, a script, `import pandas` and a sibling import, taken from part 3's provider; and with this sentence: "The image is made once for a test run, by the first worker to take a lock file in the run's shared temporary folder, saved there, and loaded by each worker that needs it."

### M4. What the command answers is not decided

[Decision 2](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md#the-image). A build step is read by its exit code. The text gives none, and does not say what is printed, whether a file already there is replaced, or whether a missing folder is made. It closes with: "It prints the path and exits `EX_OK`. A file already there is replaced whole, and a missing parent folder is made, both as `Snapshot.save` does. Any failure prints one line on standard error and exits `EX_CONFIG`; Python not downloaded is that, with the fill step named. No path is `EX_USAGE`. The command opens no database." The codes are those of `src/vfs/command_line.py`. One test holds each.

### L1. The evidence for decision 16 does not show it

The saved probe compiles the planted bytecode with the host's Python, 3.13 (READ, `probes/release-0.1.0/what_a_script_can_import_in_a_fork.py`), and the guest is 3.15, which refuses another version's bytecode whatever its rules are. Bytecode compiled by the guest itself, marked never to be checked against its source, was not run from `__pycache__`, from beside the source, or alone, in a script's folder and in a folder script, and was run from a zip (EXECUTED). Fix text: the probe compiles its planted file with a `python3 -c` run of the guest, and is saved again; the test does the same.

### L2. No saved probe prints numpy's generator

Decision 7 marks it EXECUTED. `what_a_fork_of_the_python_image_costs.py` prints `random`, `uuid` and `os.urandom` alone. It is true: `numpy.random.rand()` and `default_rng()` differed in two forks (EXECUTED). Fix text: the probe's line gains `numpy.random.rand()`.

### L3. Nothing at `/` is imported, and only a term says so

`/s.py` with `/helpers.py` beside it raised `ModuleNotFoundError`, and `-m helpers` at `/` found nothing (EXECUTED). `/` is the default directory of `vfs sh` (READ, `src/vfs/cli.py:74`), so this is the first thing some callers meet. Fix text, a row's note under decision 10's table: "Where the folder is `/`, nothing is added, which is wasiverse's rule: a script at `/`, or `-c`, `-m` and standard input run in `/`, imports no stored file. The reference page says so, and `test_nothing_beside_a_script_at_the_root_is_imported` holds it."

### L4. The Cost table leaves out three figures

Fix text for the table: "The event loop: held about 0.11 s a start, and up to 0.5 s where eight start at once", which is the plan's own figure; "Checking the image, once a process: 0.24 s on the image's thread, and the loop held about 0.1 s, since the check copies the image too" (EXECUTED); "Making it in the process, where no file is given: about 570 MiB more at its peak, and 386 to 413 MiB held after" (EXECUTED).

## Checked and found clean

- `Snapshot.save`, `load`, `check`, `origin`, `make_snapshot(packages=True, root=True)`, `run_async(snapshot=, local_imports=)` exist with the names used (READ and EXECUTED).
- `HOME`, `PYTHONPATH` and `PYTHONSTARTUP` name no code (READ, the saved probe). The run's own environment reaches a fork, and the one in the image does not carry over the caller's names (EXECUTED).
- Siblings: a package with relative imports, a namespace package, a script in a folder below the run's directory, `-m`, `-` with words, and an empty standard input (EXECUTED). A folder the caller may not list makes its files "No module named"; a helper it may not read is "Permission denied"; a script it may not read is status 2 (EXECUTED).
- A module that is not found costs one more read, of `/work/<unknown>`, when its traceback is printed (EXECUTED). It is a note for the counts of decision 20.
- `vfs.programs` is part 2's logger, and part 2 leaves the image to this part by name.
- The gap of the loop, one image for every run, nothing kept between calls, and making the image where none is named are settled; no finding is made against them.
- Not reached: Windows and macOS; an image carried between two machines; the image under part 3's handle provider, which is not built; which packages grow past the image at a first call.

## Disposition

Answered on 2026-12-22 by amending the spec. The probes named are under `probes/release-0.1.0/`.

1. H1: Fixed: decision 4 fixes the thread, `vfs-python-image`; one `concurrent.futures.Future` for each path under a lock; the wait; the place; the failure; a fork. Decision 1 states the making's own limits, and decision 8 the call that hands a row the image and the budget. Three departures from the fix text. The wait is inside `start` and so holds a place, since part 5 as rewritten the same day takes the place first and names the image as what `start` awaits; the price is stated, and `test_a_run_waiting_for_the_image_holds_no_place` is replaced by one that holds that the deadline gives the place back. `asyncio.shield` is not used: the future is marked running, so a cancelled wait cannot cancel it, and nothing is left to call into a closed loop (EXECUTED, `what_the_images_one_load_costs_and_who_can_share_it`). A failed making answers `vfs.unavailable`, 126, and not `vfs.unavailable.program`, whose hint in part 2 says that files are missing and a retry will fail; here the next run tries again.
2. H2: Fixed: decision 9, the Cost table and the paragraph under it give about 475 MiB idle and about 750 at the ceiling, from the saved probe `what_a_live_run_holds_of_the_hosts_memory`, which reads 475 to 483 where the review read 489. Part 5 carries the same product. The plan's rows are not this part's to change.
3. H3: Fixed: decision 2 names the user, decision 5 the load and then the check, and decision 6 leaves the file's checks to wasiverse. Each refused file is in a saved probe, `which_image_files_are_refused_and_how_a_making_fails`; a missing file is `SnapshotMismatch` too. Tests: one for a refusal at the load, one at the check, and the mode against wasiverse's own load.
4. M1: Fixed: decision 10 lists the flags taken and says that `-I` keeps the folder on the path and `-X dev` changes nothing; one test holds `-O` and `-I` (EXECUTED, `what_python_takes_of_its_own_words_and_directory`).
5. M2: Fixed: decision 9 refuses at the run and never when the file system is made, and the test is renamed. Two departures: the answer is `vfs.budget_exhausted`, 137, and not `vfs.invalid`, 2, since part 5 lets only a host set the budget, so no caller can mend the call; and it is asked after the place is taken, since the image's size is known only once it is loaded. The row `refused` that carries it is part 5's own, in its decision 25.
6. M3: Fixed: every behaviour has a node name; decision 20 holds a table of verb calls taken through a sketch of part 3's provider (EXECUTED, `how_many_verb_calls_a_python_start_makes`), and one test pins it; the image is made once for a test run, behind a lock file in the shared temporary folder.
7. M4: Fixed: decision 2 gives what is printed, the exit codes, the replaced file and the folder made, each of the save's three acts run in the probe of H3; three tests in `tests/test_cli.py`.
8. L1: Fixed: the probe `what_a_script_can_import_in_a_fork` compiles its bytecode in the guest and was run and saved again, for a script's folder, a folder as the script, a lone file and a zip; decision 16 and the test say the same.
9. L2: Fixed in that same probe and not in `what_a_fork_of_the_python_image_costs`, whose clock figures the plan quotes and a second run on a busy machine would change. `numpy.random.rand()` and `default_rng()` differed in two forks (EXECUTED).
10. L3: Fixed: decision 10 states the rule at `/`, with the test (EXECUTED, the probe of L1).
11. L4: Fixed: the Cost table holds the eight starts, the check at 0.3 s with a gap of 0.13 s, and a making in the process at about 610 MiB more at its peak and 255 after, as the saved probe of H1 read them.

Written in beside the findings: `-Xhost` is refused for `python` alone, in any place wasiverse reads flags; a working directory at or beneath `/usr/local/lib` answers `vfs.invalid`, 2, with its test.

## Round 2

2026-12-22, the last round, on the text of [part 9](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md) in the working tree, not yet committed, over `9b34c84e`. Read with it: parts [2](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md), [5](../part-5-a-run-is-bounded-by-the-lines-budgets.md) and [6](../part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md) as they now stand, the plan's changed rows, and the outputs of the five new probes. Box: 20 minutes, kept.

Each earlier finding:

- **H1: closed.** Decision 4 names the thread, the shared future, the wait, the place, the failure and the fork, and decision 1 the making's own limits.
- **H2: closed.** Decision 9 and the Cost table give 475 to 483 MiB idle and about 750 at the ceiling. The saved probe measured 725 with 250 MiB more held. Part 5's four places and the plan's rows now use the same product.
- **H3: closed.** Decision 2 names the user, decision 5 the load and then the check, decision 6 leaves the file's checks to wasiverse. One refusal still falls outside the two exceptions named, and is L5 below.
- **M1, M2, M3 and M4: closed.** The flags match the saved probe. The budget is judged at the run. Every behaviour has a node name, the counts of verb calls match their probe, and the image is made once for a test run. The command's three exits are decided.
- **L1, L2, L3 and L4: closed.** The bytecode is compiled in the guest, both generators are printed, `/` is in decision 10, and the Cost table holds the missing figures.

The four departures from the fix texts, each judged alone:

- **A run waiting for the image holds a place: accepted.** Part 5's decision 17 awaits the image inside `start`, so one function bounds the run and its wait. The price is written: about 1.5 s once a process with a file, 8 to 13 s without. A caller's deadline still ends the wait and gives the place back.
- **No `asyncio.shield`: accepted.** A future marked running refuses a cancel. The probe shows a wait timed out on a loop then closed, with the load neither cancelled nor lost to two later loops.
- **A failed making answers `vfs.unavailable`, 126: accepted.** The next run does try again, and part 2's kind says that a retry will fail. The error should carry that fact (L6).
- **An image over the budget answers `vfs.budget_exhausted`, 137, at the run: accepted.** Only the host sets that budget, and the size is known only from the loaded image. Part 5's decision 25 says the same.

The seams: `RunRefused` and the end `refused` are part 5's decision 25, with the two kinds and statuses part 9 raises, so the sentence of the Disposition that has part 9 adding that row is out of date and the spec is right. Part 6's decision 9 leaves room for the wider `program_keywords`, and awaits it inside `start`. 112 shell words and 23 of wasiverse's are 135; Python's two make 137 and JavaScript's four 141, in both parts. The messages built by `classified` read as decisions 4 and 9 quote them (EXECUTED). `src/vfs/offload.py` empties its pools in a forked child as cited (READ). A process that ended while the image's daemon thread was loading or making exited 0 in thirteen tries at different moments (EXECUTED). `TMPDIR` and `HOME` of the run reach a fork's `tempfile` and `expanduser` (EXECUTED).

New findings, none High or Medium:

### L5. Two damaged files raise a plain `ValueError`, which decision 5 does not name

A file whose header declares 5 GiB of memory, and one whose header line never ends, each made `Snapshot.load` raise `ValueError` and not `SnapshotMismatch` (EXECUTED; READ, wasiverse `crates/wasiverse/src/error.rs:408`). As written that is decision 4's "any other failure", so every Python run answers 126 for as long as the file is there, where every other bad file is replaced by an image made in memory. Fix text, decision 5: "With no file named, or where either raises `ValueError`, of which `SnapshotMismatch` is one, or `OSError`, the image is made in memory." The case joins `test_an_image_refused_at_the_load_is_made_again`.

### L6. The error of a failed making does not say that a retry may work

`classified(ErrorKind.unavailable, ...)` answers `retryable=False` unless it is told otherwise (EXECUTED; READ, `src/vfs/result_errors.py:643`), and the tree passes `retryable=True` where a retry is the advice (READ, `src/vfs/base.py:1261`, `:6786`). Decision 4 chooses the kind for that very advice. Fix text, decision 4, "The failure": "raises part 5's `RunRefused` with a `vfs.unavailable` error at the word's path, made with `retryable=True`, 126". `test_a_failed_making_answers_126_and_the_next_run_tries_again` holds the field.

### L7. A caller's `matplotlibrc` is not read, and nothing says so

With `HOME=/home/ann` and a `matplotlibrc` in `/home/ann/.matplotlib`, a run with no image took its `lines.linewidth` and a fork did not: the fork's settings folder is the one of the making, `/tmp/.home-wasiverse/.matplotlib` (EXECUTED). It follows from the ruling that every package is already loaded. Fix text, a last sentence for decision 18: "What a package reads from its settings as it is imported was read when the image was made, so a caller's `matplotlibrc` has no effect; a script sets `matplotlib.rcParams` itself. The reference page says so."

Disposition of round 2, on 2026-12-22: L5, L6 and L7 were applied with their fix text.

## Verdict

Fit to build. No High or Medium stands. L5, L6 and L7 are write-ins with their fix text, and need no further round.

2026-12-22, round 1, on `9b34c84e`, now superseded: Not yet, for H1, H2 and H3, with M1 to M4.
