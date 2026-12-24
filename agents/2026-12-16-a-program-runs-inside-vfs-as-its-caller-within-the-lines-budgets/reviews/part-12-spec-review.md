# Spec review: `exec` of a stored WebAssembly module runs it as its caller, where the application allows it

Dated 2026-12-22. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 12](../part-12-exec-of-a-stored-webassembly-module-runs-it.md) as an uncommitted draft over `14eed554`, whole, with [the plan](../plan.md) and parts [5](../part-5-a-run-is-bounded-by-the-lines-budgets.md), [6](../part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md) and [10](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md) whole, parts 9, 13 and 14 where they meet it, the tree at `14eed554`, and wasiverse 0.1.0 at `08726512`. Six questions came with it, and no answer and no expected verdict. The box was 30 minutes and every step was reached inside it. Three sets of throwaway probes were run, one at a time under a limit of 4 GiB of address space: what other shapes of module cost to compile at a function cost of 50, what each leaves in memory, and what a compile does to other work where wasiverse has two workers. The saved outputs of the five probes named by the part were read, not run again. The review of 2026-12-16, which this file replaces, is held by git. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## The author's questions, answered first

1. **Buildable as written.** Nearly. A builder would guess at three small places: where `PWD` is dropped (L1), which error is raised where a read answers several (L2), and which existing test the new budget breaks (L3).
2. **Facts.** Every citation of the tree that was checked holds, and so does each saved output against the text that cites it, but for one row (H1). The refusal texts, the uncompiled answer from the cache, the wait of a cancelled start and the 128 MiB cache are as stated (READ, `crates/wasiverse-core/src/cache.rs:1031-1110`, `python/wasiverse/_run.py:285-303`). Two figures that decisions rest on are not the worst and are not near it: the memory of a compile (H1) and what stays compiled (H2).
3. **Security.** What a module may reach is closed: one mount, no grant, no host call, no host variable, no disk. The checks a word gets are all there. What a compile costs the host is not bounded as claimed: memory while compiling (H1), memory afterwards (H2), and the workers that other callers' programs need (M1). "Off by default" is the right gate and is enough to protect an application that sets nothing. It does not protect one that reads the page and sets 1 MiB, because the page would give it figures that are three times too low, for one compile where four can run.
4. **Tests.** They count or read states, and each would fail before its code. Decisions 5 and 17 have none (M2).
5. **Contradictions.** None with the plan, the rulings, or parts 5, 6, 10, 13 and 14. The three seams changed (part 5's decision 26, the two functions moved out of `run_program`, the second answer of `run_stored_script_streams`) are stated as changes this part makes.
6. **Premortem.** Below.

## Decisions, one line each

- 1, off by default, the host's alone: holds; a ruling-shaped choice and the right side.
- 2, today's answers at 0: holds.
- 3 and 4, the type sends and the magic proves: hold (READ, `src/vfs/models/media.py:95-131`; the kernel probe's output).
- 5, `bash count.wasm`: holds; no test (M2).
- 6, the order of the checks: holds; it gains a row (H1).
- 7, the body read inside `start`: holds; L2.
- 8, a changed file counts at once: holds.
- 9, the one call: holds, but for `PWD` (L1).
- 10, the function cost of 50: its reason is false (H1).
- 11 and 12, a refused file's words and streams: hold. No text of the five names a host folder in the cases run.
- 13, two functions moved: holds. Parts 9 and 13 widen `run_program` and neither changes what is moved, but for part 13's evidence and faults, which `streams_of` must then take. Whichever lands second carries it.
- 14, started where a script's machine would start: holds; L2 for the narrowing in `bash FILE`.
- 15, no download and a rung of its own: holds.
- 16, wasiverse's cache alone: its cost is not stated (H2).
- 17, a compile outlives its deadline and keeps its place: holds (READ, `python/wasiverse/_run.py:294-301`); M1 for what else waits, M2 for its test.
- 18, first runs each compile: holds, and it multiplies H1 by four.
- 19, lines, pipes, sessions and policies: holds.

## Acceptance criteria, countable as written

- `tests/shell/test_module_reading.py`: countable; each names its reads and its kind.
- `tests/programs/test_modules.py`: countable; the deadline during a compile is missing (M2).
- `tests/programs/test_modules_leak.py`: countable.
- `tests/programs/test_module_runs.py`: countable; `stats()["compiled"]` is a count, and each module is made unlike any other, so a parallel run does not disturb it.
- `tests/shell/test_budgets.py`: countable. `tests/shell/test_lines.py:273` breaks and is not named (L3).
- None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one landing, green at its end.
- Dependencies: parts 2 to 6 and 10, unbuilt and named so; spec 5, on its branch and named so.

## Scale and the production posture

No statement, transaction or lock is added across a run, and a verb called directly never waits. The two reads of a module are bounded by the budget. The Cost table's row for a compile gives honest tools only, and its row for what stays compiled gives no figure. Both are per-process memory of the host that every caller shares, so both must be filled (H1, H2).

## Constitution and CLAUDE.md checks

The part composes the namespace's verbs and adds no primitive. No numpy, no assertion that validates, no fallback in Python for a hot path, no clock in a test. The budget is a statement of trust and not a cap on scale, since a host raises it.

## Premortem

1. A host reads "1 MiB, at most 453 MiB", sets the budget in a container of 4 GiB, and one caller starts four modules of 1 MiB made of empty functions. The process is killed with everyone's calls in it. H1. This is the most likely cause.
2. No one attacks at all, or someone does so slowly: a caller's build loop runs a new module each time, the process grows by tens of MiB a run and never gives them back. H2.
3. On a host of two processors, two compiles take both of wasiverse's workers, and another caller's `jq` answers 124. M1.

## Findings, most severe first

**H1. The memory of a compile is not what the text says it is, and the reason of decision 10 is false** ([decision 10](../part-12-exec-of-a-stored-webassembly-module-runs-it.md#the-run), "What a compile costs", Security, the docs). The text says that at a function cost of 50 the dearest module of 1 MiB "took 453 MiB, under the 512 MiB a run may hold anyway". A module of 1,048,456 bytes filled with empty functions took **1,526 MiB and 14 s of processor time**, at that same cost of 50 and within `max_wasm_bytes=1048576` (EXECUTED). One of 2 MiB took 3,006 MiB. Functions that load one word and drop it, 10 bytes each, took 651 MiB at 1 MiB. The function cost cannot see this shape: each function's estimate is nothing, and there are 262,000 of them. The saved row of 453 MiB is a file of 1,181,819 bytes, which a budget of 1 MiB refuses, so even that row is not of the size it is given for.

The figures are also each of one compile, while decision 18 lets `program_runs` of them go at once. Four of the shape above are about 6 GiB (INFERRED, from one), and four of the 4 MiB module the text names are 7.2 GiB. And wasiverse's own warning is quoted without the part that bears on this: "Its functions compile side by side, so their memory adds up across the processor's cores", "A file of 100 KB whose functions were each under the default passed 6.3 GiB", and "A typical file of 1 MB took 58 seconds of processor time" (READ, `SECURITY.md:11`). The readings here are of four cores.

The cost follows the count of functions, at about 6 KB each, so a count bounds it. With 20,000 functions a module of 1 MiB peaked at 128 MiB and one of 4 MiB at 132 MiB (EXECUTED). Honest files hold far fewer: 5,508 in the large Go tool, 1,706 in the small one, 217 to 329 in the Rust tools as `cargo` builds them, and 11,706 in the largest program wasiverse ships (EXECUTED, read from each file's function section). Fix text, for decision 10:

> **10. Two constants of `modules.py` bound what is compiled beyond its size: `MODULE_FUNCTION_COST`, 50, handed to wasiverse, and `MODULE_FUNCTIONS`, 20,000, counted by vfs.** `function_count(body: bytes) -> int | None` walks the headers of the module's sections, reads the count at the head of the function section and nothing else, and answers `None` where the walk leaves the file. `start` asks it after the magic. Over the bound the answer is `vfs.wrong_kind`, 126, "cannot execute binary file: it holds N functions, over 20000". `None` is left to wasiverse, which refuses such a file as malformed. Reason: a compile costs about 6 KB of memory a function however small the function is, and wasiverse's estimate looks at one function at a time: 1 MiB of empty functions took 1,526 MiB at a cost of 50 (EXECUTED). The tools measured hold 5,508 functions or fewer, and no program of wasiverse's more than 11,706.
>
> **A file system compiles and runs one stored module at a time.** `run_module` hands `within` the places `lines.module_places`, a `ToolPlaces(1)` that `RouterLines` makes at first use as it makes `run_places`. Reason: nothing ends a compile, so a count is the only bound on several at once, and a module then never holds a place that a word needs.

Decision 6 gains the row for the count. Decisions 17 and 18, the Cost rows and Security say "one" where they say `program_runs`, and Cost says that one run more than `program_runs` can be alive. Security gives the figures for the shapes above beside the five, says that they are of four cores and grow with cores, and quotes the three sentences of `SECURITY.md`. The row of 453 MiB gives its real size. Tests: `test_a_module_of_too_many_functions_is_refused_uncompiled`, at the bound and one past it, with the double called zero times for the second, and for a section that runs past the file; `test_one_module_runs_at_a_time_and_holds_no_place_of_a_words`. Evidence that closes it: the text, and the cost probe run again with empty functions among its shapes. If one module at a time is not taken, the finding closes too with every figure given as a product with `program_runs`.

**H2. What stays compiled is a standing cost of the process that no figure states, and it can be ten times the memory of a run** ([decision 16](../part-12-exec-of-a-stored-webassembly-module-runs-it.md#the-compile-and-the-cache), Cost, "Not checked"). The Cost table answers "the 128 MiB last used, counted in module bytes; the compiled code is larger | wasiverse's", and "Not checked" says it was not measured. It is the one cost that does not end with the run. EXECUTED, four different modules of 1 MiB one after the other, with freed memory handed back to the system after each:

| Shape, 1 MiB each | Kept after 1 | Kept after 4 | Each more adds about | At the cache's 128 modules (INFERRED) |
|---|---|---|---|---|
| empty functions | 136 MiB | 374 MiB | 79 MiB | 10 GiB |
| a load and a drop, 10 bytes each | 74 MiB | 208 MiB | 45 MiB | 5.6 GiB |
| 60 calls a function | 28 MiB | 81 MiB | 18 MiB | 2.2 GiB |
| 20,000 functions of 46 bytes | 23 MiB | 53 MiB after 5 | 8 MiB | 1 GiB |

So a caller who runs 128 modules, each once and each within every budget, leaves gigabytes in the process for as long as it lives, and no deadline, place or budget of the caller's covers it. At 14 s of processor time each on four cores that is some minutes of work. An honest caller whose build changes a module at every run fills it more slowly. The size of the cache is a constant of wasiverse's that no caller sets (READ, `crates/wasiverse-core/src/cache.rs:23`, `crates/wasiverse-core/src/lib.rs:115`). vfs cannot lower it, so the text must say it and the count of H1 must hold it down. Fix text, for decision 16, after "Nothing is written to disk.":

> **What the cache holds is the host's memory until the process ends.** It counts module bytes, and compiled code is larger: with the bounds of decision 10 a module of 1 MiB kept 8 to 18 MiB in the two shapes measured, so a full cache of them is about 1 to 2.5 GiB (EXECUTED for four and five modules, multiplied for 128). Nothing in 0.1.0 empties or shrinks it.

The row of Cost gives that figure as its bound, Security names it among what a hostile module can do, the production page says to add it to the memory planned for the process, and the asks of wasiverse gain "a size for the compiled cache that its caller sets". Evidence that closes it: those sentences, and a saved probe of what several modules leave behind.

**M1. A compile takes a worker that other callers' programs wait for, so another caller's program can fail by it** (Cost, "No other program starts then, because each holds a place"; "The event loop goes on"). wasiverse runs starts and every step of every run on one pool, of a worker for each processor `os.cpu_count()` reports and at most 8 (READ, `python/wasiverse/_types.py:62`, `docs/production.md:222`). With two workers, two compiles of 1 MiB held both, and a step of anything else queued behind them began after 5.86 s (EXECUTED). An `awk` cancelled after 1 s let go at 4.45 s, since a queued start is waited for (EXECUTED). The sentence quoted is true only where `program_runs` is no more than the workers and one file system is in the process. On two processors, with `program_runs` raised to 8 on four, or with a second file system beside the first, a program that holds its place waits for a compile it has nothing to do with, and answers 124. Where it had already made a verb call, part 5's decision 20 awaits it, so its caller is answered after the compile and not at its deadline (READ, `python/wasiverse/_drive.py:201-218`; INFERRED for vfs). The probe of `awk` beside a compile ran one compile on four workers and could not show it. With H1's one module at a time this needs a process of one processor, or several file systems. Fix text, for the paragraph after the Cost table:

> A compile holds one of wasiverse's workers, of which a process has one for each processor and at most 8, and the starts and steps of every other program wait for a free one. So on a host of one processor, or where as many file systems compile at once as there are workers, another caller's program waits for the compile and can answer 124 by it, or later than its deadline where it had made a verb call (EXECUTED with two workers: a step waited 5.9 s behind two compiles).

The same sentence goes to Security, and "at least two processors" to the production page. Evidence that closes it: the text, and the claim quoted removed or narrowed.

**M2. Decisions 17 and 5 have no test.** Decision 17 is the one that keeps a caller from starting more compiles than there are places, and nothing in the list fails if a build gives the place back at the deadline, awaits the compile, or runs the module after it. Part 5's tests hold `within` over doubles of `start`, and not that `run_module` puts the compile inside it. Decision 5 is held by the reader's test with no bound given, which does not show that `bash FILE` gives none. Evidence that closes it, in `tests/programs/test_modules.py`:

> - `test_a_compile_past_the_deadline_is_answered_and_keeps_its_place`: the double holds an event before its first file call, as a compile does. The call answers `vfs.timeout`, 124, while the event is unset; the place is still taken, and a second module's `exec` answers 124 with the double called once; with the event set, the place is free and no file call was made.
> - `test_bash_of_a_module_answers_as_it_did_where_modules_are_allowed`: `bash count.wasm` and `sh count.wasm` with `stored_module_bytes` set answer 126, "cannot execute binary file", with the double called zero times.

**L1. `PWD` is not said to be dropped.** A line always exports it, wasiverse raises `ValueError` for it (the answers probe), and by decision 11 that would be `vfs.internal`, 126, for every module a line starts. Part 6's decision 11 drops it for a word without naming the function that does. Fix text, for decision 9, after "no word is parsed": "`PWD` is left out of `env`, as part 6's decision 11 leaves it out, since `cwd=` sets it; it is dropped in the one place that serves both kinds of program."

**L2. Two shapes do not meet.** `read_module_body` answers `list[ResultError]` and `RunRefused` carries one. And `read_stored_script` may now answer `StoredModule` to `bash FILE`, whose call must narrow it for `ty`. Fix text, for decision 7: "Of several errors the first is raised as `RunRefused`; a read of one path answers one." For decision 14: "`bash FILE` passes no figure and can meet no `StoredModule`, so its call narrows with an `assert`, as part 10's decision 7 does for `FirstLine`."

**L3. `tests/shell/test_lines.py:273` states the members of `HOST_BUDGETS` and breaks.** Part 5 names it for its two budgets. Fix text, for Tests and Scope: "`tests/shell/test_lines.py:273` gains the name", and in "What the docs must say": "The docstrings of `HOST_BUDGETS` and `LOWERABLE`, and the sentence at `shell.md:427` on what a `cli` call may not lower, name it."

**L4. A process cannot end while a compile goes on.** `asyncio.run` cancels what is left and waits for it, and a cancelled start waits for its compile (READ, `python/wasiverse/_run.py:297-301`). So a deploy that stops the server waits out the compile, over 45 s for one shape of 4 MiB. Fix text, for decision 17: "A process that is asked to stop waits for it too, so its supervisor's own time to kill is what ends a long one."

## Checked and found clean

- **What a module can reach.** With `root=False`, one mount and nothing else named, there is no host folder, network, process or variable of the host's; the host call is refused by import (the answers probe). Compiled code never goes to disk (READ, `cache.rs:1031-1034`), so disk is no cost.
- **Another caller's compiled code** is met only by handing over the same bytes, after both reads passed as that caller. The two limits are not asked again on a hit (READ, `cache.rs:1059-1068`), which matters to no one: vfs checks the size itself, and a hit compiles nothing. The timing signal is stated honestly, with choice 3.
- **Every check a word gets.** The system actor, a call made while a policy is asked, `arguments=`, 64 MiB of words, the depth, the `ExecStep`, then the caller's `read` and the bit, twice; one `exec` row with the reads beneath it (the kernel probe).
- **A refused import, a missing `_start` and a wrong type are compiled first** (`compiled 1` in the answers probe). The text says only that no file call precedes a refusal, which is true, and the places cover it.
- **Part 5's decision 26** is amended for five texts by name, each held by a test on a real module.
- **Part 10's `FirstLine` and `interpreter_absent`** are untouched: a module is told apart before a first line is read, and one named by a `#!` line is no catalogue entry.
- **The forked worker.** `_programs_pid` is set only by a start that reads `/bin`, and running a module does not cause one, so a fork after a module's run alone answers `vfs.internal`. The text says so, and nothing hangs on it.
- **Notes.** Part 12 in 0.1.0 is ruled and not reopened. Decision 9's list of what is not handed names `executor`; an executor of vfs's own would also close M1, at the price of threads the plan removed.
- **Not reached**: four compiles at once, whose memory was not risked on a shared machine; a full cache; a host of many cores.

## Disposition

2026-12-22, after round 1. Every finding is answered in the text of part 12. Two new probes stand beside the others with their output: [the functions probe](../probes/release-0.1.0/what_a_module_of_many_functions_costs_and_leaves.py) and [the workers probe](../probes/release-0.1.0/a_compile_holds_a_worker_that_other_programs_wait_for.py).

- **H1**: taken, both halves, in decision 10, with the row in decision 6 and the figures run again (empty functions, 1.5 GiB). Four departures. The function is `shape_refusal`, since it judges two bounds. The walk is itself bounded, by `MODULE_SECTIONS`, 1,000, since half a million empty sections fit in 1 MiB and would stall the event loop. The most a compile within the bounds took is given as 384 MiB at 1 MiB and 599 MiB at 4 MiB, by nested loops and not by 20,000 small functions. "No program of wasiverse's more than 11,706" is not carried, since Python's file holds 100,629. The row of 453 MiB, a file over 1 MiB, is replaced. A second module waits inside its own deadline, then answers 124.
- **H2**: taken in decision 16, Cost, Security, the production page and the asks. One departure: the range is 9 to 58 MiB a module and about 1 to 7 GiB for a full cache, not 8 to 18 MiB and 1 to 2.5 GiB. Nested loops pass both bounds of decision 10 and left about 58 MiB each, so the count of functions does not hold this down, and the text says that nothing does.
- **M1**: taken in Cost, Security and the production page, and the sentence quoted is gone. The figures are of the workers probe: 1.6 s behind one compile with one worker, 2.9 s behind two with two.
- **M2**: taken; both tests are listed as written.
- **L1**: taken in decision 9, with the one place named, `program_environment` of `words.py`, and a test.
- **L2**: taken in decisions 7 and 14.
- **L3**: taken in Tests, Scope and the docs.
- **L4**: taken in decision 17 and on the production page.

## Round 2

Dated 2026-12-22, the last round. The amended text was read whole from the working tree against round 1, its Disposition and the saved outputs of the two new probes. Small probes were run, one at a time under 4 GiB of address space, at a function cost of 50: modules that pass both new bounds and put their bulk elsewhere, and the sizes of the sections of 21 real files. The labels are those of the first paragraph.

- **H1: open, as H3 below.** The two halves are in the text and right as far as they go: 20,000 functions, and one module at a time. The figures agree with the saved outputs, and leaving out the sentence on wasiverse's own programs was right. But the memory of a compile still escapes the bounds by other sections.
- **H2: closed.** The new range is right and the first one was too low: nested loops left 174 MiB after three, about 58 a module, and 128 of them are about 7 GiB. The text says that nothing in 0.1.0 holds it down, and the production page plans for it.
- **M1: closed.** The figures agree with the workers probe: 0.2 s to 1.8 s with one worker, 0.2 s to 3.1 s with two compiles on two.
- **M2: closed.** Both tests are listed.
- **L1, L2, L4: closed.** **L3: closed**, but for a file named wrongly (L5).

**The departures, judged.**

- **A second module waits inside its own deadline, then answers 124: sound.** It is part 5's `not_started`, with nothing read or compiled. A pipe of two modules does not wait on itself, since the second asks once its input is whole.
- **The walk of the sections: safe.** Each step reads at most 5 bytes of a length and moves forward by at least 2, and it stops at 1,000. A length past the file ends the walk, and wasmparser refuses such a file too. A length of more than 5 bytes, or past 32 bits, is refused by both. A second function section, or one out of order, is malformed to wasiverse before anything compiles, so the first count is the only one. A group of types is refused, since that feature is off (EXECUTED). The number of functions cannot be miscounted (READ and INFERRED). What escapes is not the walk but what it looks at.
- **1,000 sections: sound.** Refusing, and not giving up silently, is the right side.
- **Choice 4: keep the side taken.** Holding the place for the compile alone would be possible, and not better in 0.1.0. wasiverse gives no sign that a compile has ended, and a module that only computes makes no file call to tell it by. The one way is a run of the same bytes first with `max_fuel=1`, which compiled the module and stopped "out of fuel", after which the real run took 0.00 s and not 1.21 (EXECUTED). It costs a second copy and hash of the body on the loop's lock. It needs a second place for the real run, which is a word's. And between the two the module can leave the cache, so that the real run compiles outside the one place. At the plan's worst case, 0.2 runs a second of 2 s, the one place is in use four tenths of the time. No change is asked.

**H3 (new, High). A module of one function passes every bound of decision 10 and takes up to 1.5 GiB at 1 MiB, and 2.7 GiB at 4 MiB** ([decision 10](../part-12-exec-of-a-stored-webassembly-module-runs-it.md#the-run), the Cost row, Security, the production page). wasiverse also spends memory on each type, each entry of a table's elements, and each starting value of a global. The function cost does not see them, and the count of functions does not either. EXECUTED, each module with one empty function and a function cost of 50:

| What fills the file | Size | Peak memory | Processor time |
|---|---|---|---|
| one element segment of 1,048,276 function indices | 1 MiB | 1,452 MiB | 9.8 s |
| 113,298 different types | 1 MiB | 732 MiB, and 77 MiB left behind by each | 8.1 s |
| one element segment of 349,425 expressions | 1 MiB | 623 MiB | 3.7 s |
| 100,000 element segments | 400 KB | 493 MiB | 1.8 s |
| 209,655 globals that name a function | 1 MiB | 338 MiB | 2.6 s |
| 422,848 different types | 4 MiB | 2,657 MiB, and 565 MiB left behind | 33.7 s |
| 838,800 globals that name a function | 4 MiB | 1,352 MiB | 10.0 s |

So "the most found within the bounds was 384 MiB at 1 MiB and 599 MiB at 4 MiB" is false by a factor of four, and a host that plans its memory by the production page loses the process. A count of entries would not do, since the first row is one entry of one section. The size of the section does, and the walk reads it already. Four sections matter: types (1), tables (4), globals (6) and elements (9). Honest files are far below 64 KiB in each: the largest is 10,924 bytes, the elements of the large Go tool. Of wasiverse's programs only Python, already past 20,000 functions, is over, with 146,725 (EXECUTED, read from the headers). A module at the limit of three of the four sections at once, with 19,999 functions beside them, peaked at 266 MiB (EXECUTED), under the 384 the text gives. Imports, exports of 20,000 functions, active segments and data cost 244 MiB or less (EXECUTED). Fix text, for decision 10, whose first line says "Four constants":

> - **`MODULE_SECTION_BYTES`, 65,536, bounds each of four sections: types, tables, globals and elements** (numbers 1, 4, 6 and 9). `shape_refusal` judges the size that the section's header states, as it meets it, and reads nothing inside. Over the bound the answer is `vfs.wrong_kind`, 126, "cannot execute binary file: its section of <types, tables, globals or elements> is N bytes, over 65536". Reason: wasiverse spends memory on every type, element and global, and its estimate sees none of them: 1 MiB of element entries in a module of one function took 1.5 GiB, and 4 MiB of types 2.7 GiB (EXECUTED). The tools measured need 10,924 bytes or fewer. With each at its bound beside 20,000 functions a compile took 266 MiB.
> - **The walk goes on to the code section, number 10, or to the end of the file, and `MODULE_SECTIONS` counts the headers before it.** The answer is "it holds over 1000 sections before its code". Reason: elements stand after the functions. A section out of the format's order is wasiverse's to refuse, as malformed, before it compiles.

In the bullet on `MODULE_FUNCTIONS`, "judges this bound and the next" becomes "judges this bound and the two after it". The row of decision 6 becomes "more than 1,000 sections before the code, more than 20,000 functions, or more than 65,536 bytes of types, tables, globals or elements (decision 10)". Cost's rows say "the four bounds of decision 10" and "the headers before the code". The table of "What a compile costs" gains the first two rows and the 4 MiB row of types above. Security's "Without the count of functions 1 MiB took 1.5 GiB" becomes "Without the count of functions, or without the bound on those four sections, 1 MiB took 1.5 GiB". The third ask of wasiverse becomes "a bound on the whole file and not on one function: its types, globals and elements as well as its functions". Tests: `test_a_module_of_too_large_a_section_is_refused_uncompiled`, for each of the four at 65,536 bytes, which calls the double, and at 65,537, which does not, with a types section over the bound in a module that has no function section at all; and the case of 1,000 sections in `test_a_module_of_too_many_functions_is_refused_uncompiled` counts those before the code, with the elements after the functions. The probe is saved beside the others.

**L5 (new, Low). `RouterLines` is in `src/vfs/shell/budgets.py:123`, not in `host.py`.** Fix text, for Scope: `src/vfs/shell/host.py` loses "`module_places` where `RouterLines` holds `run_places`", and `src/vfs/shell/budgets.py` gains "(the name, its default, `RouterLines.module_places`)".

Not reached: a search for the dearest module within the four bounds, which stays a floor and not a ceiling, as the text says of itself; every row was read once.

Disposition of round 2, on 2026-12-22: H3 and L5 were applied with their fix text; no third round is held.

## Verdict

2026-12-22, round 1, on the draft over `14eed554`: Not yet: H1 and H2, and M1 and M2.

2026-12-22, round 2, re-read on the amended draft over `14eed554`: Not yet: H3. H2, M1, M2 and L1 to L4 are closed, and L5 is a write-in. The fix text of H3 closes it as it stands, with its probe saved.
