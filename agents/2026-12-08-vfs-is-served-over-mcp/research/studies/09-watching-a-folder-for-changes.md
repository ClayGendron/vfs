# 09: Watching a folder for changes

Asked: what the watcher of a served folder should be built on, and what its design must handle, so that a file added, changed or deleted on the disk reaches `.vfs/storage.db` within moments with no restart. [The plan](../../plan.md) gives the result to spec 5. Read on 2026-12-08: the tree at `99b15c1b`; clones of watchfiles (`ebd31847`, MIT, equal to release 1.3.0), notify (`9f132899`, CC0-1.0 for the notify crate, release 9.0.0 plus unreleased work), watchdog (`6009ffc6`, Apache-2.0), watchman (`df4edfc9`, MIT) and git (`dbf0ae4b`, GPL-2.0), cited clone name first; the notify 8.2.1 release source from the cargo registry, cited as `notify-8.2.1/`; and single files fetched that day from the Linux kernel (`a881f0a8`), the man-pages project (`ae6b2218`), VS Code (`7494cf5a`), @parcel/watcher (`b46c53fe`, MIT) and Microsoft's sdk-api pages (`656e9656`), cited by project name. Eight probes ran on Linux 6.18.44 x86_64, 4 cores, 16 GB, Ubuntu 24.04, ext4, user 0, Python 3.13.18, with watchfiles 1.3.0, watchdog 7.1.1 and notify 8.2.1, while other work loaded the machine. A bare `x.out` is in [the outputs](experiments/09-watching-a-folder/out/), and its script is `x.py` in [the experiment folder](experiments/09-watching-a-folder/). Nothing ran on macOS or Windows: every statement about them is READ. "An event" is one notice from the operating system that something happened at a path. "The pass" is spec 4's comparison of the folder with the database; "a whole pass" compares every file. "Lost" means the operating system dropped events. Every millisecond figure is a measurement on this machine.

## The answer

Events are hints, and the pass is the truth. No source of events gives a complete or ordered record. A queue overflows. A renamed directory sends nothing for its children. Files in a new directory are missed. A library batch names one path as both added and deleted. So the watcher's product is small: a set of paths and subtrees that may have changed, and one flag that says events were lost. The pass reads the disk and decides what happened. A whole pass on a timer must exist under every option, because it is the only answer to lost events and to file systems that send none. Of the three options, the `notify` crate inside `crates/vfs-core` fits best: it shows the lost flag that watchfiles drops, it filters before Python wakes, and it adds no distribution. watchfiles is the cheaper first cut, and is safe only beside the timer. On a local disk one save can land in 100 to 200 ms; a burst lands in seconds; on a network mount a change lands at the polling interval.

## 1. What each operating system offers, and where it breaks

