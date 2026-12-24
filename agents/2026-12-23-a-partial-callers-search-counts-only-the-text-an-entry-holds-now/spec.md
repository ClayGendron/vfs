# A partial caller's search counts only the text an entry holds now

A draft, written on 2026-12-23. It is not reviewed, and nothing is built. It was checked against `dev` at `87160619`. It serves no roadmap story; it records a defect found by study 04 of [a written file is searchable when its write returns](../2026-12-23-a-written-file-is-searchable-when-its-write-returns/research.md), whose script was run again for this spec.

## The outcome wanted

A caller who sees part of a mount gets BM25 statistics counted over the text the visible entries hold at the time of the call. A body that was rewritten, and whose old postings still sit in a live segment until the next index pass, adds nothing to that caller's document count, mean length or document frequency, and its terms are not exported to them.

## Builds on

- The visible lexicon, built on `dev`: `src/vfs/storage/backends/database/lexical.py:400` to `470` (`visible_lexicon`), `:564` to `:610` (`_visible_corpus`), `:630` to `:650` (`_visible_chunks`).
- The flag algebra, built on `dev`: a content write resets `encoded`, so a rewritten entry is `NOT encoded` until a pass covers its present version (`src/vfs/storage/backends/database/indexing.py:32` to `42`).

## Terms

- A *partial caller* is a caller whose rights admit some entries of the mount and not others.
- A *superseded posting* is a row of a live segment that describes a body its entry no longer holds.

## What the code does today

- `_visible_corpus` counts the `vfs_lex_docs` rows of the live set joined to the entries the view admits. The join has no term on `encoded` (`lexical.py:582` to `:603`).
- `_visible_chunks` resolves chunk ids to visible entries the same way, with no term on `encoded` (`lexical.py:642` to `:649`).
- `visible_lexicon`'s docstring rests on "a live chunk has one doc row" in the live set (`lexical.py:411` to `:412`). That holds for an `encoded` entry. A rewritten entry keeps its old doc rows until `publish_delta` removes them (`indexing.py:650` to `:653`).
- Run for this spec (`../2026-12-23-a-written-file-is-searchable-when-its-write-returns/spikes/04-lexical/ghosts.py`, SQLite): `/pub/plan.txt` held the word `falcon` and was indexed; it was rewritten without the word; a caller was then granted read on `/pub`. Before the next refresh that caller's search exported `df` of 1 for `falcon`. After a refresh the term was absent from the export.

## The problem

Two things are wrong, and the first is certain. The partial caller's statistics count text that no visible entry holds, so the scores they are ranked under drift with every rewrite until the next pass. The second depends on a rule not read here: if a caller granted read on an entry may not read the versions replaced before the grant, the exported `df` tells them a guessed word stood in a body they have no right to. The count is wrong under either reading.

The fresh tier of the work directory above makes the same predicate necessary for a second reason: an entry whose present text is served from the fresh tier must not also count through its superseded segment rows.

## Decisions

1. `_visible_corpus` and `_visible_chunks` admit a doc row only when its entry is `encoded`. Reason: `encoded` is the flag that says the live set holds the entry's present text; a doc row of an entry that is not `encoded` is superseded by definition.
2. The predicate goes on every branch of `_visible_corpus`: the pinned join driven from the view's visible set, the single-clause aggregate, and the per-clause read that is deduplicated in memory. Reason: each branch reads the same join, and a branch left out is the defect again on one engine or one shape of view.
3. A not-`encoded` entry the view admits is ranked by the overlay, as today, and its present text is counted there. Reason: the overlay already scores the `NOT encoded` rows the gates admit (`src/vfs/storage/backends/database/search.py`, the module docstring), so no entry is lost from the ranking.
4. The whole-view caller's statistics are left as they are. Reason: they are read from stored per-segment totals, whose over-count of superseded text is the known and bounded approximation of the delta design; making them exact would need a per-write counter, which is a hot row.

## Cost

Per verb call, on a partial caller's `search`. One boolean term is added to joins that already read the entry row, and `encoded` leads `ix_vfs_entries_encoded_kind`. No statement, round trip or lock is added.

## Tests

- `tests/storage/database/test_search.py`, a new test beside the visible-lexicon tests: index a file holding a unique word, rewrite it without the word, grant a second principal read on its directory, and assert that principal's search exports no `df` for the word and counts the rewritten file's old chunks in neither `n_docs` nor the mean length. A leak test in the sense AGENTS.md requires of a rights change.
- The same file, a second test: the rewritten file's present text is still ranked for that principal before any refresh.
- Both run on the Postgres leg, where `_visible_corpus` takes the pinned-join branch.

## Scope

In: `src/vfs/storage/backends/database/lexical.py` (`_visible_corpus`, `_visible_chunks`, the docstring of `visible_lexicon`), and the tests above.

Out: the whole-view statistics. The fresh tier, which extends the same rule to its own rows.

## Not checked

- Whether a caller granted read on an entry may read versions replaced before the grant (`src/vfs/storage/backends/database/version_reads.py`). The answer decides whether this is a leak or a miscount, and not whether it is fixed.
- The reproduction on Postgres; it was run on SQLite.

## One line

The partial caller's counts join only entries whose present text the live set holds, so rewritten text is neither counted nor exported.
