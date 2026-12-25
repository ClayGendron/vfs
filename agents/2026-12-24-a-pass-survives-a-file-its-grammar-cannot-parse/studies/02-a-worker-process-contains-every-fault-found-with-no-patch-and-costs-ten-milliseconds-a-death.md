# A worker process contains every grammar fault found, with no patch to tree-sitter, and a death costs about ten milliseconds

Study 02, on `dev` at `58652417`. The worker was built in a copy of the crates and nothing under `src/`, `tests/` or `crates/` was edited. The sources, the scripts and the command behind each figure are in `spikes/04/`. Marks: READ is a source line, EXECUTED is a script's output, INFERRED is neither. Every time is indicative, taken on a shared four-core Linux machine; the counts are exact. **Everything EXECUTED here ran on Linux. Nothing was run on macOS or Windows**, and section 9 names the test that would settle each difference.

## The answer

- **A worker process is enough, and no tree-sitter patch is needed to protect the host.** Forty-five hostile bodies went through one worker, one at a time. The host survived all of them, each fault was given to the body that caused it, and the ordinary body sent next always gave its usual rows (EXECUTED).
- **The worker is the same Python, started on the extension alone.** It imports `_native` and never `vfs`. It starts in about 10 ms; a child that imports `vfs.native` takes about 600 ms (EXECUTED).
- **One body travels in each round trip.** The culprit is then the body in flight, with nothing to search for and nothing to send again. An empty round trip costs about 60 µs (EXECUTED).
- **Three bounds stand behind the process**: a cap on the parser's heap, a count of the lexer's reads, and a deadline the host keeps. A stack overflow or an abort is bounded by the death itself.
- **Ordinary files are cut exactly as today.** 40,104 files, and 1,225 YAML files beside them, gave equal rows and no fault (EXECUTED).
- **One thing outside the worker must change with it.** On SQLite the pass splits text while it holds the database's one writer lock. A write begun during a 9.5 s split waited 9.7 s (EXECUTED). A worker does not mend that, and a deadline of seconds does not either. The split has to leave the writer's transaction.

## Sources

| Source | Commit | Licence | Read for |
|---|---|---|---|
| rust-analyzer | `ccf1f42`, 2026-12-24 | MIT or Apache-2.0 | the procedural-macro server |
| CPython | `38983f7`, 2026-12-24 | PSF | `subprocess`, `multiprocessing`, event loops, launchers |
| loky | `d749ac8`, 2026-10-27 | BSD-3-Clause | a reusable process pool |
| pytest-xdist | `a0764f3`, 2026-12-23 | MIT | crash naming and restarts |
| execnet | `0bdcb28`, 2026-12-02 | MIT | pipes to a child interpreter |
| Sourcegraph's public snapshot | `c864f15`, 2024-08-22 | Apache-2.0; the highlighter MIT | the syntax highlighter's workers |
| Zed | `51241d4`, 2026-12-24 | GPL and Apache-2.0 by part | grammars loaded as WebAssembly |
| tree-sitter | `d97971e`, 2026-08-23 | MIT | the allocator hook and the WebAssembly build |

They were read and never copied. The wrapper Sourcegraph's highlighter runs under, `http-server-stabilizer`, could not be cloned and was not read.

## 1. Where text is parsed

| Parse | Reached from | Runs in |
|---|---|---|
| `chunk.rs:122`, one a body | `native.chunk_spans`, from `split_code_batch` (`models/chunking.py:285-318`) | the chunk step of a refresh or a rebuild |
| the same, one a code cell | `split_notebook` (`models/chunking.py:378`) | the same |
| `links.rs:120` and `:153`, one for the blocks and one for each inline node | `native.markdown_refs`, from `extract_links` (`models/links.py:72-78`) | the same |
| `imports.rs:90` | `native.python_imports` | nothing in `src/vfs` calls it |

All READ. Every parse in use is reached from `_assess_and_split`, on the offload pool (`indexing.py:361`, `:766`, `:780`). No read and no write call parses. All three functions must move, the unused one too, or the first caller of it brings the fault back into the host.

