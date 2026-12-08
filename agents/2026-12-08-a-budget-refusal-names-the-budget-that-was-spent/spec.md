# A budget refusal names the budget that was spent, and its hint says what to change

A draft, written on 2026-12-08. It is not reviewed, and nothing is built. Checked against `dev` at `c6a16bb4`. It serves the shell and the serving stories of 0.1.0: a model reads a refusal's hint and acts on it, so a wrong hint is a wrong instruction. It was found by the spike of [serving vfs over MCP](../2026-12-08-vfs-is-served-over-mcp/research/studies/07-what-the-tree-already-does.md), section 5, and rests on nothing unbuilt.

## The outcome wanted

A caller whose line was ended by a budget reads which budget ended it and what to change. `fs.cli("while true; do :; done")` ends with a message that names the instruction budget and tells the caller to shorten the line's work or have the host raise that budget. A caller whose verb ran out of hops still reads the hint about the mount chain. No budget refusal prints a hint about a budget it did not spend.

## What the code does today

- Every `vfs.budget_exhausted` error prints one hint, "Raise the hop budget or shorten the mount chain; a retry will exhaust it again." It is the kind's contract in `src/vfs/result_errors.py:289-293`, and a kind has one hint.
- The kind is raised for the hop budget at `src/vfs/base.py:2933`, with the detail "the hop budget ran out routing ...". The hint fits that case.
- The kind is raised for every budget of a shell line at `src/vfs/shell/host.py:346`, with the engine's own text as its detail. That text is a debug form built in `crates/vfs-core/src/shell_binding.rs:487-573`: `Budget("fuel", 20000000000)`, `Budget("memory", 4294967295)`, `Budget("module_memory", N)`, `Budget("stack", 0)`.
- Run on 2026-12-08: `while true; do :; done` ended after 7.1 seconds with the text `ERROR: Budget exhausted: Budget("fuel", 20000000000) — Raise the hop budget or shorten the mount chain; a retry will exhaust it again. (retry: never)` and status 137. The reply's text began with an empty line.
- [The shell's reference page](../../documentation/reference/shell.md) names the same budget "Instructions executed (`fuel`)" and lists thirteen budgets, each of which can end a line.

## The problem

A model that reads the hint is told to raise a budget that had nothing to do with its line, and a line has no mount chain to shorten. The detail is a constructor's debug text, which names the budget by an internal word and gives a number with no unit. Over MCP the text of a refusal is all a model sees, so the next call it makes is guided by words written for another fault. At the reference deployment a line runs about 150,000 times a day, and a line that loops is the commonest way to spend a budget.

## Decisions

1. Decided 2026-12-08: the hint of a budget refusal follows the budget that was spent, not the kind alone. The hop budget keeps today's hint. A shell line's budget gets the hint "Do less in one line, or have the host raise this budget; the same line will spend it again." Reason: one kind covers budgets with different remedies, and a hint is an instruction.
2. Decided 2026-12-08: the remedy is carried as a child kind, `vfs.budget_exhausted.shell`, with its own contract row, beside `vfs.budget_exhausted.truncated` and `vfs.budget_exhausted.authority`. Reason: a kind has one hint by construction (`KindContract`), the two existing children were made the same way, and a caller matching the parent kind still matches.
3. Decided 2026-12-08: the detail of a shell budget refusal names the budget by the name [the shell's reference page](../../documentation/reference/shell.md) and `shell_budgets` use, with its limit in words: "the line spent its instruction budget (fuel) of 20,000,000,000". The engine's debug text never reaches a message. The budget's name and limit are also kept in `data`, as `{"vfs.budget": {"name": "fuel", "limit": 20000000000}}`. Reason: a caller lowers or raises a budget by that name, and a number with no unit cannot be acted on.
4. Decided 2026-12-08: the exit status stays 137 and `retryable` stays false. Reason: `src/vfs/results/execution.py:41` maps the parent kind and its children to 137, and the same line spends the same budget again.
5. Decided 2026-12-08: a failed line's text does not begin with an empty line. Reason: the empty line is the separator before the facts of a line that printed nothing, and it carries no information.

## Tests

- `tests/shell/test_budgets.py`: for each budget a line can spend while it runs, the refusal's kind is `vfs.budget_exhausted.shell`, its message names that budget by its documented name, its `data` holds the name and the limit, and its text holds no "hop" and no "mount chain".
- `tests/base/test_dispatch.py`: a verb refused by the hop budget keeps the parent kind and today's hint.
- `tests/results/test_execution.py`: a line ended by a budget exits 137, and its printed text does not begin with a newline.
- `tests/mcp/`: the reply to a budget-ended line carries the new text and `isError` true.

## Scope

In: `src/vfs/result_errors.py`, `src/vfs/shell/host.py`, the rendering of a failed `Run` in `src/vfs/results/execution.py`, and `documentation/reference/shell.md` where it shows a budget refusal. Out: the engine's own `Budget(...)` text in `crates/vfs-core`, which stays as the engine's reason and is parsed at the one seam that reads it today; the budgets' values; and the second printing of a refusal inside a line, which the same study found and which belongs with the reply's wording in the serving spec.

## Not checked

- Which of the thirteen budgets reach `host.py:346` and which fail the line before it starts with status 2: only the instruction budget was run.
- Whether any test or caller matches the exact text of today's detail.
- Whether the seam at `host.py:345` should match the engine's reason by prefix, as it does today, or receive a typed value from the binding.

## Choices to confirm

1. **A child kind, or a hint chosen by the producer.** Taken: a child kind, because every hint today is a kind's and callers already match kinds by prefix. The other: let `classified` take a hint, which is smaller and breaks the rule that a producer writes no prose.
2. **The words of the hint.** Taken: "Do less in one line, or have the host raise this budget; the same line will spend it again." The words are a model's instruction and are cheap to change before 0.1.0 freezes them.

## One line

A line ended by a budget says which budget and what to change, under a child kind of its own, and the hint about the mount chain is kept for the hop budget alone.
