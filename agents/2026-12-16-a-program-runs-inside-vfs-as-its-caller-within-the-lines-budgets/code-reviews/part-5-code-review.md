# Code review of "A run is bounded by the line's budgets: work done, time, memory, output, file calls and input"

2026-12-22, round 1. A fresh review of one commit, `79c53d54`, against [part 5](../part-5-a-run-is-bounded-by-the-lines-budgets.md) with its `## Built` section, whose [spec review](../reviews/part-5-spec-review.md) stands at "Fit to build". The tree was a detached worktree, clean at the commit before and after; every mutation and every fix was tried in a copy of it. The method is five lenses in order, each finding tried against its own refutation, then the Security lens. The box was 40 minutes and was not used up. EXECUTED means it was run; READ means the cited file was read; INFERRED means reasoning alone.

EXECUTED at the commit, with a full program store: `tests/programs/test_limits.py`, `tests/programs/test_limit_runs.py`, `tests/shell/test_budgets.py`, `tests/shell/test_lines.py`, `tests/test_offload.py` and `tests/lint/test_code_shape.py`, 206 passed on three workers, the `slow` run of pandas among them. `ruff check` and `ruff format --check` are at zero over `src` and `tests`; `ty check` is at zero over `src/vfs/programs`, `src/vfs/offload.py`, `src/vfs/shell`, `tests/programs` and `tests/test_offload.py`. The whole suite, the engine legs, `scripts/ci.sh` and `scripts/docs.sh check` were not run.

## Scope

- `79c53d54` Bound a program's run by the line's budgets.
- 14 files, 1,521 lines added and 30 removed: `src/vfs/programs/limits.py` (new), `src/vfs/offload.py`, `src/vfs/shell/budgets.py`, re-exports in `src/vfs/shell/host.py`, docstrings in `src/vfs/base.py` and `src/vfs/programs/__init__.py`, their tests, one rung of the ladder and `documentation/reference/shell.md`.
- No word runs a program yet, so every run below was made through `within`, as part 6 is to make it.

## Acceptance criteria against evidence

- Decisions 1 and 2, the module and the two host budgets: met. `test_the_program_budgets_are_the_hosts_alone`, `test_a_program_memory_of_nothing_or_past_4_gib_is_refused_at_construction`, `test_a_program_runs_of_nothing_is_refused_at_construction`, `test_the_shells_machine_is_handed_no_program_budget`, EXECUTED.
- Decisions 3 and 4, the figures and the lower of each inside a line: met, EXECUTED. That a line's lower `output_bytes` is taken has no test (M2).
- Decisions 5 to 7, fuel and memory: met. `test_awk_meets_each_limit_as_the_table_says`, `test_jq_past_its_memory_answers_137_and_perl_its_own_status`, and the runs under Adversarial, EXECUTED.
- Decision 8, the count of verb calls: met for each stop and for the deadline. `test_the_charge_past_the_budget_answers_edquot_and_settles_the_stop`, `test_no_verb_is_charged_after_any_stop`, EXECUTED. Not met after a cancel of the caller (M1).
- Decision 9, file calls: met. `test_awk_reads_past_a_window_under_a_lowered_verb_budget`, EXECUTED. A budget of no verb calls is reported under another name (L3).
- Decisions 10 to 13, output, open files, held bytes, input: met. `test_output_past_the_budget_across_both_streams_stops_the_run_and_keeps_the_head`, `test_a_truncated_piece_stops_the_run`, `test_input_past_the_bound_is_refused_and_exactly_the_bound_is_not`, EXECUTED. That output is dropped after a stop that is not its own has no test (L2).
- Decisions 14 to 16, the places: met. `test_runs_are_served_in_arrival_order`, `test_a_run_with_no_place_in_time_starts_nothing_and_answers_124`, `test_a_place_had_with_no_time_left_starts_nothing_and_is_given_back`, and 2,000 runs under Adversarial, EXECUTED.
- Decisions 17 and 18, one task and one place: met. `test_a_place_given_back_as_its_task_ends_is_given_back_once`, `test_a_forked_child_holds_no_task_of_its_parents`, EXECUTED. That `within` hands its task to `release_when_done` has no test (M2).
- Decisions 19 to 21, the first of three, and the wait for a verb in flight: met for a stop and the deadline. `test_a_verb_in_flight_at_a_stop_settles_before_the_answer`, `test_a_second_cancel_during_the_wait_is_raised_once_the_run_has_ended`, EXECUTED. A cancel of the caller leaves the meter open (M1), and on Python 3.11 can be lost while the run waits for its place (L1).
- Decision 22, `timeout_s`: met. `test_the_keywords_name_every_limit_and_the_meters_on_output`, EXECUTED.
- Decisions 23 to 28, one table of ends: met. `test_every_end_has_a_row_and_its_status_is_the_kinds`, `test_every_stop_word_of_wasiverse_has_an_end`, `test_a_run_that_raises_shows_no_text_and_logs_its_type`, `test_a_refusal_raised_in_start_answers_its_own_kind_and_words`, EXECUTED. That a run that raised keeps what it had printed has no test (L2).
- Every test the spec names exists, and no assertion of the new tests reads a clock, EXECUTED by a search and READ.

