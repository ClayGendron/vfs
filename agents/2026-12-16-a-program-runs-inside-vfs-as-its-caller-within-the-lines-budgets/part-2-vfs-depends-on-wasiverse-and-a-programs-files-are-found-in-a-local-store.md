# vfs depends on wasiverse, and a program's files are found in a local store

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for the release of wasiverse 0.1.0. It is part 2 of [the plan](plan.md) and the first part to be built. Nothing is built, and this text has not been reviewed; [the review](reviews/part-2-spec-review.md) read the text of 2026-12-16, which git holds. It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, tag `wasiverse-v0.1.0`, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe under [probes/release-0.1.0/](probes/release-0.1.0/), each beside its output, or by a command this text names.

## The outcome wanted

vfs installs wasiverse. A host decides which programs its application can run by filling one folder when it builds the application.

```
$ pip install vfs-py              # brings wasiverse's library, and no program
$ wasiverse download --all        # 347 MB, once, when the application's image is built
```

- **No verb call downloads anything.** A program's files are on the host before any caller asks for them, or the program is not offered.
- **A line and a program run in one process, in any order.**
- **A server that makes its file system and then forks its workers can run programs in each worker.**
- **A program whose files have gone answers one refusal**, `vfs.unavailable.program` with status 126, and the host's log says which file.
- **The suite has a store to test against.** A test names the programs it runs, and is deselected where their files are absent.

This part makes no word runnable and lists none. Part 6 does both.

## Builds on

- **Ruling 73 (2026-12-06)**: wasiverse is a core dependency.
- **Decided 2026-12-22**: one application, or one cluster, embeds vfs over one database. So every process of an application holds the same programs, and nothing here handles a mix.
- **Spec 5, built on `spec-5-side-specs` and not yet on `dev`**: a start writes the entries of `/bin` at the first call that finds the catalogue unstored (`_tools_ready`, `src/vfs/base.py`), and `shipped_catalogue()` holds the words vfs ships (`src/vfs/catalogue.py:207`).
- **wasiverse 0.1.0, released on 2026-12-21.** It has one wheel for each of six platforms, for Python 3.11 and later, and no source distribution. The Linux wheels are `manylinux_2_28`. vfs's lock resolves with `wasiverse==0.1.0` in 163 packages, one more than today (EXECUTED, `uv lock` in a copy of the tree).

## Terms

The plan's terms hold. This part adds two.

- **The compiled cache**: the folder, apart from the program store, where wasiverse keeps a program compiled for this machine. It holds machine code and must be private to the user the process runs as.
- **The fill step**: one run of `wasiverse download`, by the host, outside vfs.

## What is so today

- **vfs does not depend on wasiverse.** Its seven core dependencies are floors (`pyproject.toml`).
- **Two engines in one process fail in the natural order.** vfs's shell and wasiverse each hold a wasmtime engine. wasiverse refuses a run once another engine has taken the process's fault handler after its own started. Reading the catalogue and then running a line was enough: every later program was refused (EXECUTED, `which_engine_starts_first`).
- **Reading the catalogue starts wasiverse's engine, and a forked child of that process can run no program.** Importing wasiverse starts nothing. `catalog()`, `manual()` and `run()` each do (EXECUTED, `what_a_forked_worker_can_run`).
- **`catalog()` is cheap.** The first call took 7 ms and later ones 0.2 ms. None read a program's file or loaded one (EXECUTED).
- **A run checks every file it loads against the release's pins.** One changed byte in Python's binary or its library was refused as `NotDownloaded`. A changed `SHA256SUMS` was not, since a run never reads it (EXECUTED, `what_the_release_checks_and_where_a_run_waits`). The check is made on every run: 203 MB for `python`, 3 MB for `jq` (EXECUTED).
- **`downloaded` means the files are present, not that they are right.** It stayed true for a changed file and turned false for a missing one (EXECUTED).
- **The sizes**: all nine programs are 372,613,499 bytes on disk and 347,335,399 to download, of which Python is 311,446,334 (READ, `crates/wasiverse-catalog/artifacts.toml`).

## The problem

Every part of spec 6 runs a program, and vfs cannot import the library that runs one. A program's files cannot ride in a wheel: the package index caps a file at 100 MB and vfs's own budget is 50 MB. A fetch of 347 MB inside a verb call is a wait no caller's deadline holds. So the files arrive another way, and a file system must know cheaply which are there.

It must know without breaking the process it runs in. A file system that read the catalogue as it was made would, on wasiverse 0.1.0, lose every program at its first line, and in every forked worker.

## Decisions

### The dependency

1. **vfs depends on `wasiverse==0.1.0`, an exact pin, in `[project] dependencies`.** Reason: a release fixes the digest of every program file and the text of every manual, and vfs's tests hold for the release they ran on. It departs from vfs's other core dependencies, which are floors. The next release is taken by moving the pin.
2. **wasiverse comes from the package index alone**, with no `[tool.uv.sources]` entry. Reason: a fresh clone must reach the files CI reached.
3. **A test reads the lock and holds that wasiverse has a wheel for each platform vfs publishes, and that its Linux wheels are `manylinux_2_28` or lower.** Reason: wasiverse has no source distribution, so a platform without a wheel could install neither.

