# A pass survives a file its grammar cannot parse

A draft, rewritten on 2026-12-24 after [study 01](studies/01-what-bounds-a-parse-and-what-contains-an-abort.md). It is not reviewed, and nothing is built. It was checked against `a484f37d`, which holds all of `dev` at `58652417` and adds the study. It serves no roadmap story. It answers findings H1 and H2 of the code review of `agents/2026-12-24-a-pending-file-is-narrowed-by-its-signature-and-ranked-by-its-chunks`, which is on its own branch: that work took the grammar off its write path and left the pass as it was.

Three ways were open: limits inside the process, a worker process, and no grammars. The first is ruled: limits inside the process, a small patch to tree-sitter carried in this repository, and YAML split as plain text. Its accepted weakness is stated here once. It fixes what was found. A fault nobody has found in a grammar's C code can still end the process. A worker process is the only complete containment, and it is not in this work.

A figure marked **follow-up** comes from probes run while this draft was written, after the study. They ran on the study's corpus of 41,329 ordinary files and its hostile bodies, on 64-bit Linux, three processes at a time. Every other figure is the study's. The probes are in [`spikes/02/`](spikes/02/README.md), whose table names the command behind each figure.

## The outcome wanted

A `refresh` or a `rebuild` finishes whatever files the corpus holds.

- No body found that a caller may write ends the process, takes memory without bound, or holds a parse past a stated count of work.
- A file that passes a limit is split by the plain splitter, and the pass goes on. `grep` and `search` find the file.
- Ordinary files are cut as they are today. The limits stop 5 of 41,329.
- The pass says how many parses it stopped, and why.

It is seen in counted tests: states, stop reasons and chunks, never seconds.

## Builds on

- The chunk pass and its splitter, built on `dev`: `src/vfs/models/chunking.py`, `src/vfs/models/chunk.py`, `src/vfs/storage/backends/database/indexing.py`.
- The kernels that parse, built on `dev`: `crates/vfs-core/src/chunk.rs`, `links.rs` and `imports.rs`.
- The generation law, built on `dev`: a raise of `CHUNK_GENERATION` (`chunking.py:176`) makes stored chunks stale, and the next rebuild splits them again.
- The build of the extension on Windows and macOS in continuous integration, built on `dev`: the `engines` job of `.github/workflows/test.yml:130`.

It waits for nothing. Three pieces of work in flight touch the same files. The pending-file branch and the branch stacked on it, `claude/search-file-carries-every-ranked-chunk`, raise the kernel's protocol to 27. The branch `perf/arch-3-path-ordered-search` changes `chunk.rs`, `python.rs` and `indexing.py` and raises it to 26. Whichever lands second takes the next free number and joins the two changes; no decision here depends on the order.

## Terms

- **Grammar**: a tree-sitter parser, named by a file's extension. The pass parses a file with it and cuts chunks at the tree's nodes.
- **Core**: tree-sitter's own C library, which every grammar runs on.
- **Scanner**: the hand-written C part some grammars carry beside their generated tables. The core asks it to save its state into a buffer of 1,024 bytes, and to load it again.
- **Plain splitter**: `split_with_line_ranges` (`chunking.py:230`), which cuts on blank lines, lines and spaces and reads no grammar.
- **Callback**: the core's call to its host, once in every 100 operations of a parse.
- **Read**: one request by the core for the next piece of the body, answered with about 1 KB.
- **Recovery**: one entry of the core into its error handler, `ts_parser__handle_error`.
- **Limit**: the most of one count a body may spend. Seven counts have one.
- **Meter**: the running counts of one body. Every parse of the same body draws on the same meter.
- **Stop**: a parse ended because its meter passed a limit.

## What the code does today

- `split_one` parses with no limit of any kind (`chunk.rs:122`). So do the Markdown link extractor, once for the blocks (`links.rs:120`) and once for each inline node (`links.rs:153`), and the Python import reader (`imports.rs:90`).
- A body of at most one chunk, 2,048 bytes, is never parsed for chunks (`chunking.py:301`). The largest is 2 MiB (`indexing.py:123`). The link extractor has no size gate.
- A parse that returns nothing falls to the plain splitter (`chunking.py:310`). A parse that ends the process, or takes all memory, has no fallback.
- The core asserts that a scanner saved at most 1,024 bytes. It checks after the scanner has written, so a longer state has already overwritten the parser's next field. With assertions compiled out the same body ends in a segmentation fault (study 01, section 2).
- A notebook is split a cell at a time, one parse a cell (`chunking.py:378`), and the notebook itself names the grammar of its code cells (`chunking.py:353`).