**The split holds the writer lock on SQLite.** The slice runs inside `execute_leased`, whose transaction begins with `BEGIN IMMEDIATE` on SQLite (READ, `dialects.py:643-655`, `core.py:123-124`). The rows are read, the text is split, and the flags are written, all inside it. With one stalling Lua file in a rebuild, a write to another path waited 9.7 s for a 9.5 s split; an earlier run gave 13.5 s for 13.4 s (EXECUTED, `writer.py`). That is so today with no worker. On Postgres the slice takes no row lock before the flips (READ), so other callers do not wait.

The ruling that a write waits at most half a second is therefore broken now, and any deadline over half a second keeps it broken. The evidence supports three steps: read the slice, split it with no transaction open, then write in the leased transaction. The flips already apply only where the version is unchanged and the row is live (READ, `indexing.py:915-936`), so a file changed in between stays pending. Whether the inserted chunk rows need a guard of their own was not studied.

## 2. What the worker is

| Form | Start, median of 21 | Size | What it asks of a release |
|---|---|---|---|
| Python with `-I -S`, importing `_native` alone | 10 ms, of which the bare interpreter is 6 to 8 | nothing added | nothing |
| Python importing `vfs.native` | 575 to 673 ms | nothing added | nothing |
| a native program beside the extension | 1.5 ms | 78 MB, 7.5 MB compressed | a second artifact a platform, its executable bit, signing on macOS |

EXECUTED, `costs.py`. The extension itself is 97 MB, 13.8 MB compressed, so size does not rule the native program out of a 50 MB wheel. Packaging does: maturin's guide says that shipping a binary and a library doubles the wheel, and advises calling into the library from Python instead (READ, `guide/src/bindings.md`). The 8 ms it saves is paid only at a start.

The child is `python -I -S -c <a few lines> <directory of the extension> <limits>`. `-I` ignores the environment and the current directory, and `-S` skips site packages, so no code of the host application runs in it. Its first frame is the extension's protocol number, and the host refuses a worker that answers another.

**The host's own program must never be started.** `sys.executable` is not always a Python. In an application that embeds Python it can be the application, and in a frozen one it is. Starting it would run the application again. The rule in the spike: refuse where `sys.frozen` is set; take `sys.executable` only if it is named like a Python; else look for one under `sys.exec_prefix`; on Windows take `sys._base_executable`, since a virtual environment's `python.exe` is a launcher that starts a second process. Where none is found, nothing is started (EXECUTED on Linux with the names replaced, `faults.py`).

**Why not `multiprocessing` or `ProcessPoolExecutor`.** One dead worker breaks the whole executor and fails everything pending (READ, `Lib/concurrent/futures/process.py:622`), so the culprit is lost. Its spawn start imports the host's main module, which fails without a `__main__` guard (READ, `Lib/multiprocessing/spawn.py:138-157`), and a library cannot ask that of its host. It also allows at most 61 workers on Windows (READ, `process.py:127`).

## 3. How the two sides talk

Frames on the child's stdin and stdout: a length of four bytes, then that many bytes. A request is an operation, the chunk size, the grammar's name and the body. An answer is a status and rows.

- **No deadlock.** The host sends one body and reads one answer. The worker always has a thread reading stdin while another parses.
- **Any event loop.** The host uses `subprocess.Popen` and blocking pipes on its own threads. asyncio's subprocess calls are not used, because the selector loop on Windows supports none (READ, `Doc/library/asyncio-platforms.rst`). The pool was run beneath a `SelectorEventLoop` (EXECUTED, on Linux).
- **The worker ends with its host.** Its reading thread sees the end of stdin and exits, even in the middle of a parse. A host was killed during a stall while a child it had forked lived on, and the worker still ended (EXECUTED). Linux's parent-death signal was rejected: it fires when the starting thread ends, not the process.
- **A forked child lets go.** A fork hook closes the copies of the pipes. Without the hook the test above never ends (EXECUTED, `mutants.py`). A fork made by C code runs no hook, so there a worker outlives its host until that child ends (INFERRED).
- **A write to a dead worker is an error, not a signal.** An application that embeds Python may leave SIGPIPE at its default, which ends the process. The lane's thread blocks that signal. Without the mask the host died of it (EXECUTED, status -13).
- **A signal to the whole group ends no worker.** Ctrl-C reaches every process of a terminal, so the worker ignores SIGINT, SIGTERM and SIGHUP (EXECUTED).
- **An answer is not believed.** A damaged worker can write anything. The host checks that the spans follow one another inside the body, and takes the fallback if they do not (EXECUTED with a stand-in that lies).
- **Nothing goes to the host's stderr**, core files are turned off, and the child's current directory is the extension's own, so no directory of the caller is held open.

