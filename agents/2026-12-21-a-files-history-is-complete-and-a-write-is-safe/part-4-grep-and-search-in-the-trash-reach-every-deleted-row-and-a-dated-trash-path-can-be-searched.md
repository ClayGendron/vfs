# Grep and search in the trash reach every deleted row, and a dated trash path can be searched

A draft, written on 2026-12-21. It is not reviewed, and nothing is built. Its facts were read and run on `dev` at `29591618`. It is part 4 of [the plan](plan.md) for the work that remains under spec 7 of [the ten specs of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md#7-a-files-history-is-complete-and-a-write-is-safe), and whether it is in 0.1.0 is not ruled. It was found in writing [every deletion of a path is listed and restorable](part-2-every-deletion-of-a-path-is-listed-in-the-trash-and-can-be-restored-the-older-ones-under-a-dated-name.md), whose decision 16 leaves this out, and it waits for that work. It is a statement of the work and its open choices, not yet a spec fit to review.

## The outcome wanted

A caller that looks for a deleted file by its text finds it whichever deletion of its path holds the text. `grep` and `search` in the trash view report each hit at the trash path the listing shows for that row, plain for the newest deletion of a path and dated for an older one, and both accept a dated trash path among their `paths`.

## Builds on

- [Every deletion of a path is listed and restorable](part-2-every-deletion-of-a-path-is-listed-in-the-trash-and-can-be-restored-the-older-ones-under-a-dated-name.md), specified on `dev` and not built. Relied on: its decision 2 (the dated name), decision 4 (the row a dated path names), decision 9 (the path each deleted row is reported at) and decision 16 (`grep` and `search` refuse a dated path until this work). This work is built after it.

## What the code does today

- `grep` and `search` take the newest-only term of the trash view from `liveness_filters` (`src/vfs/storage/backends/database/scope.py:228`, `:366`; `src/vfs/storage/backends/database/descent.py:413`).
- Run ([`p03.py`](probes/part-2/output.txt)): after `/a.md` is written with "alpha one" and deleted, then written with "beta two" and deleted, `grep "one"` and `search "alpha"` in the trash find nothing, and `grep "two"` and `search "beta"` find `/.vfs/trash/a.md`.
- Run ([`p06.py`](probes/part-2/output.txt)): with the newest-only term removed for the length of the probe, the older text is still not found by either verb. Something further along drops the older row or does not hold its text; what was not found.

## The problem

A listing shows every deletion of a path once the work this builds on has landed, and a search of the trash still reads only the newest. A caller that remembers what a deleted file said, and not when it was deleted, has to read each older deletion in turn.

## Decisions

None is made. The questions the spec must settle, each from the tree and a probe before it is written:

1. What stands between an older deleted row's text and `grep`: the row is fetched and dropped where results are keyed by path, or its body is not read. `p06.py` is the starting point.
2. Whether the lexical index, the chunks and the embeddings of a row are kept when a newer row at its path is deleted, or only those of the newest deleted row. If they are not kept, whether they are kept from then on or rebuilt, and what that adds per index visit at the reference deployment, where the rebuild path is paid about 11,000,000 times a day.
3. The cost of dropping the newest-only term for the two verbs at a path with 365,000 deletions, per verb call.
4. Whether ranking treats two deletions of one path as two documents.

## Tests

Not written. The first is the conformance test that `grep` and `search` each find the older text of a path deleted twice and report it at its dated trash path, on the memory store, SQLite and the Postgres leg.

## Scope

In: `src/vfs/storage/backends/database/scope.py` and what the answers to the four questions name. Out: the listing verbs and the point verbs, which the work this builds on owns.

## Not checked

Everything past the two probes. The scope and ranking code was not read.

## One line

`grep` and `search` in the trash find the text of every deletion of a path and report each at the path the listing shows, once it is known what hides the older rows from them today.
