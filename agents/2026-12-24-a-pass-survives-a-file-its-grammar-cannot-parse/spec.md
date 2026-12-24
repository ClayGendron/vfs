# A pass survives a file its grammar cannot parse

A draft, written on 2026-12-24. It is not reviewed, and nothing is built. It replaces the design that stood in this file until `612a80a7`: limits inside the host process, a patched copy of tree-sitter, a pinned Ruby commit, and YAML split as plain text. That design is superseded because it could only stop the faults already known. While it was under review a 66 KB `.js` file was found that ended the process through every limit, and then five grammars whose scanners overflow the stack inside one call, where no limit is read ([`spikes/03/`](spikes/03/README.md)). The ruling is now a worker process on Linux, macOS and Windows. [The review beside this file](reviews/2026-12-24-spec-review-of-the-superseded-in-process-design.md) reviewed the superseded design and says nothing of this one.

The draft was checked against `612a80a7`, which holds all of `dev` at `58652417`. It serves no roadmap story. It rests on [study 01](studies/01-what-bounds-a-parse-and-what-contains-an-abort.md), what bounds a parse, and on [study 02](studies/02-a-worker-process-contains-every-fault-found-with-no-patch-and-costs-ten-milliseconds-a-death.md), the worker as a spike. A figure marked **follow-up** was measured for this draft, with a script of [`spikes/04/`](spikes/04/README.md). Every figure was measured on Linux; no part of the spike ran on macOS or Windows. Times are indicative, from a shared four-core machine, and counts are exact.

## The outcome wanted

A `refresh` or a `rebuild` finishes whatever files the corpus holds, on Linux, macOS and Windows.

- No file ends, corrupts or exhausts the host process through a grammar. The process that may die is a child that holds nothing.
- A file that ends its worker, takes too much memory or does not finish is split by the plain splitter, and the pass goes on. `grep` and `search` find the file.
- Ordinary files are cut as they are today, and give the same references.
- An operator sees how many parses failed, and sees when no parse was possible at all.

It is seen in counted tests: processes started, bodies sent, faults by kind, and chunks. Never seconds.

## Builds on

- The chunk pass and its splitter, built on `dev`: `src/vfs/models/chunking.py`, `src/vfs/models/chunk.py`, `src/vfs/models/links.py`, and `indexing.py`, `links.py` and `maintenance.py` under `src/vfs/storage/backends/database/`.
- The kernels that parse, built on `dev`: `crates/vfs-core/src/chunk.rs`, `links.rs`, `imports.rs`, and their seam, `src/vfs/native.py`.
- The generation law, built on `dev`: stored chunks carry the generation that made them, and a rebuild splits again what another generation made.
- The offload pool and the deadline, built on `dev`: `src/vfs/offload.py`, `src/vfs/deadline.py`.
- The `engines` jobs on macOS and Windows, built on `dev`: `.github/workflows/test.yml:130`.

It waits for nothing. Three branches in flight touch the same files and raise the kernel's protocol from 25: `perf/arch-3-path-ordered-search` to 26, the pending-file branch, and `claude/search-file-carries-every-ranked-chunk` to 27. Whichever lands second takes the next free number and joins the two changes. No decision here depends on the order.

## Terms

- **Grammar**: a tree-sitter parser for one language, with its **scanner**, the hand-written C part some grammars carry.
- **Plain splitter**: `split_with_line_ranges` (`chunking.py:230`), which cuts on blank lines, lines and spaces and reads no grammar.
- **Host**: the process that imports vfs.
- **Worker**: a child process that holds the native extension, parses one body at a time, and may die.
- **Lane**: one worker's place in the pool, and the host thread that drives it.
- **Pool**: the lanes of one chunk pass.
- **Body**: the text of one entry as one request carries it. A notebook's cells travel together and are one body.
- **Round trip**: one request to a worker and its answer.
- **Fault**: why a body has no rows. There are five kinds, in decision 5.
- **Pass**: one `refresh` or `rebuild`.
- **Able host**: a host that can start a worker.

## What the code does today

- Three functions of the crate parse text a caller wrote: `split_one` (`chunk.rs:122`), the Markdown extractor, once for the blocks and once for each inline node (`links.rs:120`, `:153`), and the Python import reader (`imports.rs:90`). All run in the host, on rayon's threads.
- `native.chunk_spans` and `native.markdown_refs` are reached from `_assess_and_split` alone (`indexing.py:737`), in one hop on the offload pool (`indexing.py:361`). `native.python_imports` has no caller in `src/vfs`. No read and no write call parses.
- A body of at most one chunk, 2,048 bytes, is never parsed for chunks (`chunking.py:301`). A Markdown body of any size is parsed for its links.
- A body the kernel declines falls to the plain splitter (`chunking.py:310`). A parse that ends the process has no fallback.
- A notebook is split a cell at a time, one call to the kernel for each cell (`chunking.py:378`).
- A slice of the pass holds at most 256 entries and 1 MiB of text, or one larger entry (`indexing.py:140`, `:144`). An indexable body is at most 2 MiB (`indexing.py:123`).

## The problem

A 2,200-byte `.yaml` file ends the process with SIGABRT, and so do a 4 KB `.rb` and a 134 KB `.py` file (study 01, section 2). A 400 KB `.js` file and a 2 MB OCaml comment end it by overflowing the stack (study 02, section 8). In a server that embeds vfs, every caller's work ends with it. The next pass meets the same file and ends the same way, so the index never moves past it.

Other bodies do not end the process but hold it. 32 KB named `.java` takes 2.3 GB, and 36 of 1,914 hostile bodies ran for more than 10 seconds (study 01, section 5).

Any caller who may write a file can make one. The multiplier is per changed file, about 1,050,000 a day at the reference deployment.

## The surface, before and after

