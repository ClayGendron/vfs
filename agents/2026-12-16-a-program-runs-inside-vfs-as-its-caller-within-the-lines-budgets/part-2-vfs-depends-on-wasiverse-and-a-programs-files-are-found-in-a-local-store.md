# vfs depends on wasiverse, and a program's files are found in a local store

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for the release of wasiverse 0.1.0. It is part 2 of [the plan](plan.md) and the first part to be built. It was built on 2026-12-22. It was reviewed twice on 2026-12-22 and amended to answer [the review](reviews/part-2-spec-review.md), whose Disposition says what changed; the review's standing verdict is "Fit to build". It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, tag `wasiverse-v0.1.0`, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe under [probes/release-0.1.0/](probes/release-0.1.0/), each beside its output, or by a command this text names.

## The outcome wanted

vfs installs wasiverse. A host decides which programs its application can run by one command, run when it builds the application.

```
$ pip install vfs-py              # brings wasiverse's library, and no program
$ wasiverse download --all        # 443 MB on Linux x86-64, once, when the application's image is built
```

- **No verb call downloads anything.** A program's files are on the host before any caller asks for them, or the program is not offered.
- **A line and a program run in one process, in any order.**
- **A server that makes its file system and then forks its workers can run programs in each worker.**
- **A program whose files have gone answers one refusal**, `vfs.unavailable.program` with status 126, and the host's log says which program and the command that restores it.
- **The suite has a store to test against.** A test names the programs it runs, and is deselected where their files are absent.

This part makes no word runnable and lists none. Part 6 does both.

## Builds on

- **Ruling 73 (2026-12-06)**: wasiverse is a core dependency.
- **Decided 2026-12-22**: one application, or one cluster, embeds vfs over one database. So every process of an application holds the same programs, and nothing here handles a mix.
- **Spec 5, built on `spec-5-side-specs` and not yet on `dev`**: a start writes the entries of `/bin` at the first call that finds the catalogue unstored (`_tools_ready`, `src/vfs/base.py`), and `shipped_catalogue()` holds the words vfs ships (`src/vfs/catalogue.py:207`).
- **wasiverse 0.1.0, released on 2026-12-21.** It has one wheel for each of six platforms, for Python 3.11 and later, and no source distribution. The Linux wheels are `manylinux_2_28`. vfs's lock resolves with `wasiverse==0.1.0` in 163 packages, one more than today (EXECUTED, `uv lock` in a copy of the tree).

## Terms

The plan's terms hold. This part adds two.

- **The compiled cache**: the folder, apart from the program store, where wasiverse keeps each program compiled to this machine's code. It must be private to the user the process runs as: on Linux and macOS the folder has mode 0700 and each file 0600.
- **The fill step**: one run of `wasiverse download`, by the host, outside vfs. It fills the program store, and the compiled cache with the platform's compiled programs.

## What is so today

