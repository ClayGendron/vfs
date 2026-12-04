# grep says how many bytes entries in its scope it could not read, as search does

A draft written on 2026-12-04 against `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. It is the remainder the review of [the search count spec](../2026-11-25-search-says-how-many-bytes-rows-it-could-not-read/spec.md) left out of that landing.

## The outcome wanted

A `grep` whose scope holds bytes entries still pending a rendering carries the same retryable warning a `search` carries: one record per mount, `vfs.unavailable`, severity `warning`, `data` `{"reason": "pending_rendering", "unrendered": <count>, "exact": <bool>}`, naming `refresh`. A caller with partial rights is told only about rows it may read, and a grep whose scope holds no pending binary answers with the same number of statements.

## What the code does

- `grep` reads the same scan tier as `search`, through `entries_for_scan` in `src/vfs/storage/backends/database/grep.py`, so a pending binary in its scope is among the rows it already fetches and skips for having no text (READ).
- The search count spec adds `unrendered_records(rows, *, exact)` to `src/vfs/storage/backends/database/render.py`; it takes any admitted rows.

## Decisions

### 1. grep calls `unrendered_records` over its admitted scan-tier rows

The record is the search's, built by the same function, so the two verbs cannot drift on what is counted. Reason: one predicate, one owner.

### 2. The count is exact when the scan tier was whole, else a floor

The terms are the search's: the fetch not cut, the judgement finished, the wall not passed. Reason: the same three ways the scan tier stops short.

### 3. `render_status` rides grep's nominee fetch as it rides search's

Under a narrower projection the fetch gains one select-list column, never a statement. Reason: the count must not depend on the mask.

## Tests

1. A grep over two pending binaries carries one record with `unrendered` 2 and `exact` true.
2. A grep with no pending binary issues the same number of statements as before.
3. A grants contract row on every leg: bob's and anonymous's counts hold only rows each may read.

## One line

grep says the same retryable count search says, read off the same rows it already fetches.
