# A count of callbacks does not bound a parse; counted lexer reads, scanner state, error steps and heap do, and the abort needs the scanner's length checked before the parser reads it

Study 01, on `dev` at `58652417`; `chunk.rs`, `chunking.py` and `Cargo.lock` are the same there and in the checkout read. tree-sitter is 0.26.13 and every grammar crate is the one `Cargo.lock` pins. Nothing under `src/` or `crates/` was edited. The measurements come from a standalone probe that compiles the repository's own `chunk.rs` against the same crates; the probe and the scripts are in `spikes/01/`. Marks: READ is a source line, EXECUTED is a script's output, INFERRED is neither. Every time below is indicative, taken on a shared four-core machine; the counts are exact.

## The answer

- **The abort is a real memory error that the assertion reports late.** The YAML scanner writes two bytes past a 1,024-byte buffer and onto the parser's stack pointer; then the assertion fires. With assertions compiled out the same body ends in a segmentation fault, so silence is worse than the abort.
- **YAML is not alone.** Python and Ruby abort at the same assertion, and Ruby aborts at a second one, inside its own scanner, from a heredoc word of 300 letters. No newer released crate of the three fixes them; Ruby's fix is on its main branch.
- **A budget on tree-sitter's progress callback alone does not work.** The 255 KB of prose named `.lua` makes 1,868 callbacks in 11.7 s, 7.5 a KB, which is an ordinary file's rate. The Java and C# stall is one step with no callback in it.
- **Five counts together do bound it**: callbacks, callbacks in error, blocks the lexer reads, bytes the scanner serializes, and live bytes in the parser's heap. At about twice what 41,329 ordinary files spend, they stop 5 of those files, and the census has no abort, no parse over 10 s and no parse over 2 GB up to 256 KB.
- **The Java, C# and Groovy memory needs a change in tree-sitter's core**, because the 2.3 GB is taken in one uncounted step. A cap on what that step copies takes it to 46 MB and changes no chunk of the 41,329 files.
- **A fallback needs no mark.** The pass already stamps the text and the generation it split, so an unchanged file is not split again.

## 1. The reported facts, reproduced

EXECUTED, `reproduce.py`, one child a body, 6 GB address limit, 90 s deadline. "Callbacks" is the number of times the progress callback ran. "Longest gap" is the longest time between two callbacks.

| Body | Bytes | Outcome | Time | Peak memory | Callbacks | Longest gap |
|---|---|---|---|---|---|---|
| `"- "` as YAML | 2,200 | SIGABRT, `parser.c:409`, `length <= 1024` | - | - | - | - |
| 511 nested `if x:` and one string, as Python | 133,890 | SIGABRT, the same line | - | - | - | - |
| a heredoc word of 1,019 letters, as Ruby | 4,116 | SIGABRT, the same line | - | - | - | - |
| prose as Lua | 254,865 | parsed | 11.7 s | 10 MB | 1,868 | 0.03 s |
| `<div>` as HTML | 250,000 | parsed | 6.9 s | 79 MB | 2,500 | 0.02 s |
| `a<` as reStructuredText | 16,384 | parsed | 13.6 s | 11 MB | 1,150 | 0.08 s |
| `a<` as C# | 32,768 | parsed | 7.3 s | 2,281 MB | 3,276 | 7.16 s |
| `a<` as Java | 32,768 | parsed | 2.6 s | 2,292 MB | 1,966 | 2.57 s |

The first three were also run through the installed vfs, `split_code` in a child: each exits on SIGABRT (`through_vfs.py`). The Lua time varied from 11.7 to 14.9 s between runs, and the review's 37.4 s was not seen.

## 2. The abort

**What the assertion guards.** After each external token the parser asks the scanner to write its state into `debug_buffer`, 1,024 bytes, and then asserts that the length it answers is no more than that (READ, `src/parser.c:390-411`, `src/parser.h:14`, tree-sitter 0.26.13). The scanner is not told the size of the buffer. It is trusted to know it.

**The write comes first.** The buffer is the last member of `Lexer`, with no padding after it, and `Lexer` is the first member of `TSParser`; the next member is the pointer to the parse stack (READ, `src/lexer.h:37`, `src/parser.c:90`; EXECUTED, `sizeof(Lexer)` is 1,216 and the buffer ends at 1,216). A scanner that writes past the end has changed that pointer before the assertion looks.