## The problem

Three scanners write past the buffer. A 2,200-byte `.yaml` file, a 134 KB `.py` file and a 4 KB `.rb` file each end the process with status 134 (study 01, section 2). One such file ends every pass that reaches it, so the index never moves past it.

Many more bodies hold the pass. With no limits, 36 of 1,914 pairs of a grammar and a hostile body ran past 10 seconds, and 3 took more than 2 GB (study 01, section 5). 32 KB of `a<` named `.java` takes 2.3 GB.

Any caller who may write a file can make one. The multiplier is per index visit, about 11,000,000 a day at the reference deployment, and a hostile file costs every later rebuild the same again.

## The surface, before and after

| | Before | After |
|---|---|---|
| `_native.chunk_spans` | `(bodies, *, chunk_size)`; a body gives `rows \| None` | `(bodies, *, chunk_size, together=False)`; a body gives `(rows \| None, stop \| None)` |
| `_native.markdown_refs` | a body gives `rows` | a body gives `(rows, stop \| None)` |
| `_native.python_imports` | a body gives `rows` | a body gives `(rows, stop \| None)` |
| `_native.PROTOCOL_VERSION` and `EXPECTED_PROTOCOL` | 25 | 26, or the next free number |
| `_native.supported_grammars()` | 58 names | 57; `yaml` is gone |
| `split_code_batch`, `split_notebook`, `Chunk.split_batch`, `extract_links` | as they are | one keyword more, `stops: Counter[str] \| None = None` |
| `CHUNK_GENERATION` | 2 | 3 |
| `Maintenance.errors` after a pass with stops | nothing | one `info` record with `data["leg"] == "grammar"` |

A stop is one of seven words: `callbacks`, `error_callbacks`, `recoveries`, `reads`, `scanner_bytes`, `heap`, `scanner_state`. The seam functions of `src/vfs/native.py` and the stubs in `src/vfs/_native.pyi` take the same shapes. No verb, no answer of a verb and no stored row changes shape.

## Architecture

The tree holds no architecture page for the kernels, so the diagram lives here. Solid boxes are built and change in place. Dashed boxes are planned by this spec. Dotted boxes leave.

```mermaid
flowchart TD
    pass["chunk_dirty and _assess_and_split"] --> batch["Chunk.split_batch"]
    pass --> extract["extract_link_work and extract_links"]
    batch --> code["split_code_batch"]
    batch --> notebook["split_notebook: cells together"]
    batch --> plain["split_with_line_ranges: the plain splitter"]
    code --> chunkrs["chunk.rs: split_one"]
    notebook --> chunkrs
    extract --> linksrs["links.rs: block and inline parses"]
    imports["imports.rs: python_imports"] --> bounded
    chunkrs --> bounded["bounded.rs: parse"]
    linksrs --> bounded
    limits["Limits: one table"] --> bounded
    meter["Meter: one a body"] --> bounded
    alloc["Counting allocator, a count a thread"] --> bounded
    bounded --> core["crates/tree-sitter: 0.26.13 and five changes"]
    core --> grammars["56 grammar crates; Ruby pinned to a commit"]
    core -.-> yaml["tree-sitter-yaml"]
    chunkrs -- "a stop" --> code
    code -- "a stop" --> plain
    pass --> record["ChunkCursor.grammar_record"]
    classDef planned stroke-dasharray: 6 4
    classDef retiring stroke-dasharray: 2 3
    class bounded,limits,meter,alloc,core,record planned
    class yaml retiring
```

It composes the Entry and Mount primitives. It adds no table, no column and no statement.

## Decisions

### 1. Every parse has seven limits, all of them counts

Six counts have a number. Each limit is a floor, plus a rate for each whole KB of the body, up to a cap. The seventh, `scanner_state`, is the core's own 1,024 bytes (decision 4).

| Stop | What is counted | Floor | A KB | Cap | Margin over the most an ordinary file spent |
|---|---|---|---|---|---|
| `callbacks` | callbacks | 256 | 192 | 65,536 | 1.9 times |
| `error_callbacks` | callbacks at which the parse is in error | 4,096 | 0 | 4,096 | 3.0 times |
| `recoveries` | entries into the core's error handler | 1,024 | 288 | 16,384 | 2.1 times |
| `reads` | reads | 1,024 | 160 | 32,768 | 2.4 times |
| `reads`, for `d`, `fsharp`, `gleam`, `julia` | | 1,024 | 1,024 | 262,144 | none; five files pass it |
| `reads`, for `markdown` | | 1,024 | 192 | 65,536 | 2.3 times, over the link extractor's parses |
| `reads`, for `rst` | | 256 | 16 | 4,096 | 7.2 times |
| `scanner_bytes` | bytes a scanner saved and loaded | 256 KB | 80 KB | 48 MB | 2.6 times |
| `heap` | bytes the core holds at once | 256 MB | 0 | 256 MB | 1.9 times |

