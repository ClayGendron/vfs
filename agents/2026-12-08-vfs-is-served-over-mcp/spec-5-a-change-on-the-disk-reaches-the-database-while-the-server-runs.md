# A change on the disk reaches the database while the server runs: a watcher hands hints to the pass, and a whole pass answers every loss

A draft, written on 2026-12-08. It is not reviewed, and nothing is built. It was checked against `dev` at `c6a16bb4`. It is spec 5 of [the plan](plan.md): while the server runs, a file added, changed or deleted in a served folder is brought into `.vfs/storage.db` with no restart and no request for a sync. It rests on [study 09](research/studies/09-watching-a-folder-for-changes.md), on [spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md), whose pass does the work, and on four probes run for this spec and kept with their outputs under [experiments/11-watcher-seam](research/studies/experiments/11-watcher-seam/). A bare `x.out` below is a file in that folder, the output of the probe `x.py` or `x.sh` beside it. The probes ran on Linux 6.18.44 x86_64, 4 cores, ext4, user 0, Rust 1.97.0, notify 9.0.0, beside other load; every statement about macOS or Windows is read and not run.

## The outcome wanted

A program holds a `LocalStorage` on a folder and starts a watcher on it. A file is then saved in the folder with an editor. About a fifth of a second later the file's row holds the new body, and a `read` or a `grep` through vfs answers with it. A file that is deleted leaves the namespace, a new directory arrives with everything in it, and nothing was restarted or asked for.

Where the operating system sends no events, or cannot place enough watches, the folder is compared on a timer and the change arrives at the next comparison. Where events were lost, the whole folder is compared once. Nothing a caller sees depends on an event having arrived: an event only makes the change arrive sooner.

Three pages state the behaviour: [The MCP Server](../../documentation/reference/mcp-server.md), the row "A file changes on the disk while the server runs" under "Serving a Folder" and the paragraph on a changed config file; [the tutorial](../../documentation/tutorials/serve-a-folder-over-mcp.md), step 5; and [the explanation](../../documentation/explanation/how-vfs-is-served-over-mcp.md). How it is seen: the tests under Tests, and the tutorial's step 5 run by hand once spec 8 lands.

## Builds on

- [Spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md), specified in this folder and not built. This spec is built after it. The shapes relied on, each by spec 4's decision number:
  - `LocalStorage(folder=..., exclude=(), ...)` and its property `folder`, the resolved folder as `str` (decisions 2, 4, 5).
  - The layout of `.vfs/` and its constants in `src/vfs/storage/backends/local/layout.py`: `STATE_DIRECTORY = ".vfs"`, `DATABASE_NAME = "storage.db"`, `LOCK_NAME = "lock"`, `IGNORE_NAME = ".gitignore"` and `CONFIG_NAME = "config.toml"` (decision 6).
  - What is left out: `LEFT_OUT_NAMES = frozenset({".vfs", ".git"})` and `TEMPORARY_PREFIX = ".vfs-tmp-"`, each at any depth, and what the `.gitignore` files inside the folder and the `exclude` lines leave out (decisions 13 to 17). A directory that is left out is not entered (decision 14).
  - `to_vfs_path(relative) -> Mapped`, which takes a path under the folder as the operating system spells it and answers the vfs path or a skip (decision 10).
  - The record table `vfs_local_files`, one row a path of what the disk last showed, and the rule that the disk is compared with the record and never with the row (decisions 21 and 23). This spec reads and writes no record. It relies on the rule: a file whose record equals the disk costs one `lstat` and nothing else.
  - `async scan(paths=None, *, index=True, progress=None) -> Scan` (decision 20). With `paths=None` it compares the whole folder (decision 24). With paths it compares each path and what is below it, and a path that is a directory on the disk, or whose record is a directory, is compared as a subtree (decision 30). One pass runs at a time, and a cancelled pass leaves what landed (decision 29). With `index=False` no index pass runs, "and the caller runs `index()` when it chooses; spec 5 uses this to keep its own cadence" (decision 33).
  - `Scan`, `ScanReport` and `ScanProgress` (decision 32). This spec reads `Scan.success` and the report's `new`, `changed` and `deleted`.
- **What study 09 asks of the pass, checked against spec 4.** The pass takes paths: given (decision 30). It takes subtrees: given, with no argument of its own, since a given directory is compared with what is below it (decision 30). It runs whole: given (decision 20). It refuses a missing root: given for a whole pass, which answers `vfs.unavailable` and deletes nothing when the folder cannot be listed at its root (decision 28), and for a pass over paths (decision 30). It shares one left-out test with the watcher: the rule is spec 4's alone, decision 30 applies it to every given path, and decision 24 hands out the directories the walk enters.
- **Three shapes spec 4 decides for this spec**, each built and tested in spec 4 so that this spec's build changes no line of it:
  1. `async def index(self) -> Maintenance` on `LocalStorage` (spec 4, decision 33, with 5 and 34). It runs `refresh` where `refresh_refusal` answers none and `rebuild` otherwise, the choice `scan` makes after a pass that brought something in. With it, a caller that passes `index=False` does not copy that choice: `refresh` refuses, naming `rebuild`, where no index is published or the published one was built under other options (`src/vfs/storage/backends/database/maintenance.py:160-166`).
  2. `def entered_directories(self, below: str = "/") -> Iterator[str]` on `LocalStorage` (spec 4, decision 24, with 5 and 34). It yields the path under the folder, as the operating system spells it, of each directory at or below the vfs path `below` that the walk would enter, `below` itself first as the empty string for the root, and nothing when `below` is left out or is not a directory. It lists each directory once with `os.scandir`, stats no file, and blocks. This is the one left-out test shared: the watcher places watches from the walk the pass itself uses, and holds no rule of its own.
  3. A pass over given paths refuses with `vfs.unavailable`, before any path is examined and deleting nothing, when the folder cannot be listed at its root, as a whole pass does (spec 4, decision 30, with 28). The watcher also checks the root's identity before every pass (decision 26 below); spec 4's refusal closes the hole between that check and the pass.
- **One constant shared with spec 7.** `CONFIG_NAME = "config.toml"` is spec 4's, in `layout.py` (its decision 6). The value is the plan's ruling.
- **Study 09's ten recommendations, each taken or departed from.** 1, a hint as the product: taken (decision 1). 2, three sources behind one seam: taken (decision 7). 3, `notify` 9.0 in the extension, placed directory by directory: taken (decisions 2 and 22), in a crate beside `vfs-core` and not inside it (decision 3), for the reason given there. 4, the four starting figures: taken, with the 100 milliseconds built as a tick so that a path waits 100 to 200 (decisions 13 and 14). 5, the whole pass as the fallback, each interval scaled to the last pass: taken, with ten times and 2 seconds for polling as the study gives, a thousand times and a minute chosen here for the slow timer, and the further places decision 18 lists (decisions 18 to 20). 6, a directory handed on as a subtree: taken (decisions 4 and 15). 7, the root's identity: taken, and extended with the lock file's identity because the folder's own was seen to repeat (decision 26). 8, the seams to specs 6 and 7: the plan's, restated (decisions 24 and 25). 9, the tests by counting calls to the pass: taken, each case named under Tests. 10, the three sentences: taken (What the docs must say).
- The three seams the plan fixes under "Seams fixed between specs written at the same time", restated as decisions 1, 24 and 25.
- The Rust workspace and its binding, built on `dev`: three members (`Cargo.toml:3`), the extension's `python` feature (`crates/vfs-core/Cargo.toml:16`), the binding's protocol number (`crates/vfs-core/src/python.rs:35`, `src/vfs/native.py:35`), and the shell crate as the precedent for a member that is linked into the extension and tested on its own (`crates/vfs-core/Cargo.toml:21`, `.github/workflows/test.yml:31-50`).
- [Spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md) and [spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md), written at the same time and read where they name this spec. Nothing in this spec waits for either. Quoted from spec 6: what its staging needs left out (its decision 15), and that a verb never waits for a running pass (its decision 23). Quoted from spec 7: what the callable does with a change of exclude lines, its one whole pass (its decisions 18 and 19). [Spec 8](spec-8-vfs-serve-is-one-command.md) waits for this one, and its entry point is decision 9.

## Terms

- **An event**: one notice from the operating system about a path.
- **A hint**: what the watcher hands on. A set of paths, a set of subtrees, and one flag that says events were lost. It carries no kind of event.
- **An arrival**: one batch as it comes from an event source, before it is gathered: paths relative to the folder, subtrees, and three flags.
- **A source**: where arrivals come from. There are three: operating-system events, no source at all with a timer, and a double a test drives.
- **The pass**: spec 4's `scan`. **A whole pass** compares every file. **A pass over paths** compares the paths it is given and what is below each.
- **Lost**: said of events the operating system or the watcher dropped. One whole pass answers it.
- **A tick**: one step of the gathering clock, a tenth of a second apart, taken only while something waits.
- **A watch**: one registration with the operating system. On Linux a watch covers one directory and not what is below it.
- **The crate**: the new Rust crate `crates/vfs-watch`. **The binding**: its pyo3 class in `crates/vfs-core`.

## What the code does today