- **Linux inotify watches one directory per watch, with no recursion.** READ man-pages `man7/inotify.7:710-722`. EXECUTED `1_kernel.out`: a tree of 30 directories took 31 watches, and a watch on the root alone gave 0 events for a file one level down. EXECUTED `5_poll_cost.out`: 11,111 directories took 11,111 `inotify_add_watch` calls, placed in 125 ms. notify's page says each file counts (READ `notify/notify/src/lib.rs:186`); the probe counted directories only.
- **The watch limit is per user and is small.** The default is 1% of memory, clamped to 8,192 to 1,048,576 (READ kernel `fs/notify/inotify/inotify_user.c:813-817`); this machine has 128,421. Past the limit the call fails with `ENOSPC` and that directory is silent. EXECUTED `1_kernel.out`: with the limit at 40, 40 watches were placed, the next failed with errno 28, and a file in a directory past the limit gave 0 events. The reference deployment's 1,000,000 directories is eight times this machine's limit and, at the kernel's sizing of about 1.3 KB a watch, about 1.3 GB of kernel memory. INFERRED.
- **The queue overflows at 16,384 events and names no path.** READ kernel `inotify_user.c:841-843`. EXECUTED `1_kernel.out`: 20,000 files created with no reader gave 16,384 `CREATE` events, then one `Q_OVERFLOW` with no path; 3,616 creations had no event. Identical events in a row are merged: 1,000 writes gave 1 `MODIFY`. The man page says the cache must then be rebuilt (READ `inotify.7:724-734`).
- **A rename is two events, or one, or none.** EXECUTED `1_kernel.out`. Within the watched tree: `MOVED_FROM` and `MOVED_TO` with one cookie. Moved out: `MOVED_FROM` alone. Moved in: `MOVED_TO` alone. A directory of 3 files renamed gave 3 events and none for a child; a reader that kept its own table then reported the next write under the old path. A directory moved in from outside gave 1 event for the whole tree.
- **Files in a new directory are missed.** The watch on a new directory is placed after its `CREATE` is read. EXECUTED `1_kernel.out`: another process made 300 directories with one file each, and 10 files had no event. The man page says to scan a directory after watching it (READ `inotify.7:710-722`).
- **Some file systems send nothing.** A change made on another machine to a network file system, `/proc`, `/sys`, and a write through `mmap` give no event (READ `inotify.7:681-699`). EXECUTED `1_kernel.out`: a watch on `/proc` was accepted and gave 0 events while a process started and ended. A bind mount of a local directory on the same kernel did deliver.
- **A root that goes away ends the watch silently.** EXECUTED `1_kernel.out`: a deleted root gave `DELETE_SELF` and `IGNORED`, 0 watches were left, and nothing arrived after the root was made again. An unmount gave `UNMOUNT` and `IGNORED`.
- **macOS FSEvents** watches a root recursively and reports after a latency. A rename is not paired. A drop is reported as `MustScanSubDirs` with `UserDropped` or `KernelDropped`. READ `notify/notify/src/fsevent.rs:11-31`. git's daemon saw drops at a latency of 0.1 s and none at 0.001 s (READ `git/compat/fsmonitor/fsm-listen-darwin.c:399-408`). kqueue, the other macOS and BSD source, holds an open descriptor for every watched file and directory (READ `notify/notify/src/lib.rs:156-162`).
- **Windows `ReadDirectoryChangesW`** watches a handle recursively into the caller's buffer. On overflow the call succeeds with zero bytes, and the caller must list the directory (READ sdk-api `nf-winbase-readdirectorychangesw.md:247-253`, `:289-292`). A buffer over 64 KB fails across a network (`:281-283`). A directory rename may give no event (READ `notify/notify/src/lib.rs:130`).

## 2. What the libraries do with that

| Library | Gathers events how | When events are lost |
|---|---|---|
| watchfiles 1.3.0 | a set of (kind, path), cut when a 50 ms step adds nothing or at 1,600 ms | drops the notice; says nothing |
| notify 8.2.1 | none; one callback per event | an event with no path and a `Rescan` flag, on Linux and macOS |
| notify 9.0.0 | none | the same, and on Windows |
| notify-debouncer-mini | 500 ms per path | hands `Rescan` on at once |
| watchdog 7.1.1 | none; pairs moves for 0.5 s | an `EventsLostEvent`, and it rebuilds its watches |
| watchman | settles 20 ms | recrawls the tree |
| VS Code on @parcel/watcher | 50 to 500 ms, then 75 ms, then 500 changes per 200 ms | Linux: skipped silently |
| git's fsmonitor daemon | none | a new token; every client is told to look at everything |