**Assertions are compiled in.** `ts_assert` is C's `assert` unless `NDEBUG` is defined (READ, `src/ts_assert.h`). Neither tree-sitter's `build.rs` nor any grammar's defines it, and the installed wheel aborts. A build with `CFLAGS=-DNDEBUG` was made and run: all three bodies end in SIGSEGV instead, and so does a YAML body of 600 bytes (EXECUTED). The abort is the safer of the two outcomes, and defining `NDEBUG` is not a fix. The same assertion stands in tree-sitter 0.27.3 (READ, `src/parser.c:420`) and on its main branch at `d9abfc6`. tree-sitter's own WebAssembly path already treats the same case as a scanner error that ends the parse and not the process (READ, `src/wasm_store.c:1904`).

**Which scanners can pass the length.** All 43 crates with a scanner were read for this one function. Three can pass 1,024.

| Scanner | Why | Body that does it | Upstream |
|---|---|---|---|
| YAML 0.7.2 | writes 10 bytes, then 4 for each open level while the size is under 1,024, so it ends at 1,026 (READ, `src/scanner.c:165-187`) | 254 levels, about 510 bytes | issue 48 and pull request 47 open since 2026-08-11; main at `a1c4812` is unchanged |
| Python 0.25.0 | writes 2 bytes an indent while the size is under 1,024, and one open string makes the size odd, so it ends at 1,025 (READ, `src/scanner.c:383`) | 511 nested blocks with a string inside, 134 KB | issue 350, open since 2026-09-15 |
| Ruby 0.23.1 | checks for 2 more bytes and writes 4 (READ, `src/scanner.c:110-118`) | a heredoc word of 1,019 letters, 4 KB | fixed on main at `ad907a6`, 2026-03-10; not released |

**A second assertion.** Ruby's scanner stores a heredoc word's length in one byte and asserts, on reading its state back, that it consumed all of it (READ, `src/scanner.c:116`, `:160`). A heredoc word of 300 letters aborts there (EXECUTED, `deserialize.py`). No check in the parser sees this one. Twenty-four bodies aimed at the same kind of assertion in Ruby, Bash, PHP, C#, HCL, Elm, Vim, OCaml, R and reStructuredText found no other.

**Newer or other YAML crates.** crates.io's index and API were read on 2026-12-24. `tree-sitter-yaml` 0.7.2 is the latest. `arborium-yaml` 2.18.2 and `treease-ts-yaml` 0.7.4 carry the same loop. `konomanoasa-tree-sitter-yaml` 0.13.1 (MIT) bounds its state at compile time, but it is a different grammar with 228 downloads, released the day before this study.

**The one-line fix works.** With the YAML loop's condition changed to leave room for the 4 bytes it writes, bodies of 253 to 128,000 levels parse, and 1,225 real YAML files are cut exactly as before (EXECUTED). Ruby at `ad907a6` passes every Ruby body here and cuts 1,510 real Ruby files exactly as before (EXECUTED).

## 3. What a parse can be bounded by

**The callback.** `parse_with_options` takes a callback that is given the current byte offset and whether every version of the parse is in error, and answers continue or stop (READ, `binding_rust/lib.rs:184-226`). It runs once for each 100 parser operations (READ, `src/parser.c:81`, `:1549-1567`), so it is a count and not a clock: each of 41,329 files gave the same number of callbacks in two builds (EXECUTED, `ordinary.py`). When it answers stop, `parse` returns nothing and the parser keeps its half-finished state. The next document then resumes the old one: an 8-byte document parsed after a stopped one without a reset came back with a root that ends at byte 75 (EXECUTED, `probe reset`). `reset` clears it, and `set_language` calls `reset` (READ, `src/parser.c:2008-2009`), which `split_one` already does for each body.

**Why callbacks alone fail.** An operation is a parse action, and the cost of these bodies is elsewhere.

| Body | Where the time goes | What counts it |
|---|---|---|
| prose as Lua, `a<` as reStructuredText, most stalls | each token scans on to the end of the body looking for a closer, so the lexer reads the body once a token | the blocks the lexer asks for |
| `<div>` as HTML or XML | the scanner writes and reads back up to 1 KB of open tags at each token | the bytes serialized |
| `a<` as Makefile, brackets in several | error recovery tries every token of the grammar at each step (READ, `src/parser.c:1139`) | callbacks with every version in error |
| `a<` as Java, C#, Groovy | at the end of the body one call copies the whole stack once for every fork in it (READ, `src/parser.c:1062`, `src/stack.c:389`) | nothing: no callback runs inside it |

