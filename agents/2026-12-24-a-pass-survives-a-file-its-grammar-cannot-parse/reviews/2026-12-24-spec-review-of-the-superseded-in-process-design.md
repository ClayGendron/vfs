# Spec review: A pass survives a file its grammar cannot parse

This is the review of a fresh sub-agent of the author's session; not the author. The spec read is [the draft](../spec.md) at `8aafaf6c`, on a branch whose merge base with `origin/dev` is `58652417`, with [study 01](../studies/01-what-bounds-a-parse-and-what-contains-an-abort.md), the scripts of `spikes/01/` and `spikes/02/`, and the neighbouring draft on stored bodies. The brief gave the ruling behind the spec (limits inside the process, a patched tree-sitter, YAML as plain text, a design that is not over-complicated) and a list of places to check; it gave no summary, transcript or expected verdict. The box was 45 minutes and was overrun to finish the probe behind H1; every step was reached. Probes run on 64-bit Linux, one hostile parse a child process, each with a deadline and a memory limit: the three probes of `spikes/02/` were built from `prepare.sh`; the abort bodies and the stall shapes were rerun; the census was rerun at 32 KB, 256 KB and 2 MiB with a 2 MiB stack; each limit was removed in turn from the cells it stops; 56 grammars by 64 repeated units were screened for deep recursion; 675 ordinary files were compared; the source distribution was built, unpacked, resolved and compiled offline. Labels: EXECUTED means run for this review; READ means the file cited was read; INFERRED means reasoning.

## Decisions, one line each

- Decision 1, seven limits: not held as written. `recoveries`, `scanner_bytes`, `heap` and `reads` are each needed; `error_callbacks` is not (M3); the floor of `scanner_bytes` stops three bodies of the present suite (M1).
- Decision 2, no size gate: holds for time and memory, EXECUTED; the slowest 2 MiB cell of the rerun took 4.3 s. It does not hold for the depth of the stack (H1).
- Decision 3, one owner: holds. The four calls to the parser are where the spec says, READ. How `Ok(None)` differs from `scanner_state` is not decided (M2).
- Decision 4, the patch: the list and `core.patch` agree item for item, READ. A sixth change is missing (H1) and item 5 is not needed (M4).
- Decision 5, the vendored copy: holds. EXECUTED: `path-alone` does not resolve, `patch-alone` gives an archive that does not resolve, both lines together do, and the unpacked archive compiles offline and passes the 176 unit tests of `vfs-core`.
- Decision 6, a count a thread: the mechanism is sound; the claim that every count is equal is not exact (L1).
- Decision 7, one meter a body: holds for Markdown references. The notebook rule gives an answer that depends on the order of the cells (L2).
- Decision 8, what a caller does: holds; each fallback has its reason.
- Decision 9, Ruby's pin: holds. EXECUTED: the commit is on upstream's master, dated 2026-03-10, in no tag, and changes 9 lines of `src/scanner.c`; both Ruby bodies parse with it, and the 300-letter one aborts at `scanner.c:160` without it.
- Decision 10, YAML as plain text: holds on the ruling and on section 7 of the study.
- Decision 11, generation 3: holds under the generation law. The reason given for `LINK_GENERATION` rests on a count (L6).
- Decision 12, one record: holds. The keys are bounded, 58 by 7, and the three places that carry `links_record()` are `maintenance.py:663`, `:679` and `:681`, READ.

## Acceptance criteria, countable as written

- `test_a_scanner_state_past_the_buffer_stops_and_never_aborts`: countable, in a child. EXECUTED: it also fails when item 2 alone is missing, with a segmentation fault.
- `test_each_limit_stops_its_body`: countable. READ in the author's census: each of the seven bodies stops for the reason named. The `error_callbacks` case goes with M3.
- `test_the_stack_walk_is_capped`: countable, in a child.
- `test_a_body_that_ends_inside_a_character_stops_or_parses`: countable. EXECUTED: status 139 without item 5 and 0 with it. It changes with M4.
- `test_a_parallel_batch_answers_as_single_calls_do`, `test_a_stopped_parse_leaves_the_next_body_alone`, `test_references_share_one_meter`, `test_imports_of_a_stopped_body_are_empty`: countable.
- `test_every_grammar_survives_every_shape`: countable, 627 parses. At 2,048 bytes it cannot meet H1.
- `TestStoppedParse`: countable; the notebook case does not show the sharing it is named for (L3).
- `TestHostileCorpus`: countable, in a child.
- `test_only_the_bounded_module_parses`: countable.
- The added parses are counted, about 60 and 627. No test asserts a clock.
- The **Changed** list is false for `TestMarkdownNesting` (M1).

## The diagram and the scope