- **watchfiles** is a pyo3 extension over notify 8.2.1 (READ `watchfiles/Cargo.toml:28-32`). A batch is a `HashSet` (`watchfiles/src/lib.rs:43`), so it has no order. It has three kinds; a rename is a delete and an add (`:148-149`). An event with no path is printed in debug mode and dropped (`:177-179`), and the lost notice has no path. EXECUTED `4_bursts.out`: 60,000 files with debug on printed 3 `Rescan` lines, reported 48,275 paths, and raised nothing. It polls by itself only on OS error 38 and on WSL (`src/lib.rs:229`, `watchfiles/watchfiles/main.py:362-371`). Its filter runs in Python after the batch (`main.py:296-303`), and the watches are placed first: 525 of 525 directories were watched where 503 lay under `.git` or `node_modules` (EXECUTED `6_life.out`).
- **notify** turns an inotify overflow into `Rescan` (READ `notify-8.2.1/src/inotify.rs:212-213`) and a full watch table into `MaxFilesWatch` (`notify/notify/src/inotify.rs:1275-1279`). Release 8.2.1 has a 16 KB Windows buffer and no rescan there (`notify-8.2.1/src/windows.rs:40`). Release 9.0.0, dated 2026-11-21, adds the Windows rescan and a 64 KiB buffer, reports directories found while a recursive watch is extended, "directories only", and needs Rust 1.91 (READ `notify/notify/CHANGELOG.md:15-17`, `:71`, `:110`, `:168`). No way to leave a directory out of a recursive watch was found. EXECUTED `4_bursts.out`: with a handler sleeping 200 µs an event, 30,000 files gave 22,213 events, one of them `kind=Other paths=[] rescan=true`.
- **watchdog** reports loss and rebuilds (READ `watchdog/src/watchdog/observers/inotify.py:249-262`, `:643-649`), and it makes up events for the children of a new or moved directory. It is pure Python on Linux and Windows (EXECUTED `2_weight.out`).
- **watchman** is a separate daemon. A query names a clock, and a clock it does not know gets a "fresh instance": every file, as new (READ `watchman/website/docs/file-query.md:70-81`). It recrawls on overflow (`watchman/watchman/watcher/inotify.cpp:256-258`), settles 20 ms (`watchman/website/docs/config.md:65-69`), and can refuse listed file system types (`:138-148`).
- **VS Code** logs the rescan notice and does nothing more (READ VS Code `parcelWatcher.ts:624-628`); parcel on Linux skips `IN_Q_OVERFLOW` with a `continue` (READ parcel `src/linux/InotifyBackend.cc:120-123`). parcel does build its watch tree without ignored paths (`:66-78`). VS Code caps its buffer at 30,000 changes (`parcelWatcher.ts:209-214`).
- **git's daemon** shuts its Linux listener down on overflow or unmount (READ `git/compat/fsmonitor/fsm-listen-linux.c:347-350`). On macOS and Windows it makes a new token, which tells every client that the history has a gap (`git/builtin/fsmonitor--daemon.c:349-367`). It refuses a repository on a network mount by default (`git/Documentation/git-fsmonitor--daemon.adoc:73-77`).

The tools built for correctness, watchman, git and watchdog, answer loss with a whole rescan. Two, watchfiles and parcel on Linux, hide it.

## 3. What a save looks like to a watcher

EXECUTED `3_saves.out`, 17 cases, each seen by raw inotify, watchfiles and watchdog.

| Act | Raw inotify | watchfiles batch |
|---|---|---|
| write in place (`>`, nano 7.2) | `MODIFY` once or twice, `CLOSE_WRITE` | modified `a.txt` |
| temporary file, then rename (`sed -i`) | 5 or 6 events, ending `MOVED_FROM` tmp, `MOVED_TO a.txt` | added tmp, added `a.txt`, deleted tmp |
| delete, then create | `DELETE`, `CREATE`, `MODIFY`, `CLOSE_WRITE` | added `a.txt`, deleted `a.txt` |
| vim 9.1, default save | 25 events: swap files, a probe file `4913`, `a.txt` moved to `a.txt~`, `a.txt` created, `a.txt~` deleted | 10 changes, with `a.txt` both added and deleted |
| `touch`, `chmod` | `ATTRIB` | modified `a.txt` |
| `mv notes renamed`, 3 files inside | 3 events, none for a file | added `/renamed`, deleted `/notes` |
| `mkdir -p x/y/z` and a file, at once | raw reader: `CREATE /x` only | added `/x`, added `/x/y/z/deep.txt` |
| `rm -rf notes` | a `DELETE` per file, then the directory | 4 deleted |

- **The kinds in a batch cannot be acted on.** One save reads as "added and deleted" for one path, in a set with no order. Only a stat of the path says which is true.
- **A change of metadata reads as "modified".** `touch` and `chmod` changed no byte.
- **A renamed directory names two paths and no child.** watchdog made up the three child moves; watchfiles and the raw reader did not.
- **A save leaves names that are not the file.** Swap files, backups ending `~`, and temporary names appear and vanish inside one batch.
- vim's stock `backupskip` covers `/tmp`, where the scratch folder lies, so the probe ran vim with `backupskip` emptied; with it set, vim wrote in place.

