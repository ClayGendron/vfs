# A pass survives a file its grammar cannot parse

A draft, written on 2026-12-24. It is not reviewed, and nothing is built. It was checked against `dev` at `58652417`. It serves no roadmap story; it records a defect found by the code review of [a pending file is narrowed by its signature and ranked by its chunks](../2026-12-24-a-pending-file-is-narrowed-by-its-signature-and-ranked-by-its-chunks/reviews/2026-12-24-code-review.md), findings H1 and H2. That work took the grammar off its write path and left the pass as it was, so the defect stands on `dev` exactly as it stood before.

## The outcome wanted

A `refresh` or a `rebuild` finishes whatever files the corpus holds. A file whose grammar cannot parse it in a bounded time and memory is split as plain text, and the pass goes on. No file a caller may write can end the process that runs the pass, or hold it for seconds.

## Builds on

- The chunk pass's splitter, built on `dev`: `src/vfs/models/chunking.py` (`split_code`, `split_code_batch`, `grammar_for_extension`) and the kernel it calls, `crates/vfs-core/src/chunk.rs:122`.
- The plain splitter the fallback would use, `split_with_line_ranges` in the same module.
- It waits for nothing.

## Terms

- **Grammar**: a tree-sitter parser a file's extension names. The chunk pass parses a file with its grammar and cuts chunks at the tree's nodes.
- **Scanner**: the hand-written C part some grammars carry beside their generated parser.
- **Plain splitter**: the recursive text splitter, which cuts on blank lines, lines and spaces and reads no grammar.

## What the code does today

- The pass routes every file with a mapped extension to its grammar, about a hundred extensions, and parses it with no budget of time or memory (`chunk.rs:122`).
- A parse that fails falls back to the plain splitter for some grammars (`STRUCTURE_FALLBACK_GRAMMARS`). A parse that never returns, or that ends the process, has no fallback.

## The problem

Each fact was EXECUTED by the code review named above, on its probe scripts, with the grammar reached from a write; the same call is the one the pass makes, and the review confirmed for the first that the next `refresh` aborts in the same place.

- A 2,200-byte `.yaml` file, `"- " * 1100`, ends the process with exit status 134: `ts_parser__external_scanner_serialize: Assertion 'length <= 1024' failed`. The failure is a C assertion and cannot be caught. One such file in a corpus ends every pass that reaches it, so the index never advances past it.
- 255 KB of plain prose named `.lua` takes 37.4 s to split.
- 250 KB of `<div>` named `.html` takes 5.7 s.
- 16 KB of `a<` named `.rst` takes 12.6 s.
- 32 KB of `a<` named `.cs` takes 5.2 s and 2.9 GB of memory; named `.java`, 2.7 s and 3.5 GB.
- Ordinary code, prose, SQL, CSV and JSON under their own extensions split in under 0.4 s. The defect needs a file whose text does not suit its extension, a generated file or a hostile one. Any caller who may write a file can make one.

The multiplier is per index visit, about 11,000,000 a day at the reference deployment. One hostile file costs one pass tens of seconds or its life, and it costs every later rebuild the same.

## Choices this leaves

- **A budget on the parse.** tree-sitter carries a progress callback and a timeout; past the budget the file is split by the plain splitter. Since a clock is not a count, the budget would be a count of the parser's own steps where the library offers one. The memory grows with the parse, so one budget may bound both; that is to be measured.
- **A guard before the grammar.** A scanner's assertion cannot be caught, so the file that trips one must not reach it. The choices are a guard for each known case (nesting depth for YAML), which is a list that is never complete; running the grammar in a child process a pass can lose; or dropping a grammar whose scanner can abort and splitting its files as plain text.
- **Which grammars are worth their risk.** A census of the hundred grammars against hostile inputs, by time, memory and survival, would say which to keep.
- **What a file that fell back records.** Whether the entry is marked, so a rebuild does not try the grammar again on a text that has not changed.

## Tests

Written before the code. Counts and states, never clocks.

- A pass over a corpus that holds the `.yaml` file above finishes and indexes every other file; the file itself is found by `grep` and `search` afterwards.
- A parse past the budget is counted as one fallback, and its file's chunks are the plain splitter's.
- The hostile inputs above, each under its extension, are split within a stated count of parser steps.

## Not checked

- Whether the pass's parallel form of the splitter behaves the same as its single form on these inputs.
- The memory of a parse against the budget, on any grammar.
- Other grammars than the five named.

## One line

One small file can end or stall every index pass, because a grammar parses it with no budget and a scanner's assertion cannot be caught.