- The diagram: it redraws no page and says why; it shows the components of the Design, built, planned and retiring, in the dialect asked for. One label is a crate too many (L5).
- The scope: one landing in five steps. Step 2 is red as written, because of M1.
- Dependencies: the chunk pass, the kernels, the generation law and the `engines` job are built on `dev`, READ. The three branches that touch the same files are named, and no decision depends on the order. No other dependency.

## Scale and the production posture

- No statement and no bind parameter is added. The record's data is bounded by grammars and stops, not by the corpus.
- Time and memory for a body are bounded by the caps. EXECUTED: 1,848 cells at three sizes under the spec's limits, no death and no deadline, the slowest 4.3 s.
- The depth of the C stack grows with the body and nothing in the design bounds it. This is H1.
- The caps are bounds on work for one body, past which the file is still served, so they are no cap on the corpus.
- The process-wide profile, a heap a core, is stated honestly in the Cost section.
- The Cost section names a slice of 512 files; a slice holds 256 (L4).

## Constitution and CLAUDE.md checks

- Article 1: the spec composes Entry and Mount and adds no first-class thing. Article 2: the record is classified and `info`; no answer changes shape. Articles 3 to 5: nothing touched is broken.
- `AGENTS.md`: no numpy, no pure-Python fallback for a hot path, tests before code, counts and never clocks. The copying rule stands beside a precedent, the design-system items of `docs-app/`, and a whole crate under its own name and licence does not contradict it. The sentence is best put next to that precedent. "Every line of vfs code is written here" stays true, since the crate is not vfs code.
- Licences: MIT and the Unicode licence travel in the source distribution, EXECUTED.

## Premortem

- A caller writes a 66 KB `.js` file, every limit passes it, and the process dies as before. This is H1.
- The build reaches step 2, six cases of the present suite go red, and a limit is moved in haste without a measurement. This is M1.
- A later upgrade of the core drops an item of the patch. Items 1, 2, 3 and 5 are held by tests that fail by name and item 4 by the compiler; checked and found clean but for L7.

## Findings, most severe first

### H1. A 66 KB `.js` file ends the process through every limit and the patched core

[Decision 4](../spec.md) and the outcome "no body found ... ends the process" do not hold. The core frees its parse stack by recursion: `stack_node_release` calls itself for every link of a node but the first (`src/stack.c`, inside its loop over `link_count`), 96 bytes a frame on this build. A body that leaves two links at each level overflows the thread's stack, and the process aborts.

EXECUTED: `{a:` repeated to 65,700 bytes, as `javascript`, `typescript` and `tsx`, ends with status 134 on a 2 MiB stack under the spec's limits. At 64,800 bytes it parses with 1 recovery and about 1,500 callbacks, so no limit is near. At 400 KB it also overflows a stack of 8 MiB. gdb shows some 21,000 frames of `stack_node_release`. The prototype `bounded.rs`, run in a rayon worker over two bodies of 67,200 bytes, dies the same way. So does `split_batch` as it stands on `dev`. A rayon worker has 2 MiB, and no pool in `crates/vfs-core` that parses sets another size (READ).

EXECUTED: Go (`{[`, `[{`), Java (`([{`, `({`, `{(`) and Zig (`a?(`) overflow the same way with no limits from 120 KB. The spec's cap of 16,384 recoveries stops them on a 2 MiB stack and not on one of 1.5 MiB. That margin is luck. A batch of one body is parsed on the calling thread, whose stack is 1 MiB by default on Windows (INFERRED).

The census could not see this. Its shapes do not include the unit, and it parses on the main thread, which has 8 MiB.

A small change removes it. EXECUTED: with `stack_node_release` rewritten as a loop over a list of nodes still to release, about 30 lines, every body above parses or stops, on 2 MiB and on 512 KB, in a rayon worker too. Of 3,584 pairs of a grammar and a repeated unit at 24 KB on a 256 KB stack, 9 overflowed before and none after. All 675 ordinary files sampled keep their cuts and their callback counts.

Fix text, a sixth row of decision 4: "6. The parse stack is released by a loop with a list of its own, never by recursion, so a deep body cannot overflow the thread's stack. `src/stack.c`, `stack_node_release`." Its reason: "`{a:` repeated to 66 KB as JavaScript otherwise ends the process inside every limit." `stack_node_add_link` in the same file also recurses, along merged stacks; no body was found that drives it deep, and the spec should say so under "Not checked". A test, in a child: `test_a_deep_stack_is_released[javascript]`, `[typescript]`, `[tsx]`, `[go]` and `[java]`, two bodies of 120,000 bytes in one call so that rayon's workers parse them, exits with status 0. The census runs with a stack of 2 MiB.

### M1. The floor of `scanner_bytes` stops three bodies the present suite requires to parse