The margins are the follow-up's, over all 41,329 files (`spikes/02/margins.py`). They are one table of `Limits` constants in `crates/vfs-core/src/bounded.rs`, each with its margin in its docstring.

Reason: a clock would cut a file one way on a quiet machine and another way on a busy one, and stored chunks would then depend on the load. A count gives the same cut everywhere. The floor lets a small file parse whatever its shape. The rate follows the body. The cap is what bounds a file of any size.

Five of the 41,329 files stop, four Julia and one F#, all by `reads` and all with syntax errors (follow-up, `spikes/02/`; the same five as study 01, section 4).

The four grammars with a wider limit look far ahead, so their ordinary files read many times more. Wider still would let a hostile file run long for the sake of five.

The table differs from the study's in three places, each because a probe showed the study's form did not hold.

- **Recoveries are new.** The study holds that no count separates some slow steps from ordinary work (its section 4). One does. Rust with an open quote, Elm with `a<` and Swift with `<div>` spend their time entering recovery, 33 to 90 microseconds each time. At 2 MiB the Rust body finished in 35.7 seconds under the study's limits, and stops in 1.7 with this one (follow-up, `spikes/02/`).
- **Scanner bytes count loads as well as saves.** The study counts saves alone. At 2 MiB, minified text named `.xml` took 8 to 10 seconds under the study's limits, most of it in loading. Counting both, it stops in about 1 second (follow-up, `spikes/02/`).
- **reStructuredText has a tighter limit on reads.** Its scanner is slow for each byte. `a<` took 11 seconds inside the general limit and takes under 1 second inside its own, and its ordinary files need no more than 466 reads (follow-up, `spikes/02/`).

Not chosen: a time limit, which Zed, Helix and Neovim use (study 01, section 6). An editor may show a file differently on a slow day; a stored index may not.

Not chosen: the study's five limits alone, for the three reasons above.

### 2. A body's size is not a limit

No body is refused a grammar for its length. The caps of decision 1 bound the work for a body of any size.

Reason: the caps hold where a size gate would only move the edge. With them, 616 parses of 2 MiB hostile bodies, 56 grammars and 11 shapes, all ended: the slowest took 6.5 seconds with three running at once, and that body stopped on `error_callbacks` (follow-up, `spikes/02/`). Ordinary files in that range are real: 0.19% of the files that reach a grammar are over 512 KB, and they parse well. An existing test reads the imports of a 2 MB Python body (`tests/test_native.py`, `blocks-2000`).

Not chosen: a gate of 1,000,000 bytes, which difftastic uses. It would change the chunks of ordinary files and leave a hostile file just below it as costly as before.

### 3. One function owns a bounded parse, and no other code calls the parser

`crates/vfs-core/src/bounded.rs` holds `parser()`, `Limits`, `Meter`, `Stop` and `parse(parser, body, limits, meter) -> Result<Option<Tree>, Stop>`. `Ok(None)` is the core returning no tree for a reason that is not a limit. `chunk.rs`, `links.rs` and `imports.rs` build their parsers with `parser()` and parse with `parse`. Their unit tests that call the parser directly change with them.

The function does five things.

- It passes a callback that reads the counts and ends the parse once one is past its limit.
- It answers reads in blocks that end at a multiple of 1,024 bytes, moved forward to the next character boundary.
- It answers every read past the limit as the end of the text, so the limit on reads is exact and not one callback late.
- It checks the counts once more when the parse returns. A tree built after the reads ran out is of a cut body, and is dropped as a stop.
- After a stop it resets the parser, so the next body starts clean.

Reason for the boundary: a block that ends inside a character makes the core decode an error there. The study saw 56 of 1,225 YAML files cut differently and did not trace it. This is the cause: with blocks that end on a boundary, no file differs, in YAML or any other grammar (follow-up, `spikes/02/`).

Reason for the exact read limit: many reads can fall between two callbacks. With the check at the callback alone, a 2 MiB `.svelte` body made 151,628 reads against a limit of 32,768 (follow-up, `spikes/02/`).

Reason for one owner: three files hold four calls to the parser today, and a fifth added without limits would reopen the defect. A test holds the rule (see Tests).

Not chosen: a helper each caller may use. Limits that can be forgotten are not limits.

