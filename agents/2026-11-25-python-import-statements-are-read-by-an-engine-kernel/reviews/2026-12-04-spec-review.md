# Spec review: Python import statements are read by an engine kernel

This review was written on 2026-12-04, in the light form of the spec review procedure, by a reader that did not write the spec. It read [the spec](../spec.md) as committed on `python-import-statements-are-read-by-an-engine-kernel`, cut from `dev` at `bd9bc4d1`, against the live tree at that commit. The box was 20 minutes; the review reached the verdict inside it.

Labels: EXECUTED means it was run; READ means the file cited was read; INFERRED means reasoning from the two.

## Probes of the live tree

1. The grammar is linked: `tree-sitter-python = "0.25.0"` at `crates/vfs-core/Cargo.toml:74`, `tree-sitter` 0.26.13 at `Cargo.lock:975-976` and `tree-sitter-python` 0.25.0 at `Cargo.lock:1386-1387`; the chunker loads it at `chunk.rs:93` (READ). No dependency is added, so the wheel budget is not engaged.
2. The Markdown precedent is where the spec says: `markdown_refs_batch` at `links.rs:58-63`, `fold_line` at `:71`, `MAX_CONTEXT_CHARS` at `:28`, `WalkCost` at `:102-106`, `walk` at `:114` with its empty return on a failed parse at `:117-119`, the lossy decode at `:211`, the binding at `python.rs:303-316`, `PROTOCOL_VERSION = 15` at `python.rs:29`, `EXPECTED_PROTOCOL = 15` at `native.py:35`, the seam's `markdown_refs` at `native.py:130-139`, the stub at `_native.pyi:19`, the guard test at `tests/test_native.py:273-278` and `TestMarkdownNesting` at `:321-339` (READ).
3. The grammar's three statement kinds, the `module_name` and `name` fields, `import_prefix` as `repeat1('.')`, `aliased_import` and `wildcard_import` are at `tree-sitter-python-0.25.0/grammar.js:152-202`, as decisions 4 to 6 read them (READ).

## What drifted since `27f3d24d`

1. `edges.context` is declared at `src/vfs/models/rows.py:619`, not `:576` (READ). Decision 7 is corrected.
2. "Protocol 16 is free" no longer holds: an open branch, `origin/grep-reads-a-pattern-as-its-matcher-does`, sets `PROTOCOL_VERSION` to 17 (EXECUTED: `git diff origin/dev...<branch>` over the open branches), and a second open branch takes 16. Builds on, decision 13, test 18 and the outcome are moved to 18.
3. Every other cited line holds at `bd9bc4d1` (READ, probes above).

## Decisions, one line each

1. Decision 1 holds: a new module beside `links.rs`, no dependency edited (READ, probe 1).
2. Decision 2 holds: a one-member registry would be speculative generality (INFERRED).
3. Decision 3 holds; the open choice it named is settled on its side, with the option not taken and the reason written into it (finding L1).
4. Decisions 4 to 6 hold against the grammar (READ, probe 3).
5. Decision 7 holds; one line citation drifted (drift 1).
6. Decision 8 holds: `Node::has_error` covers error and missing nodes beneath a node (INFERRED from the runtime's documented meaning).
7. Decision 9 holds: a cursor walk with field names read per child is linear, and the counters are those of the Markdown walk (READ).
8. Decisions 10 to 12 hold (READ, probe 2).
9. Decision 13 holds in rule and is moved to 18 (drift 2).
10. Decisions 14 to 18 hold (READ).

## Findings

1. L1, Low. The spec ended in a "Choices to confirm" section with one open choice, row per statement or row per module path. Fix: decision 3 states the side taken, the option not taken and why; the section is removed. Applied.
2. L2, Low. The nesting tests reached 5,000 parentheses at the seam and none in the crate, and no test fed an empty batch or a body cut mid-statement, though the outcome promises both. Fix: crate tests 16 and 17 (empty and truncated bodies; 10,000 nested parentheses, 10,000 unclosed brackets and 2,000 nested blocks, with why blocks stop at 2,000), the seam's `parens-10000`, and test 24 for the empty batch. Applied.
3. L3, Low. The gate omitted the crate's clippy run that CI holds. Fix: the gate line names `cargo clippy -p vfs-core --all-targets -- -D warnings`, and says where `scripts/docs.sh check` runs when `bun` is absent. Applied.

## Premortem

1. The kernel joins identifiers across an error node and mints a path nobody wrote: closed by decision 8 and test 9.
2. A statement of many names costs N squared through child-by-index access: closed by decision 9 and test 12.
3. The protocol number collides with an open branch and a stale extension is accepted: closed by moving to 18 (drift 2).

## Checked and found clean

1. No SQL, lock, row or verb changes, so no engine leg, budget or lock rule applies (READ, Cost).
2. No numpy, no designed cap, no pure-Python fallback; the oracle lives under `tests/support/` (READ).

## Verdict

Fit to build, on the spec as amended by findings L1 to L3 and drifts 1 and 2.