| | Before | After |
|---|---|---|
| `_native.chunk_spans`, `markdown_refs`, `python_imports` | parse in the host | gone |
| `_native.grammar_worker(stack, heap, reads)` | none | serves parses over the standard streams of a process that never imported vfs; raises `RuntimeError` in one that did |
| `_native.supported_grammars()` | 58 names | the same 58 names; it runs no grammar |
| `_native.PROTOCOL_VERSION`, `EXPECTED_PROTOCOL` | 25 | 26, or the next free number |
| `vfs.native.chunk_spans`, `markdown_refs`, `python_imports` | functions | gone; `structure_grammars` stays |
| `vfs.grammar` | none | `GrammarPool`, with methods `chunk_spans`, `markdown_refs`, `python_imports`, `able`, `stop` and `close`; `Fault`; `NoWorker` |
| `split_code`, `split_code_batch`, `split_notebook`, `Chunk.split`, `Chunk.split_batch`, `extract_links` | as they are | one required keyword more, `grammars: GrammarPool` |
| `CHUNK_GENERATION`, `LINK_GENERATION` | 2, 2 | 2, 2 |
| A stamp on an entry split where no worker could start | none | `rust:2:plain`, `md:2:plain` |
| `Maintenance.errors` | the links record | and at most one record with `data["leg"] == "grammar"` |

No verb, no answer of a verb, no table and no column changes.

## Architecture

The tree holds no architecture page for the kernels, so the diagram lives here. Solid boxes are built and change in place. Dashed boxes are planned by this spec. Dotted boxes leave.

```mermaid
flowchart TD
    pass["_chunk_pass: makes and ends the pool"] --> dirty["chunk_dirty and _assess_and_split"]
    pass --> pool
    dirty --> batch["Chunk.split_batch"]
    dirty --> extract["extract_link_work and extract_links"]
    batch --> code["split_code_batch and split_notebook"]
    code --> pool["vfs.grammar: GrammarPool, at most 4 lanes"]
    extract --> pool
    code -- "a fault" --> plain["split_with_line_ranges: the plain splitter"]
    pool -- "frames on stdin and stdout" --> worker["worker.rs: serve, one body at a time"]
    worker --> bounds["worker.rs: parse, with the heap cap and the read count"]
    bounds --> kernels["chunk.rs, links.rs, imports.rs"]
    pool --> record["ChunkCursor.grammar_record"]
    dirty --> stamp["The plain stamp"]
    host["_native parse functions and their rayon batches"]
    host -.-> kernels
    classDef planned stroke-dasharray: 6 4
    classDef retiring stroke-dasharray: 2 3
    class pool,worker,bounds,record,stamp planned
    class host retiring
```

It composes the Entry and Mount primitives. It adds no first-class thing.

## Decisions

### 1. Every parse of supplied text runs in a worker, and the host holds no way to a grammar

`chunk.rs`, `links.rs` and `imports.rs` keep their logic. They are reached from one new file, `crates/vfs-core/src/worker.rs`, whose `serve` is the worker's loop. The three Python functions that parsed in the host leave the extension, the seam and the stubs. The rayon batches beneath them leave the crate. `python_imports` moves too, though nothing calls it.

The rule holds on every platform and in every configuration. There is no setting that parses in the host.

Four checks hold it.

- The extension's public names are compared with a written list. A parse function added to the extension fails it.
- `_native.grammar_worker` raises `RuntimeError` where the module `vfs` is loaded, before it touches a stream. The test calls it in a child that has imported vfs. The worker itself never imports vfs, so the check costs it nothing.
- A lint over the crate's sources: outside unit tests, the parser is called in `worker.rs` alone, and `python.rs` names nothing of `chunk`, `links`, `imports` and `worker` but `GRAMMAR_NAMES` and `serve`.
- A rebuild over the bodies that end a process runs in a child, and that child exits with status 0.

Reason: a fallback that parses in the host brings back the fault it falls back from. Not chosen: a switch for hosts that trust their files. A file is trusted until it ends the process, and two ways to parse are two sets of behaviours to hold.

Not chosen: leaving `python_imports` in the host until it has a caller. The first caller would reopen the defect.

### 2. The worker is the host's own Python, started on the extension's file and nothing else

The command is `[python, "-I", "-S", "-c", BOOTSTRAP, extension file, stack, heap, reads]`. `-I` ignores the environment's Python settings and the current directory. `-S` skips site packages, so no code of the application runs in the worker. `BOOTSTRAP` is a constant string of a few lines in `src/vfs/grammar.py`.

**How the child finds the extension.** The host passes `vfs._native.__file__`, made absolute. The child loads that one file with `importlib.util.spec_from_file_location("_native", path)`. No directory is added to `sys.path`. The host and the worker therefore hold the same build, and the worker's first frame proves it: the protocol number and the worker's own process id.

This refines the study's spike, which added the extension's directory to `sys.path`. That directory is `src/vfs`, so every module name in it became importable in the child. Loading by file costs the same: 11 ms against 10 ms for a whole start and exit (follow-up).

**Which Python.** `interpreter()` returns the first of these that exists and is a plain Python, or none:

1. where `sys.frozen` is set, none, and the search ends;
2. on Windows, `sys._base_executable`, since the `python.exe` of a virtual environment is a launcher that starts a second process;
3. `sys.executable`;
4. `python.exe` in `sys.base_exec_prefix` on Windows, and `bin/pythonX.Y` there elsewhere, X.Y being the running version.

A plain Python is a file whose name is `python`, digits and dots, an optional `t` for the free-threaded build, and an optional `.exe`. `pythonw.exe` is answered by the `python.exe` beside it. A windowed program shows a failed C assertion in a dialog and waits for a click; a console program writes it to stderr.

**vfs never starts a host application's own program.** In an application that embeds Python, `sys.executable` can be the application. Starting it would start the application again. The name check refuses it, and step 4 may still find the Python beside its library. A frozen application, and an embedding one with no Python beside it, takes the path of decision 7.