## 4. Finding the culprit

A lane is one worker and the thread that drives it. With one body a round trip the culprit is the body in flight. For `n` bodies, `h` of which end their worker, and `w` lanes:

- round trips are exactly `n`;
- bytes sent are exactly the sum of the frames;
- starts are at least `h` and at most `min(w, n) + h`; with one lane that ends on an ordinary body they are exactly `1 + h`.

`faults.py` asserts each. With 4 lanes and 32 hostile bodies among 256, the 32 were named and round trips were 256 (EXECUTED).

The other form sends a slice in one trip and, after a death, sends each of its bodies again alone. At 1,050,000 changed files a day there are about 4,100 slices of 256. At one hostile file in a thousand:

| Form | Round trips a day | Deaths a day | Extra work |
|---|---|---|---|
| one body a trip | 1,050,000 | 1,050 | 65 s of round trips |
| a slice a trip, then one by one | 4,100, and about 237,000 again | about 2,000 | 927 slices, 22.6%, are parsed again |

INFERRED from the measured costs. The batch saves about a minute a day and needs a second protocol for the search. It is not worth it.

**One risk is accepted.** A worker ended from outside, by the kernel for memory for example, blames the body in flight. That file is cut plainly until its text changes. The chunks are correct and complete, only less well placed.

## 5. The bounds

| Bound | Value in the spike | What it does | Kept by |
|---|---|---|---|
| Live heap of the parser | 256 MB | the worker exits with status 77 | a count in tree-sitter's public allocator hook |
| Lexer reads | 524,288 blocks of 1 KB | the parse stops and the worker lives | the public read and progress callbacks |
| Deadline | 10 s | the host ends the worker | the host's clock, injected in tests |
| Stack of the parsing thread | 8 MiB | an overflow ends the worker | the size given to the thread |

**The heap cap earns its place.** `a<` as Java, 32 KB, passes 256 MB in 0.2 s. Without the cap that body takes 2.3 GB (study 01). Ordinary files reached 141 MB at most (study 01), and none met the cap here.

**The read count is worth having and is not needed for safety.** The same census of 57 grammars and 11 shapes, at 256 KB, on 3 lanes with a 30 s deadline:

| | Plain by deadline | Plain by reads | Worker starts | Elapsed |
|---|---|---|---|---|
| with the count | 2 | 35 | 15 | 133 s |
| without it | 33 | 0 | 44 | 425 s |

EXECUTED, `census.py`. The larger reason is that a count gives a file the same answer on every machine, and a clock does not. One number serves every grammar, so study 01's table of limits for each grammar is not needed. Its counts of scanner bytes and error steps were left out, and the deadline takes those cases.

**The deadline is the only bound on what no callback sees**: a scanner that loops, and memory a scanner takes for itself. The slowest of 41,329 ordinary files took 2.5 s, a 72 KB Julia file (EXECUTED). Ten seconds is four times that. A machine under heavy load could still cut a slow ordinary file plainly. A test needs no waiting: a clock that jumps ends a stand-in that never answers, and a clock that stands ends nothing (EXECUTED).

**The stack is part of the design.** Five scanners recurse once for each level of nesting, inside one call, where no count is taken (`spikes/03/`). The parse therefore runs on a thread whose stack is stated, and never on the process's main thread, whose size differs by platform. At 8 MiB the scanner bodies of 60 KB to 2 MB that overflowed 2 MiB parse, or stop by the read count. Four of those scanners still overflow 8 MiB when their body is filled to 2 MB, and the worker dies as intended (EXECUTED). A larger stack only moves the size at which a body dies.

**What stays unbounded**: a scanner's own memory until the deadline; and the machine's memory in all, which is at most lanes times the heap cap, about 1 GB on four lanes. A host with 64 cores should not start 64 workers, so the number of lanes needs a ceiling. Four were enough here and more were not measured.