## Findings, most severe first

- **M1 (Contract: breach). A cancel of the caller does not settle the meter, so a run whose cancel is swallowed goes on calling verbs for its cancelled caller.** `src/vfs/programs/limits.py:369`. A stop and the deadline each settle `meter.stopped`, and every later charge is refused. The branch for `CancelledError` only cancels the task. Decision 20 says that its rule "holds for every cancel of decision 19: a stop, the deadline and a cancel of the caller", and here the one `task.cancel()` is all that ends the run.
  - EXECUTED: `awk` writes 40 files in a loop, and what answers the verbs swallows one `CancelledError`. After a cancel of the caller at its 3rd verb call the run made 118 more, until all 40 files were written, and the caller was held 24.8 s. The same swallow at the deadline: no verb more, answered at once.
  - It is Medium because vfs's own verbs raise a cancel, so it takes a host's policy or storage that swallows one, as `asyncio.wait_for` on Python 3.11 does where its wait ended in the same turn of the loop (L1).
  - **The fix**, EXECUTED on a copy, where the same run made no verb call more: `meter.stop(End.failed)` as the first line of the `except asyncio.CancelledError` branch, before `_let_go`. The end is never read, since the cancel is raised.
  - **The test**, seen failing at the commit (a second charge answered `None`) and passing with the fix: `test_a_cancelled_run_that_goes_on_is_charged_for_no_more`. A `start` charges once, says it is inside, waits on an event, catches the `CancelledError`, charges again and returns `done(0)`; the caller is cancelled once it is inside; the second charge is `Errno.EDQUOT` and `meter.verb_calls` is 1.
- **M2 (Tests: survived mutants). Two bounds can be removed with every test green.** The code is right in both. Each test below passes at the commit and fails under its mutation, EXECUTED.
  - `src/vfs/programs/limits.py`, `budget_for`: with `output_bytes=budgets.output_bytes`, a program in a line lowered to a small `output_bytes` prints up to the file system's. `test_inside_a_line_a_run_takes_the_lower_of_each_and_the_sooner_deadline` gives the line 900 against the file system's 500, so it never sees the line's figure taken. **What closes it**: in that test, a line of `{"output_bytes": 400}` under the file system's 500 answers 400.
  - `within`: with `places.release_when_done(task)` changed to `task.add_done_callback(lambda _: places.release())`, a run cut short by a loop closed by hand holds its place for ever. The tests of the sweep drive `ToolPlaces` alone. **What closes it**: `test_a_run_cut_short_by_a_closed_loop_gives_its_place_back`, over `Bounded(1)`: a `Held` run is begun on a loop that is then closed, and a second run through `within` under `asyncio.run` ends `exited`.
- **L1 (Contract: breach). On Python 3.11 a cancel that lands as a place is handed over is lost, and the program starts for a caller that has cancelled.** `src/vfs/offload.py:457`, which `within` awaits at its first line. In 3.11 `asyncio.wait_for` returns the answer of a wait that is done and drops the cancel. EXECUTED, over `ToolPlaces` taken out of the module: on 3.11.18 `acquire` answered the place and the cancel was gone; on 3.12.3 it was raised and the place given back. `requires-python` is `>=3.11`. It is Low because the window is one turn of the loop, the run still ends at its deadline, and the line is older than this commit; a run makes it cost more than a tool did.
  - **The fix**, EXECUTED on a copy, where 3.11.18 raised the cancel with no place held, and the tests that name `ToolPlaces` or `tool_places` passed with the tests of this part, 456 in all: in `acquire`, `await asyncio.wait({waiter.future}, timeout=remaining)` in place of both awaits, the `except TimeoutError` removed, the `except BaseException` kept, and after it `if not waiter.future.done(): self._leave(waiter); return None`.