Reason for this form: it adds nothing to the wheel, it starts in about 10 ms, and it needs no import of vfs, which takes about 600 ms (study 02, section 2).

Not chosen: a native program shipped beside the extension. It starts in 1.5 ms and would serve a frozen application. It also adds a second artifact for each platform, 7.5 MB compressed, with an executable bit to keep and a signature to make on macOS, to save 8 ms a start.

Not chosen: `multiprocessing` or `ProcessPoolExecutor`. They import the host's main module, which fails in a program without a `__main__` guard, and one dead worker breaks the whole executor (study 02, section 2).

### 3. Frames cross the child's standard streams, on blocking calls from the pool's own threads

A frame is a length in four bytes, little-endian, and that many bytes. The worker sends its hello first. After that the host sends one request and reads one answer, always in turn.

| Frame | Holds |
|---|---|
| hello | the protocol number and the worker's process id, four bytes each |
| request | one byte for the operation (`c` chunks, `r` references, `i` imports), the chunk size, the number of parts, and for each part its grammar's name, its length and its text |
| answer | one byte, `0` for rows or `2` for a stop at the read count, then for each part its rows or a mark that the grammar is unknown |

A request has one part for every body but a notebook. For a notebook each cell over one chunk is a part.

- **Threads.** A lane's thread writes and reads with blocking calls. `_assess_and_split` already runs on an offload thread, and `GrammarPool.ask` blocks there. The lanes are plain `threading.Thread` objects made for one call of `ask` and joined before it returns. No event loop is touched, so the selector loop on Windows, uvloop and the synchronous face all work. asyncio's own subprocess calls are refused for that reason: the selector loop on Windows has none (study 02, section 3).
- **No deadlock.** The worker reads stdin on one thread and parses on another, so the host's write always ends.
- **The worker is not believed.** Its answer is checked before a chunk is cut: spans follow one another and lie inside the body, a text is UTF-8, a frame is no longer than the heap cap. An answer that fails is the fault `garbled`, and its worker is ended.
- **Start options.** stderr goes to the null device. The working directory is the extension's own, so the worker holds no directory of a caller open. On Windows the flag is `CREATE_NO_WINDOW`.
- **In the worker before any body.** It ignores SIGINT, SIGTERM and SIGHUP where they exist, since Ctrl-C reaches every process of a terminal. It turns core files off with `RLIMIT_CORE` on POSIX, and the system's crash dialog off with `msvcrt.SetErrorMode` on Windows.
- **SIGPIPE.** A lane's thread blocks it where it exists. An application that embeds Python may leave it at its default, and a write to a dead worker would then end the host. The spike without the mask died of it (study 02, section 3).

Not chosen: a socket or shared memory. They add names, rights and cleanup that differ by platform, to save part of a 60 µs trip.

### 4. One body a round trip, and at most four lanes

The culprit of a death is the body in flight. Nothing is searched for and nothing is sent again.

`GRAMMAR_LANES: Final = 4` in `src/vfs/grammar.py`. A pool has `min(GRAMMAR_LANES, os.cpu_count() or 1)` lanes. A lane starts its worker when it is about to take a body, so a pass with nothing to parse starts none.

The derivation, which the constant's docstring carries:

- **Memory.** Each lane may hold the heap cap, 256 MB, so four hold 1 GB at worst. After 40 MB of ordinary files a worker kept 172 MB of its own, so four hold about 0.7 GB in ordinary work (study 02, section 7).
- **Speed.** Four lanes split 5,120 bodies of 4 KB in 1.2 to 1.3 seconds, against 0.9 to 1.2 for the host's own four cores. That is about 4,000 files a second. The nightly batch brings 50 a second.
- **What it costs.** On a machine with more cores, a rebuild that splits every file again would have gone faster in the host. At 60.9 seconds for 40,104 ordinary files, 10,000,000 take about 4 hours. That is paid when a generation is raised, and this work raises none.

It is a ceiling on processes and no cap on the corpus. If a deployment measures the last case as too slow, the direction is a higher constant for a machine with the memory.

For `n` bodies sent, `h` of which end their worker, over `w` lanes:

- round trips are exactly `n`;
- workers started are at least `h` and at most `min(w, n) + h`;
- with one lane whose last body is ordinary, they are exactly `1 + h`.

`GrammarPool.counts` holds round trips, starts and each kind of fault, and the tests read it.

Not chosen: a slice in one trip, then each of its bodies alone after a death. At one hostile file in a thousand it sends 237,000 bodies again a day to save about a minute of round trips (study 02, section 4).

Not chosen: a second try of a body whose worker died. A body that ends one worker ends the next.

### 5. Four bounds, and one of them is a clock

| Bound | Value | Where it is kept | What happens | Fault |
|---|---|---|---|---|
| Live heap of the parser | `HEAP_BYTES`, 256 MiB | the worker, in tree-sitter's public allocator hook | the worker exits with status 77 | `memory` |
| Reads by the lexer | `READS`, 524,288 of 1 KB | the worker, in the parser's public read and progress callbacks | the parse stops, the worker lives | `reads` |
| Stack of the parsing thread | `STACK_BYTES`, 8 MiB | the worker's thread, made with that size | an overflow ends the worker | `died` |
| Time for one request | `DEADLINE_SECONDS`, 10.0 | the host | the host ends the worker | `deadline` |

An abort is also `died`. An answer that fails its check is `garbled`. The host tells `memory` from `died` by the status 77 alone, and never reads a signal, since Windows has none. All four numbers are constants of `src/vfs/grammar.py`, handed to the worker on its command line.

**The heap.** An ordinary file held 141 MB at most (study 01, section 4), so the cap has a margin of 1.8. `a<` in 32 KB of Java passes it in 0.2 seconds and would take 2.3 GB. The count covers what tree-sitter takes. The worker's copy of the text and its rows are outside it, and the body's size bounds them: a reference carries at most 256 characters of context (`links.rs:28`), so 2 MiB of the shortest links answer in about 100 MB, as they do in the host today. That figure is reckoned and was not run.

