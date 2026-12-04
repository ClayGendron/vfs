# A glob's literal prefix is read by its range on Postgres

A draft, written on 2026-12-04 from what [Postgres reads a subtree by its range](../2026-11-21-postgres-reads-a-subtree-by-its-range/spec.md) left as it is. The facts were read on `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

A glob or grep whose pattern starts with a literal prefix costs what that prefix holds on every Postgres connection, whatever plan the connection has cached.

## Builds on

- [Postgres reads a subtree by its range](../2026-11-21-postgres-reads-a-subtree-by-its-range/spec.md), which makes a subtree the bytewise range `path > root || '/' AND path < root || '0'` on both tuned engines behind the profile fact `bytewise_keys`, and leaves the prefilter on `LIKE`.

## What the code does today

- A pattern arm's prefilter is `path LIKE :prefix || '%'`, the prefix being the pattern's literal part escaped, or the arm's own translated `LIKE` (`src/vfs/storage/backends/database/reads.py:834-835`).
- An arm's leaf-name fact is `name LIKE :prefix || '%'` (`reads.py:873-874`).
- Both are bound values, so under a generic plan Postgres derives no index condition from either, as experiment X2 of [the drop's research memo](../2026-11-20-vfs-serves-sqlite-and-postgres-only/research.md) measured for the subtree `LIKE`.
- SQLite needs `PRAGMA case_sensitive_like = ON` for these to seek the index (`dialects.py:372`), a pragma SQLite documents as deprecated.

## The problem

A glob such as `/src/comp*` on a connection whose plan went generic scans `vfs_entries`, 10,000,000 rows at the reference deployment, per verb call. Not run: no plan of the prefilter under a generic plan was read.

## Decisions to make

1. **The range's upper bound.** A literal prefix has no fixed successor character as a subtree has: the upper bound is the prefix with its last byte raised by one, which must be spelled for a UTF-8 last character on both engines, and the empty prefix bounds nothing.
2. **Whether the translated `LIKE` stays beside the range** as the exact filter, with the range only bounding the index walk.
3. **Whether the name fact takes the same range**, on the `name` column's index, and whether that index exists in a usable shape.
4. **Whether `case_sensitive_like` can then go** on SQLite, once no `LIKE` relies on the index.

## Tests

Not decided. A Postgres-leg plan test under `force_generic_plan` reads an Index Cond on `path` for a prefixed pattern, as the subtree spec's plan test does, and a parity test shows the prefilter admits the same rows with and without the range on SQLite.

## Scope

In: the prefilter and the name fact in `reads.py`. Out: the subtree predicate, built by the spec it builds on.

## Not checked

- Whether any glob statement reaches a generic plan in practice; the subtree's `tree` statement did in X2.
- The share of glob calls with a literal prefix.

## One line

A glob's literal prefix bounds an index range on Postgres, as a subtree does, so a cached plan never scans the table for it.
