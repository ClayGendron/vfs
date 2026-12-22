# Spec review: A run is bounded by the line's budgets

Dated 2026-12-22. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 5](../part-5-a-run-is-bounded-by-the-lines-budgets.md) as an uncommitted draft over `14eed554`, with [the plan](../plan.md), parts 3, 4, 6, 8 and 9 where they meet it, the tree, and wasiverse 0.1.0 at `08726512`. Five questions came with it and no answer, summary or expected verdict. The box was 45 minutes and every step was reached inside it. Four sets of throwaway probes were run: limits at their edges and the ways a run stops; `within` as decisions 17 to 20 state it, over a loop closed by hand and over `asyncio.run`; a write in flight at the deadline, over SQLite in a file with its commit held for 1 s; and six programs reading one large file through a handle provider under the spec's fuel and file-call figures. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## The author's questions, answered first

1. **Facts about wasiverse 0.1.0.** The table of limits, `exit_code` being `None` at a stop, the pieces `on_output` is handed, the missing count of runs and the start that cannot be cut short all hold (EXECUTED and READ). Three statements do not. "A program reads it in about 16 calls of 64 KiB" is true of Python and Perl and false of `awk` and `sed`, which read 1,024 bytes a call (M1). "It runs once on every path", of the done callback, is false where the loop is closed with the run unsettled (M3). The example "stack overflow" is not what a deep recursion gave: `awk`, `jq` and `perl` each stopped with "out of bounds memory access" (L2).
2. **Budgets.** Each has a name, a default, a place it is set, a status and a kind, and the two new names fit `ShellBudgets`, `HOST_BUDGETS`, `to_limits` and `lower` as built (READ, `src/vfs/shell/budgets.py:36-44`, `:113-131`). One stop word, "cancelled", has no row that fits it (L2). The seconds left are read twice (L1).
3. **Outliving, holding, leaking.** A run ends on every path tried. A write of it can land after the caller was answered (H1). A place is held for ever by a loop closed by hand (M3). No other leak was found.
4. **The count of runs.** Four is right on the mean: 0.4 places in use, and part 8's `sed` adds about 0.03. A waiting run holds no lock, no transaction and no worker. It does hold its line's turn, so "no read waits on a run" is false (M2).
5. **Tests.** They count or read states. Each named decision has a test that would fail without it, except where H1, M1, M3 and L2 add one.

## Decisions, one line each

- 1, one module: holds, but its place in the layers is not decided (M4).
- 2, two host budgets: holds. `max_memory_bytes=1` ends "memory limit exceeded" and raises nothing, so a floor of 1 is sound (EXECUTED).
- 3, the figures: holds, but for L1.
- 4, ceilings afresh: holds, and matches `src/vfs/shell/host.py:542-547` and the documented rule for scripts.
- 5, fuel: holds.
- 6 and 7, memory: hold; the arithmetic follows from the probe's output.
- 8, the charge: holds. After a stop a close with a body to commit is refused by the same charge.
- 9, file calls: M1.
- 10, output: holds, at a budget of 0 too, since a dropped piece is marked `truncated`.
- 11, 12, 13: hold. `EFBIG` is what part 4 decision 6 expects.
- 14, four places: holds on memory; M2 for who waits.
- 15, `ToolPlaces`: holds; M3 for the case it does not reclaim.
- 16, the wait: holds.
- 17 and 18, one task and one place: hold but for M3.
- 19, first of three: holds.
- 20 and 21, not awaited and not shielded: H1.
- 22, `timeout_s` as well: holds.
- 23 to 25, the table and the streams: hold but for L2.
- 26, 134: holds (EXECUTED: `awk`, `jq` and `perl` trapped with a message that names no host path).
- 27, a cancel is raised: holds, with H1's wait before it.

## Acceptance criteria, countable as written