- **L2 (Tests: survived mutants). Three smaller conditions can be removed with every test green.** Each test passes at the commit and fails under its mutation, EXECUTED.
  - `RunMeter.on_output`, its first two lines: output after a stop that is not its own is kept. The test: a piece `a`, `meter.stop(End.deadline)`, a piece `b`; `meter.stdout` is `b"a"`.
  - `_end_of`, its last line: a run that raised loses what it had printed (decision 24). The test: a `start` that calls `keywords["on_output"]` with `before` and raises `TypeError`; `ended.stdout` is `b"before"`.
  - `src/vfs/offload.py`, `_reclaim_stranded`: with `self._held -= 1` in place of `self._hand_on()`, a newcomer overtakes the waiter in front. The test: a place held by a task on one loop, a waiter on another, the first loop closed, then an `acquire` with no time left answers `None` and the waiter has the place.
- **L3 (Contract: gap). With `verb_calls` of 0 a run that opens a file is told "the run stopped at its file_calls budget of 0", which names a budget no host sets.** `budget_for`, `file_calls`. EXECUTED with `awk` over one file. The status, 137, is right, and only a host that sets 0 meets it, since a line lowered to 0 cannot send the `exec`. **The fix**: `FILE_CALLS_PER_VERB_CALL * max(1, verb_calls)`, and a case `{"verb_calls": 0}` with `file_calls` 2,048.

## Lenses

### Contract

Each decision was read beside its lines, with the departures of `## Built`, the docstrings, the commit message and `shell.md`. The commit message says that "a cancelled run that made a verb call is awaited so no save is cut in half", and it is (Adversarial). The four budgets that `shell.md` calls the host's alone are the four that `LOWERABLE` leaves out.

Clean: the table of ends against `ENDS`, the statuses, the words, the one log line of `failed` and none for `files_gone`, `refused` or a stop; the seconds read once; the place given back on every path of `within`. Not reached: the rendered docs site.

### Scale

Work per verb call is one comparison and one addition, and per piece of output one append. The sweep visits at most `program_runs` tasks at each acquire and release. No statement, table or lock of a database is touched, and no lock is held across a wait. Output is held twice at most, in the meter and in `Completed`, each within `output_bytes`.

Clean: the figures at 0, at 1 and at 2**64 - 1 for every budget, EXECUTED with `awk`: each ended with a status of the table and none with 126. Not reached: four Python forks alive at once, which the spec lists as not checked.

### Tests

24 mutations of `limits.py`, `offload.py` and `budgets.py` were run against the four test files without the `slow` run. 17 were caught, 2 of them by a run that did not end. One was the same code in other words. Six survived: two are M2 and three are L2. The sixth removes `task.exception()` in `_let_go`, whose loss changes no answer: the loop alone reports an error nobody read.

Clean: the deadline, the wait for a verb in flight, the second cancel, the place at no time left, the sweep, the callback, the fork and the count of file calls are each pinned. A test that must see a deadline pass uses a double that always has a moment left, so no machine is too slow. Not reached: a mutation of each row of `ENDS`.

### Ownership

Layer map: `vfs.programs.limits` on a rung of its own above `vfs.tool_edges` and below `vfs.base`, `vfs.offload`, `vfs.shell.budgets`, `vfs.shell.host`, `vfs.programs` and `vfs.base` on the rungs they had; adds `vfs.deadline`, `vfs.result_errors`, `vfs.results.execution`, `vfs.shell.host` and `vfs.shell.host_components` to the first, and for typing alone `vfs.catalogue`, `vfs.offload`, `vfs.paths` and `vfs.shell.budgets`, and `vfs.offload.ToolPlaces` to `vfs.shell.budgets`, which imported that module already; ladder changed: `LAYERS` gains `vfs.programs.limits`.

Size: `src/vfs/programs/limits.py` 0 to 427, `src/vfs/offload.py` 832 to 861, `src/vfs/shell/budgets.py` 216 to 255, `src/vfs/shell/host.py` 1,159 to 1,165, `src/vfs/base.py` 7,142 to 7,145, `src/vfs/programs/__init__.py` 14 to 15; allowlist unchanged.