1. Nothing watches a disk. The tree has no dependency on `notify`, `inotify`, `watchfiles` or `watchdog` (`Cargo.lock`, `pyproject.toml:34-42`), and `LocalStorage` is itself not built.
2. The extension is one crate with a pyo3 module behind a cargo feature, and a second and third crate linked into it under that feature (`crates/vfs-core/Cargo.toml:13-24`, `crates/vfs-core/src/lib.rs:32-35`). The module is assembled in one function (`crates/vfs-core/src/python.rs:704-740`), and the seam refuses to import on a protocol mismatch (`src/vfs/native.py:35-42`, pinned at `tests/test_native.py:279`).
3. A binding class that owns state shared between threads is `#[pyclass(frozen)]` over a `Mutex` (`crates/vfs-core/src/shell_binding.rs:78-84`). A call that blocks runs inside `py.detach`, which releases the interpreter lock (`python.rs:117-120`, `shell_binding.rs:195`). The extension already starts one long-lived named thread (`shell_binding.rs:331-352`).
4. The process pool is as wide as the machine (`src/vfs/offload.py:95`, `:134-148`), and the hop every offloaded stage takes is `call_offloaded` (`offload.py:170-181`). The module's docstring lists the tree's deliberate threads and says there are no others (`offload.py:44-53`).
5. The precedent for one long-lived task that is woken from elsewhere is the kernel store's writer: a named task (`src/vfs/kernel_store/behind.py:50`, `:407`), woken across threads with `loop.call_soon_threadsafe` (`behind.py:409-417`), which logs a failure once at `WARNING` and the recovery at `INFO` with a count (`behind.py:487-499`).
6. SQLite is opened in write-ahead mode with a five-second busy timeout (`src/vfs/storage/backends/database/dialects.py:475-486`). A storage is closed by `close()` (`src/vfs/storage/backends/database/backend.py:1336-1337`), and no storage owns a task or a thread of its own.
7. The workflows pin no Rust toolchain. No `rust-toolchain` file exists, and each job adds a target to the runner's own toolchain (`.github/workflows/test.yml:38`, `:68`, `.github/workflows/publish.yml:50`, `:57`). The extension already needs Rust 1.97: `wasmtime` 51.0.0 declares it (`0_build.out`, "the Rust floor of what the extension already links").
8. The tests run on Ubuntu alone, on Python 3.11 to 3.14 (`test.yml:32`, `:53`, `:59`). Wheels are built for five platforms, two Linux, two macOS and one Windows, and no test runs on a built wheel (`publish.yml:27-31`, `:52-58`). The wheel budget is 50 MB (`scripts/ci.sh:25`, `publish.yml:122-134`).
9. No workflow and no script runs `cargo test -p vfs-core`: the name appears in neither `.github/` nor `scripts/*.sh`. The crates the workflows test are `vfs-shell` and `vfs-shell-wasm` (`test.yml:40-47`, `scripts/ci.sh:61-67`).
10. The suite has a hang guard of 600 seconds a test, "never an assertion", and the markers `slow` and `integration` (`pyproject.toml:164-165`, `:175-177`). A thread left running fails the test that left it (`pyproject.toml:167-172`). The Python gate holds 100% coverage (`pyproject.toml:193-194`).

## The problem

1. **A served folder goes stale.** Spec 4 brings the disk in at a start and at no other time. The plan rules that a watcher keeps the database in step while the server runs.
2. **No source of events is complete.** A queue overflows and names no path; a renamed directory sends nothing for its children; files in a new directory are missed; some file systems send nothing (study 09, sections 1 and 4). A design that acts on events alone is wrong some of the time and cannot know when.
3. **The cheap option hides the loss.** `watchfiles` drops the notice that events were lost, and missed 4% to 6% of the files of a burst into new directories with no error (study 09, sections 2 and 4).
4. **A watch on everything does not fit.** Linux counts one watch a directory against a limit that is 128,421 on the probed machine, and a recursive watch takes one for every directory under `.git` and `node_modules` too: 525 of 525 where 503 were left out (study 09, section 2). A build that writes into a left-out directory then floods a queue whose events are all thrown away.
5. **The pass must not run once an event.** One save by `vim` is 25 events and one `git checkout` of 3,000 files is 12,014 (study 09, sections 3 and 4). At the reference deployment's nightly rate of 50 files a second, a pass an event would be hundreds of passes a second.
6. **A folder can go away under a running server.** A deleted root ends its watches silently, and a root that is renamed keeps reporting writes under its old name (`1_seam.out`, case 7). A pass that trusted either would delete every row.
7. **A background task that fails must be seen.** The watcher runs for as long as the server does, with nobody waiting on it. A task that ends on an exception, or that retries a failing pass in a loop, is the failure nobody notices.

## Decisions

### The product

1. **Decided 2026-12-08: the watcher's product is a hint, and the pass decides what changed.** A hint is a set of paths, a set of subtrees and one flag that says events were lost. It carries no kind of event. It is handed to spec 4's pass, which looks at the disk. This is the plan's first seam and study 09's first recommendation. The reason is in what a watcher sees: one save reads as "added and deleted" for one path in a set with no order, and `touch` reads as "modified" with no byte changed (study 09, section 3). The type is in `src/vfs/storage/backends/local/watch.py`:

   ```python
   class Hint(NamedTuple):
       paths: frozenset[str] = frozenset()      # vfs paths; each is compared as itself
       subtrees: frozenset[str] = frozenset()   # vfs paths of directories; each is compared with what is below it
       lost: bool = False                       # events were lost: the whole folder is compared
   ```

### What the watcher is built on

2. **Decided 2026-12-08: operating-system events come from the `notify` crate, release 9.0.0, linked into the extension.** It is the second of the plan's three options and study 09's third recommendation. Three reasons. It passes the lost notice on every system: an inotify overflow, an FSEvents `MustScanSubDirs` and a Windows buffer overflow each become an event with a rescan flag (`notify/notify/src/inotify.rs:597-598`, `notify/notify/src/fsevent.rs:290-299`, `notify/notify/src/windows.rs:724-727`, at `9f132899`), and the probe saw it arrive in Python as the lost flag (`1_seam.out`, case 5). vfs's own callback drops what is left out before Python wakes: 141 of 143 events (`1_seam.out`, case 2). And it adds no distribution to the install. AGENTS.md's rule bears as study 09 says: a Python package that wraps this crate is "a compiled wheel with all of the portability cost of our own Rust and none of the control", and the part that runs once an event belongs in the tree's own Rust. Release 9.0.0 and not 8.2.1 because 9 adds the Windows rescan and a 64 KiB buffer there (study 09, section 2).

   - The licence is CC0-1.0 for `notify` and MIT OR Apache-2.0 for `notify-types`; the twelve packages it adds are ISC, MIT, Unlicense/MIT, BSL-1.0, or Zlib OR Apache-2.0 OR MIT (`0_build.out`, last section, read from each `Cargo.toml` and appended by hand). All can be linked into an Apache-2.0 wheel.
   - The Rust floor is 1.91 (`0_build.out`). The extension already needs 1.97 (today 7), and the workflows use the runner's stable toolchain, so no workflow changes for it.
   - The lock file gains 12 package names of the 18 under `notify` on every platform; 6 it already holds (`0_build.out`). A clean release build compiled 24 crates in 18.5 seconds against 14 in 15.3 without it, and the stripped library grew 527,568 bytes (`0_build.out`). That is one hundredth of the wheel budget.
   - The requirement is written `notify = "9.0.0"`, with its default features, which are the FSEvents source on macOS and nothing else.

   The two options not taken are under Choices to confirm. A polling pass is not an option on its own: at the reference shape a whole pass is 60 to 80 seconds (spec 4, Cost), and it is still built, as the fallback of decisions 19 to 22.

3. **Decided 2026-12-08: the Rust code is a new workspace member, `crates/vfs-watch`, and its pyo3 class is in `crates/vfs-core/src/watch_binding.rs`.** The crate holds everything that touches `notify` and no pyo3. `vfs-core` takes it as an optional dependency of its `python` feature, as it takes `vfs-shell` (`crates/vfs-core/Cargo.toml:16`, `:21`). The plan's words are "inside `crates/vfs-core`", and this departs from them in the directory alone: the code is in the same extension and the same wheel. The reason is the tests. `cargo test -p vfs-watch` builds `notify` and nothing else, in under half a minute, so it can run on three operating systems; a test inside `vfs-core` would build more than fifty grammar crates on each (`crates/vfs-core/Cargo.toml`). The manifest:

   ```toml
   [package]
   name = "vfs-watch"
   version = "0.1.0"
   edition.workspace = true
   license.workspace = true
   description = "Watches a folder and hands out the paths that may have changed"
   publish = false

   [lib]
   name = "watch"

   [dependencies]
   notify = "9.0.0"

   [lints.rust]
   unsafe_code = "forbid"
   ```

   `Cargo.toml` gains the member. `crates/vfs-core/Cargo.toml` gains `vfs-watch = { path = "../vfs-watch", optional = true }` and `"dep:vfs-watch"` in the `python` feature. `crates/vfs-core/build.rs` is not changed: the crate is native code and has no WebAssembly build.

4. **Decided 2026-12-08: the crate's one type, `Watch`, owns the `notify` watcher and a bounded set of pending paths, and sorts every event on `notify`'s thread by a fixed rule.** It is made with the folder's root, a list of names to drop, a list of name prefixes to drop, a list of relative paths to keep, and a capacity. It asks `notify` for creations, removals and modifications of data, metadata and names, `EventKindMask::CORE`, and for no access events. The rule, applied to each path of each event, in this order:

   1. An error from `notify` in place of an event sets the lost flag and keeps the error's text, the last one only.
   2. A path that is not under the root is dropped.
   3. A path that is the root itself sets the root flag.
   4. A relative path that is in the keep list sets the config flag.
   5. A path with a component equal to a drop name, or beginning with a drop prefix, is dropped.
   6. An event with the rescan flag: a path that is a directory is a subtree; with no such path, the lost flag is set.
   7. A removal is a path, and is not examined.
   8. Anything else is examined with one `symlink_metadata`. A directory named by a creation or a rename is a subtree. A directory named by any other modification is dropped. Anything that is not a directory, or cannot be examined, is a path.

   A subtree or a path is inserted into the set, which holds each once. When the set would hold more than the capacity it is emptied and the lost flag is set. Every lock is a `Mutex` held for the insert alone.

   Why a directory's own modification is dropped: a directory has no content of its own in vfs, and spec 4's pass compares a given directory as a whole subtree (spec 4, decision 30). On Windows a directory is reported modified whenever a name is added to it, and handing that on would compare the whole tree for every new file. Why a created or renamed directory is a subtree: files in a new directory are missed, and a directory moved in gives one event for its whole tree (study 09, sections 1 and 4). Run: `mkdir` arrived as a subtree, `chmod` of a directory arrived as nothing, and `mv src lib` arrived as the path `src` and the subtree `lib` (`1_seam.out`, cases 2 and 3).

