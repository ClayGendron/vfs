# A long grep pattern does not hold the event loop

A draft, written on 2026-12-03 from the second landing of [the grep pattern spec](../2026-11-21-grep-reads-a-pattern-as-its-matcher-does/spec.md) and the review of it, which found the gram walk's work growing with the square of a pattern's length. That is fixed on the branch. What is left is recorded here. The facts were read on the branch `grep-reads-a-pattern-as-its-matcher-does` at `12c4794a`, or run on 2026-12-03 on a 4-core machine with two test suites running beside the runs, so the times are loose. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

A `grep` whose pattern is very long costs the calls beside it nothing they can notice: either the pattern is refused before it is compiled, or it is compiled where no other call waits on it.

## Builds on

- [The grep pattern spec](../2026-11-21-grep-reads-a-pattern-as-its-matcher-does/spec.md), both landings built on its branch and not yet on `dev`. Its walk's work is linear in the pattern's length, nested repetitions and forks that fold back to one variant among them, since the walk keeps each variant as a rope that a step joins in constant time; pinned by `the_walks_work_is_linear_in_the_patterns_length` in `crates/vfs-core/src/gram_plan.rs`, which counts ten shapes at n and 2n. Its choice 9, ruled 2026-12-03, keeps the plan a list of whole branches.
- [The gate draft](../2026-12-03-the-grep-gate-reads-a-pattern-with-the-matchers-parser/spec.md), not built. It moves the language gate onto the matcher's parser, and a refusal by length would sit in that gate.

## The problem

- **Nothing bounds a pattern's length.** No gate, verb or face refuses a pattern for its size. Read: no length is tested in `src/vfs/pattern_matching/grep.py` or in `src/vfs/storage/backends/database/grep.py`. The `regex` crate refuses a pattern whose compiled program passes its size limit: `ab.*` repeated 10,000 times, 40,000 characters, is refused, and `[ab]c` repeated 32,000 times, 160,000 characters, compiles. Run in a scratch crate on `regex` 1.13.1 with the crate's default limits, which `crates/vfs-core/src/verify.rs` does not change.
- **The matcher is compiled on the event loop, with the interpreter lock held.** `grep_rows` calls `compile_verifier` in line (`src/vfs/storage/backends/database/grep.py:252`), and the binding's constructor runs the parse, the walk and the compile without releasing the lock (`crates/vfs-core/src/python.rs:143-147`), where every other kernel entry releases it. Read. Every other call of the process waits for that long.
- **What a compile costs, by length.** For `[ab]c` repeated, after the fix: about 0.25 milliseconds at 100 characters; 0.09 seconds at 10,000 and 0.16 seconds at 20,000 through the binding; the walk alone about 0.2 seconds at 20,000 and 2.0 seconds at 160,000; the `regex` compile alone 24 milliseconds at 20,000 and 0.36 seconds at 160,000. A `grep` on SQLite with a 10,000-character pattern holds the loop for 0.13 seconds, where the reviewed build held it for 10.7. Run.
- **The plan grows with the pattern, 64 times over.** Past the width cap every branch carries the same later grams. `[0-7][0-7]` and then 40,000 characters of literal returns 64 branches and about 1,000,000 grams, and the `grep` takes 0.75 seconds end to end. Random text with a class of two every 20 characters returns 433,408 grams at 11,500 characters. Run.
- **How long real patterns are is not known.** An agent's pattern is a word, a name or a short expression. A generated alternation of some hundreds of names is some thousands of characters, and past 64 arms the walk stops forking. A pattern of 160,000 characters is about 40,000 tokens of one tool argument. No distribution was measured.

## Decisions to make

1. **Whether a pattern is refused by its length.** A refusal at the gate, `invalid` with the length and the bound in its detail, is one comparison per call. `glob` refuses past 64 arms (`src/vfs/pattern_matching/glob.py:50`), which is the precedent. The bound is a declared number that no engine imposes, and it must be far above any honest pattern.
2. **Whether the walk gives up by its own work.** The walk counts its work already. Past a declared budget it could return no plan, which requires nothing and is always sound; the call is then served by the scan tier or refused as a pattern with no indexable literal (`src/vfs/storage/backends/database/grep.py:257-261`). This bounds the walk and the plan and not the `regex` compile.
3. **Where the compile runs.** Releasing the interpreter lock in the constructor is two lines and lets other threads run. Other calls on the loop still wait unless the compile leaves the loop for a worker thread, which costs every `grep` a thread hop, at about 150,000 verb calls a day, for a case that may never arrive. A hop only past a length is a second declared number.
4. **Whether the plan factors what its branches share.** Choice 9 of the grep pattern spec left the plan whole. A factored plan removes the 64-fold growth and changes the plan's shape, the binding and the index ladder.
5. **What the answer is when the `regex` crate refuses a pattern for its compiled size.** Today it is `invalid` with the crate's own text. Whether that text names the cause in words a caller can act on was not read.

## Tests

Not decided. Each would be a count and never a time: the statements and the kernel calls a refused pattern issues, which is none; the walk's counted work at the budget and one past it; and, where the compile leaves the loop, that a second call is served while the first compiles, shown by the order of two recorded events.

## Scope

In: the gate in `src/vfs/pattern_matching/grep.py`, the compile site in `src/vfs/storage/backends/database/grep.py`, the constructor in `crates/vfs-core/src/python.rs`, and the walk in `crates/vfs-core/src/gram_plan.rs` where decision 2 or 4 is taken. Out: the matcher and what it matches; `glob`; the shell's own pattern matching, which has [a spec of its own](../2026-11-21-the-shell-matches-in-linear-time/spec.md).

## Not checked

- The lengths of the patterns callers send. Nothing was measured.
- Whether any face bounds an argument's size before the verb is reached: the wire, the MCP adapter and the shell were not read.
- The `regex` crate's limits were not read in its source. The refusal at 40,000 characters of `ab.*` was run once.
- Other verbs that compile a caller's pattern on the event loop, `glob` among them.
- Every time above was taken once, on one machine, under load.

## One line

A grep pattern of any length is compiled on the event loop with the interpreter lock held, which costs a fraction of a millisecond at the lengths callers send and up to seconds at lengths nothing forbids, and whether to refuse, to give up, to move the compile or to shrink the plan is not yet decided.