- **vfs does not depend on wasiverse.** Its seven core dependencies are floors (`pyproject.toml`).
- **Two engines in one process fail in the natural order.** vfs's shell and wasiverse each hold a wasmtime engine. wasiverse refuses a run once another engine has taken the process's fault handler after its own started. Reading the catalogue and then running a line was enough: every later program was refused (EXECUTED, `which_engine_starts_first`).
- **Reading the catalogue starts wasiverse's engine, and a forked child of that process can run no program.** Importing wasiverse starts nothing. `catalog()`, `manual()` and `run()` each do (EXECUTED, `what_a_forked_worker_can_run`).
- **`catalog()` is cheap.** The first call took 9 ms and later ones 0.07 ms (EXECUTED, `what_one_wasiverse_object_reads_and_what_a_second_engine_costs`). It opens and hashes no program's file and compiles nothing (READ, `python/wasiverse/_artifacts.py`).
- **`catalog()` can raise.** In a child forked after wasiverse's engine started it raises `RuntimeError` (EXECUTED in [the review](reviews/part-2-spec-review.md), H1). An empty store, a missing one and a file named as the store each answer no program and raise nothing (EXECUTED, the same review).
- **A `Wasiverse()` made with no argument is the module's functions under one name.** It read the same store and cache, gave the same catalogue and manual, and shared one engine with them. Making it loaded no native module, and one made before a fork ran a program in the child. `catalog`, `manual`, `run_async`, `run_wasm_async`, `packages` and `make_snapshot` are its methods, and a run from its snapshot worked (EXECUTED, the same probe; `run_wasm_async` and `packages` READ, `python/wasiverse/_wasiverse.py`).
- **A compiled cache that is a copy is refused by default.** `jq`'s first run took 5.7 s and gave a warning that starts `[cache]`. With `trust_copied_cache=True` it took 25 ms and gave none (EXECUTED, the same probe; the first figure is a compile on a busy machine). A cache built into a container image is usually a copy where the image runs, since unpacking makes new files. Where the folder cannot be written, every start compiles again. For Python that took 38 s, 107 s of processor time and 3.4 GB of memory (READ, wasiverse `docs/production.md`, "The Store and the Cache"). No variable of wasiverse's turns the trust on (READ, `docs/store.md`).
- **A run checks every file it loads against the release's pins.** One changed byte in Python's binary or its library was refused as `NotDownloaded`. A changed `SHA256SUMS` was not, since a run never reads it (EXECUTED, `what_the_release_checks_and_where_a_run_waits`). The check is made on every run: 203 MB for `python`, 3 MB for `jq` (EXECUTED).
- **`downloaded` means the files are present, not that they are right.** It stayed true for a changed file and turned false for a missing one (EXECUTED).
- **The sizes**: the files of all nine programs are 372,613,499 bytes on disk and 347,335,399 to download, of which Python is 311,446,334 (READ, `crates/wasiverse-catalog/artifacts.toml`). The fill step also fetches each program's compiled form: for Linux x86-64, 95,667,179 bytes to download and 446,942,976 in the compiled cache (EXECUTED, summed from the manifest inside the built wheel). So one fill step downloads 443 MB.

## The problem

Every part of spec 6 runs a program, and vfs cannot import the library that runs one. A program's files cannot ride in a wheel: the package index caps a file at 100 MB and vfs's own budget is 50 MB. A fetch of 443 MB inside a verb call is a wait no caller's deadline holds. So the files arrive another way, and a file system must know cheaply which are there.

It must know without breaking the process it runs in, or a verb call. A file system that read the catalogue as it was made would, on wasiverse 0.1.0, lose every program at its first line, and in every forked worker.

## Decisions

### The dependency

1. **vfs depends on `wasiverse==0.1.0`, an exact pin, in `[project] dependencies`.** Reason: a release fixes the digest of every program file and the text of every manual, and vfs's tests hold for the release they ran on. It departs from vfs's other core dependencies, which are floors. The next release is taken by moving the pin.
2. **wasiverse comes from the package index alone**, with no `[tool.uv.sources]` entry. Reason: a fresh clone must reach the files CI reached.
3. **A test reads the lock and holds that wasiverse has a wheel for each platform vfs publishes, and that its Linux wheels are `manylinux_2_28` or lower.** Reason: wasiverse has no source distribution, so a platform without a wheel could install neither.

### Two engines in one process