**The reads.** This is the bound that gives a file the same answer on every machine. The most an ordinary file read was 377,615 (study 01, section 4), a margin of 1.4. Text is handed over in blocks of 1 KB that end on a character. The count is one for the whole request: a notebook's cells share it, and so do the blocks and inline nodes of a Markdown body. It is checked at each progress callback, before each parse, and once when the last parse returns. After a stop the parser is reset.

Without it, 33 bodies of the 256 KB census fell to a 30-second deadline, and with it 2 did (study 02, section 5).

**The stack.** Five scanners recurse once a level inside one call, where no count is read. The size is stated and is the same on every platform, because a main thread has 8 MB on Linux and macOS and 1 MB on Windows, and a new thread has 512 KB on macOS. It is no less than any thread that parses today.

**The deadline** is the backstop for what neither count sees: a scanner that loops, and the few grammars whose steps are slow. Ten seconds comes from three facts.

- It must be longer than the read count takes to act, or the clock would decide what the count should. The bodies stopped by the count took 2.7 to 3.8 seconds.
- It must let ordinary files finish on a busy machine. The slowest of 41,329 took 2.5 to 2.9 seconds. With four lanes and 4, 8 and 16 other processes taking the same four cores it took 6.5, 8.7 and 15.1 (follow-up). The next slowest took 1.4 seconds unloaded. So under a load of three processes a core every ordinary file finishes, and under five one file in 41,329 is split plainly.
- It should be as short as those two allow, since a hostile file holds a lane for all of it.

**How the deadline is tested, with no sleeping.** Each lane holds a `vfs.deadline.Deadline`, minted when a request is sent. The thread that called `ask` waits on a condition until the nearest one passes, then ends that worker. The clock is `vfs.deadline.monotonic`, which tests already replace. The wait is one method, `GrammarPool._wait(seconds)`, which a test replaces too. In the test the worker is a stand-in that says hello and never answers. The replaced wait moves the clock on by the seconds it was asked for, once a body is in flight, and returns at once. The test then reads: one fault, `deadline`; one worker started; the clock moved by exactly 10. A second test leaves the clock still over ordinary bodies and reads no fault.

A worker's start has the same deadline. A worker that does not say hello by then is ended, as decision 7 says.

**What stays unbounded.** Memory a scanner takes for itself, by `malloc` and not through the hook, is bounded by the deadline alone. So is a scanner that loops. A damaged worker that still answers in good form is not seen: the check is of shape and not of truth.

Not chosen: study 01's counts of scanner bytes and error steps, and its table of limits a grammar. They decide cases the deadline takes, and each is a number to keep true.

Not chosen: a deadline that follows the body's size. It would shorten a small stall, and on a loaded machine it would cut small ordinary files first.

Not chosen: limits of the operating system. `RLIMIT_AS` does nothing useful on macOS and does not exist on Windows.

### 6. A pool lives for one pass

`_chunk_pass` (`maintenance.py:649`) makes the pool and passes it to `chunk_dirty`, which hands it to `_assess_and_split`. A `finally` ends it. No timer, no idle worker outside a pass, no exit hook. Storage owns no background work, and a pool that exists only while a caller's own call runs is a resource of that call and not work of its own.

Reason to end it: a worker keeps its memory, 172 MB after 40 MB of files. Reason not to keep it from pass to pass: 96 passes a day at four starts of 10 ms are 4 seconds.

- **The end of a pass.** `pool.stop()` marks the pool stopped and ends every worker. It does not block, so it runs on the event loop. `pool.close()` then waits for the processes and threads, in a hop on the offload pool.
- **A cancelled pass.** The same `finally` runs. The abandoned hop is in `ask`; its lanes read the end of their pipes; `ask` raises `PoolStopped`, and the hop ends without cutting the rest plainly. Today a cancelled parse runs to its end with nobody waiting for it.
- **A stop that meets a start.** A lane that has just started a worker looks at the stopped mark again, under the pool's lock, before it sends anything, and ends the worker if the mark is set.
- **The host exits in the middle of a pass.** A host that is killed closes its ends of the pipes. The worker's reading thread sees the end of stdin and ends the process, in the middle of a parse too. A host that exits normally with a pass still running waits for the slice in hand, as it does today, since Python joins the offload threads.
- **Across `fork`.** A forked child holds copies of the pipes, and a worker would wait on them after its host died. A hook in the child closes the copies and marks the pool stopped. It takes no lock another thread could have held. The parent's pool is not touched. A fork made by C code runs no hook, so there a worker lives until that child ends.

Not chosen: one pool for the process, kept warm. It needs a timer to let go of its memory, or it holds it for ever.

### 7. Where no worker can start, files are split plainly and stamped so

A pool finds out that it can start no worker when it first needs one. Two cases are told apart.

- **No worker, for good**: `interpreter()` found none; the system refused the start for a reason that is not a shortage; or the worker ended, or named another protocol, before its hello was read. The pool stops trying for the rest of the pass and every request answers `NoWorker`.
- **No worker for now**: the start failed with `EAGAIN`, `ENOMEM`, `EMFILE` or `ENFILE`; or no hello came by the deadline; or any start failed in a pool that has already had a worker. `chunk_dirty` then answers `unavailable`, `retryable=True`, and its slice rolls back. The slices before it stay. The next pass goes on from there. A shortage of a few minutes never leaves plain chunks behind.

While one lane still has a worker, another lane that cannot start one ends, and the pool is narrower.

**The stamp.** `chunk_generation()` and `link_generation()` keep one value on every host, because the index's fingerprint holds the first (`indexing.py:170`). Two functions beside them return the plain stamps, `rust:2:plain` and `md:2:plain`. An entry is given both where any request for it was answered `NoWorker`. An entry that needed no parse, and one whose parse failed by a fault, is given the ordinary stamps.