The **Changed** list says `TestMarkdownNesting` only reads the new pairs. EXECUTED with the spec's limits: its bodies `quotes-300` (610 bytes), `quotes-2000` and `lists-2000` (4,010 bytes) all stop on `scanner_bytes`, in the block parse for chunks (336,153, 591,403 and 614,886 bytes) and in the link extractor. The test asserts the reference `a.md` and a cover of the whole body (`tests/test_native.py:344`), and `links.rs` holds a unit test of the same body, `a_body_nested_past_the_scanner_cap_yields_its_reference`. Six cases and one unit test go red in step 2, and a 610-byte file loses its reference.

Fix text, in the table of decision 1: "`scanner_bytes`: floor 1 MB", with the reason "a Markdown body nested past the scanner's own cap spends 0.6 MB, and the suite holds that it parses". XML spent its 48 MB in about a second, so a megabyte is about 20 ms. Evidence that closes it: the two classes run green under the new table, and the margins and the census rerun with it.

### M2. Nothing says how `scanner_state` is told from `Ok(None)`

Decision 3 gives two answers for "no tree and no limit passed": the stop `scanner_state`, and `Ok(None)`, "no tree for a reason that is not a limit". The patch gives no way to tell them apart. On a scanner error the core jumps to `exit` and `ts_parser_reset` clears the flag and the counts (`src/parser.c:2216`, READ). The prototype calls every such case a length stop.

With a language set, no WebAssembly and the callback not stopping, a scanner error is the only way the core returns no tree (READ, `ts_parser_parse`). So the second answer cannot occur. Fix text for decision 3: "`parse` returns `Result<Tree, Stop>`. A parse that returns no tree when no count passed its limit is `scanner_state`, since with a language loaded the core has no other cause." It closes when the signature and that sentence stand in the spec.

### M3. `error_callbacks` stops nothing that another limit does not hold

The ruling asks for no more parts than needed. EXECUTED: all 153 cells that stop first on `error_callbacks` were rerun without it and with every other limit; 57 stopped on another and 96 finished, the slowest in 7.7 s (`zig`, random text, 2 MiB) with three running at once and 347 MB at most. The spec accepts 6.5 s for a body of that size and reports 7.7 s in an earlier run. No cell at 2 KB or 32 KB stops on it. The study needed it before `recoveries` existed.

The others earn their place, EXECUTED in the same way: without `recoveries` Rust's open quote passes 30 s and Elm takes 21 s; without `scanner_bytes` `<div>` as HTML, Svelte and XML passes 30 s; without `heap` Kotlin and TypeScript take 2.5 GB. `callbacks` stops two cells in 2,464, and without it they end in 4.1 s and 1.9 s; it is worth keeping only as the general bound on steps, and the spec should give that as its reason.

Fix text: drop the row `error_callbacks`, its test case (`less`) and its word; six stops remain, and the keys of decision 12 become 348. Add to decision 1: "`callbacks` stops little that the others do not; it is kept because it is the one count every step of a parse draws on." It closes with a census of the final table, or with a hostile case only this limit stops.

### M4. The change to the lexer guards against an input no caller can send

Item 5 is reached only by a body that is not UTF-8. The lexer asks again in the middle of a character only when it failed to decode one with fewer than four bytes left (`src/lexer.c`, `ts_lexer__get_lookahead`, READ), and decision 3 already ends each block on a character. Every body vfs sends is a Python string it encoded itself (`chunking.py:300`, `links.py:78`, READ), and the spec puts a body that is not UTF-8 outside its scope.

EXECUTED: a core without item 5 parsed 7 bodies of valid text, dense in characters of two to four bytes, with 56 grammars and 4 exact read limits: 1,568 parses, 1,388 of them stopped by a limit, and none died. The body of bytes broken inside a character still faults there.

Fix text: "`parse` refuses a body that is not UTF-8 before the parser sees it, and the caller falls back." Item 5, its reason and its variant of the build go; the test sends the broken body and expects no rows and no fault; the unit test at `imports.rs:322`, which parses two bytes that are not UTF-8, is changed with it. The limit stays exact and the patch no longer touches the lexer. The looser limit, checked at the callback alone, would also serve the outcome: all 115 bodies that stop on reads still stop, the slowest in 4.4 s (`rst`, 2 MiB), EXECUTED.

### L1. A heap count depends a little on the body before it

A parser keeps the arrays the last body grew, so the next body on the same worker allocates less. EXECUTED: a 500 KB JavaScript body peaks at 65,063,304 bytes on a fresh parser and 64,800,000 on a used one. The 40-fold parallel run does not show it. Fix text for decision 6: "A parser that is used again keeps some of its arrays, so a heap count may differ by under one percent with the body before it; no ordinary file is within a factor of 1.9 of the limit." A new parser for each body would make it exact.

### L2. A notebook's cell is judged by its own grammar against counts another grammar spent

