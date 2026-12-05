# A relabel chunk keeps its row cap where rows share a path

A draft, written on 2026-12-03 from the second and third reads of [the deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), whose decision 8 keeps a relabel chunk's cut at a path and names a cut inside a path as a spec of its own. The facts were read on `dev` at `bd9bc4d1`, and the counts were run on a scratch table in those reads. It is not reviewed, and nothing is built. It serves no roadmap story. It waits on the second landing of the deletes spec: before that landing a path holds one row, and the cap holds as it stands.

## The outcome wanted

A change of posture rewrites its region in chunks of at most `relabel_rows` rows, also where thousands of deleted rows share one path. No chunk holds its row locks and the admin lock for more rows than the cap names.

## Builds on

- [The deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), reviewed fit to build on 2026-12-03 and not built. By its decision 1 any number of deleted rows share a path. By its decision 8 a relabel chunk is cut at a path and passes the cap by the deleted rows that share its points and its boundary path. Its decision 15 sets 90,000 deleted rows at one name as the design ceiling.
- The relabel, built on `dev`. A posture change rewrites the rows of its region one chunk to a transaction, and `relabel_rows`, 50,000, caps the rows of a chunk so that readers and rival rights changes are not parked behind one transaction (`src/vfs/storage/backends/database/dialects.py:80`, `:226-232`).

## The problem

- **The cap is kept by paths, not by rows.** A point counts as one row (`src/vfs/storage/backends/database/labels.py:544-549`), and a range over the cap is cut at the path found a cap's length in (`labels.py:433-448`). Both bound a chunk only while a path holds one row. Read.
- **Once deleted rows share a path, a chunk passes the cap by their number.** Run in the deletes spec's second read, on a scratch SQLite table with the key `(path, generation)`: at a cap of 7, over 98 rows of which 90 share one path, the chunks hold 94 and 4 rows. At the ceiling of 90,000 deleted rows at one name, one chunk holds up to 140,000 rows where the cap is 50,000.
- **What that costs is lock time.** A chunk holds its row locks and the admin lock until it commits. On Postgres a plain read does not wait on it. On a SQLite file a read that waits out a chunk's commit today waits that much longer. A rival rights change waits on every engine. By AGENTS.md's rule for a lock, a lock other callers need is held for the length of a commit and never for a relabel's region.
- **How often it happens is not measured.** It takes a posture change over a region that holds a name written and deleted many times inside its retention period.

## Decisions to make

1. **What the cursor is.** Today the mark's cursor is a path. A cut inside a path needs a cursor that orders the rows at one path: the path with the name generation, or the path with the row's id.
2. **How a point is counted.** A point could be counted by the rows it holds, read with the chunk's boundary probe, or be walked as a range of its own when it holds more than the cap.
3. **What the chunk's statement selects by.** The rewrite selects by membership on `path` today (`labels.py:471`). A chunk cut inside a path selects by the key of decision 1's cursor for its first and last path.
4. **Whether the mark's stored form changes.** A cursor of two columns is a change to what a relabel in flight records, and to what a resumed relabel reads.
5. **Whether a smaller step is enough.** Keeping the cut at a path and lowering the count at which a range is cut, by the largest path met, bounds a chunk at the cap plus one path's rows and changes no cursor.

## Tests

Not decided. Each is a count through a posture change, on SQLite and on the Postgres leg: with the cap at 7 and one path holding 30 deleted rows in a subtree of 20 live files, no chunk rewrites more than 7 rows, and every row of the subtree carries the new label when the walk settles; a relabel interrupted inside that path resumes and rewrites each row once.

## Scope

In: the relabel's walk, its boundary probe and its mark in `src/vfs/storage/backends/database/labels.py`, and the cap's docstring in `dialects.py`. Out: the label a row carries and who may read it, which do not change.

## Not checked

- The counts above were run on a scratch table, not on the storage, and not on Postgres.
- How long a chunk of 140,000 rows holds its locks on either engine.
- Whether any deployment would hold tens of thousands of deleted rows at one name.
- Which calls wait behind the admin lock on each engine was not read again; the deletes spec cites the memo that measured it.

## One line

Once deleted rows can share a path, a posture change's chunk can pass its row cap by their number, and how the chunk is cut inside a path is not yet decided.