- `test_limits.py`: every test names a state or a count. `test_every_stop_word_of_wasiverse_has_an_end` cannot be written as the table stands, because two of the six fixed words are not in it (L2).
- `test_limit_runs.py`: countable. No real trap is run (L2).
- `tests/shell/test_budgets.py` and `test_lines.py:273`: countable, and the cited line is the one that breaks.
- None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one landing, since nothing calls the module until part 6; green once M4 is in it.
- Dependencies: parts 2, 3 and 4, not built and named so; spec 5, on its branch and named so. The names agree with part 3 (`charge`), part 4 (`hold_bytes`) and part 6 (`stdin_refusal`, `budget_for`, `RunMeter`, `within`, `answer_of`, `run_places`).

## Scale and the production posture

No statement and no transaction is added. Each structure has a bound: the meter's bytes by `output_bytes`, the input by 16 MiB, the live runs by `program_runs`. The worst case of about 4.5 GiB at four places is stated and is a sum of ceilings. The rule that a read never waits is not met as claimed (M2).

## Constitution and CLAUDE.md checks

The part composes the namespace's verbs and adds no primitive. No dependency on numpy, no cap on scale, no assertion that validates. The two budgets are a host's to raise. Article 5's bounds are declared figures.

## Premortem

1. A program writes, the line ends 124, a rewind or a second write follows at once, and the first write lands after it. H1.
2. A caller lowers `verb_calls` to 100 and `awk` stops in a file of 2 MiB at a budget named `file_calls`, which no one can set. M1.
3. Four slow Python runs hold the places, lines that pipe into `jq` fill the line turns, and every `cat` on the file system waits. M2.

## Findings, most severe first

**H1. A run's write can land after its `exec` has answered 124** ([decisions 20 and 21](../part-5-a-run-is-bounded-by-the-lines-budgets.md#running-a-bounded-program)). `within` never awaits the cancelled task. EXECUTED: with a commit in flight at the deadline, the caller was answered, `stat` of the file answered that it did not exist, and 1.5 s later it was there. A line does the opposite today: a verb past the deadline "is cancelled and settles before this raises" (`src/vfs/shell/host.py:855-860`), and `documentation/reference/shell.md:423` promises that "the verb's storage settles that cancel before the call returns". A line that types a program would break that sentence, and a rewind or a retry straight after the answer would miss the change. The departure is not named. It can be closed without waiting for a compile, because the start is over once a run has made its first charge. Text for decision 20:

> **20. A cancelled run that has made a verb call is awaited until its task ends; one that has made none is not.** The meter's count of verb calls says which. After the first charge the program's start is over, so what is left is the verb in flight, and the answer waits for its storage to settle it, as a line's does (`src/vfs/shell/host.py:855-860`). A cancel that arrives during this wait is kept and raised once the task has ended. Before the first charge no verb was sent and nothing can land, so the task is handed to the file system's `LeftToolTasks`, which holds it, reads its error and cancels it on close. This holds for every cancel of decision 19: a stop, the deadline and a cancel of the caller. Reason: a change must never land after the `exec` that made it has answered, and a caller must not wait seconds past its deadline for a compile.

Text for the outcome: "and the caller is answered at the deadline, or as soon after it as the storage has settled the one verb then in flight." The Cost row "After a stop" then says "the statement in flight, waited for, or the start in progress, not waited for". Decision 24's streams are read after the wait. Tests: `test_a_verb_in_flight_at_a_stop_settles_before_the_answer`, once for each of the deadline, a meter's stop and a cancel of the caller, where the double makes one charge and then holds an event; and `test_the_deadline_answers_while_the_cancelled_run_is_still_settling` says that its double has made no charge.