5. **Decided 2026-12-08: the binding adds one class and five constants to `vfs._native`, and the protocol number moves from 19 to 20.** `src/vfs/_native.pyi` gains:

   ```python
   WATCH_PER_DIRECTORY: bool   # True where a watch covers one directory: Linux and Android
   WATCH_LOST: int             # 1
   WATCH_CONFIG: int           # 2
   WATCH_ROOT: int             # 4
   WATCH_CLOSED: int           # 8

   class FolderWatch:
       def __new__(
           cls, root: str, *, drop_names: list[str], drop_prefixes: list[str], keep: list[str], capacity: int
       ) -> FolderWatch: ...
       def add(self, directories: list[str]) -> tuple[int, str | None]: ...
       def add_root(self) -> str | None: ...
       def remove(self, directories: list[str]) -> int: ...
       def next(self, linger_ms: int) -> tuple[list[str], list[str], int, str | None]: ...
       def watched(self) -> int: ...
       def close(self) -> None: ...
   ```

   - `__new__` makes the `notify` watcher and places no watch. It raises `OSError` with `notify`'s text when the operating system has no event source to give.
   - `add` watches each directory, itself and not what is below it. Each is a path relative to the root, and the empty string is the root. It answers how many were placed and the first refusal: `None`, `"limit"` when the operating system's limit on watches is reached, `"closed"`, or `notify`'s own text. A directory that is gone is skipped, is not counted, and does not end the call. A directory that is already watched is counted and takes no second watch: four directories added three times held four watches (`3_again.out`). The probe's `add` stopped at a missing directory (`3_again.out`, last line), and the build's goes on with the rest.
   - `add_root` watches the root and everything below it with one registration, for the systems where that costs one watch. It answers `None` or a refusal.
   - `remove` forgets each directory and every watched directory below it, and answers how many.
   - `next` blocks, with the interpreter lock released, until the set holds something, a flag is set, or the watch is closed. It then waits `linger_ms` more, or less when the watch is closed meanwhile, and answers the paths, the subtrees, the flags as one int, and the kept error text or `None`. Every path is relative to the root as the operating system spells it. It empties what it answers. After `close` it answers at once with `WATCH_CLOSED`.
   - `watched` is the number of directories the crate's own table holds. The table is a `BTreeSet`, so that the directories below one path are one range. A path that was removed or renamed away takes its range out of the table when `next` drains it. `notify` drops the operating system's watches for such a directory itself: six watches became three after `mv src lib` with nothing asked, and a write under the new name was not reported until watches were placed there (`1_seam.out`, case 3).
   - `close` drops the `notify` watcher, which tells its thread to end, and wakes a caller in `next`. It is safe to call twice.

   Paths cross as `str` and not as bytes: pyo3 turns an `OsString` into the `str` that `os.fsdecode` would give, on every platform, and that is the spelling `to_vfs_path` takes (spec 4, decision 10). The module's assembly gains one `add_class` and the five constants (`python.rs:704-740`). `src/vfs/native.py` moves `EXPECTED_PROTOCOL` to 20 and names the surface's owner in its docstring; it gains no function, since per-surface dispatch lives with the surface's owner (`native.py:13-19`). `tests/test_native.py:279` moves with it.

6. **Decided 2026-12-08: events cross to Python through one blocking call on one thread of the watcher's own, and never through a callback from `notify`'s thread.** A Python thread named `vfs-watch`, a daemon, sits in `FolderWatch.next`. When it returns, the thread hands the arrival to the event loop with `loop.call_soon_threadsafe` and calls `next` again. Three reasons for the shape.

   - A callback into Python from `notify`'s thread would take the interpreter lock once an event. A pull lets the crate fold a burst first: 10,000 new files were 20,000 events and 66 returns of `next` with a 20 millisecond linger, against 12,439 returns with none (`1_seam.out`, case 4).
   - A thread of its own and not a worker of the process pool, because the call blocks for as long as nothing changes, and the pool is as wide as the machine: on one core it is one thread (today 4).
   - A blocked call that is released from the interpreter lock costs nothing while it waits. The main thread ran Python while the reader was blocked, and the reader made no return (`1_seam.out`, case 6).

   `LINGER_MS = 20`. It bounds the wakes to 50 a second under any flood, and adds a fiftieth of a second to a change. The precedent for waking a loop from another thread is `behind.py:409-417`. The docstring of `src/vfs/offload.py` gains the two threads in its list (today 4): the watcher's `vfs-watch` thread, and the event source's own thread inside the extension.

### The Python object

7. **Decided 2026-12-08: a source is one small protocol, and the gathering above it is the same for every source.** This is study 09's second recommendation. The module is `src/vfs/storage/backends/local/watch_source.py`:

   ```python
   class Arrival(NamedTuple):
       paths: tuple[str, ...] = ()      # relative to the folder, as the operating system spells them
       subtrees: tuple[str, ...] = ()
       lost: bool = False
       config: bool = False
       root: bool = False

   class HintSource(Protocol):
       per_directory: bool
       def start(self, deliver: Callable[[Arrival], None]) -> None: ...
       def add(self, directories: Sequence[str]) -> tuple[int, str | None]: ...
       def add_root(self) -> str | None: ...
       def remove(self, directories: Sequence[str]) -> int: ...
       def watched(self) -> int: ...
       async def close(self) -> None: ...

   class NativeSource: ...   # FolderWatch and the vfs-watch thread
   ```

   `deliver` is called on the event loop. `add`, `add_root` and `remove` block and are called on a worker of the process pool. `NativeSource.close` closes the `FolderWatch` and returns when the `vfs-watch` thread has ended. The three sources are `NativeSource`, no source at all (a folder that is polled), and the double the tests drive. The watcher branches on `source.per_directory` and never on `sys.platform`, so both branches run on the Linux gate under the double.

8. **Decided 2026-12-08: the object is `FolderWatcher`, in `src/vfs/storage/backends/local/watch.py`, and the caller that runs the server owns it.** It is exported from `vfs.storage.backends.local`.

   ```python
   WatchState = Literal["new", "watching", "polling", "gone", "stopped"]

   class FolderWatcher:
       def __init__(
           self,
           storage: LocalStorage,
           *,
           on_config: Callable[[], Awaitable[None]] | None = None,
           poll: bool = False,
           source: HintSource | None = None,
           clock: Clock | None = None,
       ) -> None: ...
       async def start(self, *, progress: Callable[[ScanProgress], None] | None = None) -> Scan: ...
       async def stop(self) -> None: ...
       async def __aenter__(self) -> FolderWatcher: ...
       async def __aexit__(self, *exc: object) -> None: ...
       @property
       def state(self) -> WatchState: ...
       @property
       def passes(self) -> int: ...
       async def wait_for_pass(self, after: int) -> None: ...
   ```

   The constructor starts nothing and touches no disk. `source=None` means the watcher chooses: a `NativeSource`, or none when the folder is polled. `clock=None` means the event loop's clock.

   The storage does not own the watcher, for three reasons. The watcher needs a running event loop and a storage's constructor has none. It needs spec 7's callable, which acts on a file system and not on a storage. And a `LocalStorage` used by a program with no server, to load a folder once, should start no thread. Nothing in `LocalStorage` changes, and `storage.close()` does not stop a watcher: the caller stops the watcher first.

9. **Decided 2026-12-08: the entry point for spec 8 is `await watcher.start(progress=...)`, which places the watches, runs the first whole pass, and answers that pass's `Scan`.** The order inside `start` is fixed, and it is what closes the window between a comparison and the first event: watch first, compare after.

   1. The identity of the folder is taken (decision 26).
   2. The mode is decided (decision 21), and the source is made and started unless the folder is polled.
   3. The watches are placed (decision 22). A change from here on is an arrival.
   4. The watcher's task is started, named `vfs-folder-watch`. Its first work is one whole pass, `storage.scan(progress=progress)`, with spec 4's default `index=True`. Arrivals that come while it runs are gathered and handed on after it.
   5. `start` returns that pass's answer, whatever it is. When the answer is a failure the watcher keeps running with a whole pass owed (decision 27), and the caller decides whether to stop.

   An exception out of the first pass, the progress callback's included, is raised from `start` after the watcher has stopped itself. A second `start` raises `RuntimeError`. `async with FolderWatcher(storage) as watcher:` is `start()` with no progress, then `stop()`. Whether the server answers its first request before `start` returns is spec 8's choice: it awaits `start` or runs it as a task.

10. **Decided 2026-12-08: `stop()` is prompt, can be called twice, and leaves no thread and no task.** It sets the state to `stopped`, cancels every timer, cancels the watcher's task and awaits it, closes the source, and returns when the `vfs-watch` thread has ended. A pass in flight is cancelled at its next await and leaves what landed, which the next start repairs (spec 4, decision 29). `stop` waits for no pass to finish, for no timer and for no stride on a pool worker; the one thing it waits for is the `vfs-watch` thread, which `close` wakes. A `stop` during `start` ends `start` with `CancelledError`. Run in the probe: after `close` the reader had returned, and the process held no thread and no watch beyond what it held before (`1_seam.out`, case 6). `notify` ends its own thread itself and does not join it (`notify/notify/src/inotify.rs:1869-1875`), so the operating system's watches are released moments after `close` returns: 11,109 of 11,111 were still counted in the instant after it (`1_seam.out`, case 9). The tests wait for that state and for no duration.

