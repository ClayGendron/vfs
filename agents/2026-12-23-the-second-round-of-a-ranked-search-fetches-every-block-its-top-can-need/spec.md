# The second round of a ranked search fetches every block its top results can need

A draft, written on 2026-12-23. It is not reviewed, and nothing is built. It was checked against `dev` at `87160619`. It serves no roadmap story; it records a defect found by two studies of [a written file is searchable when its write returns](../2026-12-23-a-written-file-is-searchable-when-its-write-returns/research.md) and rests on their executed scripts and on one two-term case run for this spec.

## The outcome wanted

A caller's `search` returns the same lexical ranking that scoring every posting block would return. Today it can return a different top ten when two or more query terms each have more than 1,024 postings. Once this is built, a test that compares the two-round ranking with an every-block ranking over a corpus with several overflowing terms passes at every depth.

## Builds on

- The lexical leg's two rounds, built on `dev`: `src/vfs/storage/backends/database/lexical.py:286` to `328`, and the kernel `select_blocks` at `crates/vfs-core/src/lexical.rs:552`.
- The parity oracle, built on `dev`: `tests/support/oracles/lexical.py:339`.

## Terms

- A *block* is up to 128 postings of one term, stored as one row with its maximum weight.
- An *overflowing term* is a query term with more than `HEAD_BLOCKS` (8) blocks, so more than 1,024 postings.
- *Round one* fetches each term's first 8 blocks and scores them. *Round two* fetches the later blocks that `select_blocks` names and scores again.
- *Theta* is the k-th best score after round one.

## What the code does today

- `select_blocks` orders the overflowing terms by their largest block maximum, and for each term passes `rest`, the summed maxima of the terms after it in that order, to `competing_blocks` (`crates/vfs-core/src/lexical.rs:558` to `567`). A block is chosen when its maximum plus `rest` reaches theta, or when a round-one candidate inside its id range would reach theta with that lift.
- The terms before the current one in the order are not counted. The docstring states the rule and calls the answer the blocks "that can still change a top-k" (`src/vfs/models/lexical.py:332` to `351`).
- The oracle has the same rule (`tests/support/oracles/lexical.py:345` to `353`), so the parity test agrees with the kernel and cannot see the defect.
- Run for this spec: two terms, one later block each over the same id range, maxima 3.0 and 1.0, theta 3.5, no round-one candidate in range. `select_blocks` answered `[[0], []]`. A chunk in both blocks can score 4.0 and belongs in the top k; round two fetches only the strong term's block and scores the chunk at most 3.0.

## The problem

A chunk first seen in round two can hold a later block of a strong term and a later block of a weaker term. The strong block is fetched. The weaker block is judged with nothing counted for the strong term, falls under theta, and is left out. The chunk then loses the weaker term's share of its score and can fall out of the top k.

Measured on a real mount of 8,000 files after a real `rebuild`, against scoring every block (`../2026-12-23-a-written-file-is-searchable-when-its-write-returns/spikes/04-lexical/round_two.py`): the top ten differed on 15 of 200 phrase queries and on 34 of 100 queries of three common words; the top one differed on 5 and 18. A second study found the same against an exhaustive ranking with one segment (`../2026-12-23-a-written-file-is-searchable-when-its-write-returns/spikes/07-compaction/exp8_exhaustive.py`).

The condition is two overflowing terms in one query. At the reference deployment's 100,000,000 chunks most words pass 1,024 postings, so most multi-word queries meet it.

## Decisions

1. A block of an overflowing term competes when its maximum plus the summed maxima of every other overflowing term reaches theta, or when a round-one candidate inside its range would reach theta with that lift. Reason: a chunk unseen in round one can take a later block from each overflowing term, so each of them is still to come for it. The terms that do not overflow are complete after round one and add nothing to an unseen chunk. Measured: this rule gave no wrong ranking on 269 replayed queries at depth 10 and depth 1,000 (`spikes/04-lexical/pruning.py` of the work directory above).
2. The order of terms no longer changes the answer and is dropped from `select_blocks`. Reason: with every other term counted, `rest` for a term is the total of the maxima less its own.
3. The kernel and the oracle change together, and the docstring in `src/vfs/models/lexical.py` states the new rule. Reason: the parity test pins the kernel to the oracle.
4. No stored row changes and `INDEX_FORMAT_VERSION` is not bumped. Reason: the summaries already hold every block's maximum.
5. A tighter bound is not built here. A per-block bound that counts only the other terms' blocks overlapping the same id range would fetch fewer rows. It is left for a later work, because the simple rule is exact and its cost is measured.

## Cost

Per verb call, on `search` only, under a tenth of the 150,000 daily calls. The rule fetched 24,897 later blocks where the shipped rule fetched 21,149 over the 269 replayed queries, 18% more, at the shipped depth of 1,000. The rows are fetched by key in the statements `tail_block_statements` already issues, packed under the same bind budget, so the statement count does not grow with the corpus. No lock is added.

## Tests

- `crates/vfs-core/src/lexical.rs`, a new unit test beside `select_blocks_orders_terms_by_maximum_and_answers_in_input_order`: the two-term case above answers `[[0], [0]]`. The existing test's expectation changes with the rule and is rewritten.
- `tests/models/test_lexical.py`, a new test in the class that holds the `select_blocks` tests: the same case through the Python seam.
- `tests/test_native.py`: the parity test against the oracle stays and passes once both change.
- `tests/storage/database/test_lexical.py`, a new test: a mount where three terms each have more than 1,024 postings and some chunks hold all three only in later blocks; `chunk_ranking` at depth 10 equals the ranking of `score_blocks` over every block of every term. It counts fetched blocks, never time. It runs on the Postgres leg as well.

## Scope

In: `crates/vfs-core/src/lexical.rs` (`select_blocks`), `src/vfs/models/lexical.py` (the docstring), `tests/support/oracles/lexical.py`, and the tests above.

Out: the scorer's own block walk, which is exact and is the subject of [the scorer visits each block once](../2026-12-23-the-scorer-visits-each-block-once/spec.md). The fresh tier of the work directory above.

## Not checked

- The shipped depth of 1,000 on a corpus larger than 8,000 files.
- Whether any ranking fixture under `tests/fixtures/ranking` changes its expected order once the ranking is exact. A fixture that moves was pinned to the inexact answer and is re-recorded.

## One line

Round two counts every other overflowing term as still to come, so no block a top result needs is left unfetched.