**M1. Sixteen file calls for a verb call is Python's figure, and `awk` and `sed` need 1,024** ([decision 9](../part-5-a-run-is-bounded-by-the-lines-budgets.md#each-figure)). Both read 1,024 bytes a call, as part 3 decision 7 says for `awk`. EXECUTED: at 160,000 file calls `sed` stopped "out of file calls" after 156 MiB, which is 156 verb calls of 10,000. EXECUTED: at 1,600, what a line lowered to `verb_calls` 100 hands over, `awk` and `sed` each stopped after 1.6 MiB, 2 verb calls of 100. So a program that reads does not meet the verb count first, and it ends under the name no host can set, which is what choice 2 says this side avoids. Text for decision 9:

> **9. wasiverse's count of file calls is 1,024 times the verb calls.** It counts every call a program makes to its files, answered from memory or not. A verb call fetches a window of 1 MiB (part 3), which Python reads in 16 calls and `awk` and `sed` in 1,024 of 1 KiB, the smallest read any of them asks for a large file (EXECUTED). So a program that reads in order meets the verb count first, at a lowered line too. The file-call count is there for the program whose calls make no verb, such as one that writes a body a byte at a time, and `fuel` and the deadline usually end that one sooner.

The table's row becomes "1,024 × `verb_calls`, at most 2**64 - 1 | 10,240,000", `FILE_CALLS_PER_VERB_CALL` is 1,024, and choice 2 says 1,024. Test: `test_awk_reads_past_a_window_under_a_lowered_verb_budget`, marked `programs("awk")`: `verb_calls` 10 over a file of 3 MiB, exit 0.

**M2. "No read waits on a run" is false: a run that waits for a place holds its line's turn** ([decision 15](../part-5-a-run-is-bounded-by-the-lines-budgets.md#runs-alive-at-once), [Cost](../part-5-a-run-is-bounded-by-the-lines-budgets.md#cost) and [Security](../part-5-a-run-is-bounded-by-the-lines-budgets.md#security)). A line keeps its turn from its start to its end (`src/vfs/shell/host.py:636-645`), and there are four a core. With four runs alive until their deadline, 16 lines that type `jq` or `awk` on a machine of 4 cores hold every turn while they wait, and the 17th line waits though it only reads (INFERRED from the code). From part 8 on `sed` joins them, at up to 13 lines a second. The verbs called directly do not wait. It is the documented behaviour of a slow tool (`shell.md:431`), so the design may stand, and the text must say it. Text for the Cost bullet:

> - **What waits on a run.** No lock and no transaction is held across one, and a verb called directly never waits. A line that types a program waits for a place and keeps its line turn meanwhile, as it does behind a slow tool. So where every place is held, enough lines that type programs hold every turn, and any other line then waits, up to its deadline. At 0.4 places in use this is rare; a host whose programs run long raises `program_runs`, and `lines` with it. Part 8's `sed` adds up to 13 runs a second of a few milliseconds each, 0.03 of a place.

Text for Security's last bullet: "Others wait in arrival order, a one-line `awk` behind four Python runs among them, and answer 124 at their own deadlines; the lines among them hold their turns meanwhile."