**The lexer's reads.** The parser asks for text through a second callback, which today hands over the rest of the body at once. Handing over at most 1 KB at a time makes every rescan visible as a count. Lua's prose then costs 1,659,174 reads, 6,667 a KB, against a median of 2.5 a KB for ordinary files.

**One warning about that.** Reads in blocks changed how 56 of 1,225 real YAML files are cut (83 with 256-byte blocks), and no file of any other grammar (EXECUTED, `compare.py`). One locale file went from 323 spans to 30. The cause was not traced. YAML therefore keeps whole-body reads or leaves the registry; no YAML body of the census was slow.

**The scanner's bytes, and the length.** A grammar's language table is a C struct that holds a pointer to the scanner's serialize function. The probe parses with a copy of the table in which that pointer is a shim: the shim lets the scanner write into 8 KB, counts the length, and hands the parser at most 1,024 bytes. A length past the buffer is recorded, an empty state is handed over, and the next callback stops the parse. All three aborting bodies then stop and fall back (EXECUTED). The shim changed no cut on 41,326 unchanged files; the other three were edited by other work between the runs. It relies on the struct's layout (serialize at byte 208, sizes by ABI version 13, 14 and 15), which tree-sitter does not promise.

**The heap.** `tree_sitter::set_allocator` takes the core's allocation functions. Counting live bytes in them gives an exact number the callback can check. It does not see what a scanner allocates for itself.

## 4. What ordinary files spend

EXECUTED, `corpus.py`, `ordinary.py`, `large.py`: 41,329 files, 985 MB, from the reference clones under `/home/user` and 40 shallow clones made for this study; for each grammar the 60 largest and up to 1,500 others picked by hash, each over 2,048 bytes and at most the pass's 2 MiB. All 58 names but `ini` (3 files), `elm` (5) and `gleam` (15) have more than twenty files.