4. **The shell's engine is made with `config.signals_based_traps(false)`**, one line in `compile` (`crates/vfs-core/src/shell_binding.rs`). The shell's module then checks its own memory bounds in compiled code and takes no fault handler. Every order of a catalogue read, a line and a program worked. Each engine still ended its own program at its fuel, and wasiverse caught a program's memory fault (EXECUTED, `which_engine_starts_first`). The shell's own trap was not raised with the line in place: the recursion in that probe ended at a budget the shell's machine counts itself. The test named below raises it. The cost: 300,000 turns of a shell loop took 2,790 ms against 2,667, a pipeline of 60,000 lines 232 ms against 223, and `true` 7.4 ms in both (EXECUTED; research, not a test). Those are warm lines. The first line of a process also compiles the shell's module, and that compile is slower with the checks: 0.7 s became 1.2 s on four cores, and 2.5 s became 4.05 s held to one core, which is what a forked worker pays (EXECUTED at the build, on release builds of both; research, not a test). The fuel of each was unchanged. With the line in place `cargo test -p vfs-core` passed, and so did the 1,227 tests of `tests/shell` not marked `slow`, on Linux (EXECUTED); the line was then taken out. Reason: the rule is then held by structure. The other way is to start the shell's engine before wasiverse's first call, which also worked, but a host that uses wasiverse itself before making a file system would break it.
5. **`config.macos_use_mach_ports(false)` stays, and its comment becomes**: "Read only where a handler is taken, which the line above turns off; kept so that a forked child could still run a line." Decision 4's line stands directly above it. The module's docstring, which speaks of faults, stands. Reason: the setting costs nothing, and it is the guard if decision 4 is ever undone.

### The program store

6. **A default install holds no program, and a program's files arrive by the fill step alone.** vfs adds no command, method or keyword that downloads. A test holds that no module of `src/vfs` reads `download`, or any name beginning `_`, off `wasiverse` or off the object of decision 7. Reason: a download that vfs's code can reach is one a verb call could one day reach.
7. **`src/vfs/programs/store.py` holds the process's one `Wasiverse`, and every use vfs makes of wasiverse goes through it.** Its accessor is `shared_wasiverse() -> Wasiverse`, a function under `functools.cache`: the object is made at the first call, never at import, and kept. Two threads that make the first call together may each make one; both hold the same settings, so they share one engine. `catalog`, `manual`, `run_async`, `run_wasm_async`, `packages` and `make_snapshot` are called as its methods, by this part and by every later one. `Snapshot.load` and `save` belong to the snapshot and use neither folder.
   - **The store and the compiled cache are wasiverse's own defaults**: `WASIVERSE_STORE` and `WASIVERSE_CACHE` where set, otherwise the platform's folders. vfs names no folder. Reason: a second name kept by vfs could point away from what the fill step filled.
   - **`VFS_TRUST_COPIED_PROGRAMS=1` makes the object with `trust_copied_cache=True`.** It is off by default, since a compiled program is machine code the process runs. Unset, empty and `0` leave it off. Any other value leaves it off too and logs one `WARNING` on `vfs.programs` that names the variable and the value. A host sets it for a cache it built into its own image, readable and writable by the user the application runs as alone. Reason: without it, the first `python3` in every new container compiles Python, which outlasts a line's deadline of 30 s and may outgrow the container's memory. A setting that turns on the running of copied machine code is the host's to make, so vfs never turns it on by itself.
   - **The cost of an object of vfs's own is nothing by default.** A host that also calls wasiverse's functions shares one engine with vfs. With the trust on the process holds two engines, since wasiverse keeps one for each choice of store, cache and trust. The second took 1 ms to start, one thread, and 24 MiB once `jq` and `python3` had run on both; each ran beside the other, whichever started first (EXECUTED, `what_one_wasiverse_object_reads_and_what_a_second_engine_costs`). `Snapshot.check()` takes the functions' engine and not the object's (EXECUTED, the same probe), so with the trust on it starts that second one. It reads the same store, so its answer is right.
   - **The object holds settings and no engine**, so one made before a fork serves the child (EXECUTED, the same probe). The rule of decision 10 is about the first call that starts the engine, not about this object.
   - A store for each file system can be added later without changing a caller.

### What is downloaded