11. **Decided 2026-12-08: the watcher says what it is doing through `state` and `passes`, and nothing else.** `state` is `new` before `start`, `watching` when events arrive for the whole folder, `polling` when the folder is compared on a timer for any reason of decision 21, `gone` under decision 26, and `stopped`. `passes` counts the passes that have ended, failed ones included. `wait_for_pass(after)` returns when `passes` is above `after`. A test takes `passes`, changes a file, and waits; it never sleeps. No verb reads either property.

12. **Decided 2026-12-08: time is injected as two functions.**

    ```python
    class Clock(Protocol):
        def now(self) -> float: ...
        def call_later(self, seconds: float, callback: Callable[[], None]) -> Cancellable: ...
    ```

    The real clock is the event loop's `time` and `call_later`. The watcher reads no other clock and never sleeps. A test's clock runs the callbacks that are due when the test advances it.

### Gathering

13. **Decided 2026-12-08: a path waits in two generations, and a tick moves on what was not named again.** `Gatherer` is a class with no clock and no I/O, in `watch.py`:

    ```python
    class Gatherer:
        def add(self, hint: Hint) -> None: ...
        def tick(self) -> None: ...
        def take(self) -> Hint | None: ...
        @property
        def waiting(self) -> bool: ...    # a tick still has work
        @property
        def pending(self) -> int: ...
    ```

    A path that is added goes into the fresh generation with the number of the tick it was first seen at. A tick moves every path of the aging generation to the ready set, then makes the fresh generation the aging one. A path that is added again while it is aging or ready goes back to fresh and keeps its first tick. So a path is ready one to two ticks after the last event that named it. A path whose first tick is `MAX_WAIT_TICKS` old is made ready at that tick whatever names it. `take` answers at most `PASS_PATHS` ready paths, oldest first, as a hint whose subtrees are the ones that were added as subtrees. The watcher asks the clock for a tick every `QUIET_SECONDS` while `waiting` is true and for none otherwise, whether or not a pass is running. The rule was run as a sketch, driven by ticks alone (`2_gather.out`).

    Each path waits for its own quiet, and not the folder for one: a file that is written without pause does not hold back the file saved beside it (`2_gather.out`, "a quiet path beside one still being named").

14. **Decided 2026-12-08: the four gathering figures are named constants in `watch.py`, each with its reason, and none is a cap on the folder.**

    | Constant | Value | What it is | Why this value |
    |---|---|---|---|
    | `QUIET_SECONDS` | `0.1` | The tick. A path is handed on 0.1 to 0.2 seconds after its last event | The kernel adds under a millisecond, so the wait is the whole lag (study 09, section 7). A tenth is above the 50 and 75 milliseconds parcel and VS Code gather for, and one save by `vim`, 25 events, lands inside it (study 09, sections 2 and 3). A file still being written is not read mid-write: ten pieces over three seconds came as ten batches (study 09, section 6) |
    | `MAX_WAIT_TICKS` | `20` | The longest a path waits, 2 seconds, however often it is named | `watchfiles` cuts at 1.6 seconds (study 09, section 2). A file written for an hour is read every two seconds at most, and spec 4 skips a file whose stat moves while it is read |
    | `PASS_PATHS` | `10_000` | The most paths one call to the pass carries | The batch AGENTS.md states as the contract. Spec 4 fetches the records of that many paths in one statement at the engines' 32,668-key chunk, and writes them as two batches of 5,000 (spec 4, decisions 26 and 30). More paths are more calls: 25,000 made three (`2_gather.out`) |
    | `PENDING_PATHS` | `100_000` | The most paths that wait. Past it the set is dropped and one whole pass is owed | It bounds memory: about 20 MB of paths in Python and 10 MB in the crate. For a folder of up to 100,000 files a whole pass stats no more files than the list names, at 0.6 to 0.8 seconds (spec 4, decision 24). VS Code keeps 30,000 (study 09, section 2) |

    `PENDING_PATHS` is also the capacity the crate's set is made with, so the bound is one number. The quiet time and the longest wait are study 09's starting figures, taken. Dropping the set does not drop the change: the whole pass finds it.

15. **Decided 2026-12-08: an arrival becomes a hint through spec 4's mapping, and a `.gitignore` that changed makes its directory a subtree.** Each relative path of an arrival is given to `to_vfs_path`. A name the namespace cannot hold is dropped and logged at `DEBUG`; the next whole pass counts it as skipped (spec 4, decision 11). A path whose last name is `IGNORE_NAME` also adds its directory to the subtrees, because the file changes what is left out below it, and spec 4's pass removes what a rule newly leaves out and reads what it newly lets in (spec 4, decision 28). The watcher reads no line of the file.

16. **Decided 2026-12-08: a hint is handed on as one call, `storage.scan(paths=sorted(hint.paths | hint.subtrees), index=False)`, and a lost hint as `storage.scan(index=False)`.** The two sets become one argument because spec 4's pass compares a given directory with what is below it, and drops a path that lies below another (spec 4, decision 30). One call runs at a time: the watcher's task awaits each. Before a subtree is handed on where watches cover one directory each, the watches below it are placed first (decision 22): watch first, compare after. A lost flag empties the gatherer, and paths that arrive before the whole pass is taken are dropped with it; paths that arrive after are gathered as usual (`2_gather.out`).

    The task's order of work, each time it is woken: stop; the folder's identity (decision 26); a settled config notice (decision 25); a whole pass that is owed; ready paths; an index pass that is due (decision 17). It does one and looks again.

17. **Decided 2026-12-08: the watcher runs the index step itself, when the folder is quiet and at least a minute after the last one, and no later than fifteen minutes after it was first owed.** An index pass is owed when a pass's report shows `new + changed + deleted` above zero. It runs, as `storage.index()`, when it is owed, no path is ready, and `INDEX_FLOOR_SECONDS = 60.0` have passed since the last index pass ended; or when it has been owed for `INDEX_CEILING_SECONDS = 900.0`. The two figures are the reference deployment's: a partial index pass every fifteen minutes, with a floor of one minute. Between a pass and its index pass a search is correct and scans what the index does not cover (spec 4, decision 33), so the cadence decides cost and never correctness. The first save after a quiet hour is indexed at once. An index pass that fails is logged (decision 27) and stays owed until the next floor.

### Lost events, and folders that send none

18. **Decided 2026-12-08: a whole pass is owed in seven places, and in no other.** At start, after the watches are placed (decision 9). On a lost flag, from the operating system or from the crate's full set. When the gatherer passes `PENDING_PATHS`. When a watch cannot be placed (decision 22). When a source dies (decision 28). When the folder returns (decision 26). And on a timer (decisions 19 and 20). The first, the second, the fourth and the two timers are the five places of study 09's fifth recommendation. A change to the config file is not one of them: the one pass it may need is spec 7's (decision 25). Owing is one flag: seven reasons at once are one whole pass. Where watches cover one directory each, a whole pass that is owed is preceded by placing the watches over the whole folder again: an overflow can lose the creation of a directory, and a directory with no watch is silent from then on. Adding a directory that is watched takes no second watch (`3_again.out`).

19. **Decided 2026-12-08: where events arrive, a whole pass still runs on a slow timer, one thousandth of the time.** After each whole pass the next is due in `max(SAFETY_FLOOR_SECONDS, SAFETY_SHARE × seconds)`, where `seconds` is how long that pass took, `SAFETY_SHARE = 1_000` and `SAFETY_FLOOR_SECONDS = 60.0`. It is the net under every loss that carries no flag: a write through `mmap`, an event the file system never sent, a watch that was never placed. At the reference shape a whole pass is 60 to 80 seconds, so the timer comes round every 17 to 22 hours: once a day, which is what AGENTS.md allows a whole-corpus operation. A folder of three files is compared every minute, three `lstat`. Study 09 asks for the slow timer and gives no figure; this one is chosen so that the reference shape lands on once a day.

20. **Decided 2026-12-08: a folder that is polled is compared whole, one tenth of the time.** After each whole pass the next is due in `max(POLL_FLOOR_SECONDS, POLL_SHARE × seconds)`, with `POLL_SHARE = 10` and `POLL_FLOOR_SECONDS = 2.0`. Ten keeps the pass near a tenth of one core, study 09's figure. Two seconds is the floor because spec 4 reads again any file modified within two seconds of a pass (spec 4, decision 23), so a sooner pass would read every fresh file twice. The length of the first pass, the one inside `start`, is not used by either timer: it holds the first read and the index build. The first interval is the floor. At the reference shape a polled folder is compared every 10 to 13 minutes, and that is 120 whole passes a day where AGENTS.md's budget is one. It is said plainly here and in the documentation: polling serves a small folder well and a large one late, and the remedy is a file system that sends events, or a raised watch limit. Nothing caps the folder.