| Count | Median a KB | 99th percentile a KB | Most a KB | Most in one file |
|---|---|---|---|---|
| Callbacks | 7.0 | 22.2 | 92 (F#); 44 without F# (Scala) | 35,191 (F#, 391 KB) |
| Callbacks with every version in error | - | - | 36 (F#, 6 KB) | 1,366 (C#, 258 KB) |
| Reads of 1 KB, four wide grammars | - | - | 909 (F#); 5,908 (Julia) | 377,615 (Julia, 72 KB) |
| Reads of 1 KB, the other 54 | - | - | 73 (Kotlin) | 13,790 (Scala, 533 KB) |
| Scanner bytes | 0 | 3,005 | 9,631 (F#) | 6,482,181 (XML, 1.2 MB) |
| Heap, bytes | - | - | - | 141 MB (F#, 391 KB); 104 MB without F# (C, 2 MB) |

The four wide grammars are D, F#, Gleam and Julia. Their scanners go back to the start of a line often, which costs a read each time (INFERRED from the counts, except Julia). Three real Julia test files are stalls in their own right: the 72 KB one took 2.3 and 2.9 s in two runs.

The largest real files of ten languages, each in its own child:

| Language | Bytes | Callbacks | Callbacks a KB | Reads a KB | Peak MB | Time |
|---|---|---|---|---|---|---|
| Python | 1,519,709 | 5,465 | 3.7 | 3.5 | 27 | 0.11 s |
| Java | 1,852,795 | 22,022 | 12.2 | 1.0 | 88 | 0.34 s |
| JavaScript | 710,966 | 5,135 | 7.4 | 1.4 | 23 | 0.12 s |
| TypeScript | 561,746 | 1,718 | 3.1 | 1.6 | 9 | 0.04 s |
| Go | 1,249,580 | 12,083 | 9.9 | 1.5 | 54 | 0.25 s |
| Rust | 1,728,523 | 15,026 | 8.9 | 2.3 | 69 | 0.30 s |
| C | 1,953,112 | 30,334 | 15.9 | 1.7 | 131 | 0.55 s |
| C++ | 1,755,266 | 10,184 | 5.9 | 4.5 | 31 | 0.47 s |
| C# | 1,365,196 | 9,433 | 7.1 | 2.1 | 48 | 0.22 s |
| Markdown | 1,260,406 | 16,538 | 13.4 | 1.8 | 77 | 0.34 s |

**The limits the numbers support.** Each is a floor, plus a rate for each KB of body, up to a cap.

| Limit | Floor | A KB | Cap | Margin over the most spent |
|---|---|---|---|---|
| Callbacks | 256 | 192 | 65,536 | 2.1 times by rate, 1.9 by cap |
| Callbacks in error | 4,096 | 0 | 4,096 | 3.0 times |
| Reads of 1 KB | 1,024 | 160 | 32,768 | 2.2 times by rate, 2.4 by cap |
| Reads, the four wide grammars | 1,024 | 1,024 | 262,144 | 1.1 times by rate, 0.99 by cap, Julia aside |
| Scanner bytes | 64 KB | 20 KB | 16 MB | 2.1 times by rate, 2.6 by cap |
| Heap | 256 MB | 0 | 256 MB | 1.9 times |

Under them 5 of the 41,329 files stop, 0.012%: four Julia files and one F# file, all stopped by reads and all with parse errors (EXECUTED, `fallbacks.py`). The five stopped parses took 1.8 s together, against the 6.4 s the same five took unbounded.

**A rate can be bought.** Java's `a<` costs 61 callbacks a KB, so a limit of 48 would stop it before the end. The same 32 KB after 98 KB of comment costs 15 a KB, stays inside any limit an ordinary file needs, and still takes 2.3 GB and 3.3 s, nearly all of it in the last step (EXECUTED, `two_mib.py`). A counted limit bounds counted work. It cannot bound a step that counts nothing.

**The core's step can be capped.** The spike adds a count to the function that walks the stack: after 1,048,576 copied subtrees it follows one path instead of forking (`patch_core.py`). It is the same kind of cut as the cap of 64 iterators already on that line. Java's body goes from 2,292 MB to 46 MB and from 2.6 s to 0.06 s, C#'s to 57 MB and 0.11 s. All 41,329 ordinary files keep the same cuts and the same callback counts (EXECUTED).

**tree-sitter 0.27.3 does not help.** The Java, C#, HTML, Lua and reStructuredText bodies cost about the same there (EXECUTED, with Perl left out). vfs could not take it today either: `tree-sitter-perl` 1.1.2 requires `tree-sitter` 0.26.

## 5. The census

EXECUTED, `census.py`, `census_table.py`: 58 grammar names, 11 bodies, 3 sizes, 1,914 cells, one child a cell with 10 s and 2 GB. No cell was cut for time. Five 256 KB cells whose 32 KB cell had already failed were not run and count as failed. `hcl` and `terraform` are one grammar. The bodies are runs of `"- "`, `<div>`, `a<`, `(`, `[`, `{`, prose and minified JavaScript, a quote never closed, nested brackets that close, and random UTF-8.

| | Bare parser | With the limits, the shim and the capped core |
|---|---|---|
| Finished | 1,868 | 1,687 |
| Stopped, and split as plain text | - | 227: 95 by reads, 82 in error, 44 by scanner bytes, 3 by heap, 3 by length |
| Aborted | 2 (YAML) | 0 |
| Over 2 GB | 3 (C#, Groovy, Java) | 0 |
| Over 10 s | 36, and 5 inferred | 0 |
| Grammars that failed | 16 of 58; 18 with the two aimed bodies of section 2 | 0 |
| Slowest cell that finished or stopped | 9.65 s | 7.70 s (reStructuredText) |

Forty of the 58 names failed nothing. A peak in the last column is of the child, which includes about 4 MB of its own.

| Grammar | Bare: abort | Bare: over 2 GB | Bare: over 10 s | Slowest finished | With limits: stopped | Slowest with limits | Peak MB with limits |
|---|---|---|---|---|---|---|---|
| bash | - | - | div 256k | 1.14 s (div 32k) | 3 by reads | 0.59 s (minified 256k) | 95 |
| c | - | - | - | 0.81 s (div 256k) | none | 0.95 s (div 256k) | 76 |
| cmake | - | - | - | 1.12 s (dash 256k) | 6 by bad | 1.06 s (dash 256k) | 63 |
| cpp | - | - | - | 2.07 s (a-less 256k) | 1 by memory | 0.90 s (nested 256k) | 305 |
| csharp | - | a-less 32k | - | 1.44 s (minified 256k) | 1 by memory | 1.74 s (minified 256k) | 303 |
| css | - | - | - | 0.77 s (nested 256k) | 3 by bad | 0.96 s (nested 256k) | 75 |
| cuda | - | - | - | 2.02 s (a-less 256k) | 1 by memory | 0.94 s (nested 256k) | 305 |
| d | - | - | div 256k, a-less 256k, minified 256k, quote 256k | 6.88 s (a-less 32k) | 11 by reads, 4 by bad | 1.75 s (div 256k) | 64 |
| dart | - | - | dash 256k, div 256k, bracket 256k, brace 256k, quote 256k, nested 256k | 4.80 s (bracket 32k) | 18 by reads | 0.64 s (dash 256k) | 98 |
| elixir | - | - | - | 1.09 s (minified 256k) | none | 1.37 s (minified 256k) | 69 |
| elm | - | - | - | 3.45 s (a-less 256k) | 2 by bad | 3.94 s (a-less 256k) | 77 |
| erlang | - | - | - | 0.56 s (minified 256k) | none | 0.56 s (minified 256k) | 71 |
| fish | - | - | - | 0.43 s (div 256k) | none | 0.45 s (bracket 256k) | 121 |
| fsharp | - | - | div 256k, a-less 256k, paren 256k, nested 256k | 6.35 s (nested 32k) | 6 by reads, 12 by state, 1 by bad | 2.29 s (a-less 256k) | 123 |
| gleam | - | - | div 256k, paren 256k, nested 256k | 3.79 s (paren 32k) | 7 by reads | 2.11 s (div 256k) | 252 |
| go | - | - | - | 1.39 s (nested 256k) | none | 1.39 s (nested 256k) | 70 |
| graphql | - | - | - | 0.27 s (nested 256k) | 3 by bad | 0.37 s (brace 256k) | 63 |
| groovy | - | a-less 32k | - | 0.64 s (div 256k) | none | 0.84 s (div 256k) | 236 |
| haskell | - | - | - | 0.75 s (bracket 256k) | 11 by state, 1 by bad | 0.40 s (a-less 256k) | 121 |
| hcl | - | - | - | 0.52 s (dash 256k) | 2 by state, 5 by bad | 0.43 s (dash 256k) | 156 |
| html | - | - | - | 8.99 s (div 256k) | 2 by state | 1.28 s (minified 256k) | 76 |
| ini | - | - | - | 0.31 s (bracket 256k) | none | 0.30 s (bracket 256k) | 63 |
| java | - | a-less 32k | - | 0.88 s (nested 256k) | 1 by bad | 1.10 s (nested 256k) | 235 |
| javascript | - | - | - | 1.59 s (nested 256k) | none | 1.60 s (nested 256k) | 71 |
| json | - | - | - | 0.32 s (nested 256k) | none | 0.43 s (nested 256k) | 70 |
| julia | - | - | div 256k, prose 256k, minified 256k, quote 256k | 3.64 s (quote 32k) | 11 by reads | 2.11 s (quote 256k) | 82 |
| kotlin | - | - | minified 256k | 1.08 s (a-less 256k) | 2 by reads | 1.51 s (a-less 256k) | 314 |
| less | - | - | - | 0.65 s (nested 256k) | 4 by bad | 0.80 s (nested 256k) | 176 |
| lua | - | - | dash 256k, div 256k, a-less 256k, bracket 256k, prose 256k, minified 256k, nested 256k | 5.17 s (bracket 32k) | 20 by reads | 0.37 s (bracket 256k) | 80 |
| make | - | - | - | 3.68 s (a-less 256k) | 5 by bad | 2.04 s (a-less 256k) | 72 |
| markdown | - | - | - | 0.67 s (dash 256k) | 2 by reads, 1 by state | 0.33 s (dash 256k) | 35 |
| nim | - | - | - | 0.59 s (minified 256k) | 2 by bad | 0.72 s (minified 256k) | 63 |
| nix | - | - | - | 1.03 s (nested 256k) | none | 1.09 s (nested 256k) | 83 |
| ocaml | - | - | - | 1.07 s (minified 256k) | none | 1.44 s (minified 256k) | 109 |
| odin | - | - | - | 0.95 s (prose 256k) | none | 1.03 s (prose 256k) | 95 |
| perl | - | - | - | 0.78 s (minified 256k) | none | 0.91 s (minified 256k) | 98 |
| php | - | - | - | 0.23 s (a-less 256k) | none | 0.27 s (a-less 256k) | 63 |
| powershell | - | - | - | 0.56 s (minified 256k) | 2 by bad | 0.74 s (minified 256k) | 72 |
| proto | - | - | - | 0.26 s (a-less 256k) | 7 by bad | 0.21 s (a-less 256k) | 76 |
| python | - | - | - | 1.25 s (quote 256k) | none | 1.43 s (quote 256k) | 69 |
| r | - | - | - | 0.54 s (div 256k) | 4 by state | 0.56 s (div 256k) | 67 |
| rst | - | - | a-less 32k | 0.31 s (quote 256k) | 2 by state, 3 by reads | 7.70 s (a-less 256k) | 61 |
| ruby | - | - | - | 1.51 s (minified 256k) | none | 1.60 s (minified 256k) | 109 |
| rust | - | - | - | 4.00 s (quote 256k) | none | 4.06 s (quote 256k) | 77 |
| scala | - | - | bracket 256k, nested 256k | 2.52 s (nested 32k) | 6 by reads | 0.38 s (nested 256k) | 70 |
| scss | - | - | - | 0.91 s (nested 256k) | 5 by bad | 0.83 s (nested 256k) | 76 |
| solidity | - | - | - | 1.10 s (minified 256k) | 5 by bad | 1.19 s (minified 256k) | 69 |
| sql | - | - | - | 0.72 s (nested 256k) | 5 by bad | 0.54 s (nested 256k) | 91 |
| svelte | - | - | a-less 256k, brace 256k | 9.65 s (a-less 32k) | 2 by state, 6 by reads | 0.32 s (a-less 256k) | 28 |
| swift | - | - | - | 5.33 s (div 256k) | none | 5.99 s (div 256k) | 373 |
| terraform | - | - | - | 0.44 s (dash 256k) | 2 by state, 5 by bad | 0.65 s (dash 256k) | 156 |
| toml | - | - | - | 0.32 s (a-less 256k) | 3 by bad | 0.37 s (a-less 256k) | 76 |
| tsx | - | - | - | 1.68 s (nested 256k) | none | 2.21 s (nested 256k) | 314 |
| typescript | - | - | - | 1.83 s (nested 256k) | none | 2.15 s (nested 256k) | 314 |
| vim | - | - | - | 0.25 s (minified 256k) | 6 by bad | 0.26 s (minified 256k) | 91 |
| xml | - | - | a-less 256k | 8.60 s (div 256k) | 6 by state, 7 by bad | 3.23 s (minified 256k) | 63 |
| yaml | dash 2k | - | - | 0.14 s (brace 256k) | 3 by length | 0.19 s (bracket 256k) | 96 |
| zig | - | - | - | 1.18 s (minified 256k) | none | 1.48 s (minified 256k) | 95 |

**What is left above 256 KB.** The pass takes bodies up to 2 MiB, so the worst shapes were run at that size with the limits on (EXECUTED, `two_mib.py`, 23 shapes, 30 s). Peak memory stayed under 335 MB in every one that ended. Eighteen stopped within 4 s. reStructuredText's `a<` took 11.6 s, Elm's 17.4 s and Swift's `<div>` 6.2 s. Rust's never-closed quote passed 30 s: it costs about 13 ms a KB in steps that no count above separates from ordinary work. Its cost grows in proportion to the body, so a cap on the body bounds it: at 512 KB it would be about 7 s (INFERRED). Of 135,282 files in the clones that reach a grammar, 252 (0.19%) are over 512 KB and 731 (0.54%) over 256 KB.

## 6. What contains an abort

| Choice | What the evidence says | What stays unsafe |
|---|---|---|
| (a) A guard on the text for each known case | YAML's depth, Python's indents and Ruby's heredoc words would each need their own reading of the language | every case not yet known; the guard for Python must know what is a string |
| (b) A fixed scanner | the YAML line is one condition; Ruby's fix exists upstream; Python's has an open issue; none changes a chunk of a real YAML or Ruby file | the next scanner with the same mistake, at the next upgrade |
| (c) Dropping a grammar that can abort | cheap for YAML, dear for Python and Ruby | nothing for the dropped; the rest as today |
| (d) A child process | contains every abort, every fault and every byte | nothing in the process that runs the pass; see the cost below |
| (e) A check of the length outside the scanner | works for all grammars at once, as the shim or as an edit of the core that also gives the scanner a wider buffer | an assertion inside a scanner, as Ruby's; a write past the shim's 8 KB |

**What structure buys for YAML.** Little. EXECUTED, `yaml_cuts.py`, on where each chunk after the first begins:

| | Chunks | At a top-level line | At a nested line | At a blank line | Inside a line |
|---|---|---|---|---|---|
| YAML, 1,225 files, grammar | 12,082 | 6.0% | 80.7% | 0.0% | 13.3% |
| YAML, plain splitter | 11,520 | 7.0% | 92.3% | 0.4% | 0.3% |
| Python, 1,553 files, grammar | 25,676 | 35.7% | 58.6% | 0.1% | 5.7% |
| Python, plain splitter | 24,768 | 5.7% | 76.3% | 17.6% | 0.5% |

For Python the grammar puts six times as many cuts at a top-level statement. For YAML it finds no more top-level cuts than the plain splitter, and it cuts inside a line forty times as often. Whether retrieval changes was not measured.

**What a child process costs.** EXECUTED, `child_cost.py`: a fresh child costs 5 to 21 ms a file, against 0.2 to 6 ms for the parse. A body sent to a waiting process and back over a pipe costs 0.01 to 0.05 ms. A body is split when its text changed, about 1,050,000 times a day at the reference deployment, not at each of the 11,000,000 visits (section 7). A fresh child for each is then 1.5 to 6 hours of machine time a day; a waiting worker is under a minute of transport. At every visit the two would be 16 to 64 hours and 2 to 10 minutes. The rule of one engine with no fallback in `AGENTS.md` is about a second implementation, and does not forbid a process. The pass runs today on a thread pool of the process, sized on the finding that one native call uses the whole machine (READ, `src/vfs/offload.py:167-181`), and a batch parses its bodies in parallel in one call. A worker would add a process to start, feed, watch and restart in every host, and would lose its whole batch to one bad body unless it was fed again body by body (INFERRED).

## 7. What a fallback records

**Nothing more is needed.** When a slice lands, every entry in it is stamped with the hash of the text it was split from and with the splitter's generation, whichever splitter cut it (READ, `indexing.py:365-370`). The next pass reads only entries that are not chunked or whose generation is stale (READ, `indexing.py:327`), and an entry whose text and generation both match its stamp is not split again (READ, `indexing.py:757-764`). The code draws no line between a grammar's chunks and the plain splitter's, so a file that fell back is not tried again until its text changes or `CHUNK_GENERATION` is raised. Today the hostile file is tried at every pass for one reason: the process dies before the slice lands. The spec's sentence that a hostile file costs every later rebuild the same is true of the abort only.

**What a try costs.** At the 0.012% of ordinary files that stop, and 0.36 s for each, 1,050,000 changed files a day is about 127 fallbacks and 46 s of machine time. Trying at each of the 11,000,000 visits would be about 1,330 fallbacks and 8 minutes. Raising the generation once splits 10,000,000 files again, about 1,200 fallbacks and 7 minutes. A mark would save less than it costs to keep.

**Two other parses.** The same slice also parses changed Markdown for links, with no budget (READ, `crates/vfs-core/src/links.rs:120`, `:153`). The 11 bodies at 32 KB and 256 KB all finished within 0.8 s there (EXECUTED, `through_vfs.py`). `imports.rs:90` parses Python with no budget and would abort on the Python body; no code under `src/vfs` calls it yet beyond the seam that exposes it.

## 8. How others bound tree-sitter

READ, in shallow clones; no code was copied.

| Project, commit, licence | Mechanism | Number |
|---|---|---|
| Zed `51241d4`, GPL-3.0 and Apache-2.0 | a clock in the progress callback; past it the parse moves off the foreground, without a limit there; the parser is reset between users (`crates/language/src/syntax_map.rs:1610-1662`, `buffer.rs:1159`, `language.rs:155-157`) | 1 ms |
| Helix `ffcec2e` with tree-house `cdaa191`, MPL-2.0 | a clock in the progress callback; past it there is no syntax tree (`helix-core/src/syntax.rs:518`, `highlighter/src/parse.rs:209-223`) | 500 ms |
| Neovim `f15a8e2`, Apache-2.0 and Vim | a clock in the progress callback; the parse yields and resumes (`languagetree.lua:49`, `lua/treesitter.c:520-525`) | 3 ms a turn |
| difftastic `b1c45a0`, MIT | a size limit and a limit on parse errors; past either it compares lines of text (`src/options.rs:17`, `:24`) | 1,000,000 bytes; 0 errors |
| ast-grep `eea3038`, MIT | a file is skipped when it passes both a size and a line count (`crates/cli/src/utils/mod.rs:206-212`) | 3,000,000 bytes and 200,000 lines |
| stack-graphs `fcb7705`, MIT or Apache-2.0 | an optional clock a file, through the cancellation flag (`tree-sitter-stack-graphs/src/cli/index.rs:84`, `:337`) | none by default |
| aider `5dc9490`, Apache-2.0 | none on the parse (`aider/repomap.py:299`) | - |

Every budget is a clock or a size. None counts, and none of the seven was found to guard against an abort. difftastic is the nearest precedent for the outcome: past the limit the file is still served, as text.

## What this says for the fix

- **For the abort**, the evidence supports checking the serialized length for every grammar at once, and Ruby pinned to its upstream fix by commit, as the SCSS grammar is pinned today. The length check has two forms that both worked: the shim in the repository's own crate, which leans on the layout of a C struct, or a patched tree-sitter core that treats the length as the WebAssembly path does. The core form must widen the buffer as well, to 4 KB in the spike, because a check after the write does not undo the write. Dropping YAML from the registry is supported as well: it loses no measured quality of cut, and it removes the one grammar that reads in blocks disturb. Dropping Python or Ruby is not supported. A text guard for YAML's depth alone is not enough, since two more grammars fail at the same line.
- **For the stall**, the evidence supports counted limits checked in the progress callback, on reads of 1 KB, scanner bytes, callbacks in error and callbacks, at the numbers of section 4, with the parser reset after a stop. A limit on callbacks alone is refuted. A test can assert each count.
- **For memory**, two parts are needed. A cap on live heap bytes, checked in the same callback, held every child to 373 MB or less. The step that forks the stack must be capped in the core, or Java, C# and Groovy files keep a way past every limit. The heap limit is for one parse, and a batch runs one parse a core, so four at once could hold about 1.4 GB (INFERRED).
- **For what a fallback records**, no new mark is supported. The stamps the pass already writes keep an unchanged file from being tried again. Taking YAML out of the registry changes chunk shapes, so it raises `CHUNK_GENERATION`; the limits alone change 5 files in 41,329.
- **What stays unsafe.** An assertion inside a scanner can still end the process, and reading and aiming bodies at ten scanners is not proof that none is left. Only a child process contains that. Its transport is affordable as a waiting worker and not as a fresh child for each file. A linear tail also remains: at 2 MiB four of the shapes run cost 6 to over 30 s, which a lower cap on the body a grammar is given would shorten.

## Not checked

- Bodies other than the 11 kinds, the 3 aimed ones and the 24 aimed at reading state back. The census cannot show that a grammar is safe, only that these bodies did not break it.
- Scanner code outside the serialize function, beyond a search for assertions. reStructuredText's scanner copies in the wrong direction when it reads its state back (READ, `src/tree_sitter_rst/scanner.c:97`); its effect was not studied.
- The census was run on an earlier build of the probe, before the heap and error counts were added, for its bare half. The parser and the grammars were the same.
- The limits against the unpatched core over the whole census: only the padded Java and C# bodies were run that way.
- Why reads in blocks change YAML's cuts.
- Retrieval quality of YAML under either splitter.
- The batch form, `split_batch`, on hostile bodies in parallel. It calls the same function for each body, with one parser a worker.
- The capped core and the shim on Windows, macOS and other processors. The struct offsets were read on 64-bit Linux.
- Whether a patched tree-sitter carries through a source distribution of the wheel.
- The bodies of the upstream issues, whose pages the network refused; their titles, states and dates came from GitHub's search API.
- Sourcegraph's scip-syntax and GitHub's semantic, which were not cloned.
- F# and Julia files from more than a few projects, so their limits rest on thin samples.

## One line

An assertion is the visible half of a memory error in three scanners, and a stall is work the parser's callback does not count; checking the length for every grammar, counting reads, state, errors and heap, and capping one step of the core turn every body tried up to 256 KB into a plain split.
