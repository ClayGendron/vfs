# A glob over both sides of the tombstone pages without losing a row

A draft, written on 2026-12-21. It is not reviewed, and nothing is built. Its facts were read and run on `dev` at `29591618`. It is part 3 of [the plan](plan.md) for the work that remains under spec 7 of [the ten specs of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md#7-a-files-history-is-complete-and-a-write-is-safe). It was found by [the review](reviews/part-2-spec-review.md) of [every deletion of a path is listed and restorable](part-2-every-deletion-of-a-path-is-listed-in-the-trash-and-can-be-restored-the-older-ones-under-a-dated-name.md), which records it as a defect on `dev` that predates that spec. It is a statement of the defect and of the one decision that repairs it.

## The outcome wanted

A `glob` whose patterns match live rows and deleted rows returns the same rows whether it is read whole or a page at a time, at any page size.

## Builds on

- [A listing comes back a page at a time](../2026-11-21-a-listing-comes-back-a-page-at-a-time/spec.md), built on `dev`.
- [Every deletion of a path is listed and restorable](part-2-every-deletion-of-a-path-is-listed-in-the-trash-and-can-be-restored-the-older-ones-under-a-dated-name.md), specified on `dev` and not built. Its decision 11 gives the kernel and the storage one function for the order of a listing, `listing_order` in `src/vfs/paths.py`. This work is that decision applied to the listing of today, and it can be built first, with the function ranking a stored path and a side, or with that work, as its first commit.

## What the code does today

- The storage orders a listing by stored path, a deleted row just after a live row at the same stored path (`src/vfs/storage/backends/database/keyset.py:233`).
- The kernel cuts and sorts a page by the reported path (`src/vfs/results/paging.py:49` to `:79`, `src/vfs/cursor.py:209` to `:234`).
- Run ([`probes/p01.py`](probes/part-3/output.txt)): with `/a.md` and `/c.md` live and `/b.md` deleted, `glob("/{*.md,.vfs/trash/*.md}")` read whole returns `/a.md`, `/.vfs/trash/b.md`, `/c.md`; drained with `limit=1` it returns `/a.md` and `/c.md`, and the deleted row is lost. `ls("/.vfs/trash")` drained the same way loses nothing.

## The problem

A page of a listing that holds both sides is cut by an order that is not the order its rows were read in, and a row that falls between the two is dropped with no error. A caller that pages, as every caller over the wire does, is shown fewer rows than a caller that does not.

## Decisions

1. **The kernel orders the rows and the keys of a listing by the function the storage orders them by.** `listing_order(path)` in `src/vfs/paths.py` ranks a reported path by its stored path, then live before deleted; `keyset.page_order`, the path reading of `src/vfs/results/paging.py` and `cursor._order_key` are that function, read in the coordinates of the mount that holds the path. Reason: two readings of one order disagree for a path under the trash head, whose reported text sorts under `/.vfs` and whose row sorts at its stored path.

Where in the two kernel modules the reported text is still compared was not traced past the lines cited; the trace is the first step of the build, and the test below is what it must pass.

## Tests

- `tests/base/test_listing_cursor.py::test_a_glob_over_both_sides_drains_whole_at_every_page_size`: the probe's three files, on the root and on a storage mounted at `/data`, drained at `limit=1`, `2` and `3`, each equal to the unpaged listing, row for row and in its order. Written first and seen failing.

## Scope

In: `src/vfs/paths.py`, `src/vfs/results/paging.py`, `src/vfs/cursor.py`, `src/vfs/storage/backends/database/keyset.py`. Out: the dated rows of the work this builds on.

## Not checked

Whether `tree` or `ls` can hold both sides in one page and lose a row the same way; the probe shows `ls` of the trash alone does not. Postgres.

## One line

The kernel cuts a page by the order the storage read it in, so a `glob` over live and deleted rows pages without losing one.