21. **Decided 2026-12-08: a folder is polled for one of four reasons, and each is logged once.**

    | Reason | How it is known | Level |
    |---|---|---|
    | The caller asked | `poll=True` | `INFO` |
    | The file system sends no events for changes made elsewhere | On Linux, the type of the mount that holds the folder, read from `/proc/self/mountinfo`, is in `NO_EVENT_FILE_SYSTEMS` | `WARNING` |
    | The operating system has no event source | `FolderWatch` raises `OSError`, or `add_root` answers a refusal | `WARNING` |
    | The watch limit was reached | `add` answers `"limit"` (decision 22) | `WARNING` |

    `NO_EVENT_FILE_SYSTEMS = frozenset({"nfs", "nfs4", "cifs", "smb3", "smbfs", "9p", "afs", "ceph", "lustre", "gpfs", "ncpfs", "vboxsf", "drvfs", "virtiofs"})` and `NO_EVENT_PREFIX = "fuse."`, in `watch_source.py`, with `mount_type(mountinfo: str, folder: str) -> str | None`, a pure function that answers the type of the longest mount point that is a prefix of the folder. A folder is polled when its type is in the set or begins with the prefix; `fuseblk`, a local disk behind a FUSE driver, does not. The set is a declared list of types whose changes can be made on another machine, and a FUSE file system's changes are made by its own program; inotify reports only what a program on this machine does through the file system (study 09, section 1; `notify/notify/src/lib.rs:37-54`). A local FUSE file system that would have sent events is polled too: the side that is late and never wrong. A probe write cannot detect such a place, because a local write is reported there too.

    On macOS and Windows no type is read, and a folder on a network drive is not detected. It is still not stale for ever: the safety timer of decision 19 compares a small folder every minute and a folder of 100,000 files about every twelve minutes, and `poll=True` is the remedy. With the first, second or third reason no source is kept. With the fourth the source is kept, so the directories that are watched still report at once, and the timer covers the rest. `state` is `polling` in all four.

22. **Decided 2026-12-08: on Linux a watch is placed on each directory the pass would enter, and on `.vfs`, and on nothing else; on macOS and Windows one watch covers the folder.** Where `source.per_directory` is true the watcher walks `storage.entered_directories()` on a pool worker and calls `source.add` with `ADD_DIRECTORIES = 1_000` directories at a time, awaiting each call so that a stop is prompt. It adds `STATE_DIRECTORY` by name, for the config file. A directory under `.git`, `node_modules` or anything else left out takes no watch and sends no event: of 513 directories on the disk, 7 were watched (`1_seam.out`, case 1), and a write under an unwatched directory reached nothing (`1_seam.out`, case 2, last line). This is study 09's third recommendation, "directory by directory, as parcel does". A new directory arrives as a subtree, and its watches are placed from `storage.entered_directories(below)` before its hint is handed on, so a new `node_modules` takes none.

    When `add` answers `"limit"`, placing stops. The watches that were placed are kept, a whole pass is owed, the folder is polled from then on (decisions 20 and 21), and one `WARNING` says how many directories are watched, how many the folder holds so far, and that `fs.inotify.max_user_watches` is the limit to raise. Nothing is retried on a timer: the limit is a setting of the machine, and a restart after it is raised places every watch. Run: with the limit at 40, 33 of 101 directories were watched, the rest of the limit being held by other processes of the same user; a file in a watched directory arrived and one past the limit did not; and no error was raised for the file that was missed (`1_seam_limit.out`).

    Where `source.per_directory` is false the watcher calls `source.add_root()` once and walks nothing.

### What is not watched, and what is not handed on

23. **Decided 2026-12-08: the watcher holds no rule about what is left out; it passes spec 4's names to the crate and takes everything else from spec 4's walk and spec 4's pass.**

    - `FolderWatch` is made with `drop_names=sorted(LEFT_OUT_NAMES)`, `drop_prefixes=[TEMPORARY_PREFIX]` and `keep=[os.path.join(STATE_DIRECTORY, CONFIG_NAME)]`. An event under `.vfs` or `.git`, or on a reserved temporary name, is dropped on `notify`'s thread: 100 writes under `.vfs` and one under `.git` woke Python for the marker written after them and for nothing else (`1_seam.out`, case 2). That covers the database's own commits, 162 events for 100 of them (study 09, section 6), and the `os.utime` on `.vfs/lock` with which every pass begins (spec 4, decision 23).
    - What a `.gitignore` or an `exclude` line leaves out is never judged by the watcher. On Linux a directory that is left out has no watch, by spec 4's walk. A file that is left out inside a watched directory, and every left-out path on macOS and Windows, is handed on, and spec 4's pass treats it as left out (spec 4, decision 30).
    - What spec 6's staging needs left out is spec 6's rule (its decision 15): a file is staged in `.vfs/tmp`, under `LEFT_OUT_NAMES`, or beside its target under `TEMPORARY_PREFIX`, and both are dropped by the names above with nothing added here. A file staged under `TEMPORARY_PREFIX` and renamed into place arrived as its target alone (`1_seam.out`, case 2).
    - A parity test holds the crate's five-line test of names to spec 4's (Tests).

24. **Decided 2026-12-08: vfs's own write is told from a person's by spec 4's record alone.** This is the plan's second seam. The watcher does not know who wrote a file, and no event says (study 09, section 6). A write by spec 6 arrives as a path, the pass finds the record equal to the disk, and it does nothing: one `lstat` and one read of the record. Nothing here reads a record, keeps a list of vfs's writes, or waits for spec 6.

25. **Decided 2026-12-08: a change to `.vfs/config.toml` settles for two ticks, then the watcher awaits `on_config()`, places its watches again, and runs no pass of its own.** This is the plan's third seam: one async callable that takes no argument, which spec 7 supplies, awaited after the file is created, changed or removed. The path is handed to no pass. The notice waits in the same two generations as a path, so that an editor's burst is one call: the callable is awaited 0.1 to 0.2 seconds after the last event on the file. Each change is one whole pass where the `exclude` lines changed and none where they did not, and that pass is spec 7's: its callable runs it between lowering access and widening it, because access may widen only after the pass (spec 7, decisions 18 and 19). A pass of the watcher's own after the callable would be a second walk that finds nothing, and a pass before it would run under the old lines. The watcher's task is inside the await for the whole of the callable's pass, so no pass of the watcher runs beside it, and arrivals are gathered meanwhile (decision 13). After the callable returns, where watches cover one directory each, the watcher places them again from `entered_directories()` (decision 22), since the lines decide which directories the walk enters. A file written in a directory that the new lines let in, after the callable's pass walked it and before its watch is placed, is found by the next whole pass, the safety timer of decision 19 at the latest. An exception out of the callable is logged at `ERROR` with its traceback, every time, and the watcher goes on; it owes no pass for it, since spec 7's callable never raises an `Exception` (its decision 19). With `on_config=None` the notice is dropped.

### A folder that goes away

26. **Decided 2026-12-08: the watcher checks that the folder is still the folder before every pass, and when it is not, it stops bringing anything in, deletes nothing, and says so once.** The identity is four numbers taken in `start`: the device and inode of the folder, and of `.vfs/lock`. Before each pass, and when an arrival carries the root flag, both are read again. When either cannot be read or differs, `state` becomes `gone`: no pass runs, arrivals are dropped, no index pass runs, the callable is not awaited, and one `ERROR` says that the folder at that path is gone or is another folder, that the database is served as it was, and that nothing is brought in. While gone, the check runs every `GONE_CHECK_SECONDS = 5.0`, one `stat` each. When the same four numbers are read again the watcher logs at `INFO`, makes a new source, places its watches, and runs a whole pass. When the path holds another folder, it stays gone until the server is restarted.

    The lock file is in the identity because the folder's own numbers are not enough: a folder that was deleted and made again had the same device and inode in the recorded run, and sent no event and no error (`1_seam.out`, case 7). A remade folder has no `.vfs/lock`. This departs from study 09's seventh recommendation in that one point. A folder renamed away kept reporting writes under its old name, which a pass would read as "no such file" for every row (`1_seam.out`, case 7); the check is what stops that pass.

    **What a caller is answered.** A verb is answered by the storage, from the database as it stood when the folder was last seen. No answer carries a notice, since no verb reads the watcher. The log and `state` say it. A write through vfs is spec 6's to answer. Whether the server should stop instead is under Choices to confirm. A file system that is unmounted in the ordinary way cannot go while the server holds `.vfs/storage.db` open; a forced or lazy unmount leaves an empty mount point, which has no `.vfs/lock` and reads as gone.

### Errors

27. **Decided 2026-12-08: a pass that fails is tried again later with the same hints, at a doubling interval, and the task never ends on an error.** A failure is an answer whose `success` is false, or any exception but `CancelledError`. The hint that was handed on is added back to the gatherer, or the whole pass stays owed. The next attempt is due after `RETRY_FLOOR_SECONDS = 1.0`, doubling at each failure in a row to `RETRY_CEILING_SECONDS = 60.0`, and one success puts it back to the floor. A minute is the ceiling because a write waits on SQLite's one writer inside a five-second busy timeout and four tries (spec 4, Cost, "Per lock"), so a pass that failed on a busy database is tried again several times inside the time one long batch holds the writer, and no faster. No attempt is made before it is due, whatever arrives. The loop of the task catches every exception but `CancelledError` around each unit of work.

    The log is `vfs.storage.backends.local.watch`. Every line names the folder.

    | What happened | Level | How often |
    |---|---|---|
    | Watching began: the number of directories watched, or that one watch covers the folder | `INFO` | once |
    | The folder is polled, and why (decision 21) | `INFO` when asked for, `WARNING` otherwise | once |
    | The watch limit was reached (decision 22) | `WARNING` | once |
    | Events were lost and the whole folder is compared | `INFO` | the first time; `DEBUG` after |
    | A pass failed, with its error, and when it is tried again | `WARNING` | the first of a run; `DEBUG` after |
    | A pass raised an exception that is not a refusal | `ERROR` with the traceback | the first of a run; `DEBUG` after |
    | A pass succeeded after failures, with how many | `INFO` | once a run |
    | An index pass failed | `WARNING` | the first of a run |
    | The folder is gone, or is back (decision 26) | `ERROR`, then `INFO` | once each |
    | The config callable raised (decision 25) | `ERROR` with the traceback | every time |
    | The source's thread ended on an error | `ERROR` with the traceback | once |
    | A name the namespace cannot hold was dropped | `DEBUG` | every time |

    The shape, once at the first failure and once at the recovery with a count, is the kernel store's (`behind.py:487-499`).

