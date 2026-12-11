# The Low findings left for a decision, decided, and the order they are built in

[The record of the Low findings](2026-12-11-the-low-findings-and-what-was-done.md) left 21 entries for a decision. Each was put as a choice and decided on 2026-12-11. This record states the decisions and cuts the work into three waves, each built test first on the pull request's own branch and pushed there. It is the contract the next review reads those commits against. A finding is cited by its id; its text and the validator's correction of it are in the review and validation files beside this one.

## Decisions

1. A database URL the engine refuses exits 78 on every engine. `vfs sh`, `vfs rebuild` and `vfs serve` open one connection when they start, and a refusal there is the one-line configuration error and exit 78 that SQLite already gives. The precedent is Unix's: `sysexits` reserves 78 for a configuration error, and a daemon checks its configuration when it starts, not at its first request (INFERRED from recall; not read in a clone).
2. A legacy HTTP session belongs to the users and the service that opened it. It is bound to the caller's subjects and its actor; a caller with other subjects or another actor can neither use nor end it. The precedent is Plan 9's: a fid belongs to the connection and the user that attached it (INFERRED from recall of `attach(5)`; not located in the clone).
3. The internal cleanups, the public renames and types, and the structural moves are all built in this pull request.
4. The specs under `agents/` that still describe MCP resources and links are not rewritten here. That work is written as a spec of its own.

Where a finding or its validation names the shape to move to, that shape is taken. Where it leaves the shape open, the builder takes the smaller change, and the record of what was done says which and why.

## Wave 1: behaviour leftovers and cleanups that touch no public name

- C6: decision 1, for Postgres as for SQLite. The connection is opened once and closed; a database that is down is the same exit 78 with its own message.
- C5: decision 2.
- Q18: one shape for the judgement functions.
- Q19: the read-terminal flag is an argument of `_read`.
- Q24: the module-level `_HELD_LOOP_WARNED` goes; the warn-once state lives on the object whose loop is held.
- Q28: the 188-line Rust test is split and its tuple named.
- R6: `_from_native_reply` is cut into named parts; `schemas.py` is public first, private last; the strict base64 decoder that `schemas.py` imports as a private name of `adapter.py` gets one public home that both import.
- M6: the retention cutoff has one copy, in a module both `trash.py` and `retention.py` can import with no cycle; the head branch of `destroy_plan` that serves `admits` alone is folded into its one caller or kept with a docstring that says why.
- The spec for decision 4 is written, in a work directory of its own under `agents/`, with the list of files and what each says that is no longer true.

Left out of wave 1 because another fix is editing the same lines: Q3 (`_route_pairs`) and Q25 (the `serve()` docstring). Both are in wave 2.

## Wave 2: public renames and types

Built alone, after wave 1 and the fixes H1 to H4 are on the branch, because it touches every file that names a step.

- S13 and S17: the step fields are renamed to `paths`, and typed with the verbs' literal types.
- S15: a `Revision` type takes the place of bare revision strings.
- S20: of the three things called `cli`, the one the finding names is renamed, and the constructor says "kernel".
- S8: `from_call_tool_result` moves to a testing module; nothing in `src/` consumes it.
- Q27: one rule across the sibling modules: a value of the wrong type raises `TypeError`, a value of the right type that is refused raises `ValueError`.
- Q23: `decisions.log` and `judging.refused` take the names the finding gives; the command line strips a name before both of its comparisons, with the system name and with the anonymous one.
- Q3: one helper for the batch tail, in all four routes.
- Q25: the "Layer 2" wording leaves the `serve()` docstring.

Every renamed public name is renamed in the documentation pages, the docs export and the examples in the same commit, and no alias for the old name is kept: the design is unreleased.

## Wave 3: structural moves

Built alone, after wave 2.

- S2, Q2 and Q17: a verb's arguments are stated once. The step is built from the keywords and routed; the argument dict is not written a second time by hand.
- S4: MCP's posture check asks the kernel through one method; the adapter reads no storage protocol for it.
- S7, Q8 and S18: `adapter.py` becomes the forward half, the inverse half and the budgets, each a module, and a helper two of them share is public where it lives.
- S10: the per-call wire rules leave the transport handler.
- S11: the serve command moves from `vfs.cli` into `vfs.mcp`; `vfs.cli` still loads no MCP module until the command is run.

## What each wave is accepted on

- Tests first for a behaviour change (C6, C5, the strip in Q23, Q27); for a move or a rename, the tests that pinned the old place pass at the new one with no assertion weakened, and the count of collected tests does not fall.
- `ruff check`, `ruff format --check` and `ty check` at zero on `src/` and `tests/`; `tests/lint` green; every changed line of `src/` executed by a test; the docs export exits 0.
- The held probes under `probes/`, `probes-re-review/` and `probes-merge-check/` that still import give the output they gave before the wave, and the rights matrix is unchanged.
- A section "What was done" is appended to this record by each wave, with commit ids, tests, and anything left undone with its reason.