### 4. The core is patched, in five places

The patch is this list. Each item is small enough to make again by hand.

| | Behaviour | Where |
|---|---|---|
| 1 | A scanner state longer than 1,024 bytes is a scanner error, which ends the parse with no tree. It is no longer an assertion. The lexer returns before it uses the state. | `src/parser.c`, `ts_parser__external_scanner_serialize` and `ts_parser__lex` |
| 2 | The buffer a scanner writes into holds 4,096 bytes. The most it may use stays 1,024. | `src/lexer.h`, `debug_buffer` |
| 3 | One walk of the parse stack copies at most 1,048,576 subtrees in its forks. Past that it follows one path. | `src/stack.c`, `stack__iter` |
| 4 | The state a callback sees carries two counts more: recoveries, and scanner bytes saved and loaded. | `include/tree_sitter/api.h`, `TSParseState`; `src/parser.c`, `ts_parser__handle_error` and the two scanner calls; `binding_rust/bindings.rs`; `binding_rust/lib.rs`, `ParseState` |
| 5 | A read that answers nothing in the middle of a character is the end of the text. | `src/lexer.c`, `ts_lexer__get_lookahead` |

Reason for each. Item 1 turns the three aborts into a stop; YAML's, Python's and Ruby's bodies all end cleanly with it (follow-up, `spikes/02/`). Item 2 gives a scanner room for what it wrote past the mark before the length is checked; the three known ones pass it by at most a few bytes. Item 3 takes Java's body from 2,292 MB to 46 MB and changes no ordinary file (study 01, section 4). Item 4 gives decision 1 two of its counts. Item 5 is what makes the exact read limit of decision 3 safe: without it, a body of 1,200,000 bytes that broke off inside a character ended the process in a segmentation fault once its reads ran out (follow-up, `spikes/02/`).

Item 3 cuts work inside one step, where no callback fires, so no limit outside the core can do its job.

Not chosen: the study's shim, which swaps the scanner's function inside a copy of each grammar's table. It depends on the byte offset of a field in a C struct on every platform. The patch depends on none, and it covers every grammar.

Not chosen: tree-sitter 0.27.3. It costs about the same on the slow bodies, and `tree-sitter-perl` requires 0.26.

### 5. The patched core is a vendored copy at `crates/tree-sitter`

The directory holds the published crate `tree-sitter` 0.26.13 as crates.io serves it, with the five changes made. Three lines wire it.

- `crates/vfs-core/Cargo.toml` depends on it by path: `tree-sitter = { version = "0.26.13", path = "../tree-sitter" }`.
- The root `Cargo.toml` puts it in place of the registry's for every other crate: `[patch.crates-io]` with `tree-sitter = { path = "crates/tree-sitter" }`.
- The root `Cargo.toml` leaves it out of the workspace: `exclude = ["crates/tree-sitter"]`, so no lint or format of this repository's own crates reaches it.

**The copying rule.** `AGENTS.md` forbids copying code from a reference repository into vfs. This is not that. It is a dependency vfs already builds and ships, kept whole, in a directory of its own, under its own name and licence. No line of it moves into a vfs module. The licence is MIT and stays at `crates/tree-sitter/LICENSE`, with the Unicode licence at `crates/tree-sitter/src/unicode/LICENSE`. The changes are listed in `crates/tree-sitter/VFS_CHANGES.md`, which also names the version and the upstream commit, `d97971e24500218865c05ed1febdee2acf41bae1`. That file is added to the crate's `include` list, so a source distribution carries it. `AGENTS.md` gains one sentence under "Reference repos for research" that says so.

**Every build path holds it** (follow-up, `spikes/02/`).

- A wheel, a fresh clone and `cargo test -p vfs-core` read the root `Cargo.toml`, on every platform.
- A source distribution carries the directory because `vfs-core` depends on it by path. With `[patch.crates-io]` alone, maturin 1.17 left the directory out and the unpacked archive did not resolve. With both lines it held the crate, its licence and its list, and resolved.
- A build that loses the `[patch.crates-io]` line does not resolve at all. Two copies of the crate would link one native library, and cargo refuses that.
- A build whose copy lost item 4 does not compile, since `bounded.rs` reads the two counts. Items 1, 2, 3 and 5 are held by tests.

The copy adds no download. It is about 1 MB of source, and it replaces code the wheel already holds, so the 50 MB budget is not touched.

An upgrade takes four steps: put the new release's files in the directory, make the changes of the list again, write the new version and commit into the list, and run the tests of decision 4.