28. **Decided 2026-12-08: a source that dies turns the folder into a polled one.** If `next` raises, the `vfs-watch` thread hands the loop one arrival with the lost flag, logs at `ERROR`, and ends. The watcher closes the source, owes a whole pass, and polls from then on. It does not make a second source: a source that died once is not trusted on that folder until a restart.

### Beside the verbs

29. **Decided 2026-12-08: the watcher takes no lock of its own, and what its pass holds is what spec 4's pass holds.** The watcher's task, its gatherer and its timers are touched on the event loop alone and need no lock. The crate's set is behind a `Mutex` that no verb takes. The pass it starts is spec 4's, with the costs spec 4 states (spec 4, Cost, "Per lock"):

    - A read never waits on it. The database is in write-ahead mode (today 6), and a pass that finds nothing issues no write.
    - It holds SQLite's one writer for one batch at a time: a few milliseconds for a pass over a handful of saved files, and 3.9 to 4.9 seconds for a batch of 5,000 files. A write through vfs that arrives during a batch waits for it inside the busy timeout. `PASS_PATHS` is 10,000, so one call is at most two such batches, with the writer free between them.
    - No lock is held across a tick, the quiet time, a walk for watches, or the callable.
    - Spec 4's own `asyncio.Lock` makes one pass run at a time, and nothing but another pass waits on it (spec 4, decision 29). Spec 6 starts a pass to bring in a path that changed on the disk only when no pass is running, and a verb never waits for a running one (spec 6, decisions 23 and 26). A pass of the watcher's that begins while spec 6's bring-in runs waits behind it.

    The watcher adds no statement to any verb and no SQL of its own.

### The gate

30. **Decided 2026-12-08: the crate is tested on three operating systems by a new job, and the Python side on the legs the Tests job already runs.** `.github/workflows/test.yml` gains one job, `watch`, with a matrix of `ubuntu-latest`, `macos-15` and `windows-latest`, the runners `publish.yml` builds on (`publish.yml:27-31`), a 15-minute timeout and `shell: bash`. Its steps are the shell job's for this crate: `cargo clippy -p vfs-watch --all-targets -- -D warnings`, `cargo fmt -p vfs-watch --check`, and `cargo test --release -p vfs-watch`. It needs no WebAssembly target. `scripts/ci.sh` gains the same three commands as a step `watch crate` on the coverage leg, beside `shell crate` (`scripts/ci.sh:61-67`, `:82`). The binding and the Python object are tested by the suite on Ubuntu on four Python versions. The binding on macOS and Windows, a class of forty lines over a crate that is tested there, is built by `publish.yml` and run by no test; that gap is under Not checked. The wheel budget does not move.

## Cost

The watcher rides on three multipliers of the reference deployment: per watched directory, which is new; per file write, since each change on the disk is one path; and per corpus, for the whole pass. It adds nothing to a verb call and nothing to an index visit. Each measured figure is one run on the probed machine, and a figure for the reference shape is that run scaled in proportion, which is an estimate and is said to be.

**Per watched directory, on Linux.**

| | 6 directories (the tutorial) | 11,111 directories (measured) | 1,000,000 directories (the reference shape, estimated) |
|---|---|---|---|
| Watches | 7 | 11,111 | 1,000,000 |
| Listing the directories | under a millisecond | 149 ms | about 13 s |
| Placing the watches | 1 call | 12 calls, 106 ms | 1,000 calls, about 10 s |
| Memory in the process | | 9,536 kB, with the probe's own list | about 0.9 GB |
| Memory in the kernel, at about 1.3 KB a watch | | 14 MB | about 1.3 GB |

- The figures are `1_seam.out`, case 9; the kernel's size of a watch is study 09's, section 1.
- **The limit.** The kernel's default is 1% of memory at about 1.3 KB a watch, clamped to between 8,192 and 1,048,576 (study 09, section 1): 128,421 on the probed machine of 16 GB. 1,000,000 directories is 7.8 times that. By the same sizing the default reaches 1,000,000 at about 130 GB of memory. The limit is for the user and not the process, so every other watcher of the same user counts against it (`1_seam_limit.out`). When it is hit the folder is polled (decision 22). At the reference shape on a machine of ordinary size that is what happens, unless the limit is raised, and the documentation says so.
- macOS and Windows take one registration for the folder and nothing a directory (read, not run: `notify/notify/src/lib.rs:69-87`, which limits the stream roots of one process on macOS to a twelfth of its file-descriptor limit, 21 by default; a served folder is one root).

**Per event.** One callback on `notify`'s thread: a comparison of each name of the path against two short lists, at most one `lstat`, and one insert under a `Mutex`. An event that is dropped costs the comparison and wakes nothing. 240,000 files created by four processes at once were 240,002 events, every path arrived, and the kernel's queue of 16,384 never overflowed (`1_seam.out`, case 5). The set holds at most `PENDING_PATHS` paths, about 10 MB.

**Per change on the disk.** One path through the gatherer and one pass over it: one `lstat`, one read of its record, and a read of the file only when its stat moved (spec 4, decision 23). The reference deployment's centre is 50,000 single-file writes a day and its ceiling 100,000: at most 100,000 such compares a day, about one a second. The nightly batch at 50 files a second is 5 paths a tick: ten passes a second of 5 paths each, one read statement a pass, about 216,000 read statements a night beside the batch's own million writes. A write that vfs itself made costs the same compare and finds nothing (decision 24).

**Per batch.** One call to the pass carries at most 10,000 paths: 10,000 `lstat`, one statement for their records, and two write batches when all of them changed. Python wakes at most 50 times a second under any flood (decision 6). A tick is ten a second while anything waits and none otherwise; each costs in proportion to the paths named since the last.

**Per whole pass.** One `lstat` a file and one read for every 10,000 records, no write when nothing changed: 0.6 to 0.8 seconds at 100,000 files and 60 to 80 seconds at the reference shape, estimated (spec 4, Cost). Where watches cover one directory each, the watches are placed again first, about 23 seconds more at the reference shape. How often:

| Why | How often, at the reference shape |
|---|---|
| The safety timer, events arriving | every 17 to 22 hours: 1,000 × 60 to 80 s |
| A lost flag, or more than 100,000 paths waiting | once for each |
| A config change | none from the watcher; spec 7's callable runs one when the exclude lines changed (spec 7, decision 18), a person's act a few times a day |
| Polling | every 10 to 13 minutes: 10 × 60 to 80 s, about 120 a day |

- A whole pass is bounded in memory and can be stopped at any await (spec 4, decision 29). It is never run once a call or once a write.
- Polling at the reference shape is 1.2 billion `lstat` a day. It is the cost of a file system that sends no events, it is a tenth of one core, and it holds no lock. It is not a cap, and it is not hidden.

**Per index pass.** `refresh` costs what was written since the last one (`src/vfs/storage/backends/database/maintenance.py:160-173`). The watcher runs at most one a minute and at least one every fifteen while changes arrive (decision 17).

**Per lock.** Decision 29. The watcher adds no lock a verb takes.

**Idle.** Nothing runs. The `vfs-watch` thread is blocked in the crate, `notify`'s thread is blocked in the kernel, and one timer is set for the next safety pass. `notify`'s thread woke 0 times in 5 idle seconds (study 09, section 5).

## Left as it is

- `LocalStorage`, its pass and its records. The three shapes named under Builds on are spec 4's, built with it.
- The order of spec 6's commit, file write and record. A pass can run a fifth of a second after spec 6 renames a file into place. If the record is not yet written the pass reads the file once, the storage answers `unchanged` for a body it already holds, and the record is written (spec 6, decision 15). The quiet time is not a guard for that order.
- A flood under a left-out directory on macOS and Windows. The events arrive, since one watch covers the folder, and are handed to the pass, which leaves them out. Past 100,000 waiting paths it costs one whole pass. Judging them in the watcher would call spec 4's `left_out` (its decision 30) for each batch of arrivals, a read of the ancestors' ignore files each time; that is the direction, and it is not built.
- A folder on a network drive on macOS and Windows is not detected (decision 21).
- A file changed through `mmap`, or on another machine, on a file system whose type is not in the list: found by the safety timer.
- The daily full rebuild of AGENTS.md's reference table. The watcher runs the incremental index pass. No spec of the plan gives a long-running server a schedule for the full one.
- The other storages. A watcher is for a `LocalStorage` alone.

## Tests

Every test is written and seen failing before the code it pins. No test reads a clock or sleeps: the gatherer is driven by `tick()`, the watcher by a clock the test advances, and a real-events test waits for a state. The doubles are in `tests/support/folder_watch.py`: `FakeSource`, which records `add`, `add_root`, `remove` and `close` and lets the test deliver arrivals, and `FakeClock`. Calls to the pass are counted with a spy on `storage.scan`, and calls to the index step with a spy on `storage.index`.

`tests/storage/local/test_gather.py`, the gatherer alone:

- `test_a_path_is_handed_on_at_the_second_tick_after_it_was_named`: no call after zero ticks or one, one after two.
- `test_a_path_named_a_thousand_times_is_one_path_in_one_call`.
- `test_a_path_named_before_every_tick_is_handed_on_at_the_twentieth`.
- `test_a_quiet_path_is_not_held_back_by_one_still_being_named`.
- `test_ten_thousand_paths_are_one_call_and_twenty_five_thousand_are_three`.
- `test_one_path_past_the_bound_empties_the_set_for_one_whole_pass`: 100,001 paths give one hint with `lost` and `pending` of zero.
- `test_a_lost_hint_empties_the_set_and_is_taken_once`.
- `test_a_path_named_after_the_whole_pass_was_taken_is_gathered`.
- `test_a_subtree_is_handed_on_as_a_subtree`.
- `test_a_ready_path_that_is_named_again_waits_again`.
- `test_nothing_waiting_means_no_tick_is_asked_for`.