8. **The 31 words and their programs are a constant, `PROGRAM_WORDS: Mapping[str, str]`, in `src/vfs/programs/store.py`.** A test compares it with the catalogue of the pinned release. Reason: `add_tool` refuses these names before any start (part 6), and asking wasiverse for them would start its engine.
9. **`downloaded_programs() -> frozenset[str]` is one call of `shared_wasiverse().catalog()`**, and answers the names of the programs whose `downloaded` is true. It is the only place vfs calls `catalog()`. Any `Exception` from the call answers the empty set and logs one `WARNING` on `vfs.programs` with the exception's words. It never leaves a verb and never fails the start, so the shell's words are served with no program. Reason: a raising read in `_tools_ready` would leave every verb that reaches `/bin`, and one in `_store_tools` would fail the start and take away all 112 shell words, so one missing library would cost the whole shell (EXECUTED in the review, H1).
10. **It is called at the file system's start, never when the file system is made.** The start is spec 5's: the first call that finds the catalogue unstored. `_tools_ready` (`src/vfs/base.py:6568`) makes the call, past its check that the root keeps tool entries and before it reads `self._catalogue`, so that part 6 can add a program's words before the start takes its snapshot. A root that keeps no tool entries reads nothing. A test makes a file system in a parent, forks, and runs a word in the child. Reason: a server that makes its application and then forks its workers is common, and wasiverse's engine must start after the fork. A server that makes a verb call before it forks loses its programs in the workers, and the production page says so. There the names were kept from the parent, so the words are still listed, and each run raises `RuntimeError` and not `NotDownloaded`; part 6 answers it. A host that used wasiverse itself before the fork, with no verb call, has a first read that raises in the worker, and decision 9 answers it: no program is listed.
11. **The answer is kept for the file system's life**, in `self._downloaded_programs: frozenset[str] | None`, which is `None` until it is read. A start made again, for a new catalogue or after a failure, does not read again. The empty set of a raising read is kept too, so the log has one line for each file system. A host that fills the store later starts its application again. Reason: an application's programs are part of its build.

### A program whose files have gone

12. **`wasiverse.NotDownloaded`, raised by a run, answers `vfs.unavailable.program`, status 126, at the word's path, and nothing runs.** The kind is new: a member `program_unavailable` of `ErrorKind`, a child of `vfs.unavailable` with `RetryClass.never`, the phrase "Program unavailable" and the hint "The application's program store lacks this program's files, so a retry will fail until its host restores them." Its `path_means` is "the entry of the program whose files are missing". Its detail is "<word>: the program <program> is not in this application's program store". Its precedent is `vfs.unavailable.integrity`. `tests/shell/test_refusal_words.py` adds it to `THE_FAMILY`. Reason: the parent says "retry shortly", which is false here. 126 is "found and not run", and the entry is there.
13. **The caller is told no host path, and the host's log is told everything.** `files_gone(word, error) -> ResultError` builds the answer and logs one `WARNING` on `vfs.programs` with the word, the program, the store and wasiverse's own message. The store is the value of `WASIVERSE_STORE`, or "the platform's folder" where it is unset, so that a host sees a wrong one. The message names the command that restores the program, and the file only where one is there and does not match its pin: for an absent file it is "jq is not downloaded; run 'wasiverse download jq' first" (EXECUTED in the review, M1). Reason: a host's folders are of no use to a caller and tell it the host's layout.
14. **vfs checks no file of the program store itself.** The check of Python's `SHA256SUMS` in the text of 2026-12-16 is dropped. Reason: a run of 0.1.0 checks each file it loads against its pin.

### Loading a program

15. **No program is loaded before its first run, and no thread of vfs's own is used.** wasiverse checks, loads and compiles on its own workers while the caller awaits, and the longest gap of the event loop was 16 ms through a run of 7.5 s that compiled JavaScript with an empty cache, on a busy machine (EXECUTED, `what_one_wasiverse_object_reads_and_what_a_second_engine_costs`). Python's image is part 9's. Amended on 2026-12-23: the work runs on threads of the file system's own, handed to wasiverse (part 5, decision 15).

### The test store

