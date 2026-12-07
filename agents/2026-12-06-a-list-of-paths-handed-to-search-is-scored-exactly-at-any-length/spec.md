# A list of paths handed to search is scored exactly at any length

A short spec, written on 2026-12-06 and not reviewed. Nothing is built. Checked against `dev` at `e975f5cf`. It records one behaviour of the database search that a chain of finding steps meets, found while [the list of paths](../2026-12-06-a-finding-program-reads-a-list-of-paths-when-told-to/spec.md) was specified, and the choices it leaves.

## The outcome wanted

`grep -rl 'TODO(security)' / | search 'token expiry' --files-from=-` answers the best files among the ones listed, whether the list holds 50 files or 50,000. The rank is taken over the listed files alone, so a file of the list is never left out because files outside the list scored higher.

## What the code does today

READ at `e975f5cf`; none of it was run at size.

- **A scope of at most 5,000 entries is scored exactly.** The entries' chunk ids become the scorer's candidate set, "filter, then fetch" (`src/vfs/storage/backends/database/search.py:23`, `:347`). `SCOPE_ID_BUDGET` is 5,000 (`src/vfs/storage/backends/database/search.py:166`).
- **A wider scope is scored the other way round.** The top chunks of the whole index are scored first, 1,000 of them (`FUSION_K`, `src/vfs/storage/backends/database/search.py:157`), and each chunk's entry is kept or dropped by the scope as its row is fetched. When too few survive, one deeper probe scores four times as many (`PROBE_DEEPEN`, `:169`), and after that the answer carries a record that says it ran short (`src/vfs/storage/backends/database/search.py:25`).
- **The vector leg takes the same ladder** (`src/vfs/storage/backends/database/search.py:57`).
- **A list of file roots reaches the search as its scope.** Each literal path is one lookup in the allow-list (`src/vfs/storage/backends/database/search.py:19`).

## The problem

The wide rung was made for a scope that is a large part of the corpus, such as a directory holding a tenth of the files. There the top chunks of the whole index mostly lie inside the scope, and gating them loses little. A list of paths is the other case. At the reference deployment a list of 6,000 files is 0.06% of 10,000,000. The top 4,000 chunks of 100,000,000 almost never belong to those files, so the answer is empty or nearly so, with the record that it ran short. The caller asked for the best of 6,000 files and the cost of an exact answer is bounded by the list: about 60,000 chunks at ten chunks a file.

The record is loud, so this is not a silent loss. It is an answer that could have been exact and is not, at the point where a chain is most useful: a first step that narrowed millions of files to thousands.

## The choices this leaves

1. **Score a list of literal paths exactly at any length.** The scope's own size bounds the work, whatever the corpus holds, which is the rule the reference deployment sets for a read. The cost at the list's bound of 16 MiB is to be measured: the chunk ids of 16,000 to 200,000 entries held as the candidate set, and the membership statements that fetch them, chunked by `membership_budget`.
2. **Raise `SCOPE_ID_BUDGET`.** It moves the edge and keeps the two rungs. A measurement would set the number: the count of entries past which scoring the candidates costs more than scoring the top of the index and gating.
3. **Choose the rung by the share of the corpus the scope holds, not by its count.** A scope that is a small share is scored exactly; one that is a large share is scored the wide way. This is what the two rungs are each good at, and it needs the corpus's entry count, which the epoch's statistics hold.

The third is the one that states the reason; the first is the simplest to build and to test. A measurement on Postgres at the reference scale, of an exact rung at 5,000, 50,000 and 200,000 entries beside the wide rung, decides between them. That measurement is the first step of this work, and it is a count of rows fetched and chunks scored, with the clock kept in a research memo.

## Not checked

- Nothing here was run. The 5,000 edge and the wide rung are read from the module and its docstring.
- Whether the in-memory lexicon path (`lexicon is not None`, `src/vfs/storage/backends/database/search.py:349`) has the same edge.
- How the overlay of rows not yet in the index behaves under a long list.

## One line

A list of more than 5,000 paths handed to `search` is scored from the top of the whole index and then gated, which at ten million files answers almost nothing; the list's own size should bound the work and make the rank exact.