The lower of each ceiling is worked out in `budget_for` and in `host.py:548`, over two shapes of budget; the spec cites the second as the rule the first follows, and one helper for both would hold two lines. Places reuse `ToolPlaces`, and tasks let go reuse `LeftToolTasks`. No misplaced block was found.

### Adversarial

EXECUTED, each through `within`:

- `node` and `python3` in a tight loop, and `python3` inside one long regular expression, all with fuel of 2**64 - 1 and a deadline of 3 s: 124 at 3.00 s, the output before it kept, the place back within 20 ms. With the default fuel both loops ended 137.
- `python3` and `node` reading a file whose verb takes 50 s, deadline 3 s: 124 at 3.00 s, one verb call made, nothing left running.
- `python3` asking for 700 MiB: `MemoryError`, status 1. Asking 8 MiB at a time until refused: it held 472 MiB of its 512. `node` at 128 MiB: its own error, 1.
- `python3` that catches every error of 200 file calls under a budget of 5 verb calls: 137, 5 calls made.
- A deadline of 1 ms, and seconds left of 1e-10, 1e-7 and 1e-4: 124, never 126.
- 2,000 runs of doubles over 3 places, with random deadlines, errors, slow cancels and cancels of the caller: at most 3 alive at once, and at the end no place held, no waiter, no task kept and none left.
- 60 runs of `awk` that write files to SQLite in a file, stopped at random moments, half by the deadline and half by a cancel, some twice: the folder and the count of verb calls were the same 80 ms after each answer as at it, 60 of 60.

Not reached: a cancel with a statement in flight on Postgres, which the spec lists as not checked; a loop closed by hand while a program's step is still on its worker thread, where the place is given back before that step ends (INFERRED, bounded by `timeout_s`).

## Security

The method is `.claude/skills/security-audit/SKILL.md` in guidance mode, with no run folder. The blocks read against are "Resource and file handling", "Business logic" and "Feature abuse and data leakage".

- Boundary: a caller's program against the host's processor, memory and places. Control: `budget_for`, the keywords, the meter, `within`. Sink: the one run of wasiverse. `rejected`: no program above outran a bound, and none can raise a figure.
- Boundary: a caller's program against the data of its caller after a stop. Control: the meter and the wait of `_let_go`. `confirmed`, low: M1, which needs a host's own code to swallow a cancel, and whose verbs are still judged as the caller.
- Boundary: the text of a host's error against the caller. Control: `answer_of`. `rejected`: only a trap's own words and a refusal's message reach the line, and `format` is given the trap as a value and never as a pattern.
- One caller can hold every place for one deadline. The spec states it and puts a bound per caller out of scope, so it is no finding.

## Standards checks

- Tests first: the red run of M1's test was seen at the commit; the red runs of the commit's own tests were not reproduced.
- The constitution: the diff adds no primitive and reaches no store; each verb of a run is still judged as its caller.
- The production posture: no statement, no assumption of SQLite, no designed cap on the corpus, no numpy. The two new budgets are the host's to raise.
- The patterns standard: a frozen dataclass for the figures, one mapping for the ends, named tuples for the answers.
- Tooling: `ruff check` and `ruff format --check` at zero, `ty` at zero over the paths named above; each `assert` narrows; imports at the top; no spec number in a comment or a docstring.

## Disposition

2026-12-22, on the working tree above `f56577a5`.

- M1: fixed. The branch for a cancel of the caller settles the meter before the run is let go. `test_a_cancelled_run_that_goes_on_is_charged_for_no_more` was seen failing before the change, its second charge answered `None`. Decision 19 and `## Built` say so.
- M2: fixed, by tests alone. `test_inside_a_line_a_run_takes_the_lower_of_each_and_the_sooner_deadline` takes a line's 400 under the file system's 500, and `test_a_run_cut_short_by_a_closed_loop_gives_its_place_back` begins a run through `within` on a loop then closed. Each was seen failing under its mutation.
- L1: fixed. `ToolPlaces.acquire` waits with `asyncio.wait`. `test_a_cancel_that_lands_as_a_place_is_handed_over_is_raised` puts 3.11's rule in place of `asyncio.wait_for` and lands the cancel in each of eight turns of the loop, so it was seen failing on 3.13 before the change. EXECUTED on 3.11 as well, over the class cut out of the module: at `f56577a5` the cancel was lost in three of the eight turns, and with the change in none.
- L2: fixed, by tests alone: `test_output_after_any_stop_is_not_kept`, `test_a_run_that_raises_keeps_what_it_had_printed` and `test_a_place_taken_back_from_a_closed_loop_goes_to_the_waiter_in_front`. Each was seen failing under its mutation.
- L3: fixed. A budget of 0 verb calls hands 2,048 file calls, so the run ends under `verb_calls`. `test_a_run_of_no_verb_calls_may_still_ask_for_a_file` was seen failing before the change. The table of decision 3 says so.