16. **A test names the programs it runs with the marker `programs(*names)`**, each one of the nine names and never an alias. A test whose marker holds any name outside the nine is never deselected, and fails in its own setup with that name and the nine. A test that carries an engine's marker (`postgres`, `postgres_psycopg`) and `programs` together is never deselected either, and fails in its setup saying so. Reason: collection runs in the xdist workers, where a usage error loses its words (EXECUTED in the review, M3). The Postgres workflow fills no store, so a test with both markers would run nowhere; what a program asks of a storage is a verb, and the verbs have their own Postgres leg.
17. **`pytest_collection_modifyitems` deselects a test whose program is not downloaded**, as it deselects an engine leg with no URL. It calls `downloaded_programs()` only where a collected test carries the marker. No test is skipped by hand.
18. **With `VFS_TEST_PROGRAMS_REQUIRED=1`, every program must be downloaded, and the check runs on the controller before a worker starts.** It names each missing program and the command that fetches it. The Tests job sets it to 1 on its pytest step. `scripts/ci.sh` exports it once, before its first leg, and runs the fill step in each leg after the install step and before either pytest command. A guard test reads both files and holds that each runs the fill step and sets it, and that in `scripts/ci.sh` the export stands before both pytest commands. The check is a `pytest.UsageError` from `pytest_configure`, which the controller prints. Reason: a broken fill step must not deselect tests in silence, and an error raised in an xdist worker's collection is lost.
19. **Every leg of the Tests job runs `wasiverse download --all`, over a program store restored from a cache keyed by the pinned release. `scripts/ci.sh` runs the same command.** The program store alone is cached, never the compiled cache, since a restored cache is a copy and wasiverse would refuse it. The command checks the store and fetches the platform's compiled programs, about 96 MB, on every run of a leg. A first run, with no cache kept yet, fetches about 443 MB on each of the five legs. On a machine whose store and compiled cache the command itself filled, it asks nothing (EXECUTED in the review, M2). `VFS_TRUST_COPIED_PROGRAMS` is not set there, so the suite runs what a default install runs.
20. **Lines of `src/vfs/programs/` are covered with no program's files wherever they can be**, by doubles and direct calls. A double takes the place of `shared_wasiverse` in the module that calls it. A test that needs a program uses the smallest that shows the behaviour, `jq`, `awk` or `utils`. One that runs `python` is also marked `slow`, since each run hashes 203 MB.
21. **The wheel check refuses a program's file in vfs's wheel**: a name ending `.wasm` or `.cwasm` fails `check_wheel_size` and the publish gate.

One more decision about the test store carries the next free number, so that no number cited elsewhere moves.

