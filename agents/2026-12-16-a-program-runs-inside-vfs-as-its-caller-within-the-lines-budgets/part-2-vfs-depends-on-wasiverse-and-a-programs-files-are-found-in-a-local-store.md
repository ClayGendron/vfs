# vfs depends on wasiverse, and a program's files are found in a local store

A draft, written on 2026-12-16. It is not reviewed, and nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `2dd1a1b7`, whose `src/`, `tests/`, `scripts/` and `.github/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 2 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "Programs run inside vfs", and the first part of that plan to be built. It is written from ruling 73, from decision 19 of [spec 5's part 19](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-every-caller-may-run-them.md), and from wasiverse's specification 224, which is reviewed and not built. A line marked READ was read in the named file. A line marked EXECUTED was run by one of two probes, each beside its output: [what the built wasiverse does with a program's files](probes/part-2/part_2_how_wasiverse_finds_verifies_and_caches_a_programs_files.py) ([output](probes/part-2/part_2_how_wasiverse_finds_verifies_and_caches_a_programs_files.txt)), run in wasiverse's own environment against its built wheel, and [what vfs installs today and what the built wheel asks of a machine](probes/part-2/part_2_what_vfs_installs_today_and_what_the_built_wasiverse_wheel_requires.py) ([output](probes/part-2/part_2_what_vfs_installs_today_and_what_the_built_wasiverse_wheel_requires.txt)), run in vfs's environment on this branch.

## The outcome wanted

vfs installs wasiverse, and a host decides which programs a file system can run by filling one directory on its machine before it makes the file system.

```
$ pip install vfs-py                       # brings wasiverse's harness; no program's files
$ wasiverse-py download --programs jq,utils
$ python - <<'EOF'
from vfs import VirtualFileSystem
fs = VirtualFileSystem()                   # reads once which programs are installed
EOF
```

- **No verb call downloads anything.** A program's files are on the host's disk before any caller asks for them, or the program is not offered.
- **What is installed is read once, when a file system is made.** It costs no network, no hash and no compile, and nothing is read again on a verb call.
- **A word read as installed whose files have gone answers one refusal**, `vfs.unavailable` with status 126, and the host's log says which file and how to put it back.
- **The suite has a store to test against.** A test names the programs it runs; where their files are absent it is deselected, and on the gate's machine every program's files are present, so nothing is deselected there.

This part makes no word runnable and lists none: part 6 runs a word and part 7 lists it. What this part makes is the dependency, the reading of the store, the refusal for files that have gone, and the test store every later part runs against.

## Builds on

- **Ruling 73 (2026-12-06)**: wasiverse is a core dependency of vfs.
- **Spec 5's part 19**, drafted and not built. Its decision 19: "A wasiverse word is listed where its program's files are in the store the file system reads. No verb call fetches a file over a network. A word whose files are absent is not listed and is not found, and the name stays refused to `add_tool`." This part supplies the reading that decision names; parts 6 and 7 apply it. Its decision 4, "the catalogue reads the tables when a file system is made", is the precedent for reading once.
- **[The plan](plan.md)**, reviewed and fit to build from. Its row for part 2 under "What each part owns" is the scope of this part, and its choice 2 is the side this part takes on how 0.1.0 depends on wasiverse.
- **wasiverse as built at `b79f2eb`**, relied on as it stands:
  - `wasiverse.run_async` looks for a program's files on every run, in the roots named by `WASIVERSE_ARTIFACTS` or the platform's default, verifies each file's SHA-256 against the digest in the wheel's embedded manifest, and raises `wasiverse.ArtifactsMissing`, a subclass of `RuntimeError`, when a file is absent, unreadable or of other bytes (READ, `python/wasiverse/_artifacts.py:278-402`, `_types.py:45-46`; EXECUTED, the first probe's parts C, D and E).
  - A file's digest is computed once in a process for each path and stat stamp, and kept (READ, `_artifacts.py:152-164`, `_process.py:65`); a loaded module is kept for each path, stamp and engine (READ, `_process.py:173-199`).
  - `wasiverse.download` and the console script `wasiverse-py download` fetch and verify pinned files into the store, with no HTTP request when the store already holds them verified (READ, `_download.py:30-68`, `cli.py:289-320`, `docs/wasiverse/python.md:19`).
- **wasiverse's specification 224, "The catalogue and a manual for every name"**, reviewed twice and not built. This part relies on three of its decisions, quoted:
  - Decision 1: "`catalog()` returns the catalogue as data. It returns a tuple of `Program`, a frozen dataclass … Its fields use the manifest's own names: `name`, `aliases` (a tuple), `tier`, `version`, `licence`, `description`, `exec_model`, `has_host_door`, `supports_sessions`, `supports_snapshots`, and `installed`."
  - Decision 2: "`installed` means a default `run` would find its files. … The check is presence only: it opens and hashes no file, opens no network connection, loads no engine and compiles nothing, and `run` still verifies digests as today. It is read afresh on each call."
  - Decision 3: "The catalogue is parsed once in a process".
  - What this part does if 224's build changes the shape is decision 14.
- **wasiverse's specification 222, "A call names its working directory"**, reviewed and not built. This part's code does not use it. The pin of decision 1 waits for the release that holds both 222 and 224, so that part 6 can build on the same pin and the pin moves once.
- **The order.** This part is built first of the work. It waits on one thing outside this repository: a release of wasiverse on the package index holding 222 and 224, with the wheels decision 3 requires. No other part of spec 6 can be built before it, since each runs a program and needs the import, the reading of the store and the test store.

## Terms

The plan's terms hold: wasiverse, a program, a wasiverse word, a run, installed, the store. This part adds four.

- **The program store**: the plan's "the store", as the docs name it, to keep it apart from the kernel store. It is the directories on the host machine where wasiverse keeps a program's files, and beside them the compiled cache.
- **The compiled cache**: the directory where wasiverse keeps a program compiled for this machine (`.cwasm` files), apart from the files the program store holds.
- **The fill step**: one run of `wasiverse-py download` (or `wasiverse.download`) by the host, outside vfs, that puts a program's files in the program store.
- **The test store**: the program store of the machine that runs the suite, and the marker, hook and steps that decide which tests run against it.

## What the code does today

### vfs

- **vfs does not depend on wasiverse.** The seven core dependencies are `pyproject.toml:35-43`; none is wasiverse, `uv.lock` holds 162 packages and no wasiverse, there is no `[tool.uv.sources]`, and `wasiverse` and `vfs.programs` cannot be imported in vfs's environment (EXECUTED, the second probe's part A). Every core dependency is a floor (`>=`); bounds above appear only on extras whose behaviour a test pins (`pyproject.toml:64-70`).
- **vfs's extension builds against the stable ABI from 3.11** (`crates/vfs-core/Cargo.toml:20`, `abi3-py311`) and links wasmtime 51.0.1 for the shell's machine (`crates/vfs-core/Cargo.toml:24`).
- **vfs publishes five wheels**: Linux x86_64 and aarch64 at `manylinux_2_28`, macOS on both chips, Windows x64 (`.github/workflows/publish.yml:26-31`; EXECUTED, part A). No musl wheel, since `sqlite-vec` ships none (`publish.yml:7-8`).
- **The wheel budget is 50 MB**, checked by `check_wheel_size` in `scripts/ci.sh:25` and `:48-58` and by the "Wheel size gate" of `publish.yml:122-135`. It measures vfs's own wheel. The shell's WebAssembly module is compiled into the extension (`crates/vfs-core/src/shell_binding.rs:31`), and no `.wasm` file is in `src/vfs`.
- **The Tests job runs five Python versions**, 3.11 to 3.15, on `ubuntu-latest`, with `uv sync --all-extras --group dev --group docs` and then lint, format, types on 3.13, and the tests, with coverage at 100% on 3.13 (`.github/workflows/test.yml:52-108`). `scripts/ci.sh` runs the same steps for one leg, 3.13 by default (`scripts/ci.sh:69-86`).
- **The suite deselects the engine legs whose URL is unset**, in `pytest_collection_modifyitems` of `tests/conftest.py:269-299`, and a guard test holds every engine marker registered (`tests/test_suite_guards.py:342-346`). Markers are registered in `pyproject.toml:180-186`.
- **The file system is made in one constructor**, `AsyncVirtualFileSystem.__init__` (`src/vfs/base.py:565-640`), which already reads the line budgets once there (`router_lines(shell_budgets)`, `:592`) and starts with an empty catalogue (`:604`).
- **A refusal's exit status is read from its kind.** `not_found` is 127, `invalid` 2, `timeout` 124, `cancelled` 130, `budget_exhausted` 137, and every other kind 126, "found and not run" (`src/vfs/results/execution.py:28-29`, `:50-57`, `:496-512`). `vfs.unavailable` is "a resource failed" (`src/vfs/result_errors.py:156`), and a `vfs.*` error is built only by `classified`, whose message must never carry a path (`result_errors.py:464-472`, `:628-674`).
- **The install page** is `documentation/get-started.md:5-19`: `pip install vfs-py`, and the Postgres extra.

### wasiverse at `b79f2eb`

- **The package is `wasiverse` 0.1.0**, built by maturin, `requires-python = ">=3.11"`, with no Python dependency (`python/pyproject.toml:1-17`). Its extension builds against the stable ABI from 3.11 (`Cargo.toml:27`, pyo3 `abi3-py311`) and links wasmtime 51.0 (`Cargo.toml:26`). Its catalogue's release tag is `wasiverse-v0.1.0` (`crates/wasiverse-manifest/artifacts.toml:2`).
- **The built wheel holds the harness alone.** EXECUTED, the second probe's part B: `wasiverse-0.1.0-cp311-abi3-manylinux_2_38_x86_64.whl`, 7,292,214 bytes, 26 files, no `.wasm`, no `.cwasm` and no program's library. Its native module needs glibc 2.38, for `__isoc23_sscanf` and `__isoc23_strtol`.
- **The release builds Linux wheels outside a manylinux container.** It runs `maturin build --release --locked --target <triple>` on `ubuntu-24.04` and passes a compatibility flag for musl alone (READ, `.github/workflows/wasiverse-release.yml:623-688`, `:781-785`). It uploads wheels and no source distribution to the package index (`:1284`, `dist-wheels/*`). It builds for eight platforms, which include vfs's five (`:623-688`).
- **Importing wasiverse loads no engine.** EXECUTED, part A: `wasiverse._native` is not in `sys.modules` after `import wasiverse`. The public names about files are `artifact_dir`, `artifacts` and `download`; there is no `catalog`, `manual` or `Program` (EXECUTED).
- **Where the program store is looked for.** `WASIVERSE_ARTIFACTS` where set; otherwise, on Linux, `$XDG_DATA_HOME/wasiverse/artifacts` or `~/.local/share/wasiverse/artifacts`; on macOS `~/Library/Application Support/wasiverse/artifacts`; on Windows `%LOCALAPPDATA%\wasiverse\artifacts` (READ, `crates/wasiverse-core/src/platform/mod.rs:117-133`, `posix.rs:122-144`, `windows.rs:71-75`). EXECUTED for Linux, part B: with `HOME=/home/someone`, `/home/someone/.local/share/wasiverse/artifacts`; with `XDG_DATA_HOME=/srv/data`, `/srv/data/wasiverse/artifacts`; with `WASIVERSE_ARTIFACTS=/srv/store`, `/srv/store`, which is then the only root a catalogue program is looked for in. A checkout's build directories are searched only when the package runs from wasiverse's own checkout, and not from an installed wheel (EXECUTED: `_REPO_ROOT` is `None`).
- **Where the compiled cache is.** `WASIVERSE_CACHE` where set; otherwise `$XDG_CACHE_HOME/wasiverse` or `~/.cache/wasiverse` on Linux, `~/Library/Caches/wasiverse` on macOS, `%LOCALAPPDATA%\wasiverse\cache` on Windows (READ, `platform/mod.rs:52-70`, `posix.rs:68-80`, `windows.rs:53-57`). `cache_dir=` of a run overrides it, and `cache_dir=False` keeps compiled modules in memory alone (READ, `_artifacts.py:50-61`). Precompiled modules are loaded only from a private, owner-only directory that is no symbolic link and not world-writable (READ, `docs/wasiverse/security.md:34`).
- **The store's layout** is `<store>/<release_tag>/<local_path>` (READ, `_download.py:42-44`), and a run looks for a file at `<root>/<release_tag>/<local_path>`, `<root>/<local_path>` and `<root>/<file name>`, in that order (READ, `_artifacts.py:294-300`).
- **A run in a store that holds nothing raises before any file call.** EXECUTED, part C: `perl`, `python` and `rev` each raised `ArtifactsMissing`, a `RuntimeError`, with no provider call, no hash, no connection, nothing loaded and nothing compiled. The messages name the host's directory and the fill command, for example "program 'perl' binary (perl-reactor.wasm) not found; install it with `wasiverse download --programs perl` or set $WASIVERSE_ARTIFACTS".
- **A program's files are verified once in a process and loaded once.** EXECUTED, part D, in a store of hard links to the built files:

  | Run | Bytes hashed | Loaded | Compiled | Connections | `os.stat` calls from Python |
  |---|---|---|---|---|---|
  | `perl`, first | 32,156,513 (2 files) | 1 | 0 | 0 | 9 |
  | `perl`, second and third | 0 | 0 | 0 | 0 | 7 |
  | `python`, first | 197,205,324 (3 files) | 1 | 0 | 0 | 10 |
  | `python`, second | 0 | 0 | 0 | 0 | 7 |

  Nothing compiled because the compiled cache already held both programs. The Rust side's own file calls were not counted.
- **Files of other bytes, and files that have gone, raise the same type.** EXECUTED, parts D and E: a `jq.wasm` whose bytes are not the pinned ones raised `ArtifactsMissing` "… failed SHA-256 verification (got b9ee96b40c6792b6…, expected 98de8d289ff5a828…)", after hashing 3,041,978 bytes. After perl had run in the process, removing its two binaries made the next run raise "binary … not found", and replacing one with other bytes made it raise "failed SHA-256 verification". The answer is read afresh on each run: a file kept in the process's memory does not mask its removal from disk.
- **What each program's files weigh.** EXECUTED, part F, from `artifacts.toml`:

  | Program | Words | A default run needs | All its files on disk | Download |
  |---|---|---|---|---|
  | python | 2 | 197,215,905 | 308,450,456 | 308,450,456 |
  | js | 4 | 4,520,087 | 5,756,594 | 2,507,682 |
  | perl | 1 | 32,156,513 | 41,084,468 | 27,948,438 |
  | jq | 2 | 3,033,770 | 3,870,130 | 1,517,420 |
  | awk | 1 | 287,371 | 378,431 | 168,787 |
  | utils | 17 | 195,062 | 497,060 | 371,666 |
  | sqlite3 | 1 | 1,809,541 | 1,899,785 | 661,270 |
  | rg | 2 | 2,225,494 | 2,803,728 | 1,218,078 |
  | sed | 1 | 131,147 | 222,915 | 136,303 |
  | all nine | 31 | 241,574,890 | 364,963,567 | 342,980,100 |

  The compiled cache this probe ran against held three compiled modules of 371,941,560, 16,839,008 and 385,064,992 bytes, 773,845,560 in all: Python's plain and snapshot modules and Perl's reactor (READ, a listing of `build/wasiverse-test-cache`). The precompiled modules a release publishes are not in the in-repository `artifacts.toml`, and their sizes were not read.
- **The legacy variable `WASI_PYTHON_ARTIFACTS`** is honoured for the Python set (`_artifacts.py:88`) and not for the other programs (`_artifacts.py:280`). Specification 224's decision 2 makes one function own the lookup.

## The problem

Every part of spec 6 runs a program, and vfs cannot import the harness that runs one. That is the first gap.

The second is size. A program's files are large: Python's run needs 197 MB, and all nine programs need 365 MB on disk. They cannot ride in a wheel, vfs's or wasiverse's: the package index caps a file at 100 MB, and vfs's own budget is 50 MB. So the files arrive by another road, and the design must say which road and when.

The road must never be a verb call. At the reference deployment a verb call is one of about 150,000 a day, about 20 a second at peak, and an agent waits on each. A 308 MB fetch inside a caller's `exec` is a wait no deadline of a line holds (30 seconds by default), and it would make one caller's latency depend on the host's network. Spec 5's part 19 decision 19 already rules this out: a word whose files are absent is not listed.

So a file system must know which programs are installed. It must know cheaply, since files are checked on the host's disk, and it must not pay for it per verb call. And when the knowledge goes stale, because a host deleted a file under a running process, the caller must get one clear refusal, and the host must get the path to fix.

The third gap is the suite. Every later part's tests run programs. A test machine without the files must still run the rest of the suite. The gate's machine must have every program, or the coverage gate and the program tests are meaningless.

## Decisions

### The dependency

1. **vfs depends on wasiverse as a core dependency, pinned to one exact release: `"wasiverse==0.1.0"` in `[project] dependencies`.** The release is the first on the package index that holds wasiverse's specifications 222 and 224. Its number is 0.1.0 by wasiverse's `python/pyproject.toml:7` and by its catalogue's release tag (`artifacts.toml:2`); if that release carries another number, the pin names that number. The number is written once, in `pyproject.toml`: the lock carries it, and the CI cache key reads it from the installed package (decision 24). A comment above the line says why it is exact. Reason: ruling 73 makes it core. It is exact because a wasiverse release fixes the digest of every program file (`artifacts.toml`), the release tag in the store's layout (`_download.py:42-44`) and, by 224's decision 8, the digest of every manual part 7 serves; a vfs release tested against one release's files and manuals is not tested against another's. A pin moves only by a pull request that runs the whole gate. Precedent: the plan's choice 2. It departs from every other core dependency, each a floor; this is the one exact pin, and its comment says so. It is choice 1.
2. **On `dev` and `main`, wasiverse comes from the package index alone.** `pyproject.toml` holds no `[tool.uv.sources]` entry for wasiverse, and the lock's entry for it has `source = { registry = "https://pypi.org/simple" }`. A work branch may add a source that names a wheel built from wasiverse's tag, to prove a part before the release exists; the test `test_vfs_declares_one_exact_wasiverse_release_from_the_package_index` fails while that source is present, so a pull request carrying it cannot be green. Reason: a published wheel's metadata cannot carry a direct reference the index will take (the plan's choice 2, READ and not checked here), and a fresh clone's `uv sync` must reach the same files CI reached.
3. **The locked release has a wheel for each of the five platforms vfs publishes, and its Linux wheels are tagged `manylinux_2_28` or lower.** The five are those of `publish.yml:26-31`: Linux x86_64 and aarch64, macOS arm64 and x86_64, Windows x64. A test reads the lock's list of wasiverse's wheels and holds both rules. Reason: wasiverse publishes no source distribution (`wasiverse-release.yml:1284`), so a platform with no wheel cannot install wasiverse, and so cannot install vfs; vfs's own source distribution, its fallback for a platform with no vfs wheel (`publish.yml:5-6`), then installs nowhere wasiverse has no wheel. A Linux wheel above `manylinux_2_28` raises vfs's floor without a word: the wheel built here needs glibc 2.38 (EXECUTED), and the release's Linux build, as configured at `b79f2eb`, runs on `ubuntu-24.04` with no compatibility flag (`wasiverse-release.yml:781-785`), so its wheels would need glibc 2.38 or later where vfs's need 2.28. That would refuse vfs on hosts such as Ubuntu 22.04 (glibc 2.35) and Debian 12 (2.36), which vfs serves today. So this part does not land on a release that fails the test. It is choice 2.
4. **One wasiverse wheel for each platform serves every Python version the matrix runs.** wasiverse builds against the stable ABI from 3.11 (`Cargo.toml:27`; the tag `cp311-abi3`, EXECUTED), as vfs's extension does (`crates/vfs-core/Cargo.toml:20`), and its `requires-python` is vfs's, `>=3.11`. The five legs of the Tests job install the same wheel, and no leg is added or dropped. Reason: a stable-ABI wheel is installed on every later CPython; the test of decision 3 also holds that each locked wheel's tag is `cp311-abi3` or names every version from 3.11 to 3.15.
5. **vfs's extension, and the wasmtime it links, are left as they are.** vfs links wasmtime 51.0.1 and wasiverse 51.0, each in its own extension. Reason: the plan's review ran both in one process, a vfs line, a wasiverse run trapped out of fuel, a vfs line again and a pandas read over a provider (EXECUTED by `probes/part-1/review_whether_both_wasmtimes_run_in_one_process`), and this part's test `test_wasiverse_runs_beside_the_shell_in_one_process` pins it on the release. wasiverse adds no Python dependency to vfs's tree (`dependencies = []`, EXECUTED).

### What a default install holds, and how a program's files arrive

6. **A default install of vfs holds wasiverse's harness and no program.** `pip install vfs-py` installs wasiverse's wheel: on Linux x86_64 here, 7,292,214 bytes, 26 files, none of them a program's (EXECUTED). No program's file ever ships in a wheel, vfs's or wasiverse's. On a fresh machine every program reads as not installed, `/bin` lists no wasiverse word (spec 5 part 19 decision 19, applied by parts 6 and 7), `exec` of a word's path finds nothing there, and no verb fetches anything. Reason: Python's files alone are 308,450,456 bytes, six times vfs's budget and three times the index's cap per file, and a program a host never runs costs it nothing.
7. **A program's files arrive by one step of the host, outside vfs: the fill step.** It is `wasiverse-py download --all`, or `wasiverse-py download --programs <names>`, or `wasiverse.download(...)` from Python. vfs adds no command, no method and no keyword that downloads, and no module under `src/vfs` names `wasiverse.download`; a test reads every module of `src/vfs` and holds that. Reason: one tool, one verification and one layout of the store; a vfs wrapper would be a second spelling of the same step with nothing to add. A download reachable from vfs's code is a download a verb call could one day reach, and the rule "no verb call downloads" is then held by structure, not by care. `wasiverse-py` is installed on the host's `PATH` with vfs, as wasiverse's console script (`python/pyproject.toml:14-15`).

### Where the program store is

8. **The program store is wasiverse's for the process, and vfs names no location of its own.** It is `WASIVERSE_ARTIFACTS` where that is set, and otherwise wasiverse's default for the platform, as "What the code does today" lists. vfs adds no environment variable, no keyword of `AsyncVirtualFileSystem` and no setting. Two file systems in one process read the same program store. Reason: wasiverse finds a catalogue program through one location for the process, and has no store for each call (the plan, "Not in wasiverse at all"). A second name kept by vfs could point elsewhere than the directory a run searches, and an answer of "installed" that disagrees with what the run finds is worse than none (224's decision 2). A host that wants a file system with no programs sets `WASIVERSE_ARTIFACTS` to an empty directory; whether a host may take a word away otherwise is spec 5 part 19's choice 5, not this part's.
9. **The compiled cache is wasiverse's default, and the one call of a run names neither `cache_dir=` nor `artifacts=`.** The cache is `WASIVERSE_CACHE` where set, otherwise the platform's default. Part 6 owns the call of `run_async` and its keywords; this decision is why those two keywords are not among them. Reason: the fill step places each precompiled module a release publishes for the platform into that same default cache (`docs/wasiverse/cli.md:18`), so a run finds it without compiling. `cache_dir=False` would compile each program in memory once in every process, a cost the fill step exists to avoid. `artifacts=` names the Python set alone (`_artifacts.py:127-138`) and would make the Python program's lookup differ from every other program's.

### Reading what is installed

10. **`src/vfs/programs/store.py` reads what is installed by one call of `wasiverse.catalog()`, and by nothing else.** `read_installed()` is its one reader. The module imports `wasiverse` at its top and calls `wasiverse.catalog()` through the module, so a test can stand a double in its place. It reads no private name of wasiverse, opens no file itself and sets no environment variable. Reason: 224's decision 2 makes `installed` the answer to "would a default run find its files", owned by the same function the run asks, so the two cannot disagree; vfs repeating that rule would be a second copy of it. The package `src/vfs/programs/` is new; this part makes its `__init__.py`, whose docstring says what the package holds and that it is not public, and which exports nothing.
11. **What is installed is read once, when a file system is made, and kept for its life.** `AsyncVirtualFileSystem.__init__` calls `read_installed()` and keeps the answer as `self._programs`, beside `self._lines`. No verb call reads the program store again, and nothing in this part refreshes the answer. A host that fills the store after making a file system makes a new file system to list the new programs. Reason: the plan's rule that whether a word is installed is read when a file system is made and never per verb call; spec 5 part 19's decision 4 reads the shell's tables the same way, and the constructor already reads the line budgets once (`src/vfs/base.py:592`). The other sides are choice 4.
12. **The answer is one frozen value, `InstalledPrograms`.** It is a dataclass, frozen and with slots, with two fields and one method:
    - `words: Mapping[str, str]`: every wasiverse word of the catalogue, installed or not, mapped to its program's name; 31 entries for 9 programs (READ, `artifacts.toml`). Built from each `Program`'s `name` and `aliases`.
    - `installed: frozenset[str]`: the names of the programs whose `installed` is true.
    - `program_for(word: str) -> str | None`: the program's name where `word` is a wasiverse word and its program is installed, and `None` otherwise.
    Parts 6 and 7 read `program_for` to decide whether a word is served; part 6's name check of `add_tool` reads `words`, so a word stays refused to a host's tool whether or not it is installed. Reason: spec 5 part 19's decision 19 needs both facts, a word that is not listed and a name that stays refused, and one value read at one moment keeps them consistent.
13. **Reading costs no network, no hash, no compile and no engine.** 224's decision 2 says so. vfs pins it on the release it installs: the test `test_reading_the_store_opens_no_connection_hashes_nothing_and_loads_nothing` counts zero socket connections, zero `hashlib.sha256` objects made, and no change in `wasiverse.stats()["loaded"]` or `["compiled"]` across `read_installed()` and the making of a file system. The first call in a process does import wasiverse's native module, since the catalogue is compiled into it (224's decision 3; `_artifacts.py:245-246`); that is a library load, once a process, and no engine. Reason: making a file system must stay cheap, since the suite makes thousands and a host may make one per request.
14. **If 224's build changes the shape, `read_installed()` is the one place that changes.** A different name for `catalog()`, `Program` or `installed` changes that function alone, since nothing else in vfs reads wasiverse's catalogue. If the release ships no presence answer at all, this part waits for one: it does not read `wasiverse._artifacts`, whose lookups are private and verify as they find (EXECUTED: the first lookup of Perl hashed 32,156,513 bytes). If the release's `catalog()` hashes, opens a connection or loads an engine, the test of decision 13 fails and this part does not land on that release.

### A word whose files have gone

15. **A word read as installed whose files have gone at its run answers `vfs.unavailable`, status 126, at `/bin/<word>`, and runs nothing.** The detail is "the host's program store no longer holds this program's files". `store.files_gone(word: str, program: str, missing: wasiverse.ArtifactsMissing) -> ResultError` builds the error with `classified`; part 6 calls it when `run_async` raises `ArtifactsMissing`, and makes it the `exec`'s refusal. The same answer covers a file absent, unreadable or of other bytes, since wasiverse raises one type for each and vfs never parses its message (EXECUTED, parts D and E). `retryable` is false. Reason for 126 and not 127: the word was found, since `stat` and the listing answer it from the reading made at the start, and 127 says nothing is at the path; 126 is "found and not run" (`execution.py:28-29`). Reason for `vfs.unavailable`: a resource of the host failed, which is neither the caller's input (`invalid`), nor its rights, nor a missing path. Precedent: `vfs.unavailable` with a detail for a body that cannot be read after its `stat` (`src/vfs/tool_input.py:510`). The other side is choice 5.
16. **The caller is told no host path; the host's log is told everything.** The error's message carries no path, as every `vfs.*` message must not (`result_errors.py:464-472`). `files_gone` logs one `WARNING` on the logger `vfs.programs` for each refusal, holding the word, the program, wasiverse's own message, which names the file and the directory, and the fill command `wasiverse-py download --programs <program>`. Reason: a host directory tells an agent the host's layout, which it has no use for and no right to; the host needs the path to fix it. One warning a refusal, not one a process, since a run refused for files that have gone is rare and each says something new.
17. **The listing does not change when files go.** A word read as installed stays listed for the file system's life, and each run of it answers decision 15 until the files are back. A host that runs the fill step again repairs every file system at once, with no remake, since wasiverse looks for the files on every run (EXECUTED, part E: a removal made after a run was seen by the next run). Reason: a listing that changes with no verb having changed anything surprises every caller who listed it, and the refusal already names the fault; decision 11 reads once.
18. **The refusal is made before any file call of the run.** wasiverse raises `ArtifactsMissing` while it prepares the run, before the program starts (EXECUTED, part C: zero provider calls). So a run refused for files that have gone leaves no row of a file call, writes nothing and holds no place of a program's file calls; the row of the `exec` is part 6's.

### Loading a program

19. **No step loads a program before its first run.** Making a file system runs no program and loads none. The first run of a program in a process pays its verification and its load, once, and every later run in that process pays neither. EXECUTED: Perl's first run hashed 32,156,513 bytes and loaded once, its next two hashed nothing and loaded nothing; Python's first run hashed 197,205,324 bytes and loaded once, its second nothing. Reason: no public name of wasiverse loads a program without running it (EXECUTED, part A), and a warm-up run at construction would run a program as no caller, outside every verb, policy and budget. It would also charge every file system made, in every test, for a program it may never run. Precedent: the plan's cost rule, "a program's files are loaded once in a process, never once a call". The other side is choice 3.
20. **Compiling is never planned inside a verb call.** The fill step places the precompiled module a release publishes for the host's platform; the release builds them for six platforms that include vfs's five (`wasiverse-release.yml:738-745`). A run that finds no compiled module compiles in the call, which wasiverse allows; that run is then bounded by part 5's deadline like any other, and the host's fix is the fill step. vfs does not check the compiled cache, and `installed` does not count it (224's decision 2: precompiled files "never count").

### The test store

21. **A test names the programs it runs with the marker `programs(*names)`.** Each name is a program's name in wasiverse's catalogue, one of the nine, never an alias: `@pytest.mark.programs("utils")`. The marker is registered in `pyproject.toml`'s markers as "programs(*names): wasiverse programs a test runs; deselected where any of their files are absent from the program store". A name that is not one of the nine, `python3` included, is a `pytest.UsageError` at collection that lists the nine. Reason: installed is a fact of a program and not of a word, an alias would hide which files a test needs, and a typo must fail loudly rather than deselect a test for good.
22. **The hook in `tests/conftest.py` deselects a test whose marker names a program not installed.** `pytest_collection_modifyitems` reads `read_installed()` once for each process that collects, and deselects, as it deselects an engine leg with no URL, each test that names a program outside `installed`. No test is skipped by hand. The hook's docstring gains the paragraph. Reason: the engine legs' precedent (`tests/conftest.py:276-295`): deselection costs no fixture and reports nothing about files a machine never had. A local `uv run pytest` with an empty store runs every other test.
23. **With `VFS_TEST_PROGRAMS_REQUIRED=1`, a program absent from the store fails the collection instead.** The hook raises `pytest.UsageError` naming each absent program and the fill command, before any test runs. The Tests job and `scripts/ci.sh` set it. Reason: a cache or fill step that broke would otherwise deselect every program test in silence on four of the five legs; only the coverage leg would notice, and only by the coverage figure.
24. **The Tests job fills the program store from a cache, on every leg.** In `.github/workflows/test.yml`'s `test` job:
    - the job's `env` sets `VFS_TEST_PROGRAMS_REQUIRED: "1"`;
    - after "Install dependencies", a step "The pinned wasiverse release" (`id: wasiverse`) writes `version=` and the installed version, read by `uv run --no-sync python -c` through `importlib.metadata.version("wasiverse")`, to `$GITHUB_OUTPUT`;
    - a step "Restore the program store" runs `actions/cache@v6` over the two paths `~/.local/share/wasiverse/artifacts` and `~/.cache/wasiverse`, with the key `wasiverse-store-${{ runner.os }}-${{ runner.arch }}-${{ steps.wasiverse.outputs.version }}`;
    - a step "Fill the program store" runs `uv run --no-sync wasiverse-py download --all`.
    No variable names the store: the job uses wasiverse's defaults, the paths a fresh host uses. Reason: the five legs share one key, since the files and the compiled modules do not depend on the Python version; a key from the pin moves the cache exactly when the files move; and on a warm cache the fill step makes no HTTP request (`docs/wasiverse/python.md:19`) and verifies what it holds. `actions/cache` at v6 is the version wasiverse's own workflows use (`.github/workflows/release.yml:253` there).
25. **`scripts/ci.sh` fills the program store as the Tests job does.** `run_leg` exports `VFS_TEST_PROGRAMS_REQUIRED=1`, and adds a step "program store (py${v})" running `uv run --no-sync --python "$v" wasiverse-py download --all` after the install step, on every leg. What the gate asks of the machine it runs on: on its first run, a connection to the release host and 342,980,100 bytes of program files (EXECUTED, part F), plus the precompiled modules for its platform, whose size was not read; on disk, 364,963,567 bytes of program files and the compiled cache (773,845,560 bytes for the three modules found here); on every later run, no HTTP request and one verification pass over the store. The inner loop `uv run pytest` asks nothing of the machine. Reason: `scripts/ci.sh` mirrors the Tests job step for step (`scripts/ci.sh:2-5`), and a gate that passed with program tests deselected would pass a part that never ran a program.
26. **The tiers of the program tests.** These bind every later part of spec 6:
    - Every line of `src/vfs/programs/store.py` is covered by tests that need no program's files: a store pointed at an empty directory, and a double of `wasiverse.catalog` that returns `Program` values. Later parts keep the same tier for their own units: the provider's two halves and `limits.py` are tested by direct calls with no program (the plan's row for part 2).
    - A test that runs a program end to end runs the smallest that shows the behaviour: `utils` or `jq` for a read, `awk` for a write.
    - A test that runs `perl` or `python` names it in its marker, so the hook deselects it where those files are absent. A test that runs `python` is also marked `slow`: the first run in each worker process hashes 197,205,324 bytes and loads Python's compiled module (EXECUTED, part D).
    - The gate's machine holds every program's files, by decisions 23 to 25, so on the gate nothing is deselected.
    Reason: the coverage gate is 100% on one leg (`pyproject.toml`, `fail_under = 100`), and a unit that can be covered only where 197 MB of files are present makes every local run of its tests depend on the fill step.
27. **The wheel budget stays 50 MB, and the check refuses a program's file in vfs's wheel.** `check_wheel_size` in `scripts/ci.sh` and the "Wheel size gate" of `publish.yml` each also fail when vfs's wheel holds a file whose name ends in `.wasm` or `.cwasm`, and print its name. Reason: a program's files belong in the program store, where wasiverse verifies them; Python's would break the budget at once, but a small program's would not (`sed.wasm` is 131,147 bytes), and a copy in vfs's wheel would be a file no digest of wasiverse's covers. vfs's own module is inside its extension (`crates/vfs-core/src/shell_binding.rs:31`), so no file of today's wheel trips it.

### What the docs say

28. **The install page, the production page and the glossary say where a program's files come from.** `documentation/get-started.md`'s "Install VFS" gains a paragraph: installing vfs installs wasiverse, which runs the programs of `/bin`; it installs none of their files; `wasiverse-py download --all` fills the program store once (about 343 MB), or `--programs` names the ones wanted; a file system lists the programs whose files are present when it is made. `documentation/how-to/take-vfs-to-production.md` gains a section: run the fill step when the host's image is built, never at a request; where the program store and the compiled cache are, and the two variables that move them; that the compiled cache must be a private directory of the host's user (`docs/wasiverse/security.md:34`); that a file system made before the fill step lists nothing new; and what a host's log says when a word's files have gone. `documentation/reference/glossary.md` and `glossary.json` gain "Program store". The module docstring of `store.py` and the docstring of `AsyncVirtualFileSystem` (one sentence: the programs it can run are those installed when it is made) say the same in brief.

## Cost

The multipliers are those of `AGENTS.md`'s reference deployment. This part adds no statement, no row, no lock and nothing to a write, an index pass or a rebuild.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| Reading what is installed | per file system made | one `catalog()`: a presence check of each program's needed files across at most two roots and three candidate paths each (224's decision 2; `_artifacts.py:294-300`); no hash, no connection, no engine | a few dozen `stat` calls, once; a host makes one file system a process, the suite thousands |
| Loading wasiverse's native module | per process | one library load at the first `catalog()` | 19,583,808 bytes mapped once (the wheel's `_native.abi3.so`, EXECUTED by listing the wheel) |
| Answering a verb call | per verb call, about 150,000 a day | nothing: `self._programs` is a value in memory, and no part of this part runs on a verb call | 0 file system calls, 0 network calls a verb call |
| `InstalledPrograms` | per file system | 31 words and up to 9 names | under a few kilobytes |
| A run's own lookup, after the first | per run, the plan's assumption of 1,500 a day | 7 `stat` calls from Python a run (EXECUTED), no hash, no connection | about 10,500 `stat` calls a day, on the host's disk, none on the database |
| A program's first run in a process | per process and program | one verification and one load | at most 241,574,890 bytes hashed a process if every program runs, Python's 197,205,324 of them (EXECUTED, part F and D); never again in that process |
| The refusal of decision 15 | per run whose files have gone | one `WARNING`, one error value | no file call of the run, no row but part 6's |
| The program store on a host | per host | the fill step, once | 364,963,567 bytes of files for all nine, plus the compiled cache; the host chooses the programs |

- **Nothing on a verb call's path reads the network or hashes a large file.** The reading is made once a file system, and wasiverse hashes a file once a process for each stamp (EXECUTED: 0 bytes hashed on every run after the first).
- **A read never waits on a writer.** Nothing here takes a lock other callers need. wasiverse's own process lock guards its caches for the length of a lookup in memory (`_process.py:188-198`).
- **No designed cap.** A host fills the program store with any or all of the nine programs; nothing here limits how many file systems, runs or words there are.

## Left as it is

- **vfs's extension, its wasmtime 51.0.1, and the shell's module embedded in it.** Two wasmtimes run in one process (decision 5).
- **The catalogue, `exec`, `/bin`, `add_tool`, the shell's `unavailable.py` hints and `sed`.** Parts 6, 7 and 8 change them. On this part's commit, `/bin` lists no wasiverse word and `exec` of `/bin/jq` answers as it does today, `vfs.not_found`, 127 (the plan's review probe, `probes/part-1/review_what_the_tree_answers_at_a_wasiverse_words_path_today`).
- **The 50 MB budget itself**, and the publish workflow's five platforms.
- **`test-dialects.yml`**, which runs only the engine-marked tests (`.github/workflows/test-dialects.yml:116`); no program test carries an engine marker.
- **vfs's command line.** `vfs` gains no subcommand that downloads (decision 7).

## Tests

Each is written and seen failing before the code it pins. Each counts or states; none reads a clock. Unless a line says otherwise, each needs no program's files and runs on any machine. The new test directory is `tests/programs/`, with an `__init__.py`.

In `tests/test_package.py`:

- `test_vfs_declares_one_exact_wasiverse_release_from_the_package_index`: `pyproject.toml`'s core dependencies hold exactly one line that names wasiverse, and it is `wasiverse==` and a version; `[tool.uv.sources]` names no wasiverse; `uv.lock` holds one `wasiverse` package whose version equals the pin and whose source is `registry = "https://pypi.org/simple"`. No program's files.
- `test_the_locked_wasiverse_has_a_wheel_for_every_platform_vfs_publishes`: from `uv.lock`'s wheels of wasiverse, one wheel matches each of the five platforms read from `publish.yml`; each wheel's Python tag is `cp311-abi3` or names every minor version from 3.11 to 3.15; each Linux wheel's highest `manylinux_2_N` tag has N at most 28. No program's files.
- `test_importing_vfs_loads_no_wasiverse_engine`: in a fresh interpreter, `import vfs` leaves `wasiverse._native` out of `sys.modules`, as `test_importing_vfs_loads_no_numpy` does for numpy. No program's files.
- `test_no_module_of_vfs_downloads`: every module under `src/vfs` is parsed, and no attribute `download` is read off `wasiverse` and no name `download` is imported from it. No program's files.

In `tests/programs/test_store.py`:

- `test_an_empty_store_installs_nothing_and_still_names_every_word`: with `WASIVERSE_ARTIFACTS` set to an empty directory by `monkeypatch`, `read_installed()` answers `installed` empty, `words` with 31 entries over 9 programs, and `program_for("jq")` `None`. No program's files.
- `test_each_installed_program_installs_its_name_and_every_alias`: a double of `wasiverse.catalog` returns the nine `Program` values with `utils` and `jq` installed; `program_for` answers `"utils"` for each of the 17 words of `utils`, `"jq"` for `jq` and `jaq`, and `None` for `python3`, `node` and a name outside the catalogue. No program's files.
- `test_reading_the_store_opens_no_connection_hashes_nothing_and_loads_nothing`: a spy on `socket.socket.connect` and on `hashlib.sha256` counts zero across `read_installed()` and the making of a file system, over an empty store and over the machine's own store; `wasiverse.stats()["loaded"]` and `["compiled"]` are unchanged. No program's files needed; on the gate it also runs over the full store.
- `test_a_file_system_reads_the_store_once_when_it_is_made`: a counting wrapper of `wasiverse.catalog`; making one file system calls it once; then 100 verb calls, `ls`, `stat`, `read`, `write`, `glob` and one `cli` line among them, call it zero more times; making a second file system calls it once more. No program's files.
- `test_a_file_system_made_before_the_fill_step_keeps_what_it_read`: a double of `catalog` answers nothing installed, a file system is made, the double then answers `jq` installed; the first file system's `program_for("jq")` stays `None`, and a second file system's answers `"jq"`. No program's files.
- `test_files_gone_answers_unavailable_126_at_the_words_path`: `files_gone("jq", "jq", ArtifactsMissing("/srv/store/jq/jq.wasm failed SHA-256 verification …"))` has kind `vfs.unavailable`, path `/bin/jq`, `exit_status` 126, `retryable` false, and a message that holds no `/srv` and no character of wasiverse's message. No program's files.
- `test_files_gone_logs_wasiverses_message_and_the_fill_command_for_the_host`: with `caplog` on `vfs.programs`, the same call logs one `WARNING` holding `/srv/store/jq/jq.wasm`, `jq` and `wasiverse-py download --programs jq`; two calls log two. No program's files.
- `test_a_run_in_an_empty_store_raises_before_any_file_call`: with `WASIVERSE_ARTIFACTS` set to an empty directory, `wasiverse.run_async(["x"], program="rev", mounts=[Mount(counting_provider, "/w")])` raises `ArtifactsMissing`, and the provider counts zero calls. This pins what decisions 15 and 18 rely on, on the installed release. No program's files.
- `test_wasiverse_runs_beside_the_shell_in_one_process`, marked `programs("utils")`: a `cli` line `echo a | wc -l` answers; `run_async(["rev"], program="rev", stdin=b"abc\n")` answers `cba\n` and exit 0; a second `cli` line answers; a spy counts zero socket connections. Needs `utils`.
- `test_a_second_run_hashes_nothing_and_loads_nothing`, marked `programs("utils")`: one run of `rev` warms the process; across a second, a spy on `hashlib.sha256` counts zero and `wasiverse.stats()["loaded"]` and `["compiled"]` are unchanged. Needs `utils`.

In `tests/test_suite_guards.py`, beside the engine legs' guards:

- `test_the_programs_marker_is_registered`: `pyproject.toml`'s markers name `programs`.
- `test_a_test_whose_program_is_absent_is_deselected`: parametrized over installed sets, the hook's selection function, given an item marked `programs("jq", "utils")` and the set `{"utils"}`, deselects it; given `{"jq", "utils"}`, keeps it; an unmarked item is always kept.
- `test_a_marker_that_names_no_program_is_a_usage_error`: `programs("python3")` and `programs("jqq")` each raise `pytest.UsageError` whose message lists the nine names.
- `test_with_programs_required_an_absent_program_fails_the_collection`: with `VFS_TEST_PROGRAMS_REQUIRED=1` and `jq` absent, the hook raises `pytest.UsageError` naming `jq` and `wasiverse-py download`; without the variable, it deselects.
- `test_the_tests_job_and_the_gate_fill_the_same_store`: `.github/workflows/test.yml` and `scripts/ci.sh` each run `wasiverse-py download --all` and set `VFS_TEST_PROGRAMS_REQUIRED` to `1`, and the workflow's cache key reads `steps.wasiverse.outputs.version`.

The wheel check of decision 27 is a step of the gate itself and is run by `scripts/ci.sh`; it has no test of its own. On the gate's machine every test above runs, and no test is deselected.

## Scope

In:

- `pyproject.toml`: the dependency and its comment (decision 1), the marker (decision 21).
- `uv.lock`: regenerated by `uv lock`, holding wasiverse from the index.
- `src/vfs/programs/__init__.py` and `src/vfs/programs/store.py`: `InstalledPrograms`, `read_installed`, `files_gone`, the logger `vfs.programs`, laid out as `AGENTS.md`'s file organization asks.
- `src/vfs/base.py`: `self._programs = read_installed()` in `AsyncVirtualFileSystem.__init__`, and one sentence of its docstring.
- `tests/conftest.py`: the hook and its docstring (decisions 22 and 23).
- `tests/programs/__init__.py`, `tests/programs/test_store.py`, and the tests named in `tests/test_package.py` and `tests/test_suite_guards.py`.
- `.github/workflows/test.yml` (decision 24), `scripts/ci.sh` (decisions 25 and 27), `.github/workflows/publish.yml` (decision 27).
- `documentation/get-started.md`, `documentation/how-to/take-vfs-to-production.md`, `documentation/reference/glossary.md`, `documentation/reference/glossary.json` (decision 28).

`scripts/ci.sh` is run, since `src/`, `tests/` and `pyproject.toml` change, and `scripts/docs.sh check`, since pages and docstrings change. Both need the release of decision 1 on the index; until it is there, the pull request is a draft whose CI is red at the install, and it is marked ready only when CI is green.

Out:

- Running a word, its entry in `/bin`, the call of `run_async` and its keywords, the name check of `add_tool`, the system actor: part 6.
- Every other face of a word and its manual: part 7.
- `sed` and the table of the 31 names: part 8.
- Every figure of a run's budgets, and the deadline that bounds a run whose compile was not done by the fill step: part 5.
- The provider: parts 3 and 4.
- A program store for each file system or each call: not in wasiverse (the plan, "Not in wasiverse at all"), and not asked of it here.
- A way for a host to take an installed word away from a file system: spec 5 part 19's choice 5.
- Any change in wasiverse, including the Linux floor of its wheels that decision 3 requires: wasiverse's own work.

## What the docs must say

Decision 28 lists the pages. In brief:

- **`documentation/get-started.md`**: installing vfs installs wasiverse and no program; one command fills the program store; a file system lists what is present when it is made.
- **`documentation/how-to/take-vfs-to-production.md`**: fill at image build; the program store's and the compiled cache's locations and their two variables; a private compiled cache; making a file system after the fill step; the log line for a word whose files have gone and its fix.
- **Glossary, "Program store"**: "The directories on the host where wasiverse keeps the files of the programs `/bin` runs, filled by `wasiverse-py download` before a file system is made; vfs never downloads into it."
- **Docstrings**: `store.py`'s module docstring, `read_installed`, `InstalledPrograms`, `files_gone`, and one sentence of `AsyncVirtualFileSystem`'s. None names a spec.

## Not checked

- wasiverse's specification 224 is not built. `catalog()`, `Program` and `installed` were read in the specification and never run; what `catalog()` costs is 224's decision 2 and its criterion 2, read and not run.
- No wasiverse release exists on the package index. `uv lock` with the dependency was not run, and no wheel of the release was seen. The Linux floor of the release's wheels is inferred from its workflow (`wasiverse-release.yml:781-785`) and from the wheel built here; a release wheel may differ.
- The fill step was not run: the release host was not reached. That a warm store makes no HTTP request is READ (`docs/wasiverse/python.md:19`, `cli.md:26`). Which precompiled modules a release publishes, and their sizes, were not read.
- wasiverse was run on Python 3.13 alone. 3.11, 3.12, 3.14 and 3.15 were not run with it; the stable-ABI tag was read.
- The JavaScript program has never been built here (the brief). `download --all` holds it only if the release does; this part's own tests do not run it.
- The program store's and the compiled cache's locations on macOS and Windows were READ and not run.
- Whether a read-only program store or a read-only compiled cache serves a run was not run. That `actions/cache` restores the compiled cache with the owner-only mode wasiverse requires (`security.md:34`) was not run.
- The time of compiling Python's module on a machine with an empty compiled cache was not measured; the cache this probe ran against was already full.
- The Rust side's own file calls during a lookup were not counted; only Python's `os.stat` calls were.
- How many file systems the suite makes, and so what decision 11 adds to a whole run, was not counted.
- The probes ran with stores of hard links to wasiverse's build. Of the built files, Python's and Perl's are at their pinned bytes; jq's and utils' are not, which is why jq showed the refusal for other bytes and no run of `utils` was made here.

## Choices to confirm

1. **How 0.1.0 depends on wasiverse**, a ruling still open. The side taken: an exact pin of one release on the package index, as a core dependency (decisions 1 and 2), and no part of spec 6 merges to `dev` before `dev` can install it; a work branch may prove a part against a wheel built from wasiverse's tag. The other sides: a floor or a compatible range, which lets a host move wasiverse under vfs to files and manuals no vfs release was tested with; a dependency on a git tag, which a published wheel's metadata cannot carry to the index; vendoring wasiverse, which ruling 73 does not ask for; an optional extra, which ruling 73 rules out.
2. **The platforms and the Linux floor required of wasiverse's release.** The side taken: a wheel for each of vfs's five platforms, with Linux at `manylinux_2_28` or lower, held by a test (decision 3), so vfs installs wherever it installs today. The other side accepts wasiverse's floor as its release builds it, about glibc 2.38 by the wheel built here, and raises vfs's own floor with it in the docs and in `publish.yml`; that is cheaper for wasiverse and refuses vfs on Ubuntu 22.04 and Debian 12.
3. **Whether a program is loaded before its first run.** The side taken: no step loads one; the first run of a program in a process pays its verification and load once (decision 19). The other side runs each installed program once when a file system is made, or offers the host a method to do so, which moves at most 241,574,890 bytes of hashing and the loads off the first caller and onto every file system made, and runs a program as no caller.
4. **When what is installed is read.** The side taken: once, when a file system is made, with no refresh (decision 11). One other side reads it again at each listing of `/bin` and each run, a few dozen `stat` calls a verb call that touches `/bin`, so a fill step is seen at once; another adds a method that reads it again on the host's request, which is one more public name and a listing that changes under callers.
5. **What a word whose files have gone answers.** The side taken: `vfs.unavailable`, 126, with the path kept for the host's log (decision 15). The other side answers `vfs.not_found`, 127, as for a word never installed, which says "nothing here" of a path that `stat` and the listing just answered.
6. **Whether the gate fills the program store itself.** The side taken: `scripts/ci.sh` runs the fill step, which downloads 343 MB on its first run and nothing after (decision 25). The other side has `scripts/ci.sh` only check the store and name the command, which keeps the gate from reaching the network and leaves a fresh machine one manual step from green.

## One line

vfs pins one wasiverse release from the package index, never downloads a program's files itself, reads once per file system and at no cost which programs the host's program store holds, refuses a word whose files have gone with `vfs.unavailable`, 126, and gives the suite a store whose absent programs deselect their tests everywhere but the gate.