Not chosen: a fork pinned by commit. It is a second repository to own, and every build would need a git host for the core. Not chosen: patches applied by a build script. Cargo gives a crate's build script no way to change another crate's source.

### 6. Counts are kept a thread, and a meter a body

The heap is counted by an allocator given to the core with `tree_sitter::set_allocator`. It is process-wide, so it is set once, before the first parser is made, by `bounded::parser()`. It adds a header of 16 bytes to each allocation to know its size on release, and it keeps the running total in a thread-local cell. A meter takes the total at its start and counts from there.

A parse runs from start to end on one thread, and its tree is dropped there, so two parses on two threads never touch the same count. Ten bodies, five of them hostile or damaged, were parsed one at a time and then 40 times in parallel, and every count and every answer was equal (follow-up, `spikes/02/`).

It allocates with Rust's `std::alloc`, not with C's `malloc`, so it is the same code on Linux, macOS and Windows. The total is judged at a callback, so one step can pass the limit before the next. The largest was 391 MB, in 256 KB of `a<` as `swift`, whose parse then finished (follow-up, `spikes/02/`).

It does not see what a scanner allocates for itself. The largest process of the census, all of its memory counted, reached 372 MB.

Reason: one process-wide total would charge a small file for its neighbour, and then the cut of a file would depend on which files share its batch.

Not chosen: an atomic total shared by the threads, for that reason.

### 7. One body has one meter, however many parses it takes

- **A Markdown body's references** take one block parse and one parse for each inline node. All draw on one meter. An ordinary document made up to 17,297 parses, and none of 1,558 stopped (follow-up, `spikes/02/`).
- **A notebook** crosses the seam once, with `together=True`: its cells are parsed in order, on one thread, under one meter whose limits are taken from the cells' total size. A cell is judged by the row of its own grammar. After a stop the remaining cells are not parsed. None of 1,486 sets of cells taken from 764 notebooks came near a limit (follow-up, `spikes/02/`).
- **Every other body** is one parse.

Reason: limits a parse would let a body buy work by being cut in pieces. 1,024 reStructuredText cells of 2 KB, each held to its own limits, would take about 46 seconds. A callback also fires only once in 100 operations, so a very small parse shows no callback at all. Its reads are counted always, and each parse makes at least one, so the limit on reads bounds the number of parses.

A Markdown file is parsed for its chunks and again for its links, on two meters. That is at most twice the bound, and it keeps the two results independent.

### 8. What each caller does when its parse stops

- **Chunks** (`chunk.rs`): the body's rows are `None`, with the stop. `split_code_batch` gives the body to the plain splitter, as it does today for a body the kernel declines.
- **A notebook**: the cells cut before the stop keep their cuts. The cell that stopped and those after it take the plain splitter, each as its own cell, so line numbers hold.
- **References** (`links.rs`): the body yields no references, and the stop. References found before the stop are dropped.
- **Imports** (`imports.rs`): the body yields no rows, and the stop.

Reason for dropping the references: a list that ends where a limit fell looks complete and is not. An edge set is replaced whole for each document, so none is a state the graph already has. Chunks are different: text that is not chunked is not found, so a body always gets chunks.

### 9. Ruby is pinned to a commit until a release holds its fix

`tree-sitter-ruby` becomes a git dependency at `ad907a69da0c8a4f7a943a7fe012712208da6dee`, as SCSS already is (`crates/vfs-core/Cargo.toml:82`). It returns to the registry at the first release that holds that commit.

Reason: version 0.23.1 has a second assertion, inside its own scanner, that the patch to the core cannot reach. A heredoc whose word has 300 letters ends the process (study 01, section 2). The commit fixes both, and 1,510 real Ruby files are cut exactly as before.

Not chosen: dropping Ruby, since a fix exists. Not chosen: a second vendored copy, since upstream already holds the fix.

### 10. YAML leaves the registry and is split as plain text

`tree-sitter-yaml` leaves `Cargo.toml` and `chunk.rs`. The extensions stay in `EXTENSION_TO_GRAMMAR` (`chunking.py:149`), and `yaml` joins `STRUCTURE_FALLBACK_GRAMMARS` (`chunking.py:172`), the list of mapped names with no crate.

Reason: it is ruled, and its scanner is the one that aborts on the smallest file, with the fix unmerged upstream. The grammar also buys little. Over 1,225 real files it cut 13.3% of chunks inside a line, against 0.3% for the plain splitter, and began 6.0% of them at a top-level key, against 7.0% (study 01, section 7).

With the patch the YAML body would stop cleanly, so safety alone no longer asks for this. The quality of the cuts still does.

