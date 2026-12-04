# A line ended by its verb budget says so on stderr, in words

A draft, written on 2026-12-04 from the landing of [a line has a verb budget and cli tightens it](../2026-11-21-a-line-has-a-verb-budget-and-cli-tightens-it/spec.md). The facts were run on `dev` at `cfd698dc` with that change applied, on memory storage. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

A caller whose shell line was ended by a budget learns that from the line's own output, in a sentence that names the budget and its size.

## Builds on

- [A line has a verb budget and cli tightens it](../2026-11-21-a-line-has-a-verb-budget-and-cli-tightens-it/spec.md), which counts the verb calls a line asks for and ends the line with status 137 at its budget.

## What the code does today

Run on 2026-12-04 with a budget of one verb call and a line that asks for two.

- The line ends with status 137 (`BUDGET_STATUS`, `src/vfs/shell/host.py:90`, `crates/vfs-shell/src/machine/mod.rs:319`).
- Its stderr is empty.
- Its `errors` hold one `vfs.budget_exhausted` whose detail is the text `Budget("verb_calls", 1)` (`host.py:292`, `host.py:378`).
- Writes the line made before the budget ended it stay written.

## The problem

Two things a reader of the line's output cannot tell.

1. **Status 137 with no stderr reads as a kill from outside.** In a POSIX shell 137 is a process ended by `SIGKILL`. A caller that reads stdout, stderr and the status, as a shell user does, sees nothing that says a budget was spent. The reason is only in the structured errors.
2. **The reason is a debug spelling.** `Budget("verb_calls", 1)` is the Rust variant's shape, `Fatal::Budget(&'static str, u64)`, passed through as text. The memory, output and loop budgets take the same path (`crates/vfs-shell/src/machine/io.rs:101-183`).

## Decisions to make

1. **A stderr line.** Whether a budget's end writes one line to the line's stderr, in the form the shell's own diagnostics take, and whether a deadline (124) and a cancel (130) do the same.
2. **The words.** A sentence per budget, such as "the line asked for more than its 1 verb call", composed in the host from the budget's name and size, so no Rust spelling crosses the seam.
3. **Whether the size and the name ride in the error's data**, so a caller can raise its own budget by the right amount without parsing prose.
4. **Whether the refusal says that earlier writes stayed.** A budget that ends a line mid-loop leaves a partial result.

## Tests

Not decided. `tests/shell/test_budgets.py` pins the status and the kind; a test of the stderr line and of the composed detail belongs beside them, for each named budget.

## Scope

In: what a line ended by a budget writes to stderr and puts in its error. Out: the budgets' sizes, what counts as a verb call, and the lower-only rule of `cli`.

## Not checked

- What a line ended by its deadline or by a cancel writes to stderr.
- Whether any caller parses the `Budget(...)` text today.

## One line

A line that runs out of verb calls should say so in plain words on stderr, not end 137 in silence.