## 4. Bursts

EXECUTED `4_bursts.out`. "Missed" is a path that was changed and never reported.

| Burst | Raw events | watchfiles | watchdog |
|---|---|---|---|
| 10,000 files into one directory | 30,000 | 2 batches of 4,207 and 5,793; 0 missed | 60,000 events; 0 missed |
| 10,000 files into 1,000 new directories | the raw reader missed 891 | 4 batches; 557 files missed; no error | 0 missed |
| the same, five more times | | 561, 611, 573, 482, 403 missed; every directory reported | 0 each time |
| `tar` unpacking 1,000 directories, 10,000 files | | 649 missed | 0 missed |
| `git checkout` changing 3,000 files | 12,014; per file `DELETE`, `CREATE`, `MODIFY`, `CLOSE_WRITE` | 1 batch of 6,007; 3,000 paths both added and deleted | 43,269 events |
| `rm -rf` of 1,000 directories, 10,000 files | 13,003 | 1 batch of 11,001 | |
| 4 processes writing 200,000 files | overflow 9 times | 3 batches, the largest 91,464; 38,500 missed; no error | 11 lost notices; 184,778 missed |

- **A burst into new directories loses files with no overflow.** watchfiles named every new directory and missed 4% to 6% of the files. A directory that is new must be handed on as a subtree, not as a path.
- **A flood loses tens of thousands of paths**, and only a source that passes the lost notice on can know.
- **Batch sizes are whatever the gather window held**, from 1 to 91,464. The watcher must cut them itself.

## 5. The three options, costed

**(a) watchfiles in the core install.** EXECUTED `2_weight.out`: one abi3 wheel per platform covers CPython 3.10 and later, 291 to 458 KB for each of vfs's five platforms, and 1.25 MB installed. Its one dependency is anyio, which the MCP SDK already brings ([study 02](02-the-python-sdk.md), finding 10). It is tested on Linux, macOS and Windows (READ `watchfiles/.github/workflows/ci.yml:24-34`). vfs's matrix is CPython 3.11 to 3.14 on five platforms (`pyproject.toml:19`, `.github/workflows/publish.yml:27-31`), so nothing is left uncovered. The costs: lost events are hidden (2), it is pinned to notify 8.2.1 and so has no Windows rescan (2), files in new directories are missed (4), and its worker thread woke 102 times in 5 idle seconds where notify's own thread woke 0 times (EXECUTED `6_life.out`).

**(b) The notify crate in `crates/vfs-core`.** EXECUTED `notify_probe_build.out`: notify 8.2.1 compiled 10 crates on Linux in 10.8 s, and the lock file for all platforms gained 18 packages, 6 of which vfs's lock file already holds; the stripped probe was 550 KB with the Rust standard library. The seam needs four things. A `#[pyclass]` that owns the watcher and a bounded set of pending paths, as `python.rs:81` and `:136` own state today. One call that blocks until a batch is ready or a timeout passes, inside `py.detach`, as `python.rs:117-120` pulls `next_batch` today. Bytes and ints across the line, which a list of paths and one flag are (`python.rs:1-6`). A protocol bump from 19 (`python.rs:35`, `src/vfs/native.py:35`). notify's own thread fills the set; one Python thread sits in the blocking call and wakes the loop with `loop.call_soon_threadsafe`, as `src/vfs/kernel_store/behind.py:407-417` does. The crate already keeps one long-lived thread (`crates/vfs-core/src/shell_binding.rs:330-352`). INFERRED. The cost: vfs's tests run on Ubuntu alone (`.github/workflows/test.yml:32`, `:59`), so the macOS and Windows sources would ship untested unless a leg is added.

**(c) A polling pass.** EXECUTED `5_poll_cost.out`: one Python pass over 100,000 files in 11,111 directories made 100,012 `lstat` and 22,244 `getdents64` calls, and five warm passes took 393 to 545 ms. A directory's own modification time moved for an add, a delete and a rename, and did not move for an edit in place, so no directory can be skipped. At 100,000 files a pass every 5 s is about a tenth of a core. At 10,000,000 files a pass is 40 to 55 s by the same rate (INFERRED), and AGENTS.md allows a whole-corpus operation once a day, never per call. watchfiles told to poll used 53% of a core with nothing changing. Polling alone fits a small folder and fails the reference deployment. It is still required as the fallback (6).