`tests/storage/local/test_watch.py`, a `FolderWatcher` on a `LocalStorage` under `tmp_path`, with `FakeSource` and `FakeClock`:

- `test_start_places_the_watches_before_the_first_pass`: the order of `add` and `scan` in one recorded list.
- `test_start_answers_the_first_whole_pass_and_passes_the_progress_on`.
- `test_a_delivered_path_makes_one_call_to_the_pass_with_that_path_and_no_index`: after two advances of the clock, one call, `paths=["/policies/mfa.md"]`, `index=False`.
- `test_an_arrival_under_the_state_directory_never_reaches_the_pass`, through `NativeSource`'s arguments: the source was made with spec 4's names.
- `test_a_lost_arrival_makes_exactly_one_whole_pass_and_empties_what_waited`.
- `test_a_new_directory_is_watched_and_then_compared_as_a_subtree`: `add` for it is recorded before the `scan` that names it.
- `test_a_new_directory_that_is_left_out_takes_no_watch`: a `.gitignore` names it; zero `add` calls.
- `test_a_changed_ignore_file_hands_on_its_directory`.
- `test_a_name_the_namespace_cannot_hold_is_dropped_and_makes_no_call`.
- `test_arrivals_during_a_pass_are_handed_on_after_it`: the second `scan` begins after the first's answer.
- `test_a_config_arrival_awaits_the_callable_once_and_runs_no_pass_of_its_own`: three config arrivals inside one tick give one await, zero calls to the pass by the watcher, and the watches placed again after the await; the config path is in no call's `paths`.
- `test_a_callable_that_raises_is_logged_and_the_watcher_goes_on`: one `ERROR`, zero calls to the pass, and the next arrival is handed on.
- The count of passes for a config change with spec 7's callable is pinned in spec 7's `test_a_config_change_through_the_watcher_is_one_pass_when_the_lines_change_and_none_otherwise` (spec 7, Tests), built after this spec.
- `test_with_no_callable_a_config_arrival_does_nothing`.
- `test_a_failed_pass_is_tried_again_with_the_same_paths_after_the_floor`: zero calls before the clock reaches one second, one after, with the same `paths`.
- `test_failures_in_a_row_double_the_wait_to_a_minute_and_a_success_resets_it`: the calls counted at each advance.
- `test_a_pass_that_raises_does_not_end_the_task`: the task is alive, and the next arrival is handed on.
- `test_a_run_of_failures_logs_one_warning_and_one_recovery`: counted in `caplog`.
- `test_the_safety_pass_is_due_a_thousand_times_the_last_pass_and_no_sooner_than_a_minute`: the fake pass advances the clock by its length.
- `test_a_polled_folder_is_compared_ten_times_the_last_pass_apart_and_no_sooner_than_two_seconds`.
- `test_the_first_passs_length_sets_no_interval`.
- `test_poll_true_makes_no_source`.
- `test_a_mount_of_a_listed_type_is_polled_and_logged_once`, and `test_a_fuse_mount_is_polled_and_a_fuseblk_mount_is_watched`.
- `test_a_source_that_cannot_start_is_polled`.
- `test_the_watch_limit_keeps_the_watches_placed_polls_and_warns_once`: `FakeSource.add` answers `"limit"` after 40.
- `test_one_watch_covers_the_folder_where_the_source_says_so`: `per_directory` false gives one `add_root` and zero `add`.
- `test_a_whole_pass_that_is_owed_places_the_watches_again_first`.
- `test_a_missing_folder_makes_no_call_and_deletes_nothing`: the folder is renamed away; a path arrives; zero calls to the pass, every row still there, `state == "gone"`, one `ERROR`.
- `test_a_folder_that_returns_is_watched_again_and_compared_whole`.
- `test_another_folder_at_the_path_stays_gone`: the folder is deleted and made again; advancing the clock makes no call.
- `test_an_index_pass_runs_once_the_folder_is_quiet_and_a_minute_after_the_last`.
- `test_an_index_pass_runs_at_fifteen_minutes_under_steady_change`.
- `test_a_pass_that_brought_nothing_in_owes_no_index_pass`.
- `test_stop_closes_the_source_once_and_leaves_no_task_and_no_timer`: `asyncio.all_tasks()` and the fake clock's pending callbacks are as before `start`.
- `test_stop_during_a_pass_does_not_wait_for_it`: the fake pass never returns; `stop` does.
- `test_stop_twice_is_one_stop`, and `test_start_twice_raises`.
- `test_a_source_that_dies_is_closed_and_the_folder_is_polled`.
- `test_the_watcher_takes_no_statement_of_its_own`: with `recorded(storage)`, a pass over one unchanged path issues the statements spec 4's pass issues and no other.

`tests/storage/local/test_watch_source.py`:

- `test_mount_type_is_the_longest_mount_point_above_the_folder`, over a recorded `mountinfo` text.
- `test_mount_type_is_none_where_no_mountinfo_exists`.
- `test_the_crate_drops_exactly_the_names_the_pass_leaves_out`: a table of paths, each written under a real `NativeSource`, and each judged by name with spec 4's constants; the two agree on every one. The parity test of decision 23.
- `test_a_file_written_on_the_disk_becomes_a_row_through_a_pass_over_its_path`, marked `integration`. The one real-events test of the Python side, on the operating system the Tests job runs, Linux. It starts a `FolderWatcher` with the real source and the real clock, takes `passes`, writes a file, and awaits `wait_for_pass` until the row holds the body. It asserts that the pass which brought the file in was called with that path, so a safety pass cannot stand in for the event. It waits for a state, bounded by the suite's hang guard (today 10), and asserts no elapsed time: on a slow runner it is slow and green.
- `test_the_native_source_stops_with_no_thread_left`: `threading.enumerate()` holds no `vfs-watch` thread after `close`.
- `test_the_native_source_can_watch_a_whole_tree`: `add_root` on a small folder, then one file, awaited the same way.

`tests/test_native.py`:

- The protocol pin moves to 20 (`tests/test_native.py:279`).
- `test_the_watch_surface_is_the_stubs`: `FolderWatch` and the five constants exist with the stub's names.

`crates/vfs-watch/src/lib.rs`, unit tests of the sorting rule, with the examination injected as a function so that none touches a disk or waits:

- `a_path_under_a_dropped_name_is_dropped_at_any_depth`.
- `a_name_with_a_dropped_prefix_is_dropped`.
- `a_kept_path_under_a_dropped_name_sets_the_config_flag`.
- `a_path_outside_the_root_is_dropped`, and `the_root_itself_sets_the_root_flag`.
- `a_created_directory_is_a_subtree_and_a_created_file_is_a_path`.
- `a_directory_whose_metadata_changed_is_dropped`.
- `a_removed_path_is_a_path_and_is_not_examined`: zero calls of the injected function.
- `a_rescan_notice_with_no_path_is_lost_and_with_a_directory_is_a_subtree`.
- `an_error_from_the_source_is_lost_and_keeps_its_text`.
- `a_path_named_many_times_is_held_once`.
- `the_set_past_its_capacity_is_emptied_and_lost`.
- `a_removed_path_takes_its_range_out_of_the_table`.
- `next_after_close_answers_closed_at_once`, and `close_wakes_a_caller_blocked_in_next`: the caller's thread is joined.

`crates/vfs-watch/tests/events.rs`, the one real-events file of the crate, run on Linux, macOS and Windows by the `watch` job. Each test blocks in `next` until the state it wants has arrived, bounded by the job's timeout, and asserts no duration:

- `a_written_file_arrives_as_its_path`.
- `a_new_directory_arrives_as_a_subtree`.
- `a_write_under_a_dropped_name_does_not_arrive`: a write under `.vfs`, then a marker; the marker arrives and the dropped path is in no batch before it.
- `the_kept_path_arrives_as_the_config_flag`.
- `closing_releases_the_handler`: the handler holds a guard whose drop sends on a channel, and the test receives it, which is `notify`'s thread letting go.
- On Linux alone: `a_directory_is_watched_alone`, a write in a child directory that was not added arrives as nothing before a marker; `a_renamed_directory_reports_nothing_until_it_is_added_again`; and `the_limit_is_answered_as_limit`, which is ignored unless `VFS_WATCH_LIMIT_TEST` is set, since it lowers a setting of the whole machine.

No Postgres leg: a watcher is for `LocalStorage`, which is SQLite by the plan's ruling. The gate is `scripts/ci.sh`, with its new step, and `scripts/docs.sh check` since docstrings and an exported name are added.

## Scope

In:

