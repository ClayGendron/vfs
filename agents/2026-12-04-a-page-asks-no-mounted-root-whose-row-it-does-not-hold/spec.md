# A page asks no mounted root whose row it does not hold

A draft, written on 2026-12-04 by the documentation work of [the docs say how a listing pages](../2026-11-21-the-docs-say-how-a-listing-pages/spec.md), against `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. It serves no roadmap story. It rests on the listing cursor of [a listing comes back a page at a time](../2026-11-21-a-listing-comes-back-a-page-at-a-time/spec.md), which is built on `dev`.

## The outcome wanted

A page of `ls`, `tree` or `glob` asks `stat` only of the mounted roots whose mount-point rows can fall on that page. Draining a listing over `m` mounts asks each mounted root about once, not once for each page.

## Builds on

The kernel's cursor, `src/vfs/cursor.py`, built on `dev`. `MountListing` in `src/vfs/listing.py`, built on `dev`. The frontier rule in `src/vfs/results/paging.py`, built on `dev`.

## Terms

- **Mounted root**: the root of the storage attached at a mount point, whose row a listing shows at that path.
- **Head**: the row a listing shows at a mount point, read by `stat` of the mounted root (`MountListing._heads`).

## What the code does today

- The cursor wraps each call of the paged verb on a storage and passes every other call through unchanged (`src/vfs/cursor.py:91-115`). The `stat` of a mounted root is another verb, so it is never cut by the key.
- `MountListing.tree` asks `_heads` for every mount the listing reaches, beside the storages' own calls (`src/vfs/listing.py:310-312`). `_heads` asks `stat` of each mounted root that answers `stat` (`src/vfs/listing.py:553-556`). An `ls` of a directory with mount points does the same (`src/vfs/listing.py:595`).
- [The mounts page](../../documentation/maintainers/mounts.md) says the mounted roots "are asked after the storages answer". That holds for `glob`; `tree` and `ls` ask the heads beside the storages, in one `gather_settled` (`src/vfs/listing.py:310-312`, `:595`).
- The rows that fall outside the page are dropped afterwards, by the frontier rule (`src/vfs/cursor.py:117-126`, `src/vfs/results/paging.py:49-80`).
- EXECUTED on `bd9bc4d1`: a root storage with `/o/f0` to `/o/f4`, and two in-memory storages mounted at `/m` and `/n` with five files each. `tree("/", limit=4)` drained in five pages. Each page asked `stat` of both mounted roots, ten calls, though the two mount-point rows were on pages 1 and 2. `ls("/", limit=2)` asked both on each of its two pages, and `glob("*", limit=2)` over the same layout, which matches at every depth, asked both on each of its nine pages. A `glob` asks only the mounted roots whose mount points its pattern matches: `glob("*.txt")` asks none.
- [The mounts page](../../documentation/maintainers/mounts.md) says this cost plainly, in the rule on pages, since the documentation work above.

## The problem

A read should cost in proportion to what it returns, never to what it skips. Today a page of a listing over `m` mounts costs `m` calls of `stat`, whatever its `limit` and wherever its key lies. Draining a listing in `p` pages costs `p × m` calls of `stat`, where `m` would do. At the reference deployment a mount is a storage, often a remote one, so each extra `stat` is a round trip. An agent paging a directory that holds mount points pays them on every page.

## Decisions

1. **A page asks `stat` only of the mounted roots whose mount-point path lies strictly after the page's key.** A mount point at or before the key cannot be on the page, because every row of a page lies strictly after its key (`src/vfs/results/paging.py:72-76`). The rule is pure and costs no storage call.
2. **A page asks `stat` of a mounted root after the key only when its mount-point path is at or before the frontier of the page's storage answers, or when every storage has finished.** A mount-point row after the frontier is dropped by the frontier rule, so asking for it buys nothing. This needs the heads to be asked after the storages answer, which costs one round trip more for a page that holds a mount point, as the unpaged `glob` already pays (`documentation/maintainers/mounts.md`, the rule that each mount point costs one `stat`).
3. **The rule lives in the cursor, beside the key's rebase.** The cursor already knows the key and the frontier (`src/vfs/cursor.py:44-126`), and `MountListing` stays free of paging, as it is today.

## Cost

Per verb call: a page asks at most the `stat` calls of the mount points it can hold, and no more than today. No statement, lock or structure is added.

## Tests

- `tests/base/test_listing_cursor.py::test_a_drained_tree_asks_each_mounted_root_once`: the layout above, drained at `limit=4`, counts one `stat` per mounted root over the whole drain, and the same rows as today.
- `tests/base/test_listing_cursor.py::test_a_page_before_every_mount_point_asks_no_mounted_root`: `ls("/", limit=1)` where the first row sorts before every mount point counts zero `stat` calls.
- The same two for `glob`, and a third that a page holding a mount point shows the same head as the unpaged listing.

## Scope

In: `src/vfs/cursor.py`, `src/vfs/listing.py` where the heads are asked, the tests above, and the rule on pages in `documentation/maintainers/mounts.md`. Out: the unpaged listing, whose cost does not change.

## Not checked

The cost on a remote storage was not measured. Whether `ls` with a page and a mount point on it shows the same head row as without a page was read, not run.

## One line

A page of a listing asks `stat` of a mounted root only when that root's row can be on the page.