23. **The Tests workflow has one job more, `engines`, on `macos-latest`.** Windows was in it and was taken out at the build: the extension does not build there, since `tree-sitter-scss` 1.0.0 hands the C compiler `-Wno-unused-parameter`, which MSVC refuses (EXECUTED, the job's first run on `windows-latest`). That is older than this part and is the release workflow's to meet as well, whose `windows-x64` wheel is built the same way. The job's steps keep what Windows needs, so that putting it back is one word. It builds the extension, runs `wasiverse download jq awk`, and runs `tests/programs/test_two_engines.py`, which holds the shell's stack trap, and then the fuel, budget and memory tests of `tests/shell/test_budgets.py` and `tests/shell/test_host.py`. The file of the two engines has a run of pytest to itself, so that a run whose tests are all deselected finds none and fails. The job runs no other test. Reason: how a WebAssembly fault is caught differs on each platform, decision 4 changes it, and every other job of the workflow runs on Linux. Windows went back in on 2026-12-22, by [the extension builds on Windows](../2026-12-22-the-extension-builds-on-windows/spec.md).

### The docs

22. **`documentation/get-started.md` says that vfs installs no program and how to fetch them. `documentation/how-to/take-vfs-to-production.md` gains a section**: "Give the application its programs". It says, in this order:
    - Run `wasiverse download --all`, or name the programs, in the build of the application, **as the user the application runs as**. A compiled cache another user made is refused, root's included. `WASIVERSE_STORE` and `WASIVERSE_CACHE` name the two folders, and the application needs the same values as the build.
    - **In a container image, set `VFS_TRUST_COPIED_PROGRAMS=1`.** Unpacking an image makes new files, so the compiled cache is a copy, and a copy is refused unless the host says to trust it. The folder must keep mode 0700 and each file 0600, and both must belong to the user the application runs as. Set it only for a cache made in the application's own build, since a compiled program is machine code the application runs.
    - What a refused or missing cache costs: each process compiles each program again at its first run where the folder cannot be written. Python took 38 seconds, 107 seconds of processor time and 3.4 GB of memory in wasiverse's own measurement, which is past a line's deadline. The sign is a Python `RuntimeWarning` that starts `[cache]`.
    - The other way is to give the cache a folder that outlives the container and to run the command there once, as the application's user. The setting is then not needed.
    - Make no verb call, and no call of wasiverse, before a fork.
    - The log line for a program whose files have gone, on `vfs.programs`.

    The glossary (`documentation/reference/glossary.json`) gains "Program store" and "Compiled cache".

## Cost

| What | Multiplier | Bound |
|---|---|---|
| `catalog()` | once a file system | 9 ms, no program's file read |
| Answering a verb call | 150,000 a day | nothing |
| Checking a program's files | once a run | 203 MB for `python`, under 0.2 s; an ask of wasiverse in the plan |
| The shell's bounds checks | per line | 4 to 5% of a tight loop |
| The shell's bounds checks, at the compile of the shell's module | once a process, at its first line | 0.5 s more on four cores (0.7 s to 1.2 s), 1.55 s more on one (2.5 s to 4.05 s) |
| The store and the compiled cache | per host | 372,613,499 and 446,942,976 bytes on Linux x86-64; 443 MB to download |
| Loading a trusted copy | once a process where the cache cannot be written, otherwise once | Python's compiled file read whole, about 0.2 s of processor time (READ, `docs/production.md`) |
| Compiling Python, where the cache is missing or refused | once a process where the cache cannot be written, otherwise once | 38 s, 107 s of processor time and 3.4 GB (READ, the same page); decision 7 is what avoids it in a container |
| A second engine, with the trust on and a host that also calls wasiverse's functions | once a process | 1 ms, one thread, 24 MiB with `jq` and `python3` run on both |

## Left as it is

- The catalogue, `exec`, `/bin`, `add_tool` and the shell's hints: part 6.
- vfs's wheel budget of 50 MB and its five platforms.
- The shell's module, its budgets and its fuel.

## Tests

Each is written and seen failing before its code.

- `tests/test_package.py`: `test_vfs_pins_one_wasiverse_release_from_the_package_index`; `test_the_locked_wasiverse_has_a_wheel_for_every_platform_vfs_publishes`; `test_importing_vfs_starts_no_engine_of_wasiverses`, which holds, in a fresh interpreter, that `wasiverse._native` is not in `sys.modules` after `import vfs`; `test_no_module_of_vfs_downloads_or_reads_wasiverses_private_names`; `test_every_call_of_wasiverse_goes_through_the_one_object`, which reads the source of `src/vfs` and holds that `store.py` alone names `Wasiverse(` and that no module calls one of decision 7's functions off the module.
- `tests/programs/test_store.py`: `test_one_wasiverse_is_made_at_the_first_call_and_kept`; `test_copied_programs_are_trusted_only_where_the_host_says_1`, over unset, empty, `0`, `1` and another value, which logs once; `test_the_words_are_the_pinned_releases`; `test_an_empty_store_has_no_program`; `test_a_downloaded_program_is_named`, on a double; `test_making_a_file_system_reads_no_catalogue`, which counts calls of a wrapped `catalog`; `test_a_file_system_reads_the_catalogue_once_at_its_start`, with a second start after `add_tool`; `test_a_catalogue_that_raises_leaves_the_shells_words_served_and_logs_once`; `test_files_gone_answers_126_and_never_retry_and_names_no_path`; `test_files_gone_logs_the_program_the_store_and_the_command`, over an absent file and a changed one. A test that sets a variable clears `shared_wasiverse`'s cache before and after.
- `tests/programs/test_two_engines.py`, marked `programs("jq", "awk")`, each in a fresh interpreter: `test_a_program_runs_after_the_catalogue_and_a_line`; `test_a_program_runs_after_a_program_and_a_line`; `test_each_engine_catches_its_own_trap_and_the_other_goes_on`, where the shell's trap is a stack overflow made on `vfs._native.ShellMachine`, since no line may raise its own depth budget: the source `f() { f; }; f` with `limits={"function_depth": 10**6, "nesting": 10**6, "depth": 10**6, "memory_bytes": 2**31, "module_memory_bytes": 2**31}`, stepped with no replies until it ends, ends with status 137 and the budget `stack` (EXECUTED on the engine as built at `14eed554`, in 177 steps); `test_a_worker_forked_after_the_file_system_is_made_runs_a_program`, not on Windows.
- `tests/test_suite_guards.py`: the marker is registered; a test whose program is absent is deselected; from a child run with two workers, a name that is no program fails that test with the name and the nine, and so does an engine's marker beside `programs` with its own words; an absent program is named under xdist when programs are required; `test.yml` and `scripts/ci.sh` each run the fill step and set `VFS_TEST_PROGRAMS_REQUIRED` to 1, and in `scripts/ci.sh` the export stands before both pytest commands.
- `tests/results/test_result_laws.py`: `test_a_missing_program_degrades_to_unavailable_and_is_never_retried`.

## Scope

In: `pyproject.toml`, `uv.lock`; `src/vfs/programs/__init__.py` and `store.py`; `tests/lint/test_code_shape.py`, where `vfs.programs` joins the rung of `vfs.results` and `vfs.skills` in `LAYERS`, since it imports `vfs.result_errors` and `vfs.paths`, and the catalogue and the file system import it; `tests/shell/test_refusal_words.py`; `src/vfs/result_errors.py`; the call of `downloaded_programs` at the start in `src/vfs/base.py`; `crates/vfs-core/src/shell_binding.rs`; `tests/conftest.py` and the tests named; `.github/workflows/test.yml` and `publish.yml`; `scripts/ci.sh`; the pages of decision 22 and `documentation/reference/glossary.json`.

Out: running a word and its entry (part 6); every budget (part 5); Python's image (part 9); every change in wasiverse (the plan's asks).