- `crates/vfs-watch/`: `Cargo.toml`, `src/lib.rs`, `tests/events.rs`.
- `Cargo.toml`, `Cargo.lock`, `crates/vfs-core/Cargo.toml`: the member and the dependency.
- `crates/vfs-core/src/watch_binding.rs`, and in `crates/vfs-core/src/lib.rs` and `python.rs` the module line, the class, the five constants and the protocol number.
- `src/vfs/_native.pyi`, `src/vfs/native.py`: the stub, the protocol number, the docstring's list of owners.
- `src/vfs/storage/backends/local/watch.py`: `Hint`, `Gatherer`, `Clock`, `FolderWatcher`, `WatchState`, and the constants `QUIET_SECONDS`, `MAX_WAIT_TICKS`, `PASS_PATHS`, `PENDING_PATHS`, `LINGER_MS`, `ADD_DIRECTORIES`, `SAFETY_SHARE`, `SAFETY_FLOOR_SECONDS`, `POLL_SHARE`, `POLL_FLOOR_SECONDS`, `INDEX_FLOOR_SECONDS`, `INDEX_CEILING_SECONDS`, `RETRY_FLOOR_SECONDS`, `RETRY_CEILING_SECONDS`, `GONE_CHECK_SECONDS`, `TASK_NAME`, `THREAD_NAME`.
- `src/vfs/storage/backends/local/watch_source.py`: `Arrival`, `HintSource`, `NativeSource`, `mount_type`, `NO_EVENT_FILE_SYSTEMS`, `NO_EVENT_PREFIX`.
- `src/vfs/storage/backends/local/__init__.py`: the export of `FolderWatcher`.
- `src/vfs/offload.py`: two threads added to the docstring's list.
- `.github/workflows/test.yml`: the `watch` job. `scripts/ci.sh`: the `watch crate` step.
- The tests under Tests, and `tests/support/folder_watch.py`.

Out:

- The pass, the record, what is left out, the walk, `index`, `entered_directories` and `CONFIG_NAME`: [spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md). This spec edits no file spec 4 makes but the package's `__init__.py`.
- Writing a file to the disk, where it is staged, and what happens when both sides changed: [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md).
- What the callable does, and the format of `.vfs/config.toml`: [spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md).
- Starting and stopping the watcher beside `serve`, the option that asks for polling, how the log is shown, and what the server does when `state` is `gone`: [spec 8](spec-8-vfs-serve-is-one-command.md).
- Reading the file system's type on macOS and Windows, and judging one path against the ignore rules in the watcher: named under Left as it is, and not built.
- A schedule for the daily full rebuild: no spec of the plan; a spec of its own.
- A test leg that runs the Python suite on macOS or Windows.

## What the docs must say

The pages are not edited by this spec. Each sentence below cannot be built as written, or leaves out something a reader will meet, and the wording after it can be built.

1. [The MCP Server](../../documentation/reference/mcp-server.md), "Serving a Folder", the table's row "A file changes on the disk while the server runs": "The server watches the folder and brings the change in within moments." It holds on a local disk and has no limit elsewhere. Buildable: "The server watches the folder and brings the change in within moments: about a fifth of a second after a save, and within a few seconds for a file that is still being written. On a network drive, or where the operating system will not watch every folder, the server compares the folder on a timer instead, and a change waits for the next comparison."
2. The same page, the paragraph on the config file: "The server watches the file, and a saved change applies to the next call." A call made inside the quiet time is answered under the settings before the save. Buildable: "The server watches the file, and a saved change applies within moments. A call made in the fifth of a second after the save can still be answered under the settings before it."
3. [The tutorial](../../documentation/tutorials/serve-a-folder-over-mcp.md), step 5: "While the server runs, it watches the folder, and a file you add, change or delete is brought into the database within moments." Buildable as written: the tutorial's folder is three files on a local disk.
4. The reference page says nothing of the watch limit, and a reader on Linux with a large folder will meet it. It must say, under "Serving a Folder": "On Linux the server takes one watch for each folder it reads, and the system limits how many a user may hold. When the limit is reached the server says so once in its log, keeps the watches it has, and compares the whole folder on a timer. Raise `fs.inotify.max_user_watches` and start the server again to watch every folder." And one sentence that folders left out of the read are not watched.
5. The reference page says nothing of a folder that is deleted, renamed or unmounted under a running server. It must say: "If the folder is deleted, renamed or unmounted while the server runs, the server brings nothing in, deletes nothing, and says so in its log. It goes on answering from the database as it was. It picks the folder up again if the same folder returns, and otherwise must be restarted."
6. The option that asks for polling is spec 8's to name; the page must document it beside the sentence of point 1.
7. `documentation/reference/python-api/storage.md` gains `FolderWatcher`, since an exported name on no page fails `scripts/docs.sh check`.

## Earlier decisions this reverses

- The binding's contract, "bytes and ints in, bytes and ints out", in the module docstring at `crates/vfs-core/src/python.rs:3-4`. A path crosses as `str` (decision 5), for the reason given there. The docstring gains the exception in words.
- "These are the tree's deliberate threads, and there are no others", in the docstring at `src/vfs/offload.py:44-53`. Two threads are added to the list (decision 6); the sentence stands once they are named.
- The plan's wording of the second option, "the `notify` crate inside `crates/vfs-core`", under "Choices no ruling settles" (`plan.md:83`). The crate is a member beside `vfs-core` (decision 3), and the choice is under Choices to confirm.
- No ruling of the plan and no decision of spec 4 is reversed. The three shapes this spec needs of spec 4 are spec 4's decisions 24, 30 and 33.

## Not checked

- macOS and Windows. Nothing was run on either. The FSEvents and `ReadDirectoryChangesW` sources are known through `notify`'s code and changelog. That one registration covers a folder there, that a directory is reported modified when a name is added on Windows, and what either reports when the folder is renamed or deleted, were read and not run.
- `notify` 9.0.0 on the wheel's five targets. It was built for Linux x86_64 alone. The manylinux 2_28 container's toolchain, the macOS targets and the Windows target were not built.
- The release wheel's size. The probe's library grew 527,568 bytes; `scripts/ci.sh` was not run.
- `cargo test -p vfs-core`, and whether the existing crates pass clippy with a fourth member beside them. Neither was run.
- A real NFS, SMB, 9p, virtiofs, FUSE, WSL or Docker Desktop mount. `NO_EVENT_FILE_SYSTEMS` is a list from documentation and no type in it was mounted; whether Docker Desktop's `virtiofs` forwards events was not established.
- The sysctl's own maximum for `fs.inotify.max_user_watches`, and the kernel source for the default: both are quoted from study 09.
- `LocalStorage`, its pass, `entered_directories` and `index`. None exists; the probes stood a name test in for the walk, and no pass was run behind a watcher.
- The length of a pass over a handful of paths, and so the full lag from a save to a row. The quiet time was run as a sketch of ticks and never against a clock.
- The four timers and the two shares as a whole design, and the retry interval against a database that is really busy.
- Memory at 1,000,000 directories. 11,111 were measured and the rest is in proportion.
- An overflow of the kernel's queue under the callback's real speed. It did not overflow at 240,000 files from four processes; the lost flag was seen by slowing the callback on purpose.
- Symbolic links to directories under a watch, hard links, and a case-folding disk.
- Python other than 3.14 for the probes, which ran with `uv run --no-project`; the abi3 library was not loaded on 3.11.
- Spec 8 as written: it is not in the folder, and the link to it uses the plan's file name. Specs 6 and 7 were read where they name this spec, and not further.
- The limit probe lowered `fs.inotify.max_user_watches` for the whole machine for about a second, and an earlier attempt left it at 40 for a few minutes before it was put back to 128,421. A write made inside `unshare -U -r` changed the value outside it.
- No test of the suite was run, and nothing was built but the probe.

## Choices to confirm

1. **What the watcher is built on.** Taken: `notify` 9.0.0 in the extension (decision 2). The first other side: the Python package `watchfiles` in the core install. It is one wheel a platform of about 0.4 MB, tested by its own project on three operating systems, and needs no Rust from vfs; it hides lost events, is pinned to `notify` 8.2.1, watches left-out directories, and would lean wholly on the safety timer. The second: a polling pass alone, which needs no dependency and fails the reference shape. The side taken is the costlier to build and the cheaper to live with. It is reversible behind decision 7's protocol: a `watchfiles` source is one more `HintSource`.
2. **The crate is a workspace member beside `vfs-core`, and not a module inside it** (decision 3). The other: `crates/vfs-core/src/watch.rs`, as the plan's words say, which keeps one crate and makes a three-system test build every grammar.
3. **Watches are placed directory by directory on Linux** (decision 22). The other: one recursive registration, which `notify` extends by itself. It is far less code, takes a watch for every left-out directory, and floods on every build into one.
4. **The server keeps answering from the database when its folder is gone** (decision 26). The others: the server exits, as git's daemon does on an unmount, which spec 8 would own; or every call is refused with `vfs.unavailable`, which needs a gate in `LocalStorage`. Keeping on is the side that changes no other spec and survives a folder that comes back.
5. **The watcher runs no pass after a config change, and spec 7's callable runs the one pass a change of exclude lines needs** (decision 25; spec 7, decision 18). The other: the watcher runs a whole pass after every config change, which is a second walk where the callable ran one, and a walk that finds nothing where the lines did not change. The cost of the side taken: a directory the new lines let in is watched only after the callable returns.
6. **`start` runs the first whole pass itself** (decision 9). The other: `start` places the watches and the caller calls `storage.scan`, which leaves the order to the caller.
7. **The watcher runs the index step, a minute apart at the soonest** (decision 17). The other: every pass runs it, `index=True`, which is simpler and runs an index pass for every save in a burst.
8. **A folder on a network drive is detected on Linux alone** (decision 21). The other: read the file system's type on macOS and Windows in the crate, which is platform code that only the `watch` job would run.
9. **The figures**: a tick of 0.1 seconds, a longest wait of 2 seconds, 10,000 paths a call, 100,000 waiting, a safety share of 1,000 with a floor of a minute, a polling share of 10 with a floor of 2 seconds. Each is a constant and none is stored.

## One line

A crate over `notify` drops what is left out and folds events into paths and subtrees on its own thread, one Python thread pulls them across, a gatherer holds each path for a fifth of a second and hands at most 10,000 to spec 4's pass, and a whole pass, owed on every loss and on a timer scaled to its own length, is what makes the database right when the events were not.