**How the two AGENTS.md rules bear.** The rule against a middle tier names numeric libraries, and says framework dependencies are a separate decision, so its letter does not forbid (a). Its reason does apply: watchfiles is "a compiled wheel with all of the portability cost of our own Rust and none of the control", wrapping a crate vfs can link itself. "Performance work goes in our own Rust crate" points at (b) for the part that runs per event: gathering, and leaving out `.vfs`. INFERRED.

## 6. What every design must handle

- **Lost events.** They happen on every system (1). The answer in every careful tool is a whole pass (2). The watcher needs the lost flag, and a timer for sources that hide it.
- **A burst.** One call to the pass takes at most the 10,000 files AGENTS.md states as the batch contract. Past a bound on pending paths, one whole pass is cheaper than the list. INFERRED from 4.
- **A file still being written.** EXECUTED `8_lag.out`: a file written in 10 pieces over 3 s reached watchfiles as 10 batches, all before the writer closed it. `CLOSE_WRITE` exists on Linux only. So a path waits until it has been quiet, and the pass re-reads a file whose stat moved while it was read.
- **The ignored set.** Events under `.vfs` and `.git` are dropped before any work: 100 SQLite commits gave 162 events in WAL mode and 825 in rollback-journal mode, all under `.vfs` (EXECUTED `7_self_write.out`). `.vfs/config.toml` is the exception, handed to spec 7. A change to a `.gitignore` is itself an event (EXECUTED `6_life.out`), and it changes what is left out below it, so that directory is handed on as a subtree. The tree holds no `.gitignore` reader yet; `src/vfs/pattern_matching/glob.py:786-790` holds one anchoring rule. One "is this path left out" test must serve spec 4's pass and the watcher.
- **vfs's own write.** No event names its writer (READ `inotify.7:676-680`). EXECUTED `7_self_write.out`: the inode, size and `mtime` taken by `fstat` on the temporary file equal the target's after the rename, and a later foreign edit moved at least one of them in 2,000 of 2,000 tries on this file system. A temporary file beside the target gave 5 events outside `.vfs`; one under `.vfs/tmp` gave 1. [Study 10](10-writing-a-change-to-a-database-and-to-a-file.md), finding 5, has the record and the file systems where the stat fails; the row's `content_hash` (`src/vfs/models/rows.py:425`) is the rule.
- **The root deleted or unmounted.** EXECUTED `6_life.out`: watchfiles reported the deletes, kept running, raised nothing, and saw nothing after the root was made again; watchdog's emitter thread died while its observer stayed alive. A missing root must never be read as "every file deleted".
- **Life beside the event loop.** EXECUTED `6_life.out`: `awatch` ran on 2 more threads, ended 21 to 48 ms after its stop event was set, ended on cancellation at once, and left 0 watches.
- **A place where events do not arrive.** A network mount, a folder shared into a virtual machine, WSL's Windows drives (READ `notify/notify/src/lib.rs:37-54`). The type in `/proc/self/mountinfo` tells some of these apart and not all. INFERRED. watchman and git refuse such places; vfs must serve them, so it polls.

## 7. What "within moments" can mean

EXECUTED `8_lag.out`, 20 writes each.

| From `write()` to | Minimum | Median | Maximum |
|---|---|---|---|
| raw inotify read | 0.1 ms | 0.2 ms | 0.9 ms |
| watchdog handler | 0.5 ms | 1.5 ms | 7.6 ms |
| watchfiles batch, defaults | 51.5 ms | 77.1 ms | 100.7 ms |
| watchfiles batch, step 200 ms | 200.7 ms | 300.1 ms | 394.7 ms |

The kernel adds under a millisecond. The lag is the gather window, one to two steps. Under a steady stream of a new file every 20 ms, watchfiles cut batches 1,655 and 1,661 ms apart: its cap. So "moments" is the quiet time plus the pass for one path on a local disk, the cap plus the batch for a burst, and the polling interval where no event arrives.