## Verdict

Does not land yet: M1, a cancelled caller's run that can go on calling verbs, closed by one line and its test; and M2, two bounds whose loss no test sees, closed by their two tests.

## Round 2

2026-12-22, on `a8497392`, a detached worktree, clean before and after. The diff from `79c53d54` was read over `src/vfs/programs/limits.py`, `src/vfs/offload.py`, `tests/programs/test_limits.py`, `tests/test_offload.py` and the text of part 5; the change to `caller_files.py` between them was not reviewed here. Every mutation was made in a copy.

EXECUTED at the commit: the four test files of round 1 that hold this part's tests, `tests/lint/test_code_shape.py` and the seven files that name `ToolPlaces` or `tool_places`, 559 passed on three workers, the runs of real programs among them. `ruff check` and `ruff format --check` are at zero over `src` and `tests`, and `ty check` is at zero over `src/vfs/programs`, `src/vfs/offload.py`, `tests/programs` and `tests/test_offload.py`. The whole suite, the engine legs, `scripts/ci.sh` and `scripts/docs.sh check` were not run.

- M1: closed. EXECUTED: the run of round 1, `awk` writing 40 files while one cancel is swallowed, made no verb call after the cancel of its caller, where it made 118, and the caller was answered at once, where it was held 24.8 s. With the new line removed, `test_a_cancelled_run_that_goes_on_is_charged_for_no_more` fails.
- M2: closed. EXECUTED: each of the two mutations now fails, the first in `test_inside_a_line_a_run_takes_the_lower_of_each_and_the_sooner_deadline`, the second in `test_a_run_cut_short_by_a_closed_loop_gives_its_place_back`.
- L1: closed. EXECUTED on Python 3.11.18 and 3.12.3, over the class cut out of the module: a cancel landed in each of eight turns after the hand-over was never lost, and no place stayed held. With `asyncio.wait_for` put back, `test_a_cancel_that_lands_as_a_place_is_handed_over_is_raised` fails.
- L2: closed. EXECUTED: each of the three mutations fails in the test written for it.
- L3: closed. EXECUTED: with `max(1, ...)` removed, `test_a_run_of_no_verb_calls_may_still_ask_for_a_file` fails.

The rewritten wait of `ToolPlaces.acquire` was attacked by itself, on 3.11.18 and 3.12.3. EXECUTED: 80 waits whose timeout and hand-over fell due in one turn of the loop, in both orders, each answered the place or `None`, and the count of held places agreed with the answer every time. 2,000 callers over 3 places, with random deadlines, some with none, and random cancels: at most 3 held at once, and at the end no place held, no waiter and none handed over and not taken. 800 runs through `within` over 3 places ended the same way. READ: a place handed to a waiter whose timeout comes first is passed on by `_leave`, and the late wake finds a future nobody waits for, which does no harm.

Two mutations of the new lines were tried as well. Without `_leave` on a cancel, the test of L1 fails. Without `_leave` on a timeout, the test files of this part pass, but `tests/base/test_tools.py` does not end: its 104 tests that are not `slow` pass in 25 s at the commit, and under the mutation the run was still held at 150 s, with `test_a_call_with_no_place_did_not_start_and_a_body_that_outlives_its_call_warns_once` among the four that had not finished. So the line is held there.

The text agrees with the code: the row of `file_calls` in decision 3, the bullet of decision 19 on a cancel of the caller, and the three paragraphs added to `## Built`. No new finding.

### Verdict of round 2

2026-12-22, re-read on `a8497392`: Lands. Every finding of round 1 is closed, by a fix or a test seen to fail without it, and the fixes brought no new one.
