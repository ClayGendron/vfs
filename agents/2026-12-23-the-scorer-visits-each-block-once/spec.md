# The scorer visits each block once

A draft, written on 2026-12-23. It is not reviewed, and nothing is built. It was checked against `dev` at `87160619`. It serves no roadmap story; it records a cost found by study 07 of [a written file is searchable when its write returns](../2026-12-23-a-written-file-is-searchable-when-its-write-returns/research.md) and confirmed by reading the kernel.

## The outcome wanted

A `search` over many live segments spends its time in proportion to the blocks it fetched. Today the scorer's work grows with the number of query-term slots times the number of blocks, which is the square of the live segment count when segments are small.

## Builds on

- The scorer kernel, built on `dev`: `crates/vfs-core/src/lexical.rs:1006` to `1061`.
- The lexical leg, which makes each (segment, term) pair a term of its own to the scorer: `src/vfs/storage/backends/database/lexical.py:289` to `292`.

## What the code does today

- `score` takes the blocks as one slice and loops over the terms in descending bound. Inside that loop it filters the whole slice for the current term: `for block in blocks.iter().filter(|b| b.term == term)` (`crates/vfs-core/src/lexical.rs:1029`).
- With q query terms and K live segments there are up to q × K term slots, and at least that many blocks. The filter therefore reads on the order of (q × K)² block headers a call.

## The problem

Measured on SQLite with 100 live segments: the statements of a search took 8 ms of 115 ms; a profile at 61 segments put 0.154 s of 0.281 s inside `lexical_score` (`../2026-12-23-a-written-file-is-searchable-when-its-write-returns/spikes/07-compaction/exp7_block_choice.py`). The same study's query cost at 1, 16 and 100 live segments was 9, 47 and 178 ms on SQLite. A design that keeps more than a few segments live pays this on every search.

## Decisions

1. `score` groups the blocks by term once, before the term loop, and each term reads only its own group. Reason: one pass over the slice replaces one pass a term. The order of blocks inside a term stays the given order, so the accumulation order and every score stay bit-identical.
2. The grouping is a counting pass that fills one index vector, with no hash map. Reason: term indexes are dense, from 0 to `idfs.len()`.
3. The oracle in `tests/support/oracles/lexical.py` keeps its readable form. Reason: it pins results, and the results do not change.

## Cost

Per verb call, on `search`. The kernel's block visits fall from terms × blocks to blocks. No statement, row or lock changes.

## Tests

- `crates/vfs-core/src/lexical.rs`, a new unit test: `score` over 64 terms of one block each returns the same ranking as today, and a counter compiled under `cfg(test)` shows each block header read once. It counts visits, never time.
- `tests/test_native.py`: the parity tests against the oracle stay and pass unchanged.

## Scope

In: `crates/vfs-core/src/lexical.rs` (`score`).

Out: which blocks round two fetches, the subject of [the second round of a ranked search fetches every block its top results can need](../2026-12-23-the-second-round-of-a-ranked-search-fetches-every-block-its-top-can-need/spec.md). How many segments stay live, which belongs to the work directory above.

## Not checked

- The share of a search this removes on Postgres, where the statements cost more.
- Whether merging a term's slots across segments before scoring would cut the work further. It would change the accumulation order and is not proposed here.

## One line

The scorer groups its blocks by term once, so a search over many segments does work in proportion to what it fetched.
