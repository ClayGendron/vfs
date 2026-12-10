# A line ended by its verb budget says so on stderr, in words

Built on 2026-12-09 for a budget: a line a budget ended while it ran prints `bash: the line stopped at its NAME budget of SIZE` on standard error, and its `vfs.budget_exhausted` fact carries `{"budget": NAME, "limit": SIZE}`. A deadline and a cancel print nothing new. A draft, written on 2026-12-04 from the landing of [a line has a verb budget and cli tightens it](../2026-11-21-a-line-has-a-verb-budget-and-cli-tightens-it/spec.md). The facts were run on `dev` at `cfd698dc` with that change applied, on memory storage. It is not reviewed, and nothing is built. It serves no roadmap story.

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

## Decisions

1. **A stderr line for a budget, not for a deadline or a cancel.** Decided 2026-12-09: a budget's end appends one line to the line's standard error, in the form of the shell's own diagnostics. A deadline (124) and a cancel (130) keep today's silence. Reason: the deadline and termination paths of `run_line` are being rebuilt by the runtime-termination work, and a sentence for them is additive there.
2. **The words.** Decided 2026-12-09: one sentence for every budget, `bash: the line stopped at its verb_calls budget of 1`, composed in the host from the name and size the machine reports (`budget_sentence` in `src/vfs/shell/host.py`). The name is the key a caller passes to `limits` (`verb_calls`, `loop_iterations`, `output_bytes`, `memory_bytes`, `module_memory_bytes`, `fuel`, `nesting`, `function_depth`); the host maps the machine's `output`, `memory`, `module_memory` and `source` to their keys. A budget no key sets (`stack`, `brace_words`, `glob_visits`) is named with no size: `bash: the line stopped at its stack budget`, and its data holds `budget` alone. The fact's detail is the same sentence without `bash: `, so no Rust spelling crosses the seam.
3. **The name and size ride in the error's data.** Decided 2026-12-09: `data == {"budget": "verb_calls", "limit": 1}`. Reason: additive, and a caller raises its budget without parsing prose.
4. **Nothing is said of earlier writes.** Decided 2026-12-09: today's behaviour; the shell reference page says that what a line wrote before it stopped stays written.

## Tests

`tests/shell/test_refusal_words.py`: a `cli` call with `verb_calls` 1 over two writes ends 137, prints exactly `bash: the line stopped at its verb_calls budget of 1` and holds the data; a line `loop_iterations` 50 ended prints the loop budget's sentence; a deadline, a cancel, a fault and a malformed reason have no sentence.

## Scope

In: what a line ended by a budget writes to stderr and puts in its error. Out: the budgets' sizes, what counts as a verb call, and the lower-only rule of `cli`.

## Not checked

- What a line ended by its deadline or by a cancel writes to stderr: left to the termination work.
- Whether any caller parses the old `Budget(...)` text: none in `src/` or `tests/` does.

## One line

A line that runs out of verb calls should say so in plain words on stderr, not end 137 in silence.
