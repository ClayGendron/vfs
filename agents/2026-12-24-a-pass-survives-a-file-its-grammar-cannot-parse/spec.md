# A pass survives a file its grammar cannot parse

A draft, written on 2026-12-24, reviewed once and amended the same day. It was built the same day, in five commits after the one that applied the last Lows, and [what was built](#as-built) states each departure and each check. It replaces the design that stood in this file until `612a80a7`: limits inside the host process, a patched copy of tree-sitter, a pinned Ruby commit, and YAML split as plain text. That design is superseded because it could only stop the faults already known. While it was under review a 66 KB `.js` file was found that ended the process through every limit, and then five grammars whose scanners overflow the stack inside one call, where no limit is read ([`spikes/03/`](spikes/03/README.md)). The ruling is now a worker process on Linux, macOS and Windows. [The review beside this file](reviews/2026-12-24-spec-review-of-the-superseded-in-process-design.md) reviewed the superseded design and says nothing of this one. [The review of this design](reviews/2026-12-24-spec-review.md) said "Not yet", and its dispositions say where each finding is closed here. Its re-read said "Fit to build" with seven Lows, whose fix texts are applied here.

The draft was checked against `612a80a7`, which holds all of `dev` at `58652417`. It serves no roadmap story. It rests on [study 01](studies/01-what-bounds-a-parse-and-what-contains-an-abort.md), what bounds a parse, and on [study 02](studies/02-a-worker-process-contains-every-fault-found-with-no-patch-and-costs-ten-milliseconds-a-death.md), the worker as a spike. A figure marked **follow-up** was measured for this draft, with a script of [`spikes/04/`](spikes/04/README.md). One marked **second follow-up** was measured for the amendment, with [`spikes/05/`](spikes/05/README.md). Every figure was measured on Linux; no part of the spike ran on macOS or Windows. Times are indicative, from a shared four-core machine, and counts are exact.

## The outcome wanted

A `refresh` or a `rebuild` finishes whatever files the corpus holds, on Linux, macOS and Windows.

- No file ends, corrupts or exhausts the host process through a grammar. The process that may die is a child that holds nothing.
- A file that ends its worker, takes too much memory or does not finish is split by the plain splitter, and the pass goes on. `grep` and `search` find the file.
- Of 41,329 ordinary files measured, 41,327 are cut as they are today. The other two gain text that no chunk holds today, because their grammar stops early (decision 3). References are the same for all.
- An operator sees how many parses failed, and sees when no parse was possible at all.

It is seen in counted tests: processes started, bodies sent, faults by kind, and chunks. Never seconds.

## Builds on

- The chunk pass and its splitter, built on `dev`: `src/vfs/models/chunking.py`, `src/vfs/models/chunk.py`, `src/vfs/models/links.py`, and `indexing.py`, `links.py` and `maintenance.py` under `src/vfs/storage/backends/database/`.
- The kernels that parse, built on `dev`: `crates/vfs-core/src/chunk.rs`, `links.rs`, `imports.rs`, and their seam, `src/vfs/native.py`.
- The generation law, built on `dev`: stored chunks carry the generation that made them, and a rebuild splits again what another generation made.
- The offload pool and the deadline, built on `dev`: `src/vfs/offload.py`, `src/vfs/deadline.py`.
- The `engines` jobs on macOS and Windows, built on `dev`: `.github/workflows/test.yml:130`.

One active spec, not built, would call a function this work removes: [Python imports become `imports` edges in the index pass](../2026-11-25-python-imports-become-imports-edges-in-the-index-pass/spec.md). Its `extract_imports` calls `native.python_imports`, in its decision 7. After this work it asks `GrammarPool.python_imports`, and its requests join the slice's one `ask` as references do. Its stamp `py:1` needs a plain form, `py:1:plain`, as `md:2:plain` is one. That spec is why the import reader moves to the worker now, though nothing calls it.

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
- **Place**: where a piece of text stands in the body, as the bytes it starts and ends at.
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
| `_native.cut_spans(body, answer)`, `cut_references`, `cut_imports` | none | the host's half of an answer, `cut_spans` given the chunk size too: they check places against the body and read the rows off it, or answer `None`; they run no grammar |
| `_native.supported_grammars()` | 58 names | the same 58 names; it runs no grammar |
| `_native.PROTOCOL_VERSION`, `EXPECTED_PROTOCOL` | 25 | 26, or the next free number |
| `vfs.native.chunk_spans`, `markdown_refs`, `python_imports` | functions | gone; `structure_grammars` stays |
| `vfs.grammar` | none | `GrammarPool`, with methods `chunk_spans`, `markdown_refs`, `python_imports`, `able`, `ask`, `stop` and `close`; `Fault`; `NoWorker`; the errors `WorkerShortage` and `PoolStopped` |
| `split_code`, `split_code_batch`, `split_notebook`, `Chunk.split`, `Chunk.split_batch`, `extract_links` | as they are | one required keyword more, `grammars: GrammarPool` |
| `SplitPlan` in `chunking.py`, `ReferencePlan` in `links.py` | none | one body's request, or none, and the function that turns its answer into rows |
| `CHUNK_GENERATION`, `LINK_GENERATION` | 2, 2 | 3, 2 |
| A stamp on an entry split where no worker could start | none | `rust:3:plain`, `md:2:plain` |
| `Maintenance.errors` | the links record | and at most one record with `data["leg"] == "grammar"` |

No verb, no answer of a verb, no table and no column changes.

## Architecture

The tree holds no architecture page for the kernels, so the diagram lives here. Solid boxes are built and change in place. Dashed boxes are planned by this spec. Dotted boxes leave.

```mermaid
flowchart TD
    pass["_chunk_pass: makes and ends the pool"] --> dirty["chunk_dirty and _assess_and_split"]
    pass --> pool
    dirty --> plans["SplitPlan and ReferencePlan, in entry order"]
    batch["Chunk.split_batch, split_code_batch, split_notebook, extract_links"] --> plans
    plans --> pool["vfs.grammar: GrammarPool, at most 4 lanes"]
    pool --> cuts["cuts.rs: places checked, rows read off the body"]
    plans -- "a fault" --> plain["split_with_line_ranges: the plain splitter"]
    pool -- "frames on stdin and stdout" --> worker["worker.rs: serve, one body at a time"]
    worker --> bounds["worker.rs: parse, with the heap cap and the read count"]
    bounds --> kernels["chunk.rs, links.rs, imports.rs"]
    pool --> record["ChunkCursor.grammar_record"]
    dirty --> stamp["The plain stamp"]
    host["_native parse functions and their rayon batches"]
    host -.-> kernels
    classDef planned stroke-dasharray: 6 4
    classDef retiring stroke-dasharray: 2 3
    class pool,plans,cuts,worker,bounds,record,stamp planned
    class host retiring
```

It composes the Entry and Mount primitives. It adds no first-class thing.

## Decisions

### 1. Every parse of supplied text runs in a worker, and the host holds no way to a grammar

`chunk.rs`, `links.rs` and `imports.rs` keep their logic. They are reached from one new file, `crates/vfs-core/src/worker.rs`, whose `serve` is the worker's loop. The three Python functions that parsed in the host leave the extension, the seam and the stubs. The rayon batches beneath them leave the crate. `python_imports` moves too, for the spec named under "Builds on". The code that folds a line and finds its number moves from `links.rs` to a new file, `cuts.rs`, which runs in the host and names no grammar.

`vfs.grammar` has a rung of its own in the layer ladder, between `vfs.deadline`'s and `vfs.models`'. It imports `vfs.native` and `vfs.deadline` alone.

The rule holds on every platform and in every configuration. There is no setting that parses in the host.

Four checks hold it.

- The extension's public names are compared with a written list. A parse function added to the extension fails it.
- `_native.grammar_worker` raises `RuntimeError` where the module `vfs` is loaded, before it touches a stream. The test calls it in a child that has imported vfs. The worker itself never imports vfs, so the check costs it nothing.
- A lint over the crate's sources, outside unit tests. It reads the files that name `tree_sitter`, and refuses that name outside `worker.rs`, `chunk.rs`, `links.rs` and `imports.rs`. In the last three it refuses a call of `parse` or `parse_with_options` on a parser. `python.rs` may name nothing of those four files but `GRAMMAR_NAMES` and `serve`. A regular expression parsed in `verify.rs` names no `tree_sitter` and is not met.
- A rebuild over the bodies that end a process runs in a child, and that child exits with status 0.

Reason: a fallback that parses in the host brings back the fault it falls back from. Not chosen: a switch for hosts that trust their files. A file is trusted until it ends the process, and two ways to parse are two sets of behaviours to hold.

Not chosen: leaving `python_imports` in the host until it has a caller. The first caller would reopen the defect.

### 2. The worker is the host's own Python, started on the extension's file and nothing else

The command is `[python, "-I", "-S", "-c", BOOTSTRAP, extension file, stack, heap, reads]`. `-I` ignores the environment's Python settings and the current directory. `-S` skips site packages, so no code of the application runs in the worker. `BOOTSTRAP` is a constant string of a few lines in `src/vfs/grammar.py`.

**How the child finds the extension.** The host passes `vfs._native.__file__`, made absolute. The child loads that one file with `importlib.util.spec_from_file_location("_native", path)`. No directory is added to `sys.path`. The host and the worker therefore hold the same build, and the worker's first frame proves it: the protocol number and the worker's own process id.

This refines the study's spike, which added the extension's directory to `sys.path`. That directory is `src/vfs`, so every module name in it became importable in the child. Loading by file costs the same: 11 ms against 10 ms for a whole start and exit (follow-up).

**Which Python.** `interpreter()` returns the first of these that is a plain Python and a regular file this process may execute, or none:

1. where `sys.frozen` is set, none, and the search ends;
2. on Windows, `sys._base_executable`, since the `python.exe` of a virtual environment is a launcher that starts a second process;
3. `sys.executable`;
4. `python.exe` in `sys.base_exec_prefix` on Windows, and `bin/pythonX.Y` there elsewhere, X.Y being the running version.

A plain Python is a file whose name is `python`, digits and dots, an optional `t` for the free-threaded build, and an optional `.exe`. Names are compared without case on Windows and macOS. A directory of that name, or a file that cannot be run, does not end the search. `pythonw.exe` is answered by the `python.exe` beside it. A windowed program shows a failed C assertion in a dialog and waits for a click; a console program writes it to stderr.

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
| answer | one byte, `0` for rows or `2` for a stop at the read count, then for each part a mark that the grammar is known or not, a count of rows, and the rows as places |

A request has one part for every body but a notebook. For a notebook each cell over one chunk is a part.

**An answer carries places and no text.** The host already holds the body, so it reads everything it stores off its own copy.

| Operation | A row on the wire | What the host reads off the body |
|---|---|---|
| chunks | start and end, eight bytes | the text, both line numbers, and whether the span is over one chunk |
| references | start and end of the destination, eight bytes | the destination, and the folded line it stands on, folded once a line and shared by its references |
| imports | start and end of the statement, whether it is a plain `import`, its count of dots, and the places of each path's identifiers | the paths, the names, and the folded statement |

**The row of an import.** An imports row is the statement's start and end, one byte that is 1 for a plain `import`, the count of dots, the count of paths, and for each path a count of places and the places. Every number but the byte is four bytes. In a `from` import the first path is the module, with no places where it names only dots, and the rest are names. `*` and `__future__` are sent as places like an identifier. The shortest form, `,b`, takes 12 bytes.

`python_imports` has three users today and no caller in the index pass: `src/vfs/native.py`, `tests/test_native.py` and the oracle `tests/support/oracles/imports.py`. The operation therefore stays, through the worker, and no parity test is deleted.

Reason: a worker that carries text can carry wrong text, and it can carry far more than the body. In the spike's first form 2 MiB of short references on wide lines answered 355 MB, since each row held a copy of its line. As places the same body answers 4.1 MB, and the rows are equal to today's (second follow-up, `places.py`).

- **Threads.** A lane's thread writes and reads with blocking calls. `_assess_and_split` already runs on an offload thread, and `GrammarPool.ask` blocks there. The lanes are plain `threading.Thread` objects made for one call of `ask` and joined before it returns. No event loop is touched, so the selector loop on Windows, uvloop and the synchronous face all work. asyncio's own subprocess calls are refused for that reason: the selector loop on Windows has none (study 02, section 3).
- **No deadlock.** The worker reads stdin on one thread and parses on another, so the host's write always ends.
- **An answer has a cap that a sound worker cannot meet.** It is `9 + 5 × parts + 8 × bytes of text sent`, and the host refuses a longer length before it reads a byte of the frame. It is derived and not chosen. Spans and destinations stand in order, do not overlap and hold at least one byte each, so a body of `n` bytes has at most `n` of them, at eight bytes. An import's shortest forms take less than eight bytes for each byte of the statement, `,b` with 12 for 2 the most. The worker keeps the same rule: it leaves out an empty place, which holds nothing the host would keep. For the largest indexable body, 2 MiB, the cap is 16 MiB. The largest answer seen is 4.1 MB, and over 41,329 ordinary files none passed 0.14 bytes for each byte of its body.
- **The worker is not believed.** `cuts.rs` checks each place before a row is made from it. Places stand in order, lie inside the body, hold at least one byte and end on whole characters. Spans meet end to end. Two neighbouring spans together are longer than one chunk, since the splitter would have joined them. So a body has at most about two spans for each chunk's length of text. The text before the first span, after the last, and in an answer with no spans is white space or a byte order mark. The counts agree with the length. An answer that fails is the fault `garbled`, and its worker is ended.
- **What a database could refuse cannot arise.** A line number is counted in the host, so it is at least 1, does not fall and is at most the body's own. A context is folded in the host to at most 256 characters. No text can hold a null character that the body does not hold, and the splitter scrubs those first, as today.
- **A sound worker is never called garbled.** The rule on uncovered text would have refused sound answers, so the worker keeps it too, by the same function. Where the text before the first span or after the last is not blank, the worker widens that span over it. A grammar skips some text that is not white space: a continued line at the top of a C or shell file, a zero-width space in JavaScript. And the YAML grammar ends its tree early where a line cannot be YAML, such as `%b` or a template's `<% if x %>` under a deeper key: 13 bytes, `a: 1`, `%b` and `c: 2` a line each, come back as the first 4. A chart template that begins with `{{- if .x }}` comes back as its first 2 bytes, however long the file is. In 2 of 41,329 ordinary files, both `.yml`, that leaves out up to 96% of the text today, which no chunk holds and no `search` finds. Widened, both files are cut whole. The other 41,327, the references of all 1,558 Markdown files, and every body of the hostile set that parsed came through the check with rows equal to today's or widened so, and none was refused (second follow-up, `places.py` and `hostile_places.py`).
- **Start options.** stderr goes to the null device. The working directory is the extension's own, so the worker holds no directory of a caller open. On Windows the flag is `CREATE_NO_WINDOW`.
- **In the worker before any body.** It ignores SIGINT, SIGTERM and SIGHUP where they exist, since Ctrl-C reaches every process of a terminal. It turns core files off with `RLIMIT_CORE` on POSIX, and the system's crash dialog off with `msvcrt.SetErrorMode` on Windows.
- **SIGPIPE.** An application that embeds Python may leave it at its default, and a write to a dead worker would then end the host. The spike without a guard died of it (study 02, section 3). Linux sends the signal to the thread that wrote, so a lane's thread blocks it. macOS sends it to the process, where any thread may take it, so there the pipe itself is told to raise none, with `F_SETNOSIGPIPE` on the host's write end after the start and before the first write. Windows has no such signal, and the write is an error there.

Not chosen: a socket or shared memory. They add names, rights and cleanup that differ by platform, to save part of a 60 µs trip.

Not chosen: the text once a line and a number for each reference, with the worker counting its answer up to 32 MiB. It bounds the size too. It still sends text the host must check, and the host has that text. A cap a body can meet would also blame a sound worker.

### 4. One body a round trip, and at most four lanes

The culprit of a death is the body in flight. Nothing is searched for and nothing is sent again. Before a body is sent the lane asks whether its worker is still alive, by `Popen.poll`. One that has ended is replaced, and no body is blamed. An idle worker may hold 172 MB, so it is a likely choice for a system short of memory.

`GRAMMAR_LANES: Final = 4` in `src/vfs/grammar.py`. A pool has `min(GRAMMAR_LANES, os.cpu_count() or 1)` lanes. A lane starts its worker when it is about to take a body, so a pass with nothing to parse starts none.

The derivation, which the constant's docstring carries:

- **Memory.** The largest peak of a worker over the hostile set was 351 MB, so four hold 1.4 GB at worst (second follow-up). After 40 MB of ordinary files a worker kept 172 MB of its own, so four hold about 0.7 GB in ordinary work (study 02, section 7).
- **Speed.** Four lanes split 5,120 bodies of 4 KB in 1.2 to 1.3 seconds, against 0.9 to 1.2 for the host's own four cores. That is about 4,000 files a second. The nightly batch brings 50 a second.
- **What it costs.** On a machine with more cores, a rebuild that splits every file again would have gone faster in the host. At 60.9 seconds for 40,104 ordinary files, 10,000,000 take about 4 hours. That is paid when a generation is raised, and this work raises one, once (decision 9).

**The ceiling is a pass's and not a host's.** A host that runs passes on several file systems side by side multiplies it. Two passes at once are eight workers, 2.8 GB at worst and about 1.4 GB in ordinary work, and they share the cores, so each is slower. A ceiling for the whole host was not taken: it would make one file system's pass wait on another's stalled file while it holds its own writer.

It is a ceiling on processes and no cap on the corpus. If a deployment measures the last case as too slow, the direction is a higher constant for a machine with the memory.

For `n` bodies sent, `h` of which end their worker, over `w` lanes:

- round trips are exactly `n`;
- workers started are at least `h` and at most `min(w, n) + h`;
- with one lane whose last body is ordinary, they are exactly `1 + h`;
- a worker that ended while idle adds one start and no fault.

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

An abort is also `died`. An answer that fails its check is `garbled`. The host tells `memory` from `died` by the status 77 alone, and never reads a signal, since Windows has none. Where the host ignores SIGCHLD, or reaps every child itself, the status is lost and `memory` is counted as `died`. The body's treatment is the same. All four numbers are constants of `src/vfs/grammar.py`, handed to the worker on its command line.

**The heap.** An ordinary file held 141 MB at most (study 01, section 4), so the cap has a margin of 1.8. `a<` in 32 KB of Java passes it in 0.2 seconds and would take 2.3 GB. The count covers what tree-sitter asks for. What it leaves out is under "What stays unbounded".

**The reads.** This is the bound that gives a file the same answer on every machine. The most an ordinary file read was 377,615 (study 01, section 4), a margin of 1.4. Text is handed over in blocks of 1 KB that end on a character. The count is one for the whole request: a notebook's cells share it, and so do the blocks and inline nodes of a Markdown body. It is checked at each progress callback, before each parse, and once when the last parse returns. After a stop the parser is reset.

Without it, 33 bodies of the 256 KB census fell to a 30-second deadline, and with it 2 did (study 02, section 5).

**The stack.** Five scanners recurse once a level inside one call, where no count is read. The size is stated and is the same on every platform, because a main thread has 8 MB on Linux and macOS and 1 MB on Windows, and a new thread has 512 KB on macOS. It is no less than any thread that parses today.

**The deadline** is the backstop for what neither count sees: a scanner that loops, and the few grammars whose steps are slow. Ten seconds comes from three facts.

- It must be longer than the read count takes to act, or the clock would decide what the count should. The bodies stopped by the count took 2.7 to 3.8 seconds.
- It must let ordinary files finish on a busy machine. The slowest of 41,329 took 2.5 to 2.9 seconds. With four lanes and 4, 8 and 16 other processes taking the same four cores it took 6.5, 8.7 and 15.1 (follow-up). The next slowest took 1.4 seconds unloaded. So with 8 other busy processes on four cores every ordinary file finishes, and with 16 other busy processes on four cores one file in 41,329 is split plainly.
- It should be as short as those two allow, since a hostile file holds a lane for all of it.

**How the deadline is tested, with no sleeping.** Each lane holds a `vfs.deadline.Deadline`, minted when a request is sent. The thread that called `ask` waits on a condition until the nearest one passes, then ends that worker. The watcher ends a worker whose `remaining()` is zero: `expired()` is true only past the instant, and a loop on it would never end at the instant itself. The deadline is held for one request, which is why a lane may hold it. The clock is `vfs.deadline.monotonic`, which tests already replace. The wait is one method, `GrammarPool._wait(seconds)`, which a test replaces too. In the test the worker is a stand-in that says hello and never answers. The replaced wait moves the clock on by the seconds it was asked for, once a body is in flight, and returns at once. The test then reads: one fault, `deadline`; one worker started; the clock moved by exactly 10. A second test leaves the clock still over ordinary bodies and reads no fault.

A worker's start has the same deadline. A worker that does not say hello by then is ended, as decision 7 says.

**What stays unbounded.** The heap count leaves out Python's own heap in the worker, about 14 MB with nothing parsed; tree-sitter memory's 16-byte header a block; and the worker's copies of the body and its places, a few times the body. That is why a worker capped at 256 MB peaked at 351. Memory a scanner takes for itself, by `malloc` and not through the hook, is bounded by the deadline alone. So is a scanner that loops. A damaged worker that still answers in good form is not seen: the check is of shape and not of truth.

Not chosen: study 01's counts of scanner bytes and error steps, and its table of limits a grammar. They decide cases the deadline takes, and each is a number to keep true.

Not chosen: a deadline that follows the body's size. It would shorten a small stall, and on a loaded machine it would cut small ordinary files first.

Not chosen: limits of the operating system. `RLIMIT_AS` does nothing useful on macOS and does not exist on Windows.

### 6. A pool lives for one pass

`_chunk_pass` (`maintenance.py:649`) makes the pool and passes it to `chunk_dirty`, which hands it to `_assess_and_split`. A `finally` ends it. No timer, no idle worker outside a pass, no exit hook. Storage owns no background work, and a pool that exists only while a caller's own call runs is a resource of that call and not work of its own.

Reason to end it: a worker keeps its memory, 172 MB after 40 MB of files. Reason not to keep it from pass to pass: 96 passes a day at four starts of 10 ms are 4 seconds.

- **The end of a pass.** `pool.stop()` marks the pool stopped and ends every worker. It does not block, so it runs on the event loop. `pool.close()` then waits for the processes and threads, in a hop on the offload pool. Each lane reaps the worker it drove, so a `close()` cut short by a second cancellation leaves no dead process unread. The deadline of a start is counted from the return of the system's call, which nothing bounds.
- **A cancelled pass.** The same `finally` runs. The abandoned hop is in `ask`; its lanes read the end of their pipes; `ask` raises `PoolStopped`, and the hop ends without cutting the rest plainly. Today a cancelled parse runs to its end with nobody waiting for it.
- **A stop that meets a start.** A lane that has just started a worker looks at the stopped mark again, under the pool's lock, before it sends anything, and ends the worker if the mark is set.
- **The host exits in the middle of a pass.** A host that is killed closes its ends of the pipes. The worker's reading thread sees the end of stdin and ends the process, in the middle of a parse too. A host that exits normally with a pass still running waits for the slice in hand, as it does today, since Python joins the offload threads.
- **Across `fork`.** A forked child holds copies of the pipes, and a worker would wait on them after its host died. A hook in the child closes the copies and marks the pool stopped. It takes no lock another thread could have held. The parent's pool is not touched. A fork made by C code runs no hook, so there a worker lives until that child ends. The same holds for a fork by another thread of the host in the moment between a worker's start and the lane's record of it, since the hook closes the pipes of the workers the lanes name.

Not chosen: one pool for the process, kept warm. It needs a timer to let go of its memory, or it holds it for ever.

### 7. Where no worker can start, files are split plainly and stamped so

A pool finds out that it can start no worker when it first needs one. Two cases are told apart.

- **The pool has never had a worker**, one that said hello. Any failure to start one is `NoWorker`: `interpreter()` found none; the system refused, a shortage of processes or memory included; the worker ended, or named another protocol, before its hello was read; no hello came by the deadline; or no thread could be started for a lane. The pool stops trying for the rest of the pass.
- **The pool has had a worker.** `ask` raises `WorkerShortage`. `chunk_dirty` answers `unavailable`, `retryable=True`, and its slice rolls back. The slices before it stay, and the next pass goes on from there.

A thread that cannot be started is treated as a worker that cannot be. Python raises `RuntimeError` for it.

Reason: a limit on a user's or a container's processes answers `EAGAIN`, and it is usually there for good. A rule that called every `EAGAIN` a passing shortage would fail the first slice of every pass on a host that indexes today. The plain stamp makes the other mistake cheap: files cut plainly in a passing shortage are repaired by the next rebuild that can start a worker.

While one lane still has a worker, another lane that cannot start one ends, and the pool is narrower.

**The stamp.** `chunk_generation()` and `link_generation()` keep one value on every host, because the index's fingerprint holds the first (`indexing.py:170`). Two functions beside them return the plain stamps, `rust:3:plain` and `md:2:plain`. An entry is given both where any request for it was answered `NoWorker`. An entry that needed no parse, and one whose parse failed by a fault, is given the ordinary stamps.

| Stored stamp | An able host reads it as | A host with no worker reads it as |
|---|---|---|
| `rust:3` | current | current |
| `rust:3:plain` | stale | current |
| any other, `rust:2` among them | stale | stale |

So the repair goes one way. A host with no worker never undoes an able host's chunks, and two such hosts on one database do not cut each other's files again without end.

**Where it is read.** The probe at the start of a rebuild asks for any stamp that is not the ordinary one, as now. Only if it finds one does the pass call `pool.able()`, in a hop on the offload pool, which starts a worker if none has been. A steady store costs no process and no statement more. `ChunkCursor` carries the stamps the pass accepts, and `_stale_generation` and the two skip tests read them. In a slice, `able()` is asked only for a row that bears a plain stamp. A refresh does not look for stale stamps, as today, so the repair is the next rebuild's.

**The repair must reach the index, and must not reach the scan.** This is a trap in the code as it stands. A re-split gives an entry new chunk rows. Today that happens to an unchanged file only when the generation changes, and then the fingerprint changes too, so a new epoch is always built. A plain stamp leaves the fingerprint alone. The rebuild was run that way over 300 files: it split them again, found nothing to encode, built no epoch, and the index named 900 chunk rows that were gone.

Clearing `encoded` mends that and brings a worse fault. Each repaired file would stand on the side every `grep` and `search` scans until the epoch is published, and they read at most 25,000 rows of it (`ops.py:426`).

So the repair leaves `encoded` as it is, and uses the mark the pass already writes. A re-split sets `indexed_epoch` to null in the slice's own transaction (`indexing.py:379`), and a publish sets it. `_work_pending` (`indexing.py:850`) also answers yes where a live row is `encoded`, `chunked` and `indexable` and has no `indexed_epoch`. The mark is a stored one, so a rebuild that fails between its slices and its publish leaves it for the next.

Run over 300 files stamped plain (second follow-up, `mark.py`):

| | On the scanned side before the publish | Marked before the publish | Dead chunk ids after |
|---|---|---|---|
| the pass as it stands | no publish | 300 | 900 |
| `encoded` cleared | 300 | 0 | 0 |
| the mark read | 0 | 300 | 0 |

With the mark, a `search` and a `grep` before the publish found their file, and a rebuild after it built no epoch, since no row was left marked. Until the publish `grep` reads the old postings, which are still true, and `search` answers a re-split entry from its live body, as it does after a raise of the generation (`tests/storage/database/test_search.py:1352`).

The added read is one a rebuild, joins no slice, and is made only where the rest of `_work_pending` found nothing. No index serves it, so on a steady store it visits the entries once, as the probe for stale stamps does today.

**What an operator sees.** One `WARNING` a storage, on `vfs.storage.backends.database.engine`'s logger, as the generic dialect has. It says that no grammar worker can be started, why, and that files are split as plain text without references until a rebuild on a host that can. Each pass that met it also answers one record: kind `unavailable`, severity `warning`, data `{"leg": "grammar", "unparsed": 12, "reason": "..."}`. The reason is one of the pool's own sentences and holds no path.

Not chosen: failing the pass. The files would then be found by no index at all, for want of better cuts.

Not chosen: a stamp by host. Two hosts would take turns for ever.

### 8. What each caller does with a fault

- **Chunks.** The body takes the plain splitter, as a body the kernel declines does today.
- **A notebook.** It is one body, so one request holds every cell that is over one chunk. On a fault every cell is split plainly, each as its own cell, so line numbers hold. Notebooks go beside the other files in one call of `ask`.
- **References.** The body gives none. A list that ends where a fault fell would look complete.
- **Imports.** The body gives no rows.

The entry is stamped as current. It is not parsed again until its text or the generation changes, so one hostile file costs one death and not one a pass. The other side of that rule is under "Accepted limits".

Reason for one request a notebook: held to its own bounds, each cell would be a body, and a notebook of 128 slow cells of 16 KB could take 128 deadlines in turn. The bounds of decision 5 then hold for a file, whatever its kind. The spike sent one text a request, so this form is new here.

### 9. YAML stays in the registry, and `CHUNK_GENERATION` is raised to 3

The superseded design took YAML out because its abort could not be contained in the host. A worker contains it. The 2,200-byte body now costs one restart.

**What changes in the cuts, exactly.** Of 41,329 ordinary files, 41,327 are cut as today, span for span. Two are widened, both `.yml`: the grammar ends its tree early on them, and the text after that is in no chunk today (second follow-up, `places.py`). The references of all 1,558 ordinary Markdown files and the imports of 1,553 Python files were equal, row for row (follow-up, `refs.py`). The line stored with a reference is the one its destination starts on. It differs from today only for a code span whose path is on a later line than its backtick, and an empty destination is left out. Neither is worth a raise, so `LINK_GENERATION` stays 2, and such a file is mended when its text changes. `tests/models/fixtures/chunking/expected.json` is not regenerated, and a difference there is a defect of the build.

**Why the generation is raised.**

- The stamp says how a file was cut. The widened spans, and the plain cut of a body that meets a bound, change how some files are cut. One stamp over two cuts would be false.
- A stored YAML file of more than one chunk that holds template lines can lack most of its text in `search`. No later edit is sure to come and mend it. A raise mends every such file.
- The project is before its first release, so there is no stored corpus to protect. The split of every file is paid once, inside a rebuild that visits every file anyway.

**What the raise costs**, once, at 10,000,000 files:

| | Cost |
|---|---|
| parses through the worker | about 4 hours on four lanes, at the ordinary corpus's rate of 1.5 ms a file |
| slices | about 40,000 at the median file of 4 KB, where 256 entries fill one; about 230,000 at the ordinary corpus's mean of 24 KB, where 1 MiB does |
| workers started | 4, and one for each file that ends its worker: at one file in a thousand, 10,000 more and under two minutes |
| chunk rows | about 100,000,000 deleted and written again; not measured |
| embeddings | only chunks whose text changed; an equal chunk keeps its vector by its hash |

It is spent across slices, each its own transaction, and a rebuild that stops part way goes on from the files still stamped 2.

**What a reader sees while it runs.** The index's fingerprint holds the chunk generation, so the published index is out of date from the first start of the new version.

- `grep` reads the gram half of the fingerprint, which does not move, so it goes on reading the published index.
- `search` ranks from the published index, and answers a file already split again from its live body. A YAML file with missing text is still not found by that text until the publish.
- Both answer in full while no more than 25,000 written files await the index. Past that they answer in part and say so. The rebuild is therefore run when few files are written, and no large batch is started until it publishes.
- `refresh` answers `unavailable`, "run rebuild", until the rebuild publishes (`indexing.py:542`). Files written in the meantime stand on the scanned side. So the rebuild is run at the upgrade and not left for the night, and the production page says so.
- On SQLite a write waits as decision 10 says, and a run of ordinary slices keeps it out for longer.

Hosts of the two versions on one database split each other's files again at each rebuild. That is so at every raise, and a fleet is upgraded before the rebuild.

The grammar for YAML does cut worse by one measure, 13.3% of its cuts inside a line against 0.3% for the plain splitter (study 01, section 7). Whether that matters to a search was never measured. It is [a draft of its own](../2026-12-24-yaml-is-split-as-plain-text/spec.md).

Not chosen: leaving the generation at 2, which keeps the missing text missing.

### 10. The split stays inside SQLite's writer transaction

The pass reads a slice, splits it and writes it in one transaction, and on SQLite that transaction holds the database's one writer from its start. It is so today, and this work does not change it. A write begun during a 9.5-second split waited 9.7 seconds (study 02, section 1). The ruling that a write waits at most half a second is therefore not met on SQLite, before this work or after it.

**A slice stops handing out bodies after a second.** `SLICE_SECONDS: Final = 1.0` in `indexing.py`. `ask` takes it as an argument, and mints a `Deadline` when it hands out the first body. Once that has passed it hands out no other. The entries whose bodies were not all handed out leave the slice, are not written, and are carried in the cursor as the byte cut's are today (`indexing.py:334`). No file is cut differently for it, and nothing is stamped.

- **The order.** Each entry's requests stand together, its chunks and then its references, and lanes take them in order. So what was not handed out is the end of the slice, and the cursor's one place in the id order still serves. This is why the pass makes one `ask` for a slice and not one for chunks and one for references: the second would come after the second had passed, and every Markdown file would leave the slice.
- **Progress.** The first entry that has a request gets all of its requests handed out whatever the time, so each slice moves the pass on. A slice cut in the middle of an entry has parsed at most one body for nothing.
- **The cursor.** `chunk_dirty` writes `next_after` and `next_pending` after the split and not before it, from the entries that were kept.
- **An ordinary slice** takes about a tenth of a second and is never cut. On a loaded machine a cut costs a transaction and a second read of at most 1 MiB.

**A cut slice lets the waiting writer in.** SQLite gives a writer that waits no place in a queue: it asks again, at most 100 ms apart. A pass that begins its next slice at once takes the writer back before it asks. This was run, with ten slices that each held the writer for a set time (second follow-up, `turns.py`):

| Each slice holds | A write begun during the first | With 0.15 s between slices |
|---|---|---|
| 1 s | waited 10.0 s, for all ten | waited 0.9 s, for the first |
| 11 s | `conflict` after 20.3 s | waited 7.5 s, for the first, and succeeded |

So a shorter slice alone would shorten no wait. Where an `ask` has outlasted `SLICE_SECONDS`, `_chunk_pass` sleeps `WRITER_TURN`, 0.15 seconds, after the slice's commit, with no transaction open. It does so on both engines, since a second fact in the dialect's profile is not worth 0.15 seconds after a slice that took more than one. An ordinary slice is followed by no wait: 40,000 of them would add 1.7 hours to a corpus split again. A run of ordinary slices therefore still keeps a waiting write out, as it does today; ten of 0.1 seconds held one for 1.2. That is for the draft named below.

What a slice can now hold the writer for:

| Slice | Two lanes or more | One lane |
|---|---|---|
| ordinary, 256 files of 4 KB | about 65 ms on four | about 220 ms |
| ordinary, 1 MB of text | about 100 ms on four | about 220 ms |
| the first of a pass | about 10 ms more, for the starts | the same |
| one file that stalls, a body or a Markdown file | at most 11 seconds | at most 11 seconds, and 20 for a Markdown file that is the slice's first, which stalls twice |
| any number of files that stall | at most 11 seconds | the same as one |
| a worker's start that never says hello | at most 10 seconds more, once a pass | the same |

Eleven is `SLICE_SECONDS` and one deadline: the last body handed out may stall for all of its own. A Markdown file is parsed twice, and with two lanes the two requests run beside each other. A pool narrowed to one lane by a shortage has the last column's holds.

Before this work a stall had no bound, and an abort ended every caller. The worker is slower than the host in one respect: a machine with more than four cores split an ordinary slice faster than four lanes do. Both stay near a tenth of a second.

What is left is one deadline. A shorter one would cut ordinary files plainly: half a second would cut at least ten of 41,329 on an idle machine, and more on a busy one. The change that ends the hold is [a draft of its own](../2026-12-24-the-pass-splits-text-outside-sqlites-writer-transaction/spec.md).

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

Reason: with no patch, all 45 hostile bodies were contained (study 02, section 8), and again with the changed answer, but for the one imports body, whose rows the second spike does not carry (`hostile_places.py`).

## Accepted limits

- **The worker contains a fault and is no sandbox.** It runs as the host's user, with the host's files, network and environment. A body that takes control of the parser has what the host has. What would address it is a sandboxed child, which is a different mechanism on each platform, or the parser compiled to WebAssembly behind the same seam. The second was weighed and not built, because its speed, its first start and its memory on Windows are not known (study 02, section 10). `GrammarPool` is where either would attach.
- **A body can be cut plainly for a cause that is not its own, and it stays so.** Three causes reach a body in flight: a machine so loaded that the deadline passes, a host that is paused for longer than the deadline, by a frozen container or Ctrl-Z, and a worker ended from outside, for memory. One file of 41,329 did not finish in 10 seconds with 16 other busy processes on four cores. The entry takes the ordinary stamp, so no rebuild mends it. It stays so until its text or the generation changes. Its chunks hold the whole text; a Markdown file has no references. What an operator sees is the pass's record: `died` or `deadline` against grammars that gave none before, on a pass that ran while the machine was busy. The record names no file. Writing the file with changed text has it parsed again. No repair pass is made for these, because the same stamp is what stops a hostile file from costing a death at every pass.
- **A worker can end between the lane's look and the send.** The body is then `died` though it was not at fault. The gap is a few microseconds.
- **A caller can still slow the pass.** A thousand stalling files a day cost about 44 minutes on four lanes. Rate is a matter for quotas.
- **A fork in the moment of a start keeps copies of a worker's pipes.** The worker then outlives a host that is killed, until the forked child ends. A lock held from the start to the record would close the moment, and every fork of the host would then wait for a process to start, on a lock the host does not know of. The harm needs a fork by another thread within that moment and a host that is killed later, so it is accepted.
- **The offload thread waits.** A split holds one thread of the offload pool, as now. On a host with one core that is the only one, and other hops queue behind it, for at most the one-lane holds of decision 10.

## What differs by platform

One mechanism serves all three. The tests below run on each unless the table says otherwise. They read no `/proc`, send no signal on Windows, and never ask whether a process id is alive.

| Behaviour | What differs | The test that proves it |
|---|---|---|
| An abort | SIGABRT on POSIX, an exit code on Windows | `test_each_ending_names_its_body[abort]` |
| A stack overflow | a signal, or an exception code | `[overflow]`; and `test_the_stack_is_the_stated_one`, where 60 KB of OCaml comments parse, which a 2 MiB stack does not allow |
| The heap exit | none expected | `[memory]` |
| Ending a stalled worker | SIGKILL, or `TerminateProcess` | `[deadline]`, over a body that is truly in a parse |
| A worker ended from outside | a signal, or an exit code | `[outside]` |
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
| a hostile file, taken as one in a thousand | 1,050 deaths of about 10 ms: 11 seconds; if every one stalls, 2.9 hours of lane time, 44 minutes on four lanes, and at most 1,050 waits of 0.15 s, under 3 minutes |
| a partial pass, 96 a day | at most 4 starts: 4 seconds a day |
| an index visit, 11,000,000 a day | nothing: an unchanged file is not parsed |
| a 10,000-file batch | nothing in the write; under a second of round trips in the pass after it |
| the generation raised to 3, 10,000,000 files, once | about 4 hours of parses on four lanes, in 40,000 to 230,000 slices, with `refresh` refused until the publish (decision 9) |
| a file indexed by a host with no worker and repaired later | split and indexed twice, and embedded twice where its chunks differ |

**A mixed fleet.** The last row is paid again for each file a host with no worker indexes. If such a host ran every partial pass, the day's 1,050,000 changed files would be split twice: about half an hour of the nightly rebuild on four lanes at the ordinary corpus's rate, and up to as many files embedded a second time, which is the larger bill where a provider charges for it. The index is built whole each night in any case. A fleet should run its passes on hosts that can start a worker, and the production page says so.

- **Memory.** A worker's measured peak was 351 MB, with its parser capped at 256 MB. Four are 1.4 GB, for the length of a pass, and for each pass that runs. The host holds none of the trees. It holds each body's answer, 4.1 MB at the most seen, and the rows it reads off the body, whose contexts are now one string a line.
- **Statements.** One read more a rebuild, where nothing else calls for an epoch, for the mark of decision 7. A refresh and a slice gain none, and no parameter list grows.
- **Locks.** None new. Decision 10 states the one that exists, and bounds it.
- **The wheel.** About 50 KB more in a 97 MB extension.
- **The host's threads.** At most four, for the length of one slice's split. The list in `offload.py`'s docstring gains them, and loses the parse from what rayon runs.

## Left as it is

- [`upstream/`](upstream/README.md), six reports drafted and not filed. Two faults have no draft there: the overflow when the core releases its parse stack, and the recursion in five scanners (OCaml, Perl, Elm, Svelte, F#).
- `spikes/01/` to `spikes/03/` and study 01, which hold the evidence of the superseded design.
- `CHUNK_SLICE_ENTRIES` and `CHUNK_SLICE_BYTES`, and the 2 MiB an indexable body may have.
- A stored body that is not UTF-8, which is [its own draft](../2026-12-24-a-pass-survives-a-stored-body-that-is-not-text/spec.md).
- The shell's WebAssembly runtime and the programs. Neither parses with a grammar.

## Tests

Each is written first and seen failing. Each reads a state or a count, and none a time. A test whose failure would end or hang the test run works in a child process.

### Support

`_unbounded_budgets` in `tests/conftest.py` sets `SLICE_SECONDS` and the pool's deadline to infinity for the session, and a test of either names its own. `tests/conftest.py` gains a session fixture, `grammars`: one `GrammarPool` of one lane for each pytest worker, made at first use. It serves every test that splits text without a pass. `tests/support/hostile_bodies.py` holds the builders of the few bodies named below. The full set of 45 stays a script, [`spikes/04/hostile_set.py`](spikes/04/hostile_set.py), and [`spikes/05/hostile_places.py`](spikes/05/hostile_places.py) for the changed answer. Each takes about 90 seconds, and each is run by hand when tree-sitter or a grammar is upgraded.

### New: `tests/test_grammar.py`

- `test_each_ending_names_its_body`, one case an ending. One lane; the hostile body between two ordinary ones. The fault is as named, the two ordinary answers are equal, round trips are 3, and starts are 2, or 1 for `reads`. The bounds are the pool's arguments, and a case that gives its own proves the same ending sooner.

| Case | Body | Bounds given | Fault | Seconds, in the spike |
|---|---|---|---|---|
| `abort` | `"- "` 1,100 times, as YAML | the shipped | `died` | 0.03 |
| `overflow` | 2 MB of `(*` as OCaml | the shipped | `died` | 0.03 |
| `memory` | 32 KB of `a<` as Java | the shipped | `memory` | 0.22 |
| `reads` | 16 KB of prose as Lua | 2,000 reads | `reads` | 0.03 |
| `deadline` | 12 KB of `a<` as reStructuredText, which parses for seconds | a clock that stands until the body is in flight and then moves by the deadline | `deadline` | 0.03 |
| `outside` | the same, ended through its `Popen` while in flight | the shipped | `died` | 0.02 |

- `test_the_shipped_bounds_reach_a_worker`: the command line of a default pool holds the three shipped bounds.
- `test_a_worker_that_died_idle_blames_no_body`: the test ends the worker and waits for it between two bodies. The next body has its rows, no fault is counted, and two workers were started.
- `test_many_lanes_name_every_culprit`: 256 bodies on four lanes, every eighth the YAML one. The 32 are named, round trips are 256, starts are from 32 to 36.
- `test_a_deadline_ends_a_worker_that_never_answers`, which stops at the exact instant, and `test_a_clock_that_stands_ends_nothing`, as decision 5 describes.
- `test_a_count_gives_one_answer_whatever_the_order`: ten bodies, two stopped by the read count, in two orders on one lane; the answers are equal body for body.
- `test_a_stopped_parse_leaves_the_next_body_alone`: a body stopped by the count, then an ordinary one of the same grammar; its rows are as they are alone, and one worker was started.
- `test_a_notebooks_cells_share_one_request`: 40 cells of prose as Lua, each of which parses alone, stop together with `reads`; round trips are 1.
- `test_an_answer_that_does_not_cut_the_body_is_garbled`, one stand-in each: a gap between spans, an overlap, two neighbouring spans that fit one chunk together, an empty span, a place past the end, one that ends before it starts, one inside a character, text left out before the first span, text left out after the last, no spans for a body with text, references out of order, a count that disagrees with the length, and a length over the cap, whose bytes are never sent. Each is `garbled`, and its worker is replaced.
- `test_a_sound_answer_is_never_garbled`: bodies whose grammar skips text or stops early, each cut whole. A byte order mark, a continued line first in C, a zero-width space first in JavaScript, a body of white space, and `a: 1\n%b\nc: 2\n` with 600 lines after it as YAML.
- `test_an_answer_carries_no_text`: 64 KB of `` `/` `` on one wide line. The answer is 8 bytes a reference and its head, the references equal the oracle's, and they share one context object.
- `test_a_spent_slice_hands_out_no_body`: one lane and a clock that passes `SLICE_SECONDS` at the second body. Two of five bodies are sent, the other three are answered as not handed out, and the first entry's two requests are both sent when the clock passes at the first.
- `test_no_interpreter_starts_nothing`, one case each: a frozen host; an executable named `uwsgi` with no Python beside it; a directory named `python` with none. `interpreter()` is `None`, no process is started, and the answer is `NoWorker`. A third case, `uwsgi` with a Python beside it, gives that Python.
- `test_windows_takes_the_console_python`: with the platform, the base executable and a directory of empty files set by the test, `pythonw.exe` gives the `python.exe` beside it. It runs everywhere.
- `test_a_worker_of_another_protocol_is_refused`, `test_a_worker_that_ends_before_its_hello_is_refused`: `NoWorker`, and no body is sent.
- `test_a_pool_that_never_had_a_worker_answers_none`, one case each for the four error numbers of a shortage, another error, a missing hello on the moved clock, and a thread that cannot start: the answer is `NoWorker`, and one start was tried.
- `test_a_pool_that_had_a_worker_raises_a_shortage`, the same cases after a body was answered: `ask` raises `WorkerShortage`.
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
- `test_an_able_host_repairs_plain_chunks_once`: after that store, an able rebuild splits exactly the plain-stamped files, and every chunk id in the published index names a live chunk row. Between the last slice and the publish, at the seam `rebuild:before-publish`, the count of live file rows that are not `encoded` is 0, and the count with no `indexed_epoch` is the number of files repaired; after the publish both are 0. A second able rebuild and a rebuild with no worker each split none.
- `test_a_repair_that_dies_before_its_publish_is_finished_by_the_next`: a rebuild fails at that seam; the next splits nothing, publishes, and leaves no dead chunk id.
- `test_a_file_of_generation_2_is_split_again_and_holds_all_its_text`: a YAML file of 3 KB whose first line is `{{- if .x }}` and an ordinary Python file, each stored with the chunks and the stamp `rust:2` the shipped code gives them; for the YAML file that is one chunk of 2 bytes. A `search` for a word of its last line finds nothing. One rebuild splits both, stamps both `rust:3`, and publishes. The YAML file's chunks, joined in order, equal its text byte for byte, and the `search` finds it. The Python file's chunks are as they were. A second rebuild splits none.
- `test_a_steady_rebuild_does_not_ask_for_a_worker`: no process is started, and the statements are those of today and the one read of the mark.
- `test_a_slow_slice_is_cut_and_its_rest_carried`: one lane, six files and a Markdown file, and a clock that passes `SLICE_SECONDS` at every second body. The slices are the number the clock gives, `WRITER_TURN` was waited after each cut slice and after no other, no body is sent twice but the one of a file cut between its two requests, and the chunk rows and edges equal those of a pass under a clock that stands.
- `test_an_empty_slice_never_happens`: the clock passes at the first body of every slice; each slice commits at least one entry, and the pass ends.
- `test_a_shortage_fails_the_pass_and_keeps_what_was_done`: the second slice's start fails with `EAGAIN`. The answer is `unavailable` and retryable, the first slice's entries are chunked, the rest are pending with no plain stamp, and the next pass finishes.

### New: the rule that the host never parses

- `tests/test_native.py`, `test_the_extension_offers_no_parse`: the public names of `_native` are the written list. `test_the_worker_loop_refuses_a_host`: in a child that imported vfs, `_native.grammar_worker(...)` raises `RuntimeError` and the child goes on to exit with status 0.
- `tests/lint/test_code_shape.py`, `test_only_the_worker_parses`: the lint of decision 1. It leaves out each file's `#[cfg(test)]` part. `LAYERS` gains the rung of `vfs.grammar`.

### Changed

- `tests/test_native.py`: `TestChunkSeam`, `TestPythonImports` and `TestPythonIdentifiers` call the fixture. `TestMarkdownNesting` and `TestPythonNesting` move to `tests/test_grammar.py`, ask the pool, and assert that no worker ended; they need no child of their own. The protocol test takes the new number and the new list.
- `tests/models/test_chunking.py`, `tests/models/test_links.py`, `tests/models/test_models.py`: the splitters take the fixture. No expected value changes.
- `tests/storage/database/test_indexing.py`: the generation tests read `_stale_generation`'s new argument. No expected value changes.
- `tests/models/test_chunking.py`, the stamp test: `rust:3`.
- The crate's unit tests in `chunk.rs`, `links.rs` and `imports.rs` call the single functions where they called the batches, and read rows through `cuts.rs`. Those of `worker.rs` read blocks at every offset of text with characters of two, three and four bytes, and count a read limit of a few. They run under `cargo test -p vfs-core`, which no workflow runs.

### What the suite gains

- The six endings take about 0.2 seconds in all, 18 bodies and 11 starts. No test of this work is marked `slow`, and none needs to be.
- The new files send about 600 bodies and start about 150 workers, by a count of the list above: under two seconds of process time, spread over the pytest workers. The tests that start a host in a child add one import of vfs each, about 0.6 seconds, five in all.
- The passes the suite already runs were counted (follow-up), over every test file that names a rebuild, a refresh or a splitter: 6,100 tests, with the server legs left out as they are by default. They run 1,075 chunk passes, of which 293 hand a body to a grammar, in 27,984 bodies. With four lanes that is at most 632 worker starts, about 6 seconds of process time spread over the pytest workers. The other 782 passes start nothing.

### The gate

`uv run pytest`, `ruff check`, `ruff format --check`, `ty check`, `cargo test -p vfs-core`, `scripts/ci.sh` with its wheel budget, and `scripts/docs.sh check` for the docstrings. Coverage counts the host's side alone: the worker's Python is a string of a few lines, and branches for one platform carry a `pragma: no cover` that names the platform. The pull request is marked ready when the three checks above are green.

## Scope

**In**, in five steps, each of which leaves the tests it touches green.

1. `worker.rs`, `grammar_worker` with its refusal, the new protocol number, `cuts.rs`, `src/vfs/grammar.py`, the hostile bodies and `tests/test_grammar.py`. The host's functions still stand and nothing calls the pool.
2. The callers: the splitters, the link extractor, `_assess_and_split` and `_chunk_pass` take the pool; a slice becomes one `ask` in entry order and a notebook one request; the slice's second and the writer's turn; faults are counted and recorded. `_SPLIT_BATCH_BYTES` leaves, since a slice is already smaller. `CHUNK_GENERATION` becomes 3, with the first pass that cuts through the worker. The changed tests take the fixture. The hostile pass goes green.
3. The host's three functions, their seam, stubs and rayon batches leave. The written list, the refusal test and the lint go in.
4. The host with no worker: the plain stamps, the accepted stamps, the repair and the mark it is found by, the warning and its record.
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
- `documentation/how-to/take-vfs-to-production.md`: an index pass starts up to four short-lived Python processes of up to 400 MB each, the measured peak of 351 rounded up. Four workers and their memory are for each pass that is running, and a host that runs passes side by side multiplies them. A container needs the memory and the right to start processes; a limit it always meets gives plain chunks. A frozen application, or a sandbox that forbids processes, gets plain chunks and a warning, and a rebuild on a host that can start them repairs it. A fleet should run its passes on hosts that can. A file cut plainly under load stays so until its text changes, and what in the pass's record shows it.
- The same page: after the upgrade, run `rebuild` once every host has the new version. Until it publishes, `refresh` is refused, and it splits every file, about 4 hours of parses at ten million files on four lanes. `grep` and `search` answer in full while no more than 25,000 written files await the index; past that they answer in part and say so. The rebuild is therefore run when few files are written, and no large batch is started until it publishes.
- `chunking.py`, the comment or docstring at `CHUNK_GENERATION`: generation 3 widens a cut over text the grammar left out.
- `documentation/reference/python-api/results.md`, "What an Index Pass Returns": the two records of the grammar.

## Not checked

- macOS and Windows, in every part. The `engines` jobs are the first run there. Three things to look for: the 60 KB OCaml body needs under 280 bytes of stack a level, which holds on Linux; macOS may write a crash report for each death and delay it; an antivirus may slow a first start on Windows.
- The multi-part request, the import rows as places, the loading by file inside the whole pool, `SLICE_SECONDS`, `PoolStopped` and the plain stamp. The spikes had one text a request, a path entry, and none of the rest.
- The writer's turn on Windows and macOS, and with several writes waiting at once. SQLite's 100 ms between tries is its default handler's; a build without a fine sleep waits a whole second between tries, and a write there may still miss its turn.
- The cost of the read of the mark at 10,000,000 rows. It is the shape of the probe for stale stamps, which a rebuild makes today.
- A real frozen application, a real application that embeds Python, and the free-threaded build.
- A machine with more than four cores, and more than four lanes.
- Hostile notebooks. Ordinary ones were not run through the worker as one request; 1,486 sets of cells came near no limit in the superseded design's probes.
- The time to delete and write 100,000,000 chunk rows in the one rebuild after the raise.
- Which other grammars end a tree early. In the corpus YAML alone did. The check mends the result whatever the cause.
- Bodies beyond those tried. The point of a worker is that this no longer decides whether the host lives.

## As built

Built on Linux, on a shared four-core machine with Python 3.13. The outcome holds there: every parse of supplied text runs in a worker. macOS and Windows have not run it yet.

### Departures

- **`cut_spans` takes a list of bodies and the chunk size.** A notebook is one request of several parts, so its answer is checked against all of them at once. The chunk size decides which span is marked as over one chunk.
- **The extension offers one constant more, `GRAMMAR_HEAP_STATUS`,** so the status that means a full heap is written once.
- **The bounds are three plain arguments of `serve`, and the heap's status stands in `cuts.rs`.** The binding then names `GRAMMAR_NAMES` and `serve` alone of the parsers' files, which is what the lint holds.
- **A worker that cannot read its request, or that panics, exits 70,** and the fault is `died`. A body that is not UTF-8 is a caller's mistake that the answer's check finds, and it is `garbled`.
- **The first worker of a pool is started alone,** and the other lanes begin once it has said hello. So a host with no worker tries once and not four times.
- **The host asks no parse for a grammar the extension does not know, nor for the references of a blank body.** Neither can have an answer worth a round trip, and a pass with nothing to parse starts no worker.
- **`ended_with_the_caller` was added in `attempts.py`.** On SQLite an attempt runs in a task that a cancellation does not reach until it ends, so the `finally` of decision 6 would have waited for the worker's deadline. The attempt now registers `GrammarPool.stop`, and the cancellation calls it at once. The first run of the cancellation test hung without it.
- **`slow` is measured from before the ask,** so it includes the start of the first worker. The clock of the ask itself starts at the first body, as decided.
- **`extract_link_work` became `needs_links` and `plan_links`,** since the parse now happens between the two.
- **`SplitPlan` and `ReferencePlan` are new names** for what a body asks and how its answer becomes pieces or references.
- **Where a row bears a plain stamp, the slice itself decides what is current.** It asks `able()`, whatever the cursor holds, so a refresh and a rebuild read such a row the same way. The cursor's accepted stamps serve the statement alone.
- **An entry keeps its plain stamps while anything it keeps bears one.** The spec said what a request answered `NoWorker` gives. A skipped entry asks nothing, and the ordinary stamps would have hidden it from the repair for good.
- **The two records of the grammar never meet in one pass.** A pool finds out that it can start no worker before any worker has read a body, so the record of decision 11 that would carry both sets of keys cannot arise and is not built.
- **The parameter that shortens a request's deadline is `request_seconds`,** since the tree's lint keeps `deadline` for a `Deadline`.
- **The hostile pass runs with a bound of 2,000 reads and an OCaml body of 1 MB.** At the shipped bound its Lua file takes 2.9 seconds, and a body of 2 MB with a word after it is past what is indexed.
- **The test on the synchronous face runs the storage's own `rebuild` on the face's loop,** because the face has no `rebuild`.

### Checks

| Check | Result |
|---|---|
| `tests/test_grammar.py`, `tests/test_native.py`, `tests/storage/database/test_grammar_pass.py` | 213 passed |
| The test files the change touches, `tests/models` whole, and eighteen storage files that run a pass or a read of its index, on SQLite | 2,472 passed |
| The storage files the change touches, on Postgres 19 | 190 passed |
| `tests/lint` and `tests/documentation` | 100 passed |
| `cargo test -p vfs-core` | 193 and 2 passed |
| `ruff check`, `ruff format --check`, `ty check` over `src/` and `tests/` | clean |
| The API export of the docs, written to a scratch file | 179 names, no error |

The three files that hold the pool, the pass and the attempts were run 38 times more on four pytest workers, and passed each time. Two hangs before that were a fault of one test, which read two words from two processes whose prints could mix; each word is now one write.

Line coverage by the touched tests is 100% for `grammar.py`, `chunking.py`, `chunk.py`, both `links.py` and `attempts.py`. In `indexing.py`, `maintenance.py`, `engine.py`, `native.py` and `offload.py` each line this work added is covered; what those tests leave uncovered there is older code that other test files cover. No pragma was added but two on functions that run only in a forked child, in the tree's own form for that shape, pinned by a test in a child process.

### Measurements

Each was run on the built code.

- **Ordinary files are cut as stated.** 40,677 files, 969 MB, went through the shipped pool and through an extension that still parses in the host: the list of the study, less the 652 files that stand in another checkout of this repository. No parse failed. Two files are cut differently, the two `.yml` files named in decision 9. The references of 1,448 Markdown files and the imports of 1,217 Python files are equal row for row. The splits took 61.6 seconds on four lanes, 43,342 round trips and 4 starts.
- **The endings.** Each body stood between two ordinary ones on one lane, and both were answered. A death, by abort or overflow, took 0.02 to 0.05 seconds; a full heap 0.06, and 0.18 at the shipped cap; reads 0.03, and 2.85 at the shipped count. Starts were 2 where the worker ended and 1 for the reads. A worker that never answers ended at its deadline.
- **Round trips and starts.** Forty bodies with none and with three hostile ones, over one, two and four lanes: round trips were 40 every time, and starts were 1, 2 and 4, and 4, 5 and 7, which is `min(w, n) + h`.
- **The writer on SQLite.** Ten slices that each held the writer for 1.05 seconds: a write begun during one waited 0.8 seconds, for that slice alone. With no turn it waited 5.1 and 6.2. With 11 seconds a slice it waited 7.5 and succeeded.
- **A steady rebuild** sent 39 statements before the plain stamps existed and sends 40, and starts no process.
- **What the suite gains.** The files of the second row closed 867 pools, of which 211 had a body, with 12,514 round trips and 403 starts. The three files of this work send 1,287 bodies and start 159 workers, those of hosts in child processes left out.

### Not run here, and what runs it

| Not run | The check that runs it |
|---|---|
| macOS and Windows | `engines (macos-latest)` and `engines (windows-latest)`, in their step "The grammar workers" |
| Python 3.11, 3.12, 3.14 and 3.15, the whole suite, and its 100% coverage | `test`, whose 3.13 leg holds the coverage |
| Postgres 15 to 18 | the dialects workflow |
| The docs site's build, its links and its terms | the `Docs site` workflow |
| The crate's own tests | no workflow; they were run here |

### What CI's first run and the code review found

The run was of `477508a7`. `lint`, the docs site and every Postgres leg were green, and the `test (3.13)` leg held 100% coverage. Three legs were red: `engines (macos-latest)` with 111 passed and 2 failed, `engines (windows-latest)` with 109 passed and 1 failed, and `test (3.13)` with 17,194 passed and 2 failed. [The code review](reviews/2026-12-24-code-review.md) names each cause, and its dispositions say where each is closed.

- **macOS sends SIGPIPE to the process,** so the thread's mask did not hold it, and a host with the signal at its default ended. The write end of each worker's pipe is now told to raise none. The branch is reached on Linux by `test_a_darwin_pipe_is_told_to_raise_no_sigpipe`, and `test_a_dead_worker_raises_no_sigpipe` on macOS is the proof. macOS has not run it since.
- **A nesting level takes under 68 bytes of stack in CI's builds, against 80 in the build measured here.** The stack test asked for an overflow of 2 MiB and got none. It now gives 256 KiB, on which an ordinary body parses first.
- **The list of files that start a thread, in `tests/test_sync.py`, lacked `grammar.py`.** It was not run here before the push.
- **The interrupt test had no body in flight.** It has one now, and fails where the stop is taken out of `_run`.
- **A lane that raised in the middle of an answer kept its worker,** and the next body would have read the rest of that answer. The worker is now ended.
- **`MAX_BODY_BYTES` was read by nothing.** A body over it is now answered `reads` and never sent, since four bytes hold a frame's length and such a body is over the count of reads in any case.
- Two mutants that had survived now fail a test each: an answer that comes as its deadline passes, and the core file.

After these, the seven targets `tests/test_grammar.py`, `tests/storage/database/test_grammar_pass.py`, `tests/storage/database/test_attempts.py`, `tests/test_sync.py`, `tests/test_native.py`, `tests/lint` and `tests/documentation` gave 599 passed, and `grammar.py` stands at 100% by its own tests.

The number of the protocol, 26, is also taken by work on another branch that is not on `dev`. Whichever lands second takes the next free one.

## One line

Every parse runs in a small Python child that holds only the extension, takes one body at a time, answers with places in it and no text, and may die; the host names the body, splits it plainly and goes on, and nothing in the host can parse at all.