**M3. A loop closed by hand leaves its places held for ever** ([decision 18](../part-5-a-run-is-bounded-by-the-lines-budgets.md#running-a-bounded-program)). "It runs once on every path" is false. EXECUTED: one place, a run cancelled and unsettled, then `loop.close()`: the callback never ran, `held_count` stayed 1 after the file system's `cancel_all`, and the next run on a new loop answered "not started". `asyncio.run` gave the place back (EXECUTED), and `vfs.sync` ends its tasks before it closes its loop (`src/vfs/sync.py:1063-1074`). `ToolPlaces` is documented for use from one loop after another, and takes back only a place handed to a waiter, not one a dead loop's task holds. Text to add to decision 18:

> The one path it does not cover is a loop closed with the task unfinished, since a closed loop runs no callback. So `run_places` is asked through `within` alone, which keeps each live run's task beside its one-time release in a set of the `RouterLines`, and before it asks for a place releases and drops each whose loop is closed. The callback and this sweep call the same one-time release, so a place is given back once.

Test: `test_a_place_held_on_a_closed_loop_is_given_back_at_the_next_run`. The signature of `within` then takes `lines: RouterLines` in place of `places`, and part 6 decision 8 passes `lines=lines`. What closes this finding otherwise is a sentence that names the case as not served, with the word "every" taken out.

**M4. The module as placed fails the layer check, and Scope does not name the change** ([decision 1](../part-5-a-run-is-bounded-by-the-lines-budgets.md#the-module-and-the-figures), [Scope](../part-5-a-run-is-bounded-by-the-lines-budgets.md#scope)). Part 2 puts `vfs.programs` on the rung of `vfs.results` in `LAYERS` (`tests/lint/test_code_shape.py:72-117`, and its uncommitted change there). `limits.py` imports `active_line_budget` and `RouterLines` from `vfs.shell`, `ToolPlaces` from `vfs.offload` and `LeftToolTasks` from `vfs.catalogue`, all on higher rungs, and an import for typing alone is an edge too (READ). The rung of the whole package cannot simply rise, because part 6 has `vfs.tools` and `vfs.catalogue` read part 2's words. The test places a module by its deepest named prefix, so the module can have a rung of its own. Text to add to decision 1: "In `LAYERS` of `tests/lint/test_code_shape.py`, `vfs.programs.limits` has a rung of its own, above `vfs.catalogue` and below `vfs.base`, while the package's other modules keep part 2's." Scope's "In" gains `tests/lint/test_code_shape.py`. Part 6's `words.py`, which imports `limits.py`, goes above it in the same way.

**L1. The time left is read twice, so a run can answer 126 for a deadline** ([decisions 3 and 16](../part-5-a-run-is-bounded-by-the-lines-budgets.md#each-figure)). `Deadline.remaining()` answers 0.0 past the instant and `timeout_s=0` raises `ValueError`, which the table calls `failed`, `vfs.internal`. Text for decision 16: "The seconds left are read once, after the place is had. At 0 nothing starts; otherwise that same figure is `timeout_s`." `keywords` then takes it: `RunBudget.keywords(meter, timeout_s)`.

**L2. Two of wasiverse's six fixed stop words have no row, and "cancelled" would be called the program's fault** ([decision 23](../part-5-a-run-is-bounded-by-the-lines-budgets.md#how-a-run-ends)). They are "cancelled" and "uncaught exception" (READ, wasiverse `python/wasiverse/_types.py:33-40`). Under "any other `stopped`" both answer 134 with `success` true. That is right for the second. Text: the row `failed` is known by "any other exception, or "cancelled" where `within` cancelled nothing"; the row `trapped` by ""uncaught exception", or a trap's own text". In decision 26 the example becomes ""out of bounds memory access", which a recursion without end gave in `awk`, `jq` and `perl` (EXECUTED)". Test: `test_awk_that_recurses_without_end_answers_134`, marked `programs("awk")`, over `function f(n){return f(n+1)+1} BEGIN{f(1)}`.

**L3. Four sentences of the docs become false and are not named** ([What the docs must say](../part-5-a-run-is-bounded-by-the-lines-budgets.md#what-the-docs-must-say)). Text to add: "`shell.md:427` says that `lines` is the one budget the host's alone and that a `cli` call may lower any but the module's memory; both name the two new budgets. `:431` says that a line waiting for a program's place holds its turn, as for a slow tool. The docstrings of `HOST_BUDGETS`, `LOWERABLE` and `RouterLines` name them, and that of `ToolPlaces` says it also counts a file system's runs of programs, which hold no thread of vfs's." `src/vfs/offload.py`, for its docstring, joins Scope.

## Checked and found clean

- **Seam with part 6, for part 6 to close.** A NUL in a word or a variable's value, an empty name, and a name with `=` each raise `ValueError` in wasiverse (EXECUTED). Part 6 decision 10 refuses surrogates and `_PYTHON_` names alone, so these would answer `vfs.internal` for a caller's mistake. Its text gains them. Part 6 also passes `places=lines.run_places`, which M3 changes.
- **Seam with part 4.** On a cancel an `async` `close` of the provider is not run (READ, wasiverse `python/wasiverse/_mounts.py:244-256`, and the saved output of `what_programs_ask_a_handle_provider_for`), so a pending body is dropped with the provider, as part 4 decision 3 allows. The body's memory goes with the task.
- **A policy that raises or a cancelled verb never swallows the cancel**: `src/vfs/judging.py:63-65` and `src/vfs/call_log.py:1478` raise it again, so a cancelled run does not go on.
- **No cycle of waits** between places of tools, line turns and places of runs: a run's file calls start no tool and no line. Part 13 is named for the case that would.
- **Edges**: fuel, file calls and output of 0, a byte of memory, 20 MiB of one word and 200,000 words raised nothing (EXECUTED).
- **The settled rulings** were not reopened, and the three choices are taken as the text takes them.
- **Citations** opened: `budgets.py:22`, `:44`, `:63`; `host.py:236-250`, `:542-547`, `:937-943`; `host_components.py:55`, `:488-500`; `offload.py:382-396`, `:426`, `:536`; `catalogue.py:285`; `execution.py:50`, `:496`; wasiverse `docs/production.md:220-224`, `_drive.py:66`, `:336-337`, `_run.py:293-301`. All say what they are cited for.
- **The logger.** The lint asks each `getLogger` for its module's own `__name__`, so the log line of decision 25 on `vfs.programs` goes through the logger part 2 shares, however part 2 settles its place.
- **Not reached**: Postgres, more than one Python fork alive, macOS and Windows. The probes' own figures of memory were read in their saved output and not run again.

## Disposition

Answered on 2026-12-22 in the text of [part 5](../part-5-a-run-is-bounded-by-the-lines-budgets.md). Decisions 25 to 27 as reviewed are 26 to 28 now.

- **H1: taken.** Decision 20 has the finding's text, with the outcome, decisions 24 and 28, the Cost row and the tests. The late write and the fixed order were run again (EXECUTED, `when_a_stopped_runs_write_lands`), as was the premise: no file call came before wasiverse's start had returned. Decision 17 adds that `start` charges the meter for nothing of its own, since the count is what tells the two cases apart.
- **M1: taken.** Decision 9, the table, the constant and choice 2 say 1,024, and the test is named. The figures were run again (EXECUTED, `how_many_file_calls_a_large_read_takes`): `sed` ended at 156 MiB under 160,000 file calls, and at 16 times 10 verb calls `awk` and `sed` ended after 0.16 MiB.
- **M2: taken.** Decision 15, Cost and Security say that a waiting line keeps its turn.
- **M3: taken, by a sweep in another place.** `ToolPlaces` gains `release_when_done(task)`, and the sweep it already makes for waiters of closed loops covers such a task too. So `within` keeps `places`, and part 6 decision 8 passes `places=lines.run_places` unchanged. The case and the sweep were run (EXECUTED, `a_place_held_on_a_closed_loop_is_given_back`). Its test is in `tests/test_offload.py`, named for the next acquire.
- **M4: taken.** Decision 1 and Scope name the rung.
- **L1: taken.** Decision 16 reads the seconds left once, and `keywords` takes them.
- **L2: taken.** The rows `failed` and `trapped`, the example and the test are changed; the trap was run again (EXECUTED, `what_a_recursion_without_end_answers`). `node` and Python report such a recursion themselves and exit 1.
- **L3: taken.** The sentences are added, and `src/vfs/offload.py` is in Scope for the method and its docstring.

## Round 2

Dated 2026-12-22, the last round. The amended text was read whole from the working tree, against `d1594fb9` for the code, with parts 3, 6 and 9 where they meet it. The probes `when_a_stopped_runs_write_lands` and `a_place_held_on_a_closed_loop_is_given_back` were run again and gave their saved answers (EXECUTED). The saved outputs of the two others were read. The labels are those of the first paragraph.

- **H1: closed.** Decision 20 awaits a run that has been charged and hands over one that has not. The awaited order was answered after the file was there, for a deadline, a cancel and a second cancel (EXECUTED). The premise is stated and checked: no file call comes before the start has returned, and `start` charges nothing of its own. A budget of 0 verb calls sends no verb and counts none, so it is rightly not awaited. The outcome, decisions 24 and 28, the Cost row and the tests agree.
- **M1: closed**, but for the margin in L4.
- **M2: closed.** Decision 15, Cost and Security say what a waiting line holds.
- **M3: closed.** The sweep in `ToolPlaces` is the better place: it runs where the stranded waiters are already taken back, at each acquire and release, and `within` and part 6 keep their shapes. The set decides who gives a place back, so the callback and the sweep give it back once between them, and the next run on a new loop ran (EXECUTED). A forked child starts with the set empty beside a count of 0.
- **M4: closed.** The rung is named, and part 6 puts `words.py` above it.
- **L1, L2, L3: closed.** The time is read once, all six fixed stop words have an end, and the sentences of the docs are named.
- **The new decision 25, `RunRefused`: sound.** It needs no rule of its own for the place, the count or the streams, its status comes from the kind as every other does, and parts 6 and 9 use the same names and the same words.
- **The renumbering: clean.** Decisions 26 to 28 and the choices that cite them agree.
- **The default of 10,240,000 file calls: no new risk was found.** The calls are answered one at a time, and 160,000 of them already took longer than the 30 s deadline from a provider in memory (EXECUTED in round 1, 52 s for `sed`).

**L4 (new, Low). 1,024 leaves no room for the calls that open, end and close a file** ([decision 9](../part-5-a-run-is-bounded-by-the-lines-budgets.md#each-figure)). The text says that opening a file is a verb call of its own, whose 1,024 leave that room. Part 3 decision 9 makes the open and the read of the first window one verb call. Its probe shows `awk` reading 3 MiB in 3 verb calls and 3,076 file calls (READ, `a_read_provider_over_vfs_verbs_run_by_real_programs.txt`), where 3 times 1,024 is 3,072. So a program that reads whole windows to the end of its verb budget still ends as `file_calls`, within the last 0.4% of it. The effect is small, and no other text rests on it. Fix text for decision 9, in place of its first sentence and of "Opening a file is a verb call of its own (part 3), so its 1,024 leave room for the few calls that open and close it.":

> **9. wasiverse's count of file calls is 2,048 times the verb calls.** [...] That is twice the 1,024, because an open and the read of its first window are one verb call (part 3), so the 1,024 alone leave no room for the calls that open, end and close a file: `awk` read 3 MiB in 3 verb calls and 3,076 file calls (EXECUTED, `a_read_provider_over_vfs_verbs_run_by_real_programs`).

The table's row then says "2,048 × `verb_calls`, at most 2**64 - 1 | 20,480,000", `FILE_CALLS_PER_VERB_CALL` is 2,048, and choice 2 says 2,048. In `test_awk_reads_past_a_window_under_a_lowered_verb_budget` the budget is the exact one, `verb_calls` 3 over a file of 3 MiB, which fails at 1,024.

Not reached: a build of `within` over part 3's own provider, which does not exist yet, and Postgres.

Disposition of round 2, on 2026-12-22: L4 was applied with its text: the multiplier is 2,048 in decision 9, its table row, choice 2 and `FILE_CALLS_PER_VERB_CALL`, and the test's budget is `verb_calls` 3.

## Verdict

2026-12-22, round 1, on the draft over `14eed554`: Not yet: H1, and M1, M2, M3 and M4.

2026-12-22, re-read on the amended draft over `d1594fb9`: Fit to build. L4 is a write-in and needs no round.
