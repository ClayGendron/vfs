# What crosses the shell's boundary is typed and declared once

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `39bc44e7`. It was found by two structural readings of the shell of 0.1.0 ([the first](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-the-structure-of-the-shell-structural-review.md), [the second](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md)) and is not needed for 0.1.0.

## The outcome wanted

Why a line ended, a budget's name, an exit status, an error's name and the shape of a reply are each declared in one place and cross between Rust and Python as fields, never as text to be parsed.

## Builds on

- [The shell crosses its boundary in binary](../2026-11-21-the-shell-crosses-its-boundary-in-binary/spec.md), a draft. The once-declared coding is a requirement of it; this spec is the part that can land on the JSON wire first.
- [A line that is ended is ended everywhere](../2026-12-09-a-line-that-is-ended-is-ended-everywhere/spec.md), a draft.

## What the code does today

| Fact | How it is known |
|---|---|
| `Fatal` is `Budget(&'static str, u64)`, `Cancelled`, `Internal(String)` in `crates/vfs-shell/src/machine/mod.rs:380`. `crates/vfs-shell-wasm/src/wire.rs:286` writes it as `format!("{fatal:?}")`. | READ |
| `crates/vfs-core/src/shell_binding.rs` formats strings of the same shape by hand for the budgets it enforces itself. `src/vfs/shell/host.py` parses them with `_BUDGET_REASON`, a regular expression, and `startswith`, maps names through `_BUDGET_KEYS`, and builds one such string itself to parse it a few lines later. | READ |
| Renaming a variant of `Fatal` would make the host classify the ending as `internal` with no test failing on the Rust side. | INFERRED from the two facts above |
| The budget keys are listed in `machine/mod.rs`, twice in `wire.rs`, twice in `shell_binding.rs` and twice in `host.py`. The exit statuses are declared three times. `_UNCOUNTED` in `host.py` is a hand twin of a list in `machine/io.rs`. | READ |
| `error_of` and `kind_of` exist in both `wire.rs` and `shell_binding.rs`. A reply reaches Rust from Python as a tuple; `decode_reply` accepts a `stat` of 6, 4, 3 or 2 fields and three shapes of `entries`. | READ |
| `wire.rs` holds every JSON number as `f64` and reads a `u64` with `n.max(0.0) as u64`: a value above 2^53 loses precision and a negative number becomes 0. Whether any value on the wire today is that large or negative was not traced. | READ; the hazard is INFERRED |
| `Request::Value` names its value by a string. `from` and `to` on the wire are `source` and `target` in the binding. | READ, the second reading |

## The problem

The boundary's vocabulary is kept equal by hand on each side. A change on one side is a silent change of meaning on the other.

## Decisions

1. **A budget is an enum named by its `limits` key, declared once in the machine and exported to Python.** `_BUDGET_KEYS` and `_BUDGET_REASON` go.
2. **The ending crosses as fields: its kind, and for a budget its key and limit.** No side formats or parses a `Debug` string.
3. **The exit statuses the two sides share are exported once.**
4. **A reply has named fields, and `decode_reply` accepts one shape of each.** Reason: the code is not released; no older shape needs reading.
5. **`error_of` and `kind_of` live on the types and are written once.**
6. **A number on the wire is read as the integer type its field declares.** Where the binary boundary lands first, this decision is met there.

## Choices to confirm

- Whether the limits a caller passes become a small frozen type in Python in place of a mapping checked against four sets, as the second reading proposes. This spec leaves the public shape as it is and types only what crosses.

## Cost

About 150 lines for decisions 1 to 3 and about 120 for 4 and 5, by the first reading's count. The protocol number moves.

## Tests

- A test over every variant of `Fatal` and every budget: the host's classification is read from fields, generated from the exported enum.
- A reply of an older shape is refused in words.
- A `u64` above 2^53 and a negative status cross the wire unchanged.

## Scope

In: `crates/vfs-shell/src/machine/mod.rs`, `crates/vfs-shell-wasm/src/wire.rs`, `crates/vfs-core/src/shell_binding.rs`, `src/vfs/shell/host.py`. Out: the binary coding itself.

## Not checked

- Which fields can hold a value above 2^53 today.

## One line

Each word the two sides share is declared once and crosses as a field.