## Not checked

- Windows. The extension does not build there (decision 23), so neither engine was run on it. Decision 4 was run on Linux, and on macOS by the `engines` job. Both were run there on 2026-12-22, by [the extension builds on Windows](../2026-12-22-the-extension-builds-on-windows/spec.md).
- A real container image, built and then run on another host. The copy of the compiled cache was made in a folder on one machine, with its modes kept, and only `jq` was run on it. The cost of compiling Python is wasiverse's figure and was not run again.
- Whether every folder above the compiled cache on CI's machine is closed to other users' writes, as wasiverse asks. Where it is not, each run warns and compiles in memory.

## Choices to confirm

1. **Whether a wasiverse word is listed where its program is not downloaded.** The side taken: no, so a caller is never shown a word that cannot run. The other side lists all 31 everywhere and answers 126 for a missing one, which needs no read at the start.
2. **How a compiled cache built into a container image is used (decision 7).** The side taken: vfs holds one `Wasiverse` of its own, and `VFS_TRUST_COPIED_PROGRAMS=1` makes it trust a copied cache, off by default. It keeps the outcome wanted, one command in the application's build. The other side keeps to wasiverse's functions and no setting of vfs's, and the page tells a container host to give the cache a folder that outlives the container and to run the fill step there. The side taken can be dropped later, since the setting is off unless a host names it.

## One line

vfs pins wasiverse 0.1.0, its shell's engine gives up the fault handler so that both engines run in any order, a program's files are put on the host when the application is built, one `Wasiverse` serves the process, and a file system reads which are there at its start and never when it is made.
