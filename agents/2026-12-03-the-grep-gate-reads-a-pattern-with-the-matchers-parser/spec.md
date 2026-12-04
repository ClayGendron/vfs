# The grep gate reads a pattern with the matcher's parser

A draft, written on 2026-12-03 beside the rewrite of [the grep pattern spec](../2026-11-21-grep-reads-a-pattern-as-its-matcher-does/spec.md), whose decision 3 leaves the language gate as it is and names this spec for what the gate gets wrong. The facts were read or run on `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. It serves no roadmap story. It is best built after the second landing of the grep pattern spec, when the gate is the last reader of a pattern that is not the matcher's parser.

## The outcome wanted

A pattern is admitted or refused by `grep` on one reading of it, the matcher's. A pattern the matcher can run is refused only for a stated rule of the verb, with a message that names the rule, and the answer is the same on every interpreter.

## Builds on

- [The grep pattern spec](../2026-11-21-grep-reads-a-pattern-as-its-matcher-does/spec.md), a draft and not built. After its decision 1 the gram plan is read off the matcher's parse, and the gate's reading decides only whether a pattern is admitted.
- The matcher, built on `dev`. It refuses a pattern its parser cannot read, and a pattern that can match only a line terminator (`crates/vfs-core/src/verify.rs:86-101`, `:280-283`).

## The problem

- **The gate parses with Python's `sre`, and the matcher with regex-syntax.** The gate's docstring says it refuses what the regex crate refuses (`src/vfs/pattern_matching/grep.py:260-261`). It refuses by `sre`'s rules instead. Read.
- **A pattern the matcher can run is refused.** `\p{L}_count` is `invalid`, "bad escape \p at position 0", from a directory and in hand alike. Run, in the grep pattern spec's probe p01.
- **A pattern the two read differently is admitted, with a warning the caller never sees.** `[[:alpha:]]_count` is read by `sre` as a set followed by a literal `]`. It is admitted, and Python emits `FutureWarning: Possible nested set` in the server process on each parse. Run, p01.
- **The gate's reading moves with the interpreter.** `sre` is the running Python's, so what is admitted can differ between the interpreters vfs runs on. Read; no difference was run.
- **The matcher's test oracle is Python `re`.** It matches under the gate's language (`tests/support/oracles/matcher.py:1-11`), so it reads `[[:alpha:]]` as `sre` does, and the parity tests hold only for patterns the two parsers read alike. Read.

## Decisions to make

1. **Where the gate lives.** One shape drops the `sre` parse and lets `Matcher::new` be the gate, with each of today's refusals restated over the HIR: the text anchors, and whatever else the verb's line law forbids. Another keeps the `sre` gate and adds refusals for each construct the two parsers read apart, which is the list a differential test finds.
2. **What the admitted language becomes.** With the matcher as the gate, `\p{L}`, `\x{...}`, `(?x)` and `a++` (a repetition of a repetition in the crate, a possessive quantifier in Python) are admitted, and `\A` and `\z` need a rule of their own. Each is a change to the verb's contract.
3. **What the refusal messages say.** Today's messages are the gate's own for five constructs and `sre`'s for a parse error. The crate's messages differ in wording.
4. **What the oracle matches with.** An oracle in Python `re` can pin the matcher only inside the two parsers' common language, so the tests need that language written down, or another oracle.

## Tests

Not decided. Each is a count: for a list of patterns, the number admitted, the number refused and the message of each refusal, the same from a directory and in hand, on each interpreter in the CI matrix; and 0 warnings raised by an admitted pattern.

## Scope

In: `_gate` and its walk in `src/vfs/pattern_matching/grep.py`, `Matcher::new` in `crates/vfs-core/src/verify.rs`, and `tests/support/oracles/matcher.py`. Out: the gram plan and the index fold, which are the grep pattern spec's.

## Not checked

- No pattern was run on Python 3.11, 3.12 or 3.14.
- The full list of constructs the two parsers read apart. Six were run in p01; the differential test of the grep pattern spec will find more.
- Whether any caller depends on a refusal's wording.

## One line

The gate that admits a `grep` pattern still reads it with Python's parser, so it refuses patterns the matcher can run and admits one it misreads, and how it moves to the matcher's parse is not yet decided.