### 11. `CHUNK_GENERATION` goes from 2 to 3

YAML files over one chunk are cut differently, and so are the five files that stop. The generation law says chunks from two splitters never stand side by side, so the number is raised once, with the fixtures regenerated in the same step.

The cost falls on the next rebuild after an upgrade, which splits all 10,000,000 files again. A rebuild visits them all anyway; what is added is the parse. A refresh leaves a new generation to the rebuild. A chunk whose text is unchanged keeps its embedding, so only YAML's chunks, and those of files that stop, are embedded again. About 1,200 files stop in such a rebuild, 7 minutes of one core's time in all.

`LINK_GENERATION` stays. The references of all 1,558 ordinary Markdown files were equal in number with the limits and without (follow-up, `spikes/02/`).

Not chosen: no raise. Old YAML chunks would stay until each file is next written.

### 12. A stop is counted in the pass's answer and stored nowhere

`split_code_batch`, `split_notebook`, `Chunk.split_batch` and `extract_links` take `stops`, a `Counter` they add to when one is given. `_assess_and_split` passes one, `_ChunkWork` carries it, and `ChunkCursor` sums it over the committed slices as it sums the link counts (`indexing.py:236`). `ChunkCursor.grammar_record()` then gives at most one record, beside `links_record()`:

- kind `budget_exhausted`, severity `info`;
- detail `"3 parses stopped at a limit; a stopped file is split as plain text and gives no references"`;
- data `{"leg": "grammar", "stopped": 3, "by": {"julia:reads": 2, "links:heap": 1}}`.

A key is the grammar and the stop, or `links` and the stop. There are 57 grammars, the links and 7 stops, so at most 406 of them, whatever the corpus holds. A notebook that stops counts once, under the grammar of the cell that stopped.

Every place in `maintenance.py` that carries `links_record()` out of `_chunk_pass` carries both. A pass that stopped nothing says nothing.

Reason: a file that fell back is a file with chunks, and the pass has no use for the difference. The fingerprint already keeps it from being parsed again until its text or the generation changes. An operator sees a number that is near zero on an ordinary corpus, so a rise says that something writes files unlike their names.

Not chosen: a mark on the entry. It would be a column and a write for a fact nothing reads. Not chosen: the paths of the files in the record, which would grow with the corpus.

## Cost

**An ordinary parse.** The counting could not be told from noise on a shared machine. Five runs over 900 Python files, 31 MB, had a median of 5.1 seconds bare and 5.1 bounded; 900 Java files 2.86 and 2.97; 634 Lua files 1.84 and 1.82 (follow-up, `spikes/02/`).

**Per changed file**, about 1,050,000 a day: 0.012% stop, so about 127 files a day. At the study's 0.36 seconds each that is 46 seconds a day.

**Per index visit**, about 11,000,000 a day: nothing is added for a file whose text has not changed, since it is not parsed.

**A hostile file.** The follow-up's census (`spikes/02/census.py`) ran 56 grammars against 11 shapes at 2 KB, 32 KB, 256 KB and 2 MiB, 2,464 parses in all. 1,711 finished and 753 stopped. None ended the process. The slowest, with three running at once:

| Body | Slowest | Which |
|---|---|---|
| 2 KB | 0.14 s | `rust`, an open quote |
| 32 KB | 1.2 s | `rust`, an open quote |
| 256 KB | 4.0 s | `d`, minified JavaScript |
| 2 MiB | 6.5 s | `go`, random text |

The times follow the load on the machine. An earlier run gave 0.07, 0.94, 4.2 and 7.7 seconds.

**Memory.** A parse is stopped at the first callback that finds over 256 MB, and one step can add to that before it is seen. The largest process was 372 MB. The kernel parses one body a core, so four hostile bodies at once can hold about 1.5 GB. That grows with the cores and not with the corpus. Bodies over a quarter of a megabyte seldom meet, since a slice holds at most 1 MB of text or one file (`indexing.py:144`).

**Locks.** The parse runs in the offload pool, before the slice takes any row, as today. No caller waits on a slow one.

**The pass can still be slowed.** A caller who writes many hostile files makes the pass spend up to seconds on each large one, once for each change. Small ones cost more for their size: a slice of 512 files of 2 KB, all of the slowest kind, is 35 to 70 seconds of one core. The work is bounded and the pass finishes. Rate is a matter for quotas and not for the parser.

## Tests

Each is written first and seen failing. Each asserts a state, a count or a stop, never a time. A body that can end the process is parsed in a child process.

In `tests/test_native.py`, a new class `TestBoundedParse`:

- `test_a_scanner_state_past_the_buffer_stops_and_never_aborts[python]`, `[ruby-1019]` and `[ruby-300]`, each in a child. The first is 511 nested blocks with a string inside, 133,890 bytes, and stops with `scanner_state`. The two Ruby heredocs exit with status 0 and give rows. The Python case fails by name if item 1 of the patch is missing.
- `test_each_limit_stops_its_body`, seven cases, one for each of the six numbered limits and one for the row of `rst`: `scala` with 32 KB of `[` stops with `reads`; `json` with 32 KB of closed brackets, `recoveries`; `haskell` with 32 KB of `[`, `scanner_bytes`; `less` with 256,000 bytes of `(`, `error_callbacks`; `elm` with 2 MiB of `(`, `heap`; `odin` with 2 MiB of closed brackets, `callbacks`; `rst` with 32 KB of `a<`, `reads`.
- `test_the_stack_walk_is_capped`: 32 KB of `a<` as `java` gives rows, in a child whose memory is limited to 2 GB. The limit is set on Linux alone; elsewhere the test asserts the rows. It fails if item 3 is missing.
- `test_a_body_that_ends_inside_a_character_stops_or_parses`: 1,200,000 bytes of a broken UTF-8 sequence as `lua` stops with `reads`, in a child. It fails if item 5 is missing.
- `test_a_parallel_batch_answers_as_single_calls_do`: ten bodies, the hostile ones above of 256 KB or less among ordinary ones, in one call and one at a time; rows and stops are equal, and the ordinary bodies have no stop.
- `test_a_stopped_parse_leaves_the_next_body_alone`: a hostile and an ordinary body of one grammar, in that order and alone; the ordinary body's rows are equal.
- `test_references_share_one_meter`: 256,000 bytes of one-letter paragraphs give no references and stop with `reads`; each paragraph alone stops nothing.
- `test_imports_of_a_stopped_body_are_empty`: the Python body of the first test, in a child, gives no rows and `scanner_state`.
- `test_every_grammar_survives_every_shape`, marked `slow`: 57 names by 11 shapes at 2,048 bytes, 627 parses in one child; it exits with status 0 and answers for all of them.

In `tests/models/test_chunking.py`:

- `TestStoppedParse::test_a_stopped_body_takes_the_plain_splitters_chunks`: the `scala` body above; the chunks equal `split_with_line_ranges` and `stops` is `{"scala:reads": 1}`.
- `TestStoppedParse::test_a_notebook_has_one_meter`: a notebook whose kernel is `rst` with 40 cells of 4 KB of `a<`; `stops` holds one, every cell has chunks, and the line ranges are true.
- `TestStoppedParse::test_yaml_takes_the_plain_splitter`: `"- " * 1100` as `.yaml` and `.yml`; the chunks equal the plain splitter's and `stops` is empty.

In `tests/storage/database/test_indexing.py`, `TestHostileCorpus`:

- `test_a_pass_over_hostile_files_finishes[refresh]` and `[rebuild]`, in a child: the YAML, Python and Ruby bodies, the `scala` body, a hostile notebook and three ordinary files, each with a word of its own. The pass succeeds, `grep` and `search` find every file by its word, and the pass's record is the one decision 12 gives.
- `test_a_pass_with_no_stop_says_nothing`: ordinary files alone; no record with the leg `grammar`.
- `test_a_stopped_file_is_not_parsed_again`: a second pass over unchanged files calls the kernel no times and carries no record.

In `tests/lint/test_code_shape.py`, `test_only_the_bounded_module_parses`: no file under `crates/vfs-core/src` but `bounded.rs` holds `Parser::new(`, `.parse(` on a tree-sitter parser, or `.parse_with_options(`.

In `crates/vfs-core/src/bounded.rs`, unit tests give `Limits` of a few counts, so each stop is reached with a body of a few hundred bytes. One more, `blocks_join_to_the_body_and_end_on_characters`, reads bodies of two, three and four byte characters at every offset in a block: the blocks join to the body, and none ends inside a character. They run under `cargo test -p vfs-core`, which no workflow runs. That last rule rests on the local gate alone, because only YAML files were seen to be cut differently without it, and YAML leaves.

**Changed.** `TestChunkSeam`, `TestMarkdownNesting`, `TestPythonImports` and `TestPythonNesting` read the new pairs. `test_the_protocol_version_names_the_binding_surface` takes the new number. `TestChunkGeneration` reads `"rust:3"`, and `tests/models/fixtures/chunking/expected.json` is regenerated and changes in its stamp alone. The four sample files keep their chunks; a difference there is a fault. `test_native_registry_covers_the_map_minus_declared_fallbacks` holds without an edit.