**How long one slice can take** is about `n × deadline ÷ lanes`. The smallest body that met the deadline was 16 KB, so a slice of 1 MiB holds about 64, which is 160 s on four lanes (INFERRED). The lease lasts 300 s and is renewed every 60 s (READ, `maintenance.py:100-101`).

## 6. When workers live

- **Start**: when the first body needs one. A corpus with no grammar to parse starts none.
- **End**: with the pass that used them. The pass owns the pool as it owns its lease. Ending matters: a worker that had parsed 40 MB of ordinary files kept 172 MB of its own (EXECUTED).
- **What storage owns**: no timer, no idle process and no exit hook. A worker exists only while a call that a caller made is running. That is the line between a resource and background work.
- **A host that never closes** leaves nothing behind, since no worker outlives a pass. A host that dies closes the pipes.
- **No worker can be started**: every body takes the plain splitter, links take none, and one WARNING is logged. The generic dialect's one WARNING is the precedent. A start that fails for want of processes, memory or file handles is different. It is for now and not for ever, so the slice should fail and be tried again rather than be cut plainly.
- **The stamp**: `CHUNK_GENERATION` need not rise, because ordinary files are cut the same. A host that can start no worker is the one hard case. If it writes the ordinary stamp, a later host that can never repairs its chunks. If the generation itself differed by host, two hosts would cut each other's files again without end. A stamp that a capable host reads as stale and an incapable host reads as current goes one way only (INFERRED; not built). `chunk_generation()` is also hashed into the index options, so it must stay the same on every host (READ).

## 7. What it costs

EXECUTED, `costs.py`, two runs.

| Work | In process, all cores | 1 worker | 4 workers | Round trips | Bytes out, in |
|---|---|---|---|---|---|
| 5,120 bodies of 4 KB, 20 slices | 0.94 and 1.15 s | 4.23 and 4.62 s | 1.21 and 1.34 s | 5,120 | 19.5 MB, 0.3 MB |
| 1,749 ordinary files, 40 slices of 1 MB | 3.60 and 4.45 s | 7.91 and 8.89 s | 3.97 and 4.48 s | 1,749 | 37.4 MB, 0.4 MB |

So a 256-body slice takes about 65 ms on four workers against about 52 ms in process. The whole ordinary corpus, 965 MB, took 60.9 s against 59.1 s.

| Event | Cost |
|---|---|
| Start to the first frame | about 10 ms |
| A death and the restart after it | 9 to 11 ms |
| An empty round trip | 57 to 62 µs |
| Idle worker, nothing parsed | 14 MB resident, 3 MB its own |
| Idle worker, 57 grammars used | 44 MB resident, 3 MB its own; the rest is the extension's file, shared |
| Idle worker after 40 MB of ordinary files | 258 MB resident, 172 MB its own |

Against the reference deployment (INFERRED from these):

| Multiplier | Cost |
|---|---|
| a read or a write call | none: neither parses |
| 1,050,000 changed files a day | about 65 s of round trips, spread over the lanes |
| 1,050 deaths a day | about 11 s of restarts |
| the same 1,050, all stalls to the deadline | 2.9 hours of lane time, 44 minutes on four lanes |
| 96 partial passes a day, four starts each | about 4 s |
| a 10,000-file batch | under 1 s of round trips |
| 10,000,000 files parsed again after a generation is raised | about 6 minutes more on four lanes |

A Markdown file makes two trips, one for its chunks and one for its links; the table counts one.

## 8. The hostile set

`hostile_set.py`, one lane, each body followed by an ordinary one, the worker under a 4 GB address limit. The bodies are those of study 01, the spec review and `spikes/03/`.

| Outcome | Bodies | Which |
|---|---|---|
| died, abort | 6 | YAML at 254 and 1,100 levels; Python's 511 blocks, for chunks and for imports; two Ruby heredocs |
| died, stack overflow | 8 | `{a:` at 400 KB as JavaScript, TypeScript and TSX; the scanners of OCaml, Elm, Perl (two) and Svelte at 2 MB |
| ended by the heap cap | 11 | `a<` as Java (two), C#, Groovy, Kotlin and Swift; `<div>` as Swift; `(` as Elm; Go, Java and Zig brackets at 400 KB |
| ended by the deadline | 5 | reStructuredText (two), Rust, Elm, XML |
| stopped by the read count | 2 | prose as Lua; Svelte's scanner at 300 KB |
| parsed | 13 | the smaller sizes, HTML's `<div>`, F#'s scanner, the one-letter paragraphs |