## What this means for spec 5

1. **Make the watcher's product a hint.** A batch is a set of paths, a set of subtrees and a lost flag. Kinds are not carried (3, 4). Spec 4's pass must therefore take paths, take subtrees, run whole, and refuse to run on a missing root (6).
2. **Put three sources behind one seam:** operating-system events, a timer, and injected batches for tests. The gathering logic sits above the seam and is the same for all three (5).
3. **Build the event source on notify 9.0 or later in `crates/vfs-core`**, option (b). It passes the lost flag on every system, drops `.vfs` and `.git` before Python wakes, and adds no distribution (2, 5, 6). If a first cut ships on watchfiles instead, it ships with recommendation 5's timer, because its loss is silent. Which one is a choice to confirm.
4. **Start from these figures.** A path is handed on after 100 ms with no event naming it: above parcel's 50 ms and VS Code's 75 ms, under watchman's users' need for 20 ms (2, 7). A path that keeps changing is handed on after 2 s anyway. A call to the pass carries at most 10,000 paths. Above 100,000 pending paths the set is dropped for one whole pass (4, 6). All four are INFERRED starting points.
5. **Make the whole pass the fallback, in five places:** at start, after the watches are placed; on a lost flag; when a watch cannot be placed; on a timer where the file system sends no events or the option says to poll; and on a slow timer everywhere. Scale each interval to the length of the last pass, for example ten times it and at least 2 s when polling, so that the pass stays near a tenth of a core (1, 5, 6).
6. **Hand a directory on as a subtree** when it is added, moved, renamed or holds a changed `.gitignore` (1, 3, 4, 6).
7. **Watch the root's identity.** Compare its device and inode before each pass. When it is gone, stop the passes, delete nothing, try again, and run a whole pass when it returns (1, 6).
8. **Fix the seams to specs 6 and 7.** Spec 6 writes the record of finding 6 before or with the rename, and may stage under `.vfs/tmp` to leave one event, not five. A change to `.vfs/config.toml` goes to spec 7 and to no pass.
9. **Pin the gathering logic with injected events and an injected clock, by counting calls to the pass.** 10,000 injected paths make one call; 25,000 make three. One path injected 1,000 times makes one call. An event under `.vfs` makes none. A lost flag makes exactly one whole pass and empties the pending set. A new directory makes one subtree call. A missing root makes no call and no delete. A stop closes the source once and leaves no thread or task. One smoke test per real source writes a file and waits for the row under the test's own timeout, and asserts no elapsed time.
10. **Three accepted sentences need a qualifier.** `documentation/reference/mcp-server.md:89` and `documentation/tutorials/serve-a-folder-over-mcp.md:149` say "within moments"; that holds on a local disk, and elsewhere the folder is checked on a timer (6, 7). `mcp-server.md:146` says a saved config change "applies to the next call"; a call inside the gather window sees the old settings, so "applies within moments" can be built (7).

## Not read or not checked

- macOS and Windows: nothing was executed. Apple's FSEvents documentation was not read; FSEvents is known here through notify, watchman and git.
- notify 9.0 was read and not built; the probes ran 8.2.1. The Rust version in vfs's wheel build containers was not compared with notify 9's floor of 1.91. The size notify adds to a release wheel was not measured.
- chokidar and the notify debouncers' code past their defaults were not read. git's listeners were read at the cited lines only.
- A real NFS, SMB, 9p, virtiofs, Docker Desktop or WSL mount was not probed. The mount types that send no events are from documentation.
- A cold-cache walk, a walk in Rust, and any tree above 100,000 files were not measured; the 10,000,000-file figures are linear estimates.
- Symlinks, hard links, case-insensitive file systems and Unicode normalisation of names were not probed.
- Python other than 3.13, PyPy and the free-threaded build were not run.
- The 100 ms, 2 s, 100,000 and interval figures are untested as a whole design.

## One line

Treat every event as a hint that a path or a subtree may have changed, let spec 4's pass decide by reading the disk, run a whole pass whenever events were lost or cannot arrive, and build the event source on notify inside vfs's own crate so that the lost notice is seen.