| Stored stamp | An able host reads it as | A host with no worker reads it as |
|---|---|---|
| `rust:2` | current | current |
| `rust:2:plain` | stale | current |
| any other | stale | stale |

So the repair goes one way. A host with no worker never undoes an able host's chunks, and two such hosts on one database do not cut each other's files again without end.

**Where it is read.** The probe at the start of a rebuild asks for any stamp that is not the ordinary one, as now. Only if it finds one does the pass call `pool.able()`, in a hop on the offload pool, which starts a worker if none has been. A steady store costs no process and no statement more. `ChunkCursor` carries the stamps the pass accepts, and `_stale_generation` and the two skip tests read them. In a slice, `able()` is asked only for a row that bears a plain stamp. A refresh does not look for stale stamps, as today, so the repair is the next rebuild's.

**The repair must reach the index.** This is a trap in the code as it stands. A re-split gives an entry new chunk rows. Today that happens to an unchanged file only when the generation changes, and then the fingerprint changes too, so a new epoch is always built. A plain stamp leaves the fingerprint alone. The rebuild was run that way: it split the file again, found nothing to encode, built no epoch, and the published index named chunk rows that were gone (follow-up, `restamp.py`). With `encoded` cleared on the entry, the epoch was built and every row was true. So the update that clears `indexed_epoch` on re-split entries (`indexing.py:379`) also clears `encoded`, for those whose old stamp was plain and for no others. Clearing it for all would put a whole corpus on the side every grep scans, at each raise of a generation.

**What an operator sees.** One `WARNING` a storage, on `vfs.storage.backends.database.engine`'s logger, as the generic dialect has. It says that no grammar worker can be started, why, and that files are split as plain text without references until a rebuild on a host that can. Each pass that met it also answers one record: kind `unavailable`, severity `warning`, data `{"leg": "grammar", "unparsed": 12, "reason": "..."}`. The reason is one of the pool's own sentences and holds no path.

Not chosen: failing the pass. The files would then be found by no index at all, for want of better cuts.

Not chosen: a stamp by host. Two hosts would take turns for ever.

### 8. What each caller does with a fault

- **Chunks.** The body takes the plain splitter, as a body the kernel declines does today.
- **A notebook.** It is one body, so one request holds every cell that is over one chunk. On a fault every cell is split plainly, each as its own cell, so line numbers hold. `Chunk.split_batch` sends notebooks beside the other files in one call of `ask`.
- **References.** The body gives none. A list that ends where a fault fell would look complete.
- **Imports.** The body gives no rows.

The entry is stamped as current. It is not parsed again until its text or the generation changes, so one hostile file costs one death and not one a pass.

Reason for one request a notebook: held to its own bounds, each cell would be a body, and a notebook of 128 slow cells of 16 KB could take 128 deadlines in turn. The bounds of decision 5 then hold for a file, whatever its kind. The spike sent one text a request, so this form is new here.

### 9. YAML stays in the registry, and no generation is raised

The superseded design took YAML out because its abort could not be contained in the host. A worker contains it. The 2,200-byte body now costs one restart.

`CHUNK_GENERATION` and `LINK_GENERATION` do not move, because ordinary files are cut as today. 41,329 ordinary files, YAML's 1,225 among them, were cut the same by the worker and by the host, with no fault (study 02, section 7). The references of all 1,558 ordinary Markdown files and the imports of 1,553 Python files were equal, row for row (follow-up, `refs.py`). In the suite, `tests/models/fixtures/chunking/expected.json` holds it: it is not regenerated, and a difference there is a defect of the build.

A few hostile or damaged files that parse today will now be split plainly under the same generation. Their stored chunks stay until their text changes. Both cuts hold the whole text, and no ordinary file seen is among them.

The grammar for YAML does cut worse by one measure, 13.3% of its cuts inside a line against 0.3% for the plain splitter (study 01, section 7). Whether that matters to a search was never measured. It is [a draft of its own](../2026-12-24-yaml-is-split-as-plain-text/spec.md).

Not chosen: raising the generation to be safe. It splits 10,000,000 files again to change none.

### 10. The split stays inside SQLite's writer transaction

The pass reads a slice, splits it and writes it in one transaction, and on SQLite that transaction holds the database's one writer from its start. It is so today, and this work does not change it. A write begun during a 9.5-second split waited 9.7 seconds (study 02, section 1). The ruling that a write waits at most half a second is therefore not met on SQLite, before this work or after it.

What a slice can now hold the writer for, on four lanes:

| Slice | Hold |
|---|---|
| ordinary, 256 files of 4 KB | about 65 ms |
| ordinary, 1 MB of text | about 100 ms |
| the first of a pass | about 10 ms more, for the starts |
| one file that stalls | 10 seconds |
| `k` files that stall | the deadline times `k` over the lanes, rounded up |
| the worst made of bodies seen, 64 of 16 KB | about 160 seconds |

Before this work a stall had no bound, and an abort ended every caller. The worker is slower than the host in one respect: a machine with more than four cores split an ordinary slice faster than four lanes do. Both stay near a tenth of a second.

The bounds cannot make the hold short without harm. Half a second would cut at least ten ordinary files of 41,329 on an idle machine, and more on a busy one. A write that waits more than SQLite's five-second `busy_timeout` may be answered `conflict` after its retries. The change that ends the hold is [a draft of its own](../2026-12-24-the-pass-splits-text-outside-sqlites-writer-transaction/spec.md).

On Postgres a slice takes no row lock before its flips, so no other caller waits on a split.

### 11. Faults are counted in the pass's answer

`_ChunkWork` carries a count of faults by grammar and kind, and `ChunkCursor` sums it over the committed slices as it sums the link counts (`indexing.py:236`). `ChunkCursor.grammar_record()` gives at most one record beside `links_record()`, wherever `_chunk_pass` carries that one:

- kind `budget_exhausted`, severity `info`;
- detail `"3 parses failed; a file whose parse fails is split as plain text or gives no references"`;
- data `{"leg": "grammar", "failed": 3, "by": {"yaml:died": 2, "links:reads": 1}}`.

A key is a grammar's name or `links`, and one of five kinds, so there are at most 295 whatever the corpus holds. A notebook counts under `notebook`, which makes 300. Where a pass also met `NoWorker`, the warning of decision 7 is the one record and carries both sets of keys.

Reason: a fault is otherwise silent, and a rise says that something writes files unlike their names. Not chosen: the paths, which grow with the corpus.

### 12. No patch, no copy, no pin

tree-sitter 0.26.13 and every grammar stay the releases `Cargo.lock` names. `AGENTS.md` does not change. Every limit of the superseded design that needed the core is gone.

Reason: with no patch, all 45 hostile bodies were contained (study 02, section 8).

## Accepted limits

- **The worker contains a fault and is no sandbox.** It runs as the host's user, with the host's files, network and environment. A body that takes control of the parser has what the host has. What would address it is a sandboxed child, which is a different mechanism on each platform, or the parser compiled to WebAssembly behind the same seam. The second was weighed and not built, because its speed, its first start and its memory on Windows are not known (study 02, section 10). `GrammarPool` is where either would attach.
- **A worker ended from outside blames its body.** If the system ends a worker for memory, the body in flight is split plainly until its text changes. The chunks are whole, and the record counts it.
- **A loaded machine can split a slow ordinary file plainly.** One file of 41,329 did not finish in 10 seconds with five busy processes a core.
- **A caller can still slow the pass.** A thousand stalling files a day cost about 44 minutes on four lanes. Rate is a matter for quotas.
- **The offload thread waits.** A split holds one thread of the offload pool, as now. On a host with one core that is the only one, and other hops queue behind it, for at most the holds of decision 10.

## What differs by platform

One mechanism serves all three. The tests below run on each unless the table says otherwise. They read no `/proc`, send no signal on Windows, and never ask whether a process id is alive.

| Behaviour | What differs | The test that proves it |
|---|---|---|
| An abort | SIGABRT on POSIX, an exit code on Windows | `test_each_ending_names_its_body[abort]` |
| A stack overflow | a signal, or an exception code | `[overflow]`; and `test_the_stack_is_the_stated_one`, where 60 KB of OCaml comments parse, which a 2 MiB stack does not allow |
| The heap exit | none expected | `[memory]` |
| Ending a stalled worker | SIGKILL, or `TerminateProcess` | `test_a_deadline_ends_a_worker_that_never_answers` |
| A host that is killed | the end of stdin everywhere | `test_a_worker_ends_with_its_host` |
| The Python chosen | a launcher in a Windows virtual environment; a framework build on macOS | `test_the_worker_is_the_direct_child`: the process id in the hello is the one `Popen` holds |
| The event loop | the selector loop on Windows has no subprocess | `test_a_pass_runs_under_the_selector_loop` |
| A crash dialog | Windows alone | `[abort]` and `[overflow]` end with the fault `died` and not `deadline`, which a dialog would give |
| A directory held open | Windows refuses to delete it | `test_a_worker_holds_no_directory_of_the_caller` |
| SIGPIPE, `fork`, signals to a group | none of them on Windows | three tests, skipped there by a marker on `sys.platform` |
| The console window | Windows alone | no test sees it |

**How a test knows a worker is gone, on every platform.** The test starts a host in a child whose stderr is a pipe the test reads. That host replaces the pool's start options so that its worker inherits stderr, where the shipped options send it to the null device. The test kills the host in the middle of a stall and reads the pipe to its end. The end comes only when every process that holds it has gone, the worker included. The read blocks, and the test's own timeout is the backstop.

**The console window** is prevented by construction: the start options hold `CREATE_NO_WINDOW` on Windows, and one unit test reads the options for each platform. Whether a window flashes was not seen by anyone.

**The proof that it works on Linux, macOS and Windows** is three checks of the pull request, and it is not proved until all are green: `test` on its five Python versions on Linux, `engines (macos-latest)` and `engines (windows-latest)`. The `engines` job gains one step after its shell step, with the same `if`:

```yaml
- name: The grammar workers
  if: ${{ !cancelled() }}
  run: >-
    uv run pytest tests/test_grammar.py tests/storage/database/test_grammar_pass.py
    --tb=short -n 0 --timeout-method=thread
```

The two files hold every test named below that the table needs, and none that needs a downloaded program or a server.

## Cost

Against the reference deployment. The figures are study 02's, section 7.

| Multiplier | Cost |
|---|---|
| a verb call, 150,000 a day | nothing: no read and no write parses |
| a changed file, 1,050,000 a day | a round trip of 60 µs, two for a Markdown file: 65 to 130 seconds a day over the lanes |
| a hostile file, taken as one in a thousand | 1,050 deaths of about 10 ms: 11 seconds; if every one stalls, 2.9 hours of lane time, 44 minutes on four lanes |
| a partial pass, 96 a day | at most 4 starts: 4 seconds a day |
| an index visit, 11,000,000 a day | nothing: an unchanged file is not parsed |
| a 10,000-file batch | nothing in the write; under a second of round trips in the pass after it |
| a generation raised, 10,000,000 files | about 4 hours on four lanes |

- **Memory.** At most 256 MB of parser a lane, 1 GB in all, for the length of a pass. The host no longer holds any of it.
- **Statements.** None added in a steady store. The repair of plain stamps adds one probe to a rebuild that finds one, and no parameter list grows.
- **Locks.** None new. Decision 10 states the one that exists.
- **The wheel.** About 50 KB more in a 97 MB extension.
- **The host's threads.** At most four, for the length of one slice's split. The list in `offload.py`'s docstring gains them, and loses the parse from what rayon runs.

## Left as it is

