# How the tests were judged

Written on 2026-12-25. The eight files beside this one each judge one area of `tests/`: for every test, whether it earns its place. Nothing was deleted or changed. The lists are judgements from reading; no test, mutant or coverage run was made for them, and the seconds they cite come from one recorded run that names only the 30 costliest files and the 50 costliest tests.

## What was read

- The tree at `cffd8588`, which is `dev` at `0b0dbfda` with the first stage of the faster checks.
- 17,504 collected tests in 422 files and 235,000 lines; the Postgres legs add 2,904 more by parametrization.
- The history of the checkout was shallow and began on 2026-12-05, so a test that began as the reproduction of a fault could not be told from its commit.

## The areas

| File | Area | Collected |
|---|---|---|
| `01-database-a-to-reads` | `tests/storage/database/`, through `test_reads.py` | 1,443 |
| `02-database-after-reads` | `tests/storage/database/`, after `test_reads.py` | 1,235 |
| `03-storage-conformance` | the files of `tests/storage/` and their contract modules | 2,210 |
| `04-base` | `tests/base/` | 2,531 |
| `05-top-level` | the files of `tests/` | 2,370 |
| `06-mcp` | `tests/mcp/` and `tests/mcp_servers/` | 2,008 |
| `07-shell-programs` | `tests/shell/` and `tests/programs/` | 2,186 |
| `08-smaller-areas` | kernel store, models, results, rendering, pattern matching, ranking, embedding, documentation, lint and scripts | 3,519 |

## The rules each list was judged by

A test earns its place when it pins something that matters and that nothing cheaper pins. For each test, or each group of tests that stand or fall together (a parametrized function, a class, a file of one shape), find:

1. **What it pins.** The contract, in words: a docstring's promise, a spec'd behaviour, a refusal, a permission rule, a bound at scale, a named past bug (docstrings that begin "Guards ..." name the fault they hold off).
2. **What else pins it.** Search for the same contract asserted elsewhere: at another layer (a unit test and the conformance suite and an engine leg), in another file, by a neighbouring parameter. Give `path:line`.
3. **What it costs.** Collected count, and seconds where the supplied facts have them.
4. **What would be lost.** Name one plausible fault in `src/` or `crates/` that this test catches and no other does. If none can be named after an honest look, say so.

Then one verdict:

- **Keep**: pins a contract nothing else pins, or a permission, data-loss, corruption or concurrency fault, or a scale bound, or a named bug.
- **Keep, cheaper**: the assertion is worth having and the work around it is not (a corpus larger than the assertion needs, a world rebuilt per test, a wait, a loop where a count would do). Say what the cheaper form is.
- **Thin the parameters**: a parametrized test whose cases fall into fewer real classes than it runs. Name the classes that matter and the cases that repeat one. Engine parameters count: a behaviour that no engine's SQL can change, run once per engine, repeats itself.
- **Merge**: two or more tests assert the same contract; name the one that stays.
- **Remove**: pins nothing a caller or a later change depends on. The kinds: asserts a private detail that is free to change (an exact statement text with no declared budget behind it, a private helper's shape, an internal call order); asserts its own double or fixture; exists to reach a line and asserts no behaviour; pins behaviour of code that is itself dead or due to go (say why); repeats another test word for word; guards a rule about documents or layout that no longer serves (for `tests/lint`).
- **Unsure**: say what would settle it.

Be conservative where the product's promise lives. Permission and rights tests, refusal classification, the caps and chunking at 10,000 files, crash and cancellation paths, replay and idempotence, and the two-engine parity of anything whose SQL differs are what vfs is for: the bar to call one of these removable is a second test, cited, that fails for the same fault. Be unsentimental elsewhere: a test is not valuable for being old, long, or hard to write.

Three checks before any verdict of Remove or Merge:
- **Coverage.** CI requires 100% line coverage of `src/vfs`. If a test may be the only thing that reaches a line, say "needs a coverage check" and name the lines; it can still be the wrong test for that line (then the verdict is "replace with a test of the behaviour", or the line is dead).
- **The mutant ledger.** A test that the ledger names as a mutant's killer is kept unless another killer is cited.
- **History.** `git log -S` or `git blame` on the test: a test added with a fix for a real fault says so in its commit.

Try to refute each Remove and Merge verdict before writing it down: look for the fault only this test would catch. Write down only the verdicts that survive, and mark each with a confidence (high, medium, low).

Also report, since the same reading shows it:
- **Gaps**: a contract in the area's source that no test pins, where one was noticed. Briefly; this is not the task.
- **Costly shapes**: a fixture or pattern that makes many tests in the area slow for no assertion's sake.

## What is owed before any row is acted on

- A coverage run with the row's tests removed, since CI holds `src/vfs` at 100% of its lines.
- A replay of each mutant the row names, and of every row of `context/standards/mutant-ledger.md` whose killer is among the tests removed.
- The full history of each test to be merged or removed.
- A recorded run with seconds for every test, on SQLite and on one Postgres version, since most savings in the lists are inferred.