**The time added.** On every push, about 60 parses, of which three are of 2 MiB. The `slow` test adds 627 small ones, 3.5 seconds of one core.

### Platforms

The study and the follow-up ran on 64-bit Linux alone. What could differ elsewhere is small, by design: no struct offset is read, the counts are fixed-width integers (`uint32_t`, `uint64_t`), and the allocator is Rust's own. The new fields of `TSParseState` are declared twice, in C and in Rust, and the two must agree on order and width.

The `engines` job of `.github/workflows/test.yml` runs on macOS and Windows for every pull request. It gains one step, `uv run pytest tests/test_native.py -k "BoundedParse or MarkdownNesting or PythonNesting" --tb=short -n 0 --timeout-method=thread`. `test_each_limit_stops_its_body` proves the counts and the allocator there, and the scanner cases prove the patch. A platform whose counts differed would stop a different body and fail by name.

The limits themselves count the parser's own steps, which do not depend on the platform. The heap does: a pointer of 32 bits would make it smaller, and no wheel is built for such a platform.

### The gate

`uv run pytest`, `ruff check`, `ruff format --check`, `ty check`, `cargo test -p vfs-core`, and `scripts/ci.sh`, whose wheel check holds the size. One build of the source distribution, unpacked and installed in an empty environment, holds decision 5's second point. It is run once before the pull request, since the release workflow builds the source distribution and does not install it.

## Scope

**In**, in five steps. Each leaves the tests it touches green.

1. The vendored core, unchanged, wired by the three lines, with its licence and an empty list of changes. The suite passes as it did.
2. The five changes; `bounded.rs`; the three callers; the new shapes at the seam and the new protocol number; `TestBoundedParse` and the lint. Behaviour changes for a body that stops, which now takes the plain splitter.
3. Ruby's pin. YAML's removal, the raise to generation 3 and the fixtures.
4. `together` for notebooks; `stops` through the splitters, the link extractor and the pass; the record; `TestStoppedParse` and `TestHostileCorpus`.
5. The step in the `engines` job, the sentence in `AGENTS.md`, and the check of the source distribution.

It is one landing: steps 2 to 4 together are what the outcome says.

**Out:**

- A worker process. It is the only containment of a fault not yet found, and it may follow. It would cost 0.01 to 0.05 milliseconds a body to send the text, and a process to start and watch (study 01, section 3). The function of decision 3 is where it would attach, since every parse passes there.
- A fault in a grammar's C code that writes outside its buffer and is not one of the three known.
- A stored body that is not UTF-8. It cannot be reached by a write: a lone surrogate is refused, bytes given as `data` are stored as a blob and never as text, and a rendering is cleaned. It takes a change of the table behind vfs, on SQLite. The pass then ends with a classified failure and no abort, `refresh failed: Could not decode to UTF-8 column 'content'`, and every later pass does the same (follow-up, `spikes/02/`). The cause is the pass's own read, before any grammar. It is the draft [a pass survives a stored body that is not text](../2026-12-24-a-pass-survives-a-stored-body-that-is-not-text/spec.md).
- Reporting the scanners' defects upstream. YAML's and Python's are already reported there.
- Better cuts for YAML, such as a splitter that knows its top-level keys.

## What the docs must say

The docstrings of `split_code`, `split_code_batch` and `split_notebook` say that a body past a limit takes the plain splitter. The docstring of `Maintenance` says the errors may hold the `grammar` record, beside the links'. The comment over `STRUCTURE_FALLBACK_GRAMMARS` says a grammar may be left out by choice. The module docstring of `bounded.rs` holds the accepted weakness, in the words of the second paragraph above. No page of `documentation/` names a grammar, so none changes.

## Earlier decisions this reverses

- That the grammar for YAML is served by the kernel.
- That a grammar's crate is always a release from the registry or a pinned commit. The core is now a copy in the tree.

## Not checked

- Any platform but 64-bit Linux.
- The full build of a wheel or a source distribution with the vendored core. The archive was built, unpacked and resolved; it was not compiled.
- Inputs outside the 11 shapes and the aimed bodies. No fuzzer was run on any scanner.
- The memory of four hostile bodies parsed at once. It is worked out from the largest single one.
- The cost of the counting on a quiet machine, and on Markdown.
- Ordinary notebooks whose kernel is not Python: 761 of the 764 found were Python.

## One line

Every parse is held to counted limits and every scanner to its buffer, so a file a grammar cannot parse is split as plain text and the pass goes on.