- [`upstream/`](upstream/README.md), six reports drafted and not filed. Two faults have no draft there: the overflow when the core releases its parse stack, and the recursion in five scanners (OCaml, Perl, Elm, Svelte, F#).
- `spikes/01/` to `spikes/03/` and study 01, which hold the evidence of the superseded design.
- Every size of a slice, and the 2 MiB an indexable body may have.
- A stored body that is not UTF-8, which is [its own draft](../2026-12-24-a-pass-survives-a-stored-body-that-is-not-text/spec.md).
- The shell's WebAssembly runtime and the programs. Neither parses with a grammar.

## Tests

Each is written first and seen failing. Each reads a state or a count, and none a time. A test whose failure would end or hang the test run works in a child process.

### Support

`tests/conftest.py` gains a session fixture, `grammars`: one `GrammarPool` of one lane for each pytest worker, made at first use. It serves every test that splits text without a pass. `tests/support/hostile_bodies.py` holds the 45 bodies of study 02, section 8, each with its grammar and the fault it is to give; it is written from the builders in `spikes/01/hostile.py` and `spikes/04/hostile_set.py`.

### New: `tests/test_grammar.py`

- `test_each_ending_names_its_body`, one case an ending. One lane; the hostile body between two ordinary ones. The fault is as named, the two ordinary answers are equal, round trips are 3, and starts are 2, or 1 for `reads`. The cases: `abort`, `"- "` 1,100 times as YAML; `overflow`, 2 MB of `(*` as OCaml; `memory`, 32 KB of `a<` as Java; `reads`, 255 KB of prose as Lua. The deadline has its own test below.
- `test_a_worker_ended_from_outside_is_replaced`: the test ends the worker through its `Popen` between two bodies. The next body is `died`, the one after it has its rows, and two workers were started. On POSIX this is a death by a signal nobody in the worker raised.
- `test_every_hostile_body_is_contained`, `slow`: the 45 bodies, each followed by an ordinary one, in one lane. Each fault is one the body's row allows, since a slow machine may meet the deadline first; no ordinary answer changes; starts are one more than the workers ended; round trips are 91.
- `test_many_lanes_name_every_culprit`: 256 bodies on four lanes, every eighth the YAML one. The 32 are named, round trips are 256, starts are from 32 to 36.
- `test_a_deadline_ends_a_worker_that_never_answers` and `test_a_clock_that_stands_ends_nothing`, as decision 5 describes.
- `test_a_count_gives_one_answer_whatever_the_order`: ten bodies, two stopped by the read count, in two orders on one lane; the answers are equal body for body.
- `test_a_stopped_parse_leaves_the_next_body_alone`: a body stopped by the count, then an ordinary one of the same grammar; its rows are as they are alone, and one worker was started.
- `test_a_notebooks_cells_share_one_request`: 40 cells of prose as Lua, each of which parses alone, stop together with `reads`; round trips are 1.
- `test_an_answer_that_does_not_cut_the_body_is_garbled`: stand-ins that answer spans with a gap, spans past the end, a text that is not UTF-8 and a length over the cap. Each is `garbled`, and its worker is replaced.
- `test_no_interpreter_starts_nothing`, one case each: a frozen host; an executable named `uwsgi` with no Python beside it. `interpreter()` is `None`, no process is started, and the answer is `NoWorker`. A third case, `uwsgi` with a Python beside it, gives that Python.
- `test_windows_takes_the_console_python`: with the platform, the base executable and a directory of empty files set by the test, `pythonw.exe` gives the `python.exe` beside it. It runs everywhere.
- `test_a_worker_of_another_protocol_is_refused`, `test_a_worker_that_ends_before_its_hello_is_refused`: `NoWorker`, and no body is sent.
- `test_a_shortage_is_not_a_verdict`, one case an error number, and one for a start that fails after a worker has run: `ask` raises the retryable error.
- `test_the_worker_is_the_direct_child`, `test_the_stack_is_the_stated_one`, `test_a_worker_holds_no_directory_of_the_caller`, `test_a_worker_ends_with_its_host`, `test_the_start_options_of_each_platform`.
- `test_closing_leaves_no_process_and_no_thread`: every `Popen` has a return code, and the count of threads is as before.
- `test_a_stop_ends_an_ask_that_waits`: the stand-in never answers; `stop` from another thread makes `ask` raise `PoolStopped`, with one worker started. `test_a_stop_that_meets_a_start_ends_the_new_worker` does the same with the start held at a gate.
- POSIX only: `test_a_dead_worker_raises_no_sigpipe`, in a child with SIGPIPE at its default; `test_a_signal_to_the_group_ends_no_worker`; `test_a_forked_child_does_not_keep_a_worker`, the host test again with a forked child that closes its stderr and lives on.

### New: `tests/storage/database/test_grammar_pass.py`, on SQLite

- `test_a_pass_over_hostile_files_finishes[rebuild]` and `[refresh]`, in a child: one file for each ending that needs no stand-in, a hostile notebook, a hostile Markdown file and three ordinary files, each with a word of its own. The pass succeeds. `grep` and `search` find every file by its word. The record is the one decision 11 gives. The child exits with status 0. It fails first, with the child's death.
- `test_a_faulted_file_is_not_parsed_again`: a second rebuild sends no body and starts no worker.
- `test_a_pass_with_nothing_to_parse_starts_no_worker`
- `test_a_pass_runs_under_the_selector_loop`
- `test_the_synchronous_face_runs_a_pass`
- `test_a_cancelled_pass_ends_its_workers`: the pass is cancelled while the stand-in holds a body. The await returns, every worker has a return code, the lease is free, and the next pass finishes.
- `test_a_pass_with_no_worker_splits_plainly_and_says_so`: the chunks equal the plain splitter's, a Markdown file has no extracted edge, the stamps are the plain ones on the entries that needed a parse and the ordinary ones on the rest. One `WARNING` over two passes, and one record in each.
- `test_an_able_host_repairs_plain_chunks_once`: after that store, an able rebuild splits exactly the plain-stamped files, and every chunk id in the published index names a live chunk row. A second able rebuild and a rebuild with no worker each split none.
- `test_a_steady_rebuild_does_not_ask_for_a_worker`: no process is started, and the statements are those of today.
- `test_a_shortage_fails_the_pass_and_keeps_what_was_done`: the second slice's start fails with `EAGAIN`. The answer is `unavailable` and retryable, the first slice's entries are chunked, the rest are pending with no plain stamp, and the next pass finishes.

### New: the rule that the host never parses

- `tests/test_native.py`, `test_the_extension_offers_no_parse`: the public names of `_native` are the written list. `test_the_worker_loop_refuses_a_host`: in a child that imported vfs, `_native.grammar_worker(...)` raises `RuntimeError` and the child goes on to exit with status 0.
- `tests/lint/test_code_shape.py`, `test_only_the_worker_parses`: the lint of decision 1. It leaves out each file's `#[cfg(test)]` part.

### Changed

- `tests/test_native.py`: `TestChunkSeam`, `TestPythonImports` and `TestPythonIdentifiers` call the fixture. `TestMarkdownNesting` and `TestPythonNesting` move to `tests/test_grammar.py`, ask the pool, and assert that no worker ended; they need no child of their own. The protocol test takes the new number and the new list.
- `tests/models/test_chunking.py`, `tests/models/test_links.py`, `tests/models/test_models.py`: the splitters take the fixture. No expected value changes.
- `tests/storage/database/test_indexing.py`: the generation tests read `_stale_generation`'s new argument. No expected value changes.
- The crate's unit tests in `chunk.rs`, `links.rs` and `imports.rs` call the single functions where they called the batches. Those of `worker.rs` read blocks at every offset of text with characters of two, three and four bytes, and count a read limit of a few. They run under `cargo test -p vfs-core`, which no workflow runs.

### What the suite gains

- The new files send about 500 bodies and start about 120 workers without the `slow` case, by a count of the list above; the `slow` case adds 91 bodies and 31 workers and takes about 90 seconds. It is marked `slow` for that.
- The passes the suite already runs were counted (follow-up), over every test file that names a rebuild, a refresh or a splitter: 6,100 tests, with the server legs left out as they are by default. They run 1,075 chunk passes, of which 293 hand a body to a grammar, in 27,984 bodies. With four lanes that is at most 632 worker starts, about 6 seconds of process time spread over the pytest workers. The other 782 passes start nothing.

### The gate

`uv run pytest`, `ruff check`, `ruff format --check`, `ty check`, `cargo test -p vfs-core`, `scripts/ci.sh` with its wheel budget, and `scripts/docs.sh check` for the docstrings. Coverage counts the host's side alone: the worker's Python is a string of a few lines, and branches for one platform carry a `pragma: no cover` that names the platform. The pull request is marked ready when the three checks above are green.

## Scope

**In**, in five steps, each of which leaves the tests it touches green.

1. `worker.rs`, `grammar_worker` with its refusal, the new protocol number, `src/vfs/grammar.py`, the hostile bodies and `tests/test_grammar.py`. The host's functions still stand and nothing calls the pool.
2. The callers: the splitters, the link extractor, `_assess_and_split` and `_chunk_pass` take the pool; a notebook becomes one request; faults are counted and recorded. The changed tests take the fixture. The hostile pass goes green.
3. The host's three functions, their seam, stubs and rayon batches leave. The written list, the refusal test and the lint go in.
4. The host with no worker: the plain stamps, the accepted stamps, the repair, the warning and its record.
5. The step in the `engines` job, and the documentation.

It is one landing: without step 3 the outcome is not true, and without step 4 a host with no worker would fail or lie.

**Out:**

- Splitting outside SQLite's writer transaction, and YAML as plain text. Each has its draft.
- The parser as WebAssembly, and a sandboxed child.
- Filing any report upstream.
- One parse shared between a Markdown file's chunks and its links.

## What the docs must say

- `src/vfs/grammar.py`, module docstring: what a worker is, the four bounds and what each cannot see, the life of a pool, and the accepted limits in the words above.
- `src/vfs/offload.py`: the list of deliberate threads gains the lanes, and the note on forking says that rebuild's parse no longer runs on rayon.
- `chunking.py`, `chunk.py`, `links.py` and `native.py`: the lines that say the engine parses a batch in parallel in the host, and the engine note on a pure-Python install, are corrected.
- `documentation/how-to/take-vfs-to-production.md`: an index pass starts up to four short-lived Python processes of up to 256 MB each. A container needs the memory and the right to start a process. A frozen application, or a sandbox that forbids processes, gets plain chunks and a warning, and a rebuild on a host that can start them repairs it.
- `documentation/reference/python-api/results.md`, "What an Index Pass Returns": the two records of the grammar.

## Not checked

- macOS and Windows, in every part. The `engines` jobs are the first run there. Three things to look for: the 60 KB OCaml body needs under 280 bytes of stack a level, which holds on Linux; macOS may write a crash report for each death and delay it; an antivirus may slow a first start on Windows.
- The multi-part request, the loading by file inside the whole pool, `PoolStopped` and the plain stamp. The spike had one text a request, a path entry, and none of the last two.
- A real frozen application, a real application that embeds Python, and the free-threaded build.
- A machine with more than four cores, and more than four lanes.
- Whether a write on SQLite is answered `conflict` during a hold longer than its five seconds. One of 9.5 seconds was waited out.
- Hostile notebooks. Ordinary ones were not run through the worker as one request; 1,486 sets of cells came near no limit in the superseded design's probes.
- Bodies beyond those tried. The point of a worker is that this no longer decides whether the host lives.

## One line

Every parse runs in a small Python child that holds only the extension, takes one body at a time and may die; the host names the body, splits it plainly and goes on, and nothing in the host can parse at all.
