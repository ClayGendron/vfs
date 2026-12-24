# A grep skips a file the index refuses when it cannot match

A draft, written on 2026-12-23. It is not reviewed, and nothing is built. It was checked against `dev` at `7e0f3363`. It serves no roadmap story; it records a cost found by study 02 of [a written file is searchable when its write returns](../2026-12-23-a-written-file-is-searchable-when-its-write-returns/research.md) and confirmed by reading the index gate.

## The outcome wanted

A `grep` or a `search` reads the body of a file the index refuses only when that file can hold a match. Today every such file in scope is read whole by every call, for as long as the file lives.

## Builds on

- The index gate, built on `dev`: `src/vfs/storage/backends/database/indexing.py:122` to `124` and `_indexable` at `:843`.
- The scan tier of `grep` and the overlay of `search`, which read every live body that is `NOT encoded`.
- The per-file gram signature proposed in the work directory above. This spec is one more use of that row, and is not buildable before it.

## What the code does today

- A body over 2 MiB, or one with more than 20,000 distinct trigrams, is stamped not indexable (`MAX_INDEXABLE_BYTES`, `MAX_DISTINCT_GRAMS`). The comment beside the constants gives the reason: such a body would bloat the index and add little coverage, and it is "served by the scan side forever".
- No pass ever encodes it. It stays `NOT encoded`, so the scan tier fetches and matches its body on every `grep` whose scope holds it, and the overlay fetches it on every `search`.

## The problem

- Measured: in a corpus of 10,000 files one file was refused, and each unscoped call read its 1.1 MB (`../2026-12-23-a-written-file-is-searchable-when-its-write-returns/studies/02-baseline.md`, part 1).
- Measured on 51,586 files from ten source trees: 16 pass the 20,000-gram cap, about 3 in 10,000 (`../2026-12-23-a-written-file-is-searchable-when-its-write-returns/studies/03-gram-fresh-tier-shapes.md`).
- Inferred: at 10,000,000 files the same shares give 1,000 to 3,000 refused files and about 1 GB of body read by every unscoped call. Per verb call is the multiplier, about 150,000 a day. The share in a real estate is not known.
- The cost is a read in proportion to the corpus and not to the answer. The gate itself is sound: it keeps the index small.

## Decisions

1. A refused file keeps a gram signature row for as long as it lives. Reason: the signature is the one index structure whose size does not grow with a body's posting count beyond a few kilobytes, so it bounds what a refused file costs a call that cannot match it.
2. A refresh or a rebuild never folds that row and never reclaims it while its stamp is the entry's. Reason: no segment will ever hold the file.
3. `grep` reads the body only when the signature admits the pattern, or when the row is missing. Reason: a signature can name too many files and never too few, and the body is still the verifier, so every answer stays exact.
4. `search` is left as it is for refused files in a first version. Reason: scoring words needs the words; the choice of storing them for a 2 MiB body is left open below.

## Choices this leaves

- Whether the signature of a refused file is capped. At 2.5 bits a distinct gram a body of 100,000 distinct grams takes 32 KB. A cap raises the false-candidate rate for exactly the largest bodies.
- Whether `search` stores words for a refused file, skips it with a named warning, or keeps reading it.
- Whether the two caps should rise instead. That costs index bytes on every pass.

## Cost

Per verb call: for each refused file in scope, one signature row read in place of one body of up to 2 MiB. Per file write: nothing new beyond the signature row the write already stores. No lock changes.

## Tests

- `tests/storage/database/`: a body over the gram cap is written and a pass runs; a `grep` for a literal the body lacks is counted to fetch no body, and a `grep` for a literal it holds returns its line. The test counts bodies fetched, never time.
- The same test with the signature row deleted shows the body is read and the answer unchanged.

## Scope

In: the life cycle of the signature row for entries stamped not indexable; the scan tier's candidate choice.

Out: the signature's format and the fresh tier itself, which belong to the work directory above. The two caps of the index gate.

## Not checked

- The share of refused files in a real estate, and how it differs between code and rendered documents.
- The false-candidate rate of a capped signature on bodies of 2 MiB.
- A signature row that is never folded, kept in a table whose other rows turn over within minutes. The read of 1.1 MB was measured on both engines; this was not.

## One line

A file too large for the index keeps a small signature, so a grep that cannot match it never reads it.