### Two engines in one process

4. **The shell's engine is made with `config.signals_based_traps(false)`**, one line in `compile` (`crates/vfs-core/src/shell_binding.rs`). The shell's module then checks its own memory bounds in compiled code and takes no fault handler. Every order of a catalogue read, a line and a program worked, and each engine still caught its own program's memory fault and its own spent budget (EXECUTED). The cost: 300,000 turns of a shell loop took 2,790 ms against 2,667, a pipeline of 60,000 lines 232 ms against 223, and `true` 7.4 ms in both (EXECUTED; research, not a test). The fuel of each was unchanged. With the line in place `cargo test -p vfs-core` passed, and so did the 1,227 tests of `tests/shell` not marked `slow`, on Linux (EXECUTED); the line was then taken out. Reason: the rule is then held by structure. The other way is to start the shell's engine before wasiverse's first call, which also worked, but a host that uses wasiverse itself before making a file system would break it.
5. **`config.macos_use_mach_ports(false)` stays as it is, with its comment changed**, since the shell now takes neither kind of handler. Reason: it costs nothing, and it is the guard if decision 4 is ever undone.

### The program store

6. **A default install holds no program, and a program's files arrive by the fill step alone.** vfs adds no command, method or keyword that downloads. A test holds that no module of `src/vfs` reads `download`, or any name beginning `_`, off `wasiverse`. Reason: a download that vfs's code can reach is one a verb call could one day reach.
7. **The program store and the compiled cache are wasiverse's own, one of each for the process**: `WASIVERSE_STORE` and `WASIVERSE_CACHE` where set, otherwise the platform's folders. vfs adds no setting, and calls the module's functions, never a `Wasiverse` of its own. Reason: a second name kept by vfs could point away from what a run searches. A store for each file system can be added later without changing a caller.

### What is downloaded

8. **The 31 words and their programs are a constant, `PROGRAM_WORDS: Mapping[str, str]`, in `src/vfs/programs/store.py`.** A test compares it with `wasiverse.catalog()` of the pinned release. Reason: `add_tool` refuses these names before any start (part 6), and asking wasiverse for them would start its engine.
9. **`downloaded_programs() -> frozenset[str]` is one call of `wasiverse.catalog()`**, and answers the names of the programs whose `downloaded` is true. It is the only place vfs calls `catalog()`.
10. **It is called at the file system's start, never when the file system is made.** The start is spec 5's: the first call that finds the catalogue unstored. A test makes a file system in a parent, forks, and runs a word in the child. Reason: a server that makes its application and then forks its workers is common, and wasiverse's engine must start after the fork. A server that makes a verb call before it forks loses its programs in the workers, and the production page says so.
11. **The answer is kept for the file system's life.** A host that fills the store later starts its application again. Reason: an application's programs are part of its build.

### A program whose files have gone

12. **`wasiverse.NotDownloaded`, raised by a run, answers `vfs.unavailable.program`, status 126, at the word's path, and nothing runs.** The kind is new: a member `program_unavailable` of `ErrorKind`, a child of `vfs.unavailable` with `RetryClass.never`, the phrase "Program unavailable" and the hint "The application's program store lacks this program's files, so a retry will fail until its host restores them." Its precedent is `vfs.unavailable.integrity`. Reason: the parent says "retry shortly", which is false here. 126 is "found and not run", and the entry is there.
13. **The caller is told no host path, and the host's log is told everything.** `files_gone(word, error) -> ResultError` builds the answer and logs one `WARNING` on `vfs.programs` with the word, the program and wasiverse's own message, which names the file and the command that restores it. Reason: a host's folders are of no use to a caller and tell it the host's layout.
14. **vfs checks no file of the program store itself.** The check of Python's `SHA256SUMS` in the text of 2026-12-16 is dropped. Reason: a run of 0.1.0 checks each file it loads against its pin.

### Loading a program

15. **No program is loaded before its first run, and no thread of vfs's own is used.** wasiverse checks, loads and compiles on its own workers while the caller awaits, and the longest gap of the event loop was 6 ms while it compiled JavaScript with an empty cache (EXECUTED). Python's image is part 9's.

### The test store