All cells draw on one meter, and each is judged by its own row. Reads a code cell spent under the wide row of `julia` can then stop an ordinary Markdown cell after it, whose row is five times tighter, and the same cells in another order pass. 2.8% of the Julia files and 45% of the F# files in the corpus read more a KB than the Markdown row allows (EXECUTED over the author's rows). Fix text for decision 7: "A notebook is judged throughout by the row of its code cells' grammar."

### L3. The notebook test does not show that cells share a meter

EXECUTED: one 4 KB cell of `a<` as `rst` makes 7,168 reads against its own limit of 320, so the first cell stops alone. Fix text: "a notebook of cells that each parse alone and stop together".

### L4. A slice holds 256 files, not 512

`CHUNK_SLICE_ENTRIES` is 256 (`indexing.py:140`), and a body of 2,048 bytes is never parsed for chunks (`chunking.py:301`). Fix text in Cost: "a slice of 256 files just over 2 KB, all of the slowest kind, is 18 to 36 seconds of one core".

### L5. Fifty-five grammar crates remain, not 56

`crates/vfs-core/Cargo.toml` names 56 with YAML among them. Fix text in the diagram: "55 grammar crates; Ruby pinned to a commit".

### L6. The references were compared by number and not by content

`LINK_GENERATION` stays because 1,558 documents gave as many references as before. Equal numbers can hide a different reference. Fix text: "The references of all 1,558 documents were equal, row for row", after the probe prints a digest of the rows.

### L7. An upgrade of the core has a fifth step

A new release may cut ordinary files differently, and no test of decision 4 would say so. Fix text: "compare the chunks of an ordinary corpus before and after, and raise `CHUNK_GENERATION` if any differ".

### L8. Two counts cannot be checked again at the return

Decision 3 checks the counts once more when the parse returns. By then the core has cleared recoveries and scanner bytes (`src/parser.c:2216`, READ), so only reads and the heap can be read. Fix text: "It checks the reads once more when the parse returns; what the core counted after the last callback, under 100 operations, is not seen."

## Checked and found clean

- Every `path:line` the spec cites in `chunk.rs`, `links.rs`, `imports.rs`, `chunking.py`, `indexing.py`, `Cargo.toml` and `test.yml` names what it says. READ.
- The three aborting bodies end cleanly under the patched core, and the stall shapes match the spec's figures: Rust 1.1 s, XML 0.9 s, reStructuredText 0.9 s, Svelte 32,770 reads against 151,628, Swift 391 MB. EXECUTED.
- Ordinary chunks: of the author's 41,329 rows, 41,322 have equal cuts between the bare core and the final one; the other 7 are files of a checkout edited between the two runs, and their sizes differ. A fresh sample of 675 files has no difference. EXECUTED. The evidence is enough for the claim, over this corpus.
- Writes past a buffer: the serialize functions of the pinned scanners were read again. Only the three known ones can pass 1,024 bytes, by at most 3, so 4,096 is ample. Every other use of `debug_buffer` in the core is bounded by the old constant, the WebAssembly path copies at most 1,024 bytes, and no code copies the buffer by its size. The state is copied into a token only after the length check. READ.
- The assertions inside the scanners of Bash, C#, Elm, HCL, PHP and Vim that compare lengths on loading were read against what they save; none was found to fail. READ.
- The new fields of `TSParseState` agree in order and width in C and in Rust. READ.
- The count a thread and work stealing: a parse calls nothing of rayon's, the parser made by `map_init` stays with one worker, and the tree is dropped where it was made. Memory freed on another thread would lower that thread's count and never corrupt memory, since the size travels in the header. READ and INFERRED.
- Another copy of tree-sitter in the process: the built `libvfs_core.so` exports no symbol of tree-sitter, so the Python `tree_sitter` package keeps its own allocator. EXECUTED on Linux.
- Setting the allocator once before the first parser is enough: nothing in `vfs-core` makes a tree, a query or a cursor before a parser. READ.
- The vendored copy against a fork and against a build script: the reasons hold. The copy adds no network need, and Ruby's git dependency uses the host SCSS already needs.
- `NDEBUG` is defined by no build script, and items 1 and 2 do not depend on it. READ.
- The platform step runs the tests that prove the counts, the allocator and the patch on macOS and Windows. With the test of H1 added it also proves the depth of the stack there.
- The neighbouring draft: the reason the fault is outside holds. The failure is in the pass's own read, before any grammar, and no write reaches it. READ; not rerun.
- The seam's `together` is one parameter for a real case, since cells held to limits of their own multiply a body's bound by their number. Kept.
- Not run: a wheel, macOS, Windows, a fuzzer, the 2 KB census, and the pytest suite against a patched build.

## Disposition

Awaits the author.

## Verdict

Not yet: H1, and M1 to M4.
