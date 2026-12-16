# vfs depends on wasiverse, and a program's files are found in a local store

A draft, written on 2026-12-16. It was reviewed twice that day ([the review](reviews/part-2-spec-review.md)); the review's Disposition and its Round 2 say how each finding was answered, and the write-ins of Round 2 are in this text. Nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `2dd1a1b7`, whose `src/`, `tests/`, `scripts/` and `.github/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 2 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "Programs run inside vfs", and the first part of that plan to be built. It is written from ruling 73, from decision 19 of [spec 5's part 19](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-every-caller-may-run-them.md), and from wasiverse's specification 224, which is reviewed and not built. A line marked READ was read in the named file. A line marked EXECUTED was run by a probe under [probes/part-2/](probes/part-2/), each beside its output: this part's two, [what the built wasiverse does with a program's files](probes/part-2/part_2_how_wasiverse_finds_verifies_and_caches_a_programs_files.py) and [what vfs installs today and what the built wheel asks of a machine](probes/part-2/part_2_what_vfs_installs_today_and_what_the_built_wasiverse_wheel_requires.py), and the review's four, named `review_*` where cited.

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
- **What is installed is read once, when a file system is made**, with no network, no hash and no compile.
- **A word read as installed whose files have gone answers one refusal**, `vfs.unavailable.program` with status 126, which tells the caller not to retry; the host's log says which file and how to put it back.
- **The Python program's files are checked against the release's pin**, not only against a sums file beside them.
- **The suite has a store to test against.** A test names the programs it runs; where their files are absent it is deselected, and on the gate's machine every program is present.

This part makes no word runnable and lists none: part 6 runs a word and part 7 lists it.

## Builds on

- **Ruling 73 (2026-12-06)**: wasiverse is a core dependency of vfs.
- **Spec 5's part 19**, drafted and not built. Its decision 19: "A wasiverse word is listed where its program's files are in the store the file system reads. No verb call fetches a file over a network. A word whose files are absent is not listed and is not found, and the name stays refused to `add_tool`." This part supplies the reading; parts 6 and 7 apply it. Its decision 4, "the catalogue reads the tables when a file system is made", is the precedent for reading once.
- **[The plan](plan.md)**: its row for part 2 under "What each part owns" is this part's scope, and its choice 2 is the side taken on how 0.1.0 depends on wasiverse.
- **wasiverse as built at `b79f2eb`**, relied on as it stands:
  - `run_async` looks for a program's files on every run, in the roots named by `WASIVERSE_ARTIFACTS` or the platform's default, and raises `wasiverse.ArtifactsMissing`, a `RuntimeError`, when a file is absent, unreadable or of other bytes (READ, `python/wasiverse/_artifacts.py:278-402`, `_types.py:45-46`; EXECUTED, the first probe's parts C to E).
  - For the eight programs other than Python, a run checks each file against the digest in the wheel's embedded manifest (READ, `_artifacts.py:352-402`). The Python set is checked against the `SHA256SUMS` file beside it, which no pin covers (READ, `_artifacts.py:203-232`; EXECUTED, `review_what_a_presence_check_costs_and_what_verifies_the_python_set`, parts B and C: an altered `MANIFEST`, and a module planted in the standard-library zip, each with an agreeing `SHA256SUMS`, ran). Decision 15 is vfs's answer.
  - A file's digest is computed once a process for each path and stat stamp, and a loaded module is kept for each path, stamp and engine (READ, `_artifacts.py:152-164`, `_process.py:173-199`).
  - `wasiverse.download` and the console script `wasiverse-py download` fetch and verify pinned files into the store, with no HTTP request when the store already holds them (READ, `_download.py:30-68`, `cli.py:289-320`, `docs/wasiverse/python.md:19`).
  - `wasiverse.artifact_dir()` is public and names the directory of the Python set a run uses (READ, `__init__.py:9`, `_artifacts.py:85-101`).
- **wasiverse's specification 224, "The catalogue and a manual for every name"**, reviewed twice and not built. Three decisions are relied on, quoted:
  - Decision 1: "`catalog()` returns the catalogue as data. It returns a tuple of `Program`, a frozen dataclass … Its fields use the manifest's own names: `name`, `aliases` (a tuple), `tier`, `version`, `licence`, `description`, `exec_model`, `has_host_door`, `supports_sessions`, `supports_snapshots`, and `installed`."
  - Decision 2: "`installed` means a default `run` would find its files. … The check is presence only: it opens and hashes no file, opens no network connection, loads no engine and compiles nothing, and `run` still verifies digests as today. It is read afresh on each call."
  - Decision 3: "The catalogue is parsed once in a process".
  - What this part does if 224's build changes the shape is decision 14.
- **wasiverse's specification 222**, reviewed and not built. This part's code does not use it; the pin of decision 1 waits for the release that holds 222 and 224, so the pin moves once.
- **A release of wasiverse on the package index that holds everything listed under "What this part asks of wasiverse"**, below. State today: no release exists; 222 and 224 are reviewed and not built; the release workflow at `b79f2eb` builds Linux wheels that need glibc 2.38 and checks the Python set against its own sums file. No wasiverse specification yet carries the last two. Ruled 2026-12-16: vfs works just about anywhere it is needed, so wasiverse's Linux wheels are built for the floor vfs's own are built for, `manylinux_2_28` (`.github/workflows/publish.yml:27-28`), and vfs's floor is not raised. No wasiverse specification carries that change yet, and this part waits on it as it waits on the release itself. This part builds when such a release is on the index, and not before.
- **The order.** This part is built first of the work. No other part of spec 6 can be built before it, since each runs a program and needs the import, the reading of the store and the test store.

## What this part asks of wasiverse

Each item is a condition on the release decision 1 pins and is wasiverse's own work to carry. Each is held by a named test, except item 3, for which vfs's check of decision 15 stands in.

1. **Specifications 222 and 224 built and released.** vfs reads `catalog()` and `Program.installed` (224 decisions 1 to 3), and part 6 needs `cwd=` (222); held by `test_an_empty_store_installs_nothing_and_still_names_every_word`.
2. **A wheel for each of vfs's five platforms, with Linux wheels at `manylinux_2_28` or lower.** The wheel built here needs glibc 2.38 for `__isoc23_sscanf` and `__isoc23_strtol` (EXECUTED), the release runs `maturin build` on `ubuntu-24.04` with a compatibility flag for musl alone (READ, `.github/workflows/wasiverse-release.yml:781-785`), and it uploads no source distribution (`:1284`), so as built it would refuse vfs on Ubuntu 22.04 and Debian 12, where vfs installs today; held by `test_the_locked_wasiverse_has_a_wheel_for_every_platform_vfs_publishes`.
3. **The Python set checked against its pinned digests.** `artifacts.toml:41-51` pins `MANIFEST` and `SHA256SUMS`, and a run should refuse a set whose `SHA256SUMS` is not at its pin, as it refuses any other program's file; until it does, vfs's check of decision 15 is made before the run and leaves the window decision 15 names, and this item has no test of vfs's that a release must pass.
4. **The release's catalogue holds the nine programs and 31 words of `artifacts.toml` at `b79f2eb`, with each program's files published for the gate's platform.** Decisions 12, 22 and 24 and their tests count nine and 31; wasiverse ruled the full catalogue for its first release (READ, wasiverse `context/decisions.md:771`); the JavaScript program has never been built here. Held on the gate by decision 24's check and by `test_an_empty_store_installs_nothing_and_still_names_every_word`; while it is not met, this part does not land.

## Terms

The plan's terms hold: wasiverse, a program, a wasiverse word, a run, installed, the store. This part adds four.

- **The program store**: the plan's "the store", as the docs name it, to keep it apart from the kernel store. It is the directories on the host machine where wasiverse keeps a program's files.
- **The compiled cache**: the directory, apart from the program store, where wasiverse keeps a program compiled for this machine (`.cwasm` files).
- **The fill step**: one run of `wasiverse-py download` (or `wasiverse.download`) by the host, outside vfs, that puts a program's files in the program store.
- **The test store**: the program store of the machine that runs the suite, and the marker, hooks and steps that decide which tests run against it.

## What the code does today

### vfs

- **vfs does not depend on wasiverse.** The seven core dependencies are `pyproject.toml:35-43`, each a floor; `uv.lock` holds 162 packages and no wasiverse; there is no `[tool.uv.sources]`; `wasiverse` and `vfs.programs` cannot be imported (EXECUTED, the second probe's part A). Bounds above appear only on extras whose behaviour a test pins (`pyproject.toml:64-70`).
- **vfs's extension builds against the stable ABI from 3.11** (`crates/vfs-core/Cargo.toml:20`) and links wasmtime 51.0.1 (`:24`).
- **vfs publishes five wheels**: Linux x86_64 and aarch64 at `manylinux_2_28`, macOS on both chips, Windows x64 (`.github/workflows/publish.yml:26-31`), and a source distribution as the fallback for a platform with none (`publish.yml:5-6`).
- **The wheel budget is 50 MB**, checked by `check_wheel_size` (`scripts/ci.sh:25`, `:48-58`) and the "Wheel size gate" (`publish.yml:122-135`). The shell's module is inside the extension (`crates/vfs-core/src/shell_binding.rs:31`), and no `.wasm` file is in `src/vfs`.
- **The Tests job runs Python 3.11 to 3.15** on `ubuntu-latest`, with coverage at 100% on 3.13 (`.github/workflows/test.yml:52-108`); `scripts/ci.sh` mirrors it for one leg (`scripts/ci.sh:2-5`, `:69-86`). The suite runs under xdist, `-n auto` (`pyproject.toml`, `addopts`).
- **The suite deselects an engine leg whose URL is unset** in `pytest_collection_modifyitems` (`tests/conftest.py:269-299`), and a guard test holds every engine marker registered (`tests/test_suite_guards.py:342-346`).
- **The file system is made in one constructor** (`src/vfs/base.py:565-640`), which reads the line budgets once (`:592`) and starts with an empty catalogue (`:604`).
- **A refusal's status is read from its kind**: `not_found` 127, `invalid` 2, `timeout` 124, `cancelled` 130, `budget_exhausted` 137, any other 126, "found and not run" (`src/vfs/results/execution.py:28-29`, `:50-57`, `:496-512`). A kind's contract carries a retry class and a hint the renderer prints (`src/vfs/result_errors.py:356-380`, `src/vfs/results/render.py:937-956`). `vfs.unavailable` is `RetryClass.transient`, "Retry shortly"; its child `vfs.unavailable.integrity` is `RetryClass.never` (`result_errors.py:356-360`, `:374-379`). A `vfs.*` message never carries a path (`:464-472`).
- **Blocking work leaves the loop through `call_offloaded`** on the process's one pool (`src/vfs/offload.py:1-40`, `:162`, `:224`).

### wasiverse at `b79f2eb`

- **The package is `wasiverse` 0.1.0**, `requires-python = ">=3.11"`, no Python dependency (`python/pyproject.toml:1-17`), stable ABI from 3.11 (`Cargo.toml:27`), wasmtime 51.0 (`Cargo.toml:26`), catalogue release tag `wasiverse-v0.1.0` (`crates/wasiverse-manifest/artifacts.toml:2`).
- **The built wheel holds the harness alone**: `wasiverse-0.1.0-cp311-abi3-manylinux_2_38_x86_64.whl`, 7,292,214 bytes, 26 files, no program's file (EXECUTED, the second probe's part B).
- **Importing wasiverse loads no engine**, and its public names about files are `artifact_dir`, `artifacts` and `download` (EXECUTED, the first probe's part A).
- **Where the program store is looked for**: `WASIVERSE_ARTIFACTS` where set; otherwise `$XDG_DATA_HOME/wasiverse/artifacts` or `~/.local/share/wasiverse/artifacts` on Linux, `~/Library/Application Support/wasiverse/artifacts` on macOS, `%LOCALAPPDATA%\wasiverse\artifacts` on Windows (READ, `crates/wasiverse-core/src/platform/mod.rs:117-133`, `posix.rs:122-144`, `windows.rs:71-75`; EXECUTED for Linux, part B). With the variable set, it is the only root a catalogue program is looked for in (EXECUTED). The older `WASI_PYTHON_ARTIFACTS` names the Python set where the new name is unset (`_artifacts.py:19-22`, `:88`).
- **Where the compiled cache is**: `WASIVERSE_CACHE`, or the older `WASI_PYTHON_CACHE`, where set; otherwise `$XDG_CACHE_HOME/wasiverse` or `~/.cache/wasiverse`, `~/Library/Caches/wasiverse`, `%LOCALAPPDATA%\wasiverse\cache` (READ, `platform/mod.rs:52-70`, `posix.rs:68-80`, `windows.rs:53-57`, `_artifacts.py:50-61`). Precompiled modules load only from a private, owner-only directory (READ, `docs/wasiverse/security.md:34`, `posix.rs:455`).
- **The store's layout** is `<store>/<release_tag>/<local_path>` (READ, `_download.py:42-44`).
- **A run in an empty store raises before any file call**, with no hash, connection, load or compile (EXECUTED, part C).
- **A program is verified and loaded once a process.** EXECUTED, part D: Perl's first run hashed 32,156,513 bytes and loaded once, later runs nothing; Python's first hashed 197,205,324 bytes and loaded once, its second nothing; each later run made 7 `os.stat` calls from Python. A removal or a replacement after a run is seen by the next run (part E).
- **What the programs weigh** (EXECUTED, part F, from `artifacts.toml`): a default run of each of the nine needs 241,574,890 bytes, Python's 197,215,905 of them; all their files are 364,963,567 bytes on disk and 342,980,100 to download. The compiled cache the probe used held 773,845,560 bytes for Python's two modules and Perl's.

## The problem

Every part of spec 6 runs a program, and vfs cannot import the harness that runs one.

A program's files are large: all nine need 365 MB on disk, Python 308 MB. They cannot ride in a wheel; the package index caps a file at 100 MB and vfs's budget is 50 MB. So they arrive by another road, and the road must never be a verb call: at the reference deployment a verb call is one of about 150,000 a day, 20 a second at peak, with an agent waiting on each, and a 308 MB fetch inside an `exec` is a wait no line's deadline (30 s) holds.

So a file system must know cheaply which programs are installed, and not per verb call. When that knowledge goes stale, the caller must get one clear refusal and the host the path to fix. And what is run must be what the release pinned: a program store that a second account can write must not become a way to run its code as every caller's `python3`.

The suite needs a store too: a machine without the files must still run the rest, and the gate's machine must hold every program, or the coverage gate and the program tests mean nothing.

## Decisions

### The dependency

1. **vfs depends on wasiverse as a core dependency, pinned to one exact release: `"wasiverse==0.1.0"` in `[project] dependencies`.** The release is the first on the package index that holds everything under "What this part asks of wasiverse". Its number is 0.1.0 by `python/pyproject.toml:7` and `artifacts.toml:2`; if that release carries another, the pin names it. The number is written once, in `pyproject.toml`, with a comment saying why it is exact. Reason: ruling 73 makes it core; it is exact because a release fixes the digest of every program file, the release tag in the store's layout and, by 224's decision 8, every manual's digest, so a vfs release tested against one release's files is not tested against another's. Precedent: the plan's choice 2. It departs from every other core dependency, each a floor. It is choice 1.
2. **On `dev` and `main`, wasiverse comes from the package index alone.** `pyproject.toml` holds no `[tool.uv.sources]` entry for it, and its lock entry has `source = { registry = "https://pypi.org/simple" }`. A work branch may add a source naming a wheel built from wasiverse's tag to prove a part early; the test of decision 1 fails while it is there, so no pull request carrying it is green. Reason: a published wheel's metadata cannot carry a direct reference the index takes (the plan's choice 2), and a fresh clone must reach the files CI reached.
3. **The locked release has a wheel for each of vfs's five platforms, and its Linux wheels are `manylinux_2_28` or lower.** A test reads the lock and holds both. Reason: wasiverse uploads no source distribution (`wasiverse-release.yml:1284`), so a platform without its wheel installs neither wasiverse nor vfs, and vfs's own source distribution then helps nowhere wasiverse has no wheel; a Linux wheel above 2.28 would raise vfs's floor without a word. This is a condition on the release, item 2 of "What this part asks of wasiverse", and the build waits on it.
4. **One wasiverse wheel a platform serves the five Python versions of the matrix.** Both extensions use the stable ABI from 3.11 (`Cargo.toml:27`, `crates/vfs-core/Cargo.toml:20`; tag `cp311-abi3`, EXECUTED), and `requires-python` is `>=3.11` in both. No leg changes. The test of decision 3 also holds each locked wheel's tag to `cp311-abi3` or to every version from 3.11 to 3.15.
5. **vfs's extension and its wasmtime are left as they are.** Two wasmtimes ran in one process (EXECUTED by `probes/part-1/review_whether_both_wasmtimes_run_in_one_process`), and `test_wasiverse_runs_beside_the_shell_in_one_process` pins it on the release. wasiverse adds no Python dependency (EXECUTED).

### What a default install holds, and how a program's files arrive

6. **A default install of vfs holds wasiverse's harness and no program.** No program's file ever ships in a wheel. On a fresh machine every program reads as not installed, `/bin` lists no wasiverse word (applied by parts 6 and 7), and no verb fetches anything. Reason: Python's files alone are six times vfs's budget, and a program a host never runs costs it nothing.
7. **A program's files arrive by the fill step alone, outside vfs.** It is `wasiverse-py download --all`, or `--programs <names>`, or `wasiverse.download(...)`. vfs adds no command, method or keyword that downloads; no module of `src/vfs` reads `download` or any name beginning `_` off `wasiverse` or a submodule of it, names `wasiverse-py`, or reads or sets an environment variable beginning `WASIVERSE` or `WASI_PYTHON`. One test holds all four. Reason: one tool, one verification, one layout; a download reachable from vfs's code is one a verb call could one day reach, and the rule is then held by structure.

### Where the program store and the compiled cache are

8. **The program store is wasiverse's for the process, and vfs names no location of its own.** It is `WASIVERSE_ARTIFACTS` where set, otherwise wasiverse's platform default. vfs adds no variable, keyword or setting; two file systems in one process read the same store. wasiverse also honours `WASI_PYTHON_ARTIFACTS` for the Python set and `WASI_PYTHON_CACHE` for the cache where the new names are unset; vfs reads neither, and the production page tells a host to set only `WASIVERSE_ARTIFACTS` and `WASIVERSE_CACHE`. Reason: wasiverse has one store a process and none a call (the plan, "Not in wasiverse at all"), and a second name kept by vfs could point away from what a run searches; 224's decision 2 makes "installed" agree with the run. A host that wants no programs points `WASIVERSE_ARTIFACTS` at an empty directory.
9. **The compiled cache is wasiverse's default, and the one call of a run names neither `cache_dir=` nor `artifacts=`.** Part 6 owns that call; this is why those two keywords are not in it. Reason: the fill step puts each precompiled module a release publishes into the default cache (`docs/wasiverse/cli.md:18`); `cache_dir=False` would compile in memory once a process; `artifacts=` names the Python set alone (`_artifacts.py:127-138`).

### Reading what is installed

10. **`src/vfs/programs/store.py` reads what is installed by one call of `wasiverse.catalog()`, and by nothing else.** `read_installed()` is its one reader. The module imports `wasiverse` at its top and calls `wasiverse.catalog()` through the module, so a test can stand a double in its place. Reason: 224's decision 2 has the run and `installed` asked of one function, so they cannot disagree, and vfs repeating the rule would be a second copy. The package `src/vfs/programs/` is new; its `__init__.py` holds a docstring saying what the package holds and that it is not public, and exports nothing.
11. **What is installed is read once, when a file system is made, and kept for its life.** `AsyncVirtualFileSystem.__init__` keeps `read_installed()`'s answer as `self._programs`. No verb call reads the program store again; nothing refreshes the answer; a host that fills the store later makes a new file system to list the new programs. Reason: the plan's rule, never per verb call; spec 5 part 19's decision 4 and `src/vfs/base.py:592` read once the same way. Choice 3 gives the other sides.
12. **The answer is one frozen value, `InstalledPrograms`**, a dataclass with `frozen=True, slots=True, eq=False`, since no code compares or hashes two answers:
    - `words: Mapping[str, str]`, a `types.MappingProxyType` over a dict built once in `read_installed()`: every wasiverse word, installed or not, to its program's name; 31 entries for 9 programs.
    - `installed: frozenset[str]`: the names of the programs whose `installed` is true.
    - `program_for(word: str) -> str | None`: the program's name where `word` is a word whose program is installed, else `None`.
    Parts 6 and 7 read `program_for`; part 6's name check of `add_tool` reads `words`, so a word stays refused to a host's tool whether or not it is installed. Reason: spec 5 part 19's decision 19 needs both facts, and one value read at one moment keeps them consistent.
13. **Reading costs no network, no hash, no compile and no engine.** 224's decision 2 says so, and a vfs test pins it on the release: zero socket connections, zero `hashlib.sha256` objects, and `wasiverse.stats()["loaded"]` and `["compiled"]` unchanged across `read_installed()` and the making of a file system. The first call a process imports wasiverse's native module, where the catalogue is compiled in (`_artifacts.py:245-246`): a library load, once, and no engine.
14. **If 224's build changes the shape, `read_installed()` is the one place that changes.** A rename changes that function alone. If the release ships no presence answer, this part waits for one: it does not read `wasiverse._artifacts`, whose lookups are private and hash as they find (EXECUTED: 32,156,513 bytes for Perl's first). If `catalog()` hashes, connects or loads an engine, the test of decision 13 fails and this part does not land on that release.

### What a run of the Python program is checked against

15. **Before each run of the `python` program, vfs checks the set's `SHA256SUMS` against the digest the pinned release gives it.** `store.check_python_set(word: str) -> ResultError | None`, given the word typed (`python` or `python3`), takes the directory from `wasiverse.artifact_dir()`, reads `SHA256SUMS` there, 10,581 bytes at 0.1.0, and compares its SHA-256 with the constant `PYTHON_SUMS_SHA256`, the digest of `python/SHA256SUMS` in the pinned release's embedded manifest (`c656ca0f…dc61` in `artifacts.toml:51` at `b79f2eb`; the release's value is the one written). A mismatch, or a set that cannot be found or read, answers decision 16's refusal and logs which file. Part 6 calls it before every run whose program is `python`, and makes a refusal the `exec`'s answer; the work is one `call_offloaded` hop on the process pool (`src/vfs/offload.py:224`). Reason: wasiverse checks the Python set's other files against that `SHA256SUMS` and never checks the sums file itself (READ, `_artifacts.py:203-232`), so a matching sums file closes the chain to the pin; without it, anyone who can write the program store runs code of their choosing as every caller's `python3` (EXECUTED, `review_what_a_presence_check_costs_and_what_verifies_the_python_set`, part C). The constant is a second copy of a pin, kept honest by `test_the_python_sums_digest_is_the_pinned_releases`, which reads the release's embedded manifest in the test alone; a pin moved without it fails there. On POSIX, `check_python_set` also refuses, with decision 16's answer and a log line naming the path and its mode, a Python set that an account other than the process's own or root could change: the directory `wasiverse.artifact_dir()` names, each of its ancestors, and its four files `MANIFEST`, `SHA256SUMS`, `python-snapshot.wasm` and `python-stdlib.zip` must each be owned by the process's effective user or by root and must not be writable by group or other, except an ancestor owned by root with the sticky bit, as `/tmp` is. wasiverse refuses its compiled cache on the same test (READ, wasiverse `crates/wasiverse-core/src/platform/posix.rs:455`). Cost: about ten `stat` calls a run of `python`, inside the same `call_offloaded` hop. What stays true only if wasiverse is changed: between vfs's check and wasiverse's own read of the sums file the file can still be swapped, and with the ownership check that window is open only to the host's own user, who can already change the process. On Windows no ownership check is made, and the production page says the program store and the compiled cache must be writable by the host's user alone, since a file the store holds runs as every caller's program; item 3 of "What this part asks of wasiverse" closes the window everywhere.

### A word whose files have gone

16. **A word read as installed whose files have gone, or whose Python set fails decision 15, answers `vfs.unavailable.program`, status 126, at `/bin/<word>`, and runs nothing.** The kind is new: a member `program_unavailable = "vfs.unavailable.program"` of `ErrorKind`, named as `backend_unavailable` is (`result_errors.py:157`), and a contract in `KIND_CONTRACTS` with the phrase "Program unavailable", `RetryClass.never`, the hint "The host's program store lacks this program's files; a retry will fail until the host restores them.", and the locus "the word's path in `/bin`". Its status is 126 through its parent, as any kind not in the table. `store.files_gone(word: str, program: str, missing: str) -> ResultError` builds it with `classified`, with the detail "the host's program store does not hold this program's files as the release pinned them"; part 6 calls it when `run_async` raises `ArtifactsMissing`, and `check_python_set` calls it. The answer covers a file absent, unreadable or of other bytes, since wasiverse raises one type for each and vfs never parses its message. Reason for a child of `unavailable`: a resource of the host failed, not the caller's input or rights; its parent's contract says "retry shortly", which files that stay gone until the host acts make false (EXECUTED, `review_what_a_caller_is_shown_for_decision_15s_refusal`: the rendered refusal said "Retry shortly"). Precedent: `vfs.unavailable.integrity`, a child with `RetryClass.never` (`result_errors.py:374-379`). Reason for 126 and not 127: `stat` and the listing answer the word from the reading made at the start, and 127 says nothing is there. Choice 4 gives the other side.
17. **The caller is told no host path; the host's log is told everything.** The message carries no path (`result_errors.py:464-472`; EXECUTED, the review's rendering). `files_gone` logs one `WARNING` on the logger `vfs.programs` for each refusal, with the word, the program, wasiverse's or vfs's own message naming the file, and `wasiverse-py download --programs <program>`. Reason: a host directory tells an agent the host's layout, which it has no use for; the host needs the path.
18. **The listing does not change when files go.** A word read as installed stays listed for the file system's life, and each run answers decision 16 until the files are back; a fill step repairs every file system at once, since wasiverse looks on every run (EXECUTED, part E). Reason: a listing that changes with no verb surprises every caller who listed it, and the refusal names the fault.
19. **The refusal is made before any file call of the run.** wasiverse raises `ArtifactsMissing` while it prepares (EXECUTED, part C: zero provider calls), and decision 15's check runs before the call; so a refused run leaves no file call's row and writes nothing.

### Loading a program

20. **No step loads a program before its first run.** Making a file system runs and loads no program. The first run of a program in a process pays its verification and its load once, and later runs pay neither (EXECUTED, part D). Reason: no public name of wasiverse loads a program without running it (EXECUTED, part A); a warm-up run would run a program as no caller, outside every verb, policy and budget, and would charge every file system made, in every test, for a program it may never run. Choice 2 gives the other side.
21. **A run of a program never runs on the file system's event loop, so its first verification and load never hold that loop.** wasiverse verifies, loads and, where no compiled module was placed, compiles before `run_async`'s first `await`, on the thread that calls it (READ, `_runner.py:1181-1184`, `:837-856`; EXECUTED, `review_whether_a_first_run_verifies_and_loads_on_the_event_loop`). vfs holds the loop free on its own side: part 6's one call site runs each `run_async` on a thread of a pool of its own, `vfs-programs`, inside an event loop of that thread, and the provider's calls reach the file system's loop through `asyncio.run_coroutine_threadsafe`, so every verb a program makes still runs where every other verb runs (EXECUTED, `review_whether_vfs_can_keep_its_loop_free_by_running_a_run_on_a_thread_of_its_own`: the main loop ticked through all three digests and the load; the provider's call ran on the main thread). The precedent is `shell_pool` (`src/vfs/offload.py:193-207`), where every line's machine runs. The pool's width is part 5's count of runs alive at once, so no run waits on `offload_pool` and none on a line. Part 5's outer deadline answers the caller at its time and cancels the run's task through that thread's loop (`loop.call_soon_threadsafe`); a verification, load or compile that finishes after it is kept by wasiverse's caches and the compiled cache, so the next run does not pay it again. Part 6 builds this at its call site and pins it with `test_a_first_run_leaves_the_loop_free`; this part names the rule. What bounds the work: the bytes a default run needs, at most 197,215,905 for Python and 241,574,890 for all nine in a process; a compile where none was placed is bounded by nothing vfs sets, and the fill step is the host's fix.

### The test store

22. **A test names the programs it runs with the marker `programs(*names)`.** Each name is one of the nine program names, never an alias. The marker is registered in `pyproject.toml` as "programs(*names): wasiverse programs a test runs; deselected where any of their files are absent from the program store". A name not among the nine, `python3` included, is a `pytest.UsageError` at collection listing the nine. Reason: installed is a fact of a program, and a typo must fail loudly rather than deselect a test for good.
23. **`pytest_collection_modifyitems` in `tests/conftest.py` deselects a test whose marker names a program not installed**, reading `read_installed()` once for each process that collects, as it deselects an engine leg with no URL (`tests/conftest.py:276-295`). No test is skipped by hand. Reason: deselection costs no fixture, and a local `uv run pytest` with an empty store runs every other test.
24. **With `VFS_TEST_PROGRAMS_REQUIRED=1`, every program must be installed, and the check runs on the controller before any worker starts.** `pytest_configure`, where `config` has no `workerinput`, reads `read_installed()` and raises `pytest.UsageError` naming every one of the nine programs not installed and the command `wasiverse-py download --all`. The Tests job and `scripts/ci.sh` set the variable, and the gate fills all nine, so the check names all nine. Reason: a broken cache or fill step must not deselect program tests in silence; and an error raised in a worker's collection is lost under xdist (EXECUTED, `review_whether_a_collection_usage_error_reaches_the_reader_under_xdist`: with `-n 2`, 39 lines of `INTERNALERROR`, exit 3, no message), while one raised on the controller is printed.
25. **The Tests job fills the program store from a cache, on every leg.** In `.github/workflows/test.yml`'s `test` job: the job's `env` sets `VFS_TEST_PROGRAMS_REQUIRED: "1"`; after "Install dependencies", a step "The pinned wasiverse release" (`id: wasiverse`) writes `version=` and `importlib.metadata.version("wasiverse")`, read by `uv run --no-sync python -c`, to `$GITHUB_OUTPUT`; "Restore the program store" runs `actions/cache@v6` over `~/.local/share/wasiverse/artifacts` and `~/.cache/wasiverse` with the key `wasiverse-store-${{ runner.os }}-${{ runner.arch }}-${{ steps.wasiverse.outputs.version }}`; "Fill the program store" runs `uv run --no-sync wasiverse-py download --all`. No variable names the store: the job uses the defaults a fresh host uses. Reason: the five legs share one key, since the files do not depend on the Python version; a key from the pin moves when the files move; a warm fill makes no HTTP request. `actions/cache` v6 is what wasiverse's own workflows use (its `release.yml:253`).
26. **`scripts/ci.sh` fills the program store as the Tests job does.** `run_leg` exports `VFS_TEST_PROGRAMS_REQUIRED=1` and adds the step "program store (py${v})", `uv run --no-sync --python "$v" wasiverse-py download --all`, after the install on every leg. It asks of its machine, on the first run, the release host and 342,980,100 bytes plus the precompiled modules for its platform; on disk, 364,963,567 bytes and the compiled cache; on later runs, no HTTP request. The inner loop `uv run pytest` asks nothing. Reason: `scripts/ci.sh` mirrors the Tests job step for step, and a gate that passed with program tests deselected would pass a part that never ran a program. Choice 5 gives the other side.
27. **The tiers of the program tests**, binding every later part of spec 6:
    - Every line of `src/vfs/programs/store.py` is covered with no program's files: an empty store, a double of `wasiverse.catalog`, and a directory standing in for the Python set. Later parts keep the tier: the provider's two halves and `limits.py` are tested by direct calls with no program.
    - An end-to-end test runs the smallest program that shows its behaviour: `utils` or `jq` for a read, `awk` for a write.
    - A test that runs `perl` or `python` names it in its marker; one that runs `python` is also `slow`, since its first run in each worker hashes 197,205,324 bytes and loads Python's module.
    - The gate's machine holds every program, by decisions 24 to 26, so nothing is deselected there.
    Reason: coverage is gated at 100% on one leg, and a unit coverable only where 197 MB of files are present ties every local run to the fill step.
28. **The wheel budget stays 50 MB, and the check refuses a program's file in vfs's wheel.** `check_wheel_size` and `publish.yml`'s "Wheel size gate" each also fail, printing the name, when vfs's wheel holds a file ending `.wasm` or `.cwasm`. Reason: a program's files belong in the program store, where wasiverse verifies them, and a small one (`sed.wasm`, 131,147 bytes) would pass the budget.
29. **The docs say where a program's files come from.** `documentation/get-started.md`'s "Install VFS" gains a paragraph: installing vfs installs wasiverse and no program; `wasiverse-py download --all` (about 343 MB) or `--programs` fills the program store; a file system lists what is present when it is made. `documentation/how-to/take-vfs-to-production.md` gains a section: fill at image build, never at a request; the program store's and compiled cache's locations and the two variables a host sets; both writable by the host's user alone, since a file the store holds runs as every caller's program; make the file system after the fill step; the log line for a word whose files have gone. `documentation/reference/glossary.md` and `glossary.json` gain "Program store": "The directories on the host where wasiverse keeps the files of the programs `/bin` runs, filled by `wasiverse-py download` before a file system is made; vfs never downloads into it." `store.py`'s docstrings and one sentence of `AsyncVirtualFileSystem`'s (the programs it can run are those installed when it is made) say the same in brief, naming no spec.

## Cost

The multipliers are those of `AGENTS.md`'s reference deployment. This part adds no statement, no row and nothing to a write, an index pass or a rebuild.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| Reading what is installed | per file system made | one `catalog()`: about 31 host `stat` calls and 9 calls into wasiverse's native module, empty store or full (EXECUTED by the review's emulation of 224 decision 2) | once; a host makes one a process, the suite 1,499 in its source (the review's count) |
| Loading wasiverse's native module | per process | one library load at the first `catalog()` | 19,583,808 bytes mapped once |
| Answering a verb call | per verb call, about 150,000 a day | nothing: `self._programs` is in memory | 0 file and network calls |
| Decision 15's check | per run of `python` | `artifact_dir()`'s lookup, one read of 10,581 bytes and its digest, on the pool | under 1,500 a day at the plan's assumption of 1,500 runs; about 16 MB hashed a day |
| A run's own lookup, after the first | per run | 7 `stat` calls from Python (EXECUTED) | about 10,500 a day, on the host's disk |
| A program's first run in a process | per process and program | one verification and one load, on a thread of part 6's `vfs-programs` pool (decision 21) | at most 241,574,890 bytes hashed a process; never again in it |
| A refusal of decision 16 | per refused run | one `WARNING`, one error value | no file call, no row but part 6's |
| The program store | per host | the fill step, once | 364,963,567 bytes for all nine, plus the compiled cache |

- **Nothing on a verb call's path reads the network or hashes a large file.** The largest file vfs itself hashes is the 10,581-byte sums file, off the loop.
- **A read never waits on a writer or on a program's load.** Decision 21 keeps the first load off the loop; nothing here takes a lock another caller needs.
- **No designed cap**: a host fills the store with any of the nine programs.

## Left as it is

- **vfs's extension, its wasmtime and the shell's embedded module.**
- **The catalogue, `exec`, `/bin`, `add_tool`, the shell's `unavailable.py` hints and `sed`**: parts 6 to 8. On this part's commit `exec` of `/bin/jq` answers `vfs.not_found`, 127, as today (`probes/part-1/review_what_the_tree_answers_at_a_wasiverse_words_path_today`).
- **The 50 MB budget and the five published platforms.**
- **`test-dialects.yml`**, which runs only engine-marked tests (`.github/workflows/test-dialects.yml:116`).
- **vfs's command line**, which gains no subcommand that downloads.

## Tests

Each is written and seen failing before its code, counts or states, and reads no clock. Each needs no program's files unless it says so. `tests/programs/` is new, with an `__init__.py`.

In `tests/test_package.py`:

- `test_vfs_declares_one_exact_wasiverse_release_from_the_package_index`: one core dependency names wasiverse, with `==`; no `[tool.uv.sources]` entry for it; one locked `wasiverse` at the pin, from `registry = "https://pypi.org/simple"`.
- `test_the_locked_wasiverse_has_a_wheel_for_every_platform_vfs_publishes`: one locked wheel for each of the five platforms read from `publish.yml`; each tag `cp311-abi3` or naming 3.11 to 3.15; each Linux wheel's highest `manylinux_2_N` at most 28.
- `test_importing_vfs_loads_no_wasiverse_engine`: in a fresh interpreter, `import vfs` leaves `wasiverse._native` out of `sys.modules`.
- `test_no_module_of_vfs_downloads_or_reads_wasiverses_private_names`: every module under `src/vfs` is parsed; no name `download` and no name beginning `_` is read off `wasiverse` or imported from it or a submodule; no string `wasiverse-py` appears; no `os.environ` key beginning `WASIVERSE` or `WASI_PYTHON` is read or set.

In `tests/programs/test_store.py`:

- `test_an_empty_store_installs_nothing_and_still_names_every_word`: with `WASIVERSE_ARTIFACTS` an empty directory, `installed` is empty, `words` has 31 entries over 9 programs, `program_for("jq")` is `None`.
- `test_each_installed_program_installs_its_name_and_every_alias`: a double of `wasiverse.catalog` with `utils` and `jq` installed; `program_for` answers `"utils"` for each of its 17 words, `"jq"` for `jq` and `jaq`, `None` for `python3`, `node` and a name outside the catalogue; `words` cannot be assigned to.
- `test_reading_the_store_opens_no_connection_hashes_nothing_and_loads_nothing`: spies on `socket.socket.connect` and `hashlib.sha256` count zero across `read_installed()` and the making of a file system, over an empty store and the machine's own; `stats()["loaded"]` and `["compiled"]` unchanged.
- `test_a_file_system_reads_the_store_once_when_it_is_made`: a counting wrapper of `wasiverse.catalog`; one call for one file system, zero more across 100 verb calls (`ls`, `stat`, `read`, `write`, `glob` and a `cli` line among them), one more for a second file system.
- `test_a_file_system_made_before_the_fill_step_keeps_what_it_read`: a double first answers nothing installed, then `jq`; the first file system's `program_for("jq")` stays `None`, a second's is `"jq"`.
- `test_files_gone_answers_program_unavailable_126_and_never_retry`: `files_gone("jq", "jq", "/srv/store/jq/jq.wasm failed SHA-256 verification …")` has kind `vfs.unavailable.program`, `kind_family` `vfs.unavailable`, path `/bin/jq`, `exit_status` 126, retry class `never`; its rendering holds the hint "a retry will fail until the host restores them", no "Retry shortly", and no `/srv`.
- `test_files_gone_logs_the_file_and_the_fill_command_for_the_host`: with `caplog` on `vfs.programs`, one call logs one `WARNING` holding `/srv/store/jq/jq.wasm` and `wasiverse-py download --programs jq`; two calls log two.
- `test_a_python_set_whose_sums_are_not_at_the_pin_is_refused`: a directory standing in for the Python set, named by `WASIVERSE_ARTIFACTS`, holding a `MANIFEST` and a `SHA256SUMS` of other bytes; `check_python_set("python3")` answers `vfs.unavailable.program` at `/bin/python3` and logs the file; a set holding no `MANIFEST` answers the same; a spy counts one `call_offloaded` hop.
- `test_the_python_sums_digest_is_the_pinned_releases`: `PYTHON_SUMS_SHA256` equals the digest the installed release's embedded manifest gives `python/SHA256SUMS`, read in the test through wasiverse's native manifest text.
- `test_a_python_set_at_the_pin_passes`, marked `programs("python")`: on the machine's store `check_python_set("python")` answers `None`. Needs `python`.
- `test_a_run_in_an_empty_store_raises_before_any_file_call`: with `WASIVERSE_ARTIFACTS` empty, `run_async(["x"], program="rev", mounts=[Mount(counting_provider, "/w")])` raises `ArtifactsMissing` with zero provider calls.
- `test_wasiverse_runs_beside_the_shell_in_one_process`, marked `programs("utils")`: a `cli` line answers; `run_async(["rev"], program="rev", stdin=b"abc\n")` answers `cba\n`, exit 0; a second `cli` line answers; zero socket connections. Needs `utils`.
- `test_a_second_run_hashes_nothing_and_loads_nothing`, marked `programs("utils")`: after one warming run, a second makes zero `hashlib.sha256` objects and leaves `stats()["loaded"]` and `["compiled"]` unchanged. Needs `utils`.
- `test_a_python_set_another_account_could_change_is_refused`: a stand-in set under a temporary directory passes at modes 0755 and 0644, and is refused at `/bin/python3` once its directory is made group-writable, and again once `SHA256SUMS` is; no program's files. `test_a_first_run_leaves_the_loop_free` is part 6's, with the call site it pins (decision 21).

In `tests/test_suite_guards.py`:

- `test_the_programs_marker_is_registered`.
- `test_a_test_whose_program_is_absent_is_deselected`: the hook's selection function, given `programs("jq", "utils")` and `{"utils"}`, deselects; given both, keeps; an unmarked item is kept.
- `test_a_marker_that_names_no_program_is_a_usage_error`: `programs("python3")` and `programs("jqq")` each raise `pytest.UsageError` listing the nine.
- `test_with_programs_required_an_absent_program_is_named_under_xdist`: a subprocess runs a two-test project using this conftest's hooks with `-n 2`, `VFS_TEST_PROGRAMS_REQUIRED=1` and `WASIVERSE_ARTIFACTS` an empty directory; its output holds each of the nine names and `wasiverse-py download --all`, holds no `INTERNALERROR`, and its exit status is 4; without the variable, the two tests are deselected and the status is 5.
- `test_the_tests_job_and_the_gate_fill_the_same_store`: `test.yml` and `scripts/ci.sh` each run `wasiverse-py download --all` and set `VFS_TEST_PROGRAMS_REQUIRED` to `1`; the cache key reads `steps.wasiverse.outputs.version`; `check_wheel_size` and the "Wheel size gate" each name `.wasm` and `.cwasm`.

In `tests/results/test_result_laws.py`, beside the integrity kind's law:

- `test_a_missing_program_degrades_to_unavailable_and_is_never_retried`: `kind_family("vfs.unavailable.program")` is the new member, its retry class is `never`, and `exit_status` is 126.

On the gate's machine every test runs and none is deselected.

## Scope

In: `pyproject.toml` (decisions 1, 22); `uv.lock`, regenerated; `src/vfs/programs/__init__.py` and `src/vfs/programs/store.py` (`InstalledPrograms`, `read_installed`, `check_python_set`, `PYTHON_SUMS_SHA256`, `files_gone`, the logger `vfs.programs`); `src/vfs/result_errors.py` (the member and its contract, decision 16); `tests/results/test_execution.py` (the count of kinds, 30 to 31) and `tests/shell/test_refusal_words.py` (the new child joins `THE_FAMILY`); the shell's `_HOST_ERROR_TABLE` (`src/vfs/shell/invocation.py:57-69`) reads the new kind through its family as `Input/output error` and gains no row; `src/vfs/base.py` (`self._programs` and one docstring sentence); `tests/conftest.py` (decisions 23, 24); the tests named; `.github/workflows/test.yml`, `scripts/ci.sh`, `.github/workflows/publish.yml`; the four documentation files of decision 29. `scripts/ci.sh` and `scripts/docs.sh check` are run. Both need the release of decision 1; until it is on the index, the pull request is a draft, red at the install.

Out:

- Running a word, its entry, the call of `run_async` and its keywords, the name check of `add_tool`, the `vfs-programs` pool and the hop of a provider's call to the file system's loop (decision 21), and the calls of `check_python_set` and `files_gone` in the `exec` path: part 6.
- Every other face of a word: part 7. `sed` and the 31 names: part 8.
- Every figure and status of a run's budgets and deadline, and what a deadline that passes during a run's preparation answers: part 5.
- The provider: parts 3 and 4.
- A program store for each file system or call, and a way for a host to take an installed word away: not here (the plan; spec 5 part 19's choice 5).
- Every change in wasiverse: "What this part asks of wasiverse" lists them as wasiverse's own work.

## Not checked

- 224 is not built: `catalog()` was read, and its cost emulated by the review from today's lookups, not run.
- No wasiverse release exists: `uv lock` with the dependency, a release wheel, and the release's value of `PYTHON_SUMS_SHA256` were not seen.
- The fill step was not run against a release; which precompiled modules a release publishes, and their sizes, were not read.
- wasiverse was run on Python 3.13 alone; macOS and Windows paths were READ only; the JavaScript program has never been built here.
- A read-only store or cache was not run, nor whether `actions/cache` restores the cache with the owner-only mode wasiverse requires.
- The time of compiling Python's module into an empty cache was not measured.
- `check_python_set` and the controller check of decision 24 were not prototyped; the review's xdist probe ran a hook of its own shape.
- The probes' stores were hard links to wasiverse's build, where only Python's and Perl's files are at their pinned bytes.

## Choices to confirm

1. **How 0.1.0 depends on wasiverse**, a ruling still open. The side taken: an exact pin of one release on the package index, as a core dependency (decisions 1 and 2), and no part of spec 6 merges to `dev` before `dev` can install it. The other sides: a floor or a range, which lets a host move wasiverse to files and manuals no vfs release was tested with; a git tag, which a published wheel cannot carry to the index; vendoring, which ruling 73 does not ask for; an optional extra, which ruling 73 rules out.
2. **Whether a program is loaded before its first run.** The side taken: no (decision 20). The other side runs each installed program once when a file system is made, moving at most 241,574,890 bytes of hashing off the first run onto every file system made, and running a program as no caller.
3. **When what is installed is read.** The side taken: once, when a file system is made (decision 11). The other sides read it again at each listing of `/bin` and each run, about 31 `stat` calls a verb call that touches `/bin`, or add a method to read it again, a public name and a listing that changes under callers.
4. **What a word whose files have gone answers.** The side taken: a new child kind `vfs.unavailable.program`, 126, never retried (decision 16). The other side answers `vfs.not_found`, 127, as for a word never installed, which says "nothing here" of a path `stat` just answered.
5. **Whether the gate fills the program store itself.** The side taken: `scripts/ci.sh` runs the fill step, 343 MB on its first run and nothing after (decision 26). The other side only checks the store and names the command, leaving a fresh machine one manual step from green.

## One line

vfs pins one wasiverse release from the package index, never downloads a program's files itself, reads once per file system and at no cost which programs the host's program store holds, checks the Python set against the release's pin, refuses a word whose files have gone with `vfs.unavailable.program`, 126, never retried, and gives the suite a store whose absent programs deselect their tests everywhere but the gate, where they fail it by name.