16. **A test names the programs it runs with the marker `programs(*names)`**, one of the nine names and never an alias. A name outside the nine is a `pytest.UsageError` at collection.
17. **`pytest_collection_modifyitems` deselects a test whose program is not downloaded**, as it deselects an engine leg with no URL. No test is skipped by hand.
18. **With `VFS_TEST_PROGRAMS_REQUIRED=1`, every program must be downloaded, and the check runs on the controller before a worker starts.** It names each missing program and the command that fetches it. The Tests job and `scripts/ci.sh` set it. Reason: a broken fill step must not deselect tests in silence, and an error raised in an xdist worker's collection is lost.
19. **The Tests job fills the store from a cache keyed by the pinned release, on every leg, and `scripts/ci.sh` runs the same `wasiverse download --all`.** The first run asks the release host for 347 MB, and later runs ask nothing.
20. **Lines of `src/vfs/programs/` are covered with no program's files wherever they can be**, by doubles and direct calls. A test that needs a program uses the smallest that shows the behaviour, `jq`, `awk` or `utils`. One that runs `python` is also marked `slow`, since each run hashes 203 MB.
21. **The wheel check refuses a program's file in vfs's wheel**: a name ending `.wasm` or `.cwasm` fails `check_wheel_size` and the publish gate.

### The docs

22. **`documentation/get-started.md` says that vfs installs no program and how to fetch them. `documentation/how-to/take-vfs-to-production.md` gains a section**: fill the store in the build of the application, as the user the application runs as, since a compiled cache another user made is refused; the two variables; make no verb call before a fork; the log line for a program whose files have gone. The glossary gains "Program store".

## Cost

| What | Multiplier | Bound |
|---|---|---|
| `catalog()` | once a file system | 7 ms, no program's file read |
| Answering a verb call | 150,000 a day | nothing |
| Checking a program's files | once a run | 203 MB for `python`, under 0.2 s; an ask of wasiverse in the plan |
| The shell's bounds checks | per line | 4 to 5% of a tight loop |
| The store | per host | 372,613,499 bytes and the compiled cache |

## Left as it is

- The catalogue, `exec`, `/bin`, `add_tool` and the shell's hints: part 6.
- vfs's wheel budget of 50 MB and its five platforms.
- The shell's module, its budgets and its fuel.

## Tests

Each is written and seen failing before its code.

- `tests/test_package.py`: `test_vfs_pins_one_wasiverse_release_from_the_package_index`; `test_the_locked_wasiverse_has_a_wheel_for_every_platform_vfs_publishes`; `test_importing_vfs_starts_no_engine_of_wasiverses`; `test_no_module_of_vfs_downloads_or_reads_wasiverses_private_names`.
- `tests/programs/test_store.py`: `test_the_words_are_the_pinned_releases`; `test_an_empty_store_has_no_program`; `test_a_downloaded_program_is_named`, on a double; `test_making_a_file_system_reads_no_catalogue`, which counts calls of a wrapped `catalog`; `test_a_file_system_reads_the_catalogue_once_at_its_start`; `test_files_gone_answers_126_and_never_retry_and_names_no_path`; `test_files_gone_logs_the_file_and_the_command`.
- `tests/programs/test_two_engines.py`, marked `programs("jq", "awk")`, each in a fresh interpreter: `test_a_program_runs_after_the_catalogue_and_a_line`; `test_a_program_runs_after_a_program_and_a_line`; `test_each_engine_catches_its_own_memory_fault_and_the_other_goes_on`; `test_a_worker_forked_after_the_file_system_is_made_runs_a_program`, not on Windows.
- `tests/test_suite_guards.py`: the marker is registered; a test whose program is absent is deselected; a name that is no program is a usage error; an absent program is named under xdist when programs are required; the Tests job and the gate fill the same store.
- `tests/results/test_result_laws.py`: `test_a_missing_program_degrades_to_unavailable_and_is_never_retried`.

## Scope

In: `pyproject.toml`, `uv.lock`; `src/vfs/programs/__init__.py` and `store.py`; `src/vfs/result_errors.py`; the call of `downloaded_programs` at the start in `src/vfs/base.py`; `crates/vfs-core/src/shell_binding.rs`; `tests/conftest.py` and the tests named; `.github/workflows/test.yml` and `publish.yml`; `scripts/ci.sh`; the pages of decision 22.

Out: running a word and its entry (part 6); every budget (part 5); Python's image (part 9); every change in wasiverse (the plan's asks).

## Not checked

- macOS and Windows. Decision 4 was run on Linux alone. The shell's catching of its own faults on macOS with no handler, and Windows's order of handlers, are the first things to run in the build.
- Whether a compiled cache made while a container image is built is accepted when the image runs on another host. wasiverse refuses a cache "copied from another host" by default (READ, `docs/store.md`). If it is refused there, each process compiles again at its first run, or the application passes `trust_copied_cache`, which needs a `Wasiverse` of vfs's own and so changes decision 7.
- `actions/cache` restoring the compiled cache with the private mode wasiverse asks for.

## Choices to confirm

1. **Whether a wasiverse word is listed where its program is not downloaded.** The side taken: no, so a caller is never shown a word that cannot run. The other side lists all 31 everywhere and answers 126 for a missing one, which needs no read at the start.

## One line

vfs pins wasiverse 0.1.0, its shell's engine gives up the fault handler so that both engines run in any order, a program's files are put on the host when the application is built, and a file system reads which are there at its start and never when it is made.
