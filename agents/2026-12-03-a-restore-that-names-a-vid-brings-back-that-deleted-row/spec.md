# A restore that names a vid brings back that deleted row, newest or not

Superseded on 2026-12-21 by [every deletion of a path is listed and restorable](../2026-12-21-a-files-history-is-complete-and-a-write-is-safe/part-2-every-deletion-of-a-path-is-listed-in-the-trash-and-can-be-restored-the-older-ones-under-a-dated-name.md), which reaches an older deleted row by a dated trash path and keeps a vid as a guard; this draft is kept for its facts and is not to be built. A draft, written on 2026-12-03 from the amendment of that day to [the deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), whose decision 9 keeps a vid given to `restore` as a guard and leaves the choice of a row by its vid to this spec. The facts were read or run on `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. It serves no roadmap story. It waits on the second landing of the deletes spec: before that landing a path holds at most one deleted row, and there is nothing to choose among.

## The outcome wanted

A caller that holds the vid of a deleted file restores that file in one call, also when a newer deleted file lies at the same path. The newer deleted file is left as it is, and no live file is moved to reach the older one.

## Builds on

- [The deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), reviewed fit to build on 2026-11-24, amended on 2026-12-03, and not built. By its decision 1 any number of deleted rows may share a path. By its decisions 7 and 9 a `restore` reaches the newest deleted row at a path, or the caller's own newest where the caller is refused that one, and a vid given to it is compared with the row reached. By its decision 10 the trash view shows the newest deleted row at a path and no other.
- [The vid spec](../2026-11-22-a-row-carries-a-vid-and-a-change-can-require-it/spec.md), built on `dev`. `restore` takes `if_vid` and `if_vids`, and a vid other than the deleted row's is `conflict` (`src/vfs/storage/backends/database/trash.py:351-352`).
- [The rewind draft](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md), not built. Its restore of a deleted file carries the deleted row's vid, and the deletes spec reads its lookups as choosing by vid among the deleted rows at a path. It keeps the vid of a deleted row that may no longer be the newest when the rewind runs.

## The problem

- **An older deleted row is reached only by moving what lies over it.** Once the deletes spec is built, the row beneath a newer deleted row at one path comes back by a `restore` of the newest, a `move` of that file aside and a second `restore`. That is three calls, and it brings back and moves a file the caller did not ask for. The other way is a `destroy` of the newest, which cannot be undone. Read, in the deletes spec's decision 9.
- **No index leads from a vid to a row.** A vid is a keyed digest of an entry's key and its version. It is compared and never taken apart (`src/vfs/vid.py:3-8`). Finding the deleted row a vid names at a path means reading the entry key and the version of each deleted row there and minting each one's vid. The deletes spec's decision 15 sets 90,000 deleted rows at one path as the design ceiling. Read.
- **A caller rarely holds the vid of an older row.** The trash view reports a vid for the newest deleted row at a path alone. The vid a delete reports is the file's vid from before the delete, one version below the deleted row's, and a `restore` that requires it is `conflict`. So a caller holds an older row's vid only if it read the trash view before the newer delete and kept what it read. Run on 2026-12-03, on the in-memory store, for the two vids of one deleted file.

## Decisions to make

1. **How the row is found.** One shape reads the deleted roots at the path newest first, through the deletes spec's index on `(path, deleted_at, name_generation)`, mints each one's vid and stops at the match, in pages of a declared size. Its cost is the rows above the one wanted. Another shape stores what a seek can find: the deleted row's vid in a column, written by the delete, in a partial index on the deleted side. Its cost is 20 bytes and one index entry for each deleted row, and a format change. Neither may cap how many deleted rows a path holds.
2. **How a caller learns the vid.** A delete could report the deleted row's own vid beside the one it reports today. A verb could list every deleted row at a path, which the deletes spec leaves out because a listing resumes by path. Without one of the two, only a caller that kept an earlier trash listing can name an older row.
3. **Whether the vid selects at both spellings.** By the deletes spec's decision 7 a trash path names the newest deleted row for every caller, and a row's own path names the row the caller reaches. A vid that selects at the own path and guards at the trash path is one rule. A vid that selects at both is another, and it changes what a trash path names.
4. **What a caller who may not act on the row is told.** The row a vid names is judged at restore's rung, as every deleted row is. A caller that is refused it must learn nothing from the vid: the answer to a vid that names a row the caller may not see is the answer to a vid that names no row.
5. **The answer when no deleted row at the path has the vid.** `conflict`, as a guard answers today, or `not_found`.
6. **What a batch costs.** `if_vids` maps a path to a vid for each target of a batch. The lookup of decision 1 runs for each target that carries one, and its statements are chunked by the parameter budget.

## Tests

Not decided. Each is a count through the public `restore`, on memory, on SQLite and on the Postgres leg: with 3 deleted rows at one path, a `restore` that names the oldest by its vid leaves 1 live row with the oldest body and 2 deleted rows; the rows read to find it are counted against the shape decision 1 chooses, at a path with 3 deleted rows and at one with 2,000; a caller refused the row named is answered as a caller whose vid names nothing. A rights change carries a leak test.

## Scope

In: the restore ladder in `src/vfs/storage/backends/database/trash.py`, the lookup of the deleted side in `descent.py`, and whatever decisions 1 and 2 add to the row or to a verb's answer. Out: the trash view, which keeps to the newest row; `destroy` by vid; a listing of every deleted row at a path, unless decision 2 chooses it.

## Not checked

- The rewind draft was not read whole. What it needs is taken from its lines on a restore that carries a deleted row's vid, and from the deletes spec's note on its decision 5.
- Whether any caller but a rewind would keep the vid of a deleted row. No use was measured, and the other specs under `agents/` were not searched for one.
- Neither shape of decision 1 was run. No statement was written and no plan was read, on either engine.

## One line

A vid given to `restore` could choose a deleted file beneath a newer one at the same path, and what that costs to find, and how a caller comes to hold such a vid, are not yet decided.