EXECUTED: 45 bodies, 91 round trips, 30 workers ended, 31 started. That is `1 + h` exactly.

**The census at the chosen limits**, 627 bodies a size:

| Size | Parsed | Reads | Heap | Deadline | Died |
|---|---|---|---|---|---|
| 2 KB | 626 | 0 | 0 | 0 | 1 |
| 32 KB | 608 | 14 | 3 | 1 | 1 |
| 256 KB | 577 | 35 | 12 | 2 | 1 |
| 2 MB | 297 | 41 | 271 | 17 | 1 |

At 2 MB the heap cap is the common end. These are hostile shapes; the ordinary corpus holds files up to 2 MB and lost none.

**Through vfs itself.** With the two parse functions replaced at run time, a rebuild over nine files, seven of them hostile, succeeded. A search for a word at the end of each file found all nine (EXECUTED, `whole_pass.py`).

## 9. What differs by platform

The code is the same on all three: pipes, a stated stack, a heap count, a deadline and a kill. No mechanism belongs to one platform alone. The `engines (macos-latest)` and `engines (windows-latest)` jobs already build the extension and run chosen test files (READ, `.github/workflows/test.yml:130-177`). They need one more step that runs the worker's tests with `-n 0 --timeout-method=thread`.

| Difference | macOS | Windows | The test that proves it |
|---|---|---|---|
| How a death looks | a signal, as on Linux | an exit code, and no signal | an abort and an overflow each give `died`; the host reads the end of the pipe and never the status |
| The heap exit | 77 | 77 | a Java body gives `memory` |
| Stack overflow | a thread's default stack is smaller than the main one, so the size is stated | the same, and a guard page raises an exception code | OCaml's 60 KB body parses and its 2 MB body dies |
| Ending a stalled worker | SIGKILL | `TerminateProcess` | a stand-in that never answers, with an injected clock |
| Host dies | end of stdin | end of stdin; no parent signal exists | a host killed in the middle of a stall; the worker is gone |
| Crash dialog or report | the system may write a crash report for each death | a dialog could hold the process open; the child turns it off with `SetErrorMode` | the abort case ends inside the job's deadline |
| Which Python | a framework build's Python | the launcher in a virtual environment | the pool starts under `uv run` and its child is the direct child |
| Console window | none | `CREATE_NO_WINDOW` | not seen by a test |
| Event loop | any | the selector loop has no subprocess | the pool beneath a `SelectorEventLoop` |
| fork | exists, with the hook | does not exist | the fork test is skipped on Windows |
| SIGPIPE | as on Linux | does not exist; the write fails | a write to a worker that was ended |
| Current directory | no effect | a directory in use cannot be deleted | a temporary directory is removed while a worker runs |

Every macOS and Windows entry is INFERRED from CPython's and Rust's sources and documents. The `SetErrorMode` line in particular has never run.

## 10. The other design: the parser as WebAssembly

The whole parser, core and grammars, could be compiled to WebAssembly and run in the runtime vfs already embeds for its shell. It was read about and not built.

**On containment it is as good or better.** An abort, an overflow and a write outside memory become a trap, an error the host catches. Fuel, the runtime's count of instructions, bounds a parse by a number that is the same everywhere (READ, `wasmtime` 51.0.1, `src/config.rs:629-650`). There is no process, so frozen hosts and sandboxes work as well.

**On cost nothing is known, and three facts warn.**

- The first start of the shell's module, 2 MB, took 1.5 to 2.8 s here, and later ones 1 to 3 ms (EXECUTED, `shell_compile.py`). The grammars carry about 76 MB of tables and 4 MB of code (EXECUTED, `size` on the native program).
- Those tables are the module's memory. Sharing them between instances works fully on Linux, only for a precompiled file on macOS, and never on Windows, where they are copied for each instance (READ, `src/config.rs:2336-2348`).
- tree-sitter's own documentation calls its WebAssembly build considerably slower under Node.js (READ, `lib/binding_web/README.md:196`). Only 9 of the 56 grammar crates have a build script that knows the target (READ).

A spike would have to show equal cuts on the 41,329 files, the speed on them, the first start or the size of a precompiled module against the 50 MB wheel, the memory of an instance on Windows, and the hostile set trapped. The evidence is not strong enough to displace the worker. The seam would be the same, so the worker does not close the door.

## 11. How others do it

| Project | Mechanism | After a death | Limits | Windows |
|---|---|---|---|---|
| rust-analyzer | a helper program, pipes, a version check at the start, one request at a time in each process, a small pool (READ, `proc-macro-api/src/process.rs`, `pool.rs:33-52`) | remembered as exited and not started again | none on time or memory | the same code |
| pytest-xdist on execnet | a Python child on pipes, given its first line as an argument (READ, `gateway_io.py:34-51`) | the test in flight is named and the worker replaced, up to 4 times the number of workers (READ, `dsession.py:257-291`, `:616-633`) | that count | the same code |
| loky | an executor of its own | the executor breaks; the next call makes a new one | an idle worker ends, by default after 10 s | supported |
| Sourcegraph's highlighter | four worker processes, said to be more resilient to bad pairs of grammar and file (READ, `BUILD.bazel:140-144`) | not read | not read | not read |
| Zed | extension grammars as WebAssembly; the core stays in the host (READ, `language/src/language.rs:105-172`) | no process | not read | the same code |

The worker here is pytest-xdist's crash naming on rust-analyzer's protocol. A ceiling on restarts is not copied: each body is sent once, so deaths are at most the number of bodies.

## What this says for the design

1. **Parse sites**: all three functions move; none is on a read or a write call. The split must leave SQLite's writer transaction.
2. **The worker**: the same Python on the extension alone, never the host's own program.
3. **Transport**: frames on stdin and stdout, from the pool's own threads.
4. **Culprit**: one body a round trip; the formulas of section 4 are the tests.
5. **Bounds**: the heap cap and the deadline are needed, the read count is worth keeping, and the stack is stated at 8 MiB.
6. **Lifecycle**: a pool lives for a pass, with a ceiling on its lanes. No worker means plain chunks, one WARNING and a stamp that a capable host can see.
7. **Cost**: about a minute of round trips a day at the reference deployment, and about 10 ms a death.
8. **Hostile set**: every body contained, with starts equal to the formula.
9. **YAML**: the abort no longer decides it, since a YAML body that aborts costs one restart and gets plain chunks. The quality evidence still leans to the plain splitter: 13.3% of the grammar's cuts fall inside a line, against 0.3% (study 01). Leaving the registry raises `CHUNK_GENERATION` to 3; staying leaves it at 2. The two changes are separate, and the worker does not need YAML to go.
10. **WebAssembly**: a possible successor behind the same seam, not a reason to wait.
11. **Prior art**: the mechanism is ordinary; the bounds on time and memory are stricter than any project read.
12. **Platforms**: one mechanism, and one CI step on two jobs that exist.

**No tree-sitter patch is needed.** The upstream faults are still worth reporting, since each one costs a file its structure.

## Not checked

- macOS and Windows, in every respect. The spike built and ran on Linux alone, and its tests read `/proc`, so those cases need another way to ask whether a process is gone.
- The split outside the writer transaction. It is a direction and was not built, and neither was the one-way stamp.
- More than four lanes, and a machine whose cores are busy.
- A frozen application and a real application that embeds Python. The names were replaced in a test instead.
- A sandbox that forbids starting a process. It should take the no-worker path.
- Silent corruption: a scanner that writes outside its buffer and lives. The answer is checked for shape and not for truth, and the same worker takes the next body.
- Security beyond faults. The worker has the host's rights, so it is no defence against a body that takes control of the parser.
- The heap cap at 512 MB over the 2 MB census, and the cost of links on a large corpus.
- The free-threaded build of Python.

## One line

Every parse moves to a Python child that holds only the extension, takes one body at a time and may die; the host names that body, cuts it plainly and starts another in ten milliseconds, and the pass must stop holding SQLite's writer while it waits.
