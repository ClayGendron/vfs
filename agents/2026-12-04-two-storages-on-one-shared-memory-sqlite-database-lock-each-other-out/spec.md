# Two storages on one shared-memory SQLite database lock each other out

A draft, written on 2026-12-04 from the code review of `agents/2026-11-21-a-storage-owns-its-engine-well/spec.md`, landing 1. It is not reviewed, and nothing is built.

## The outcome wanted

Two storages on one SQLite database held in shared memory either serve together, waiting for each other as two storages on one file do, or the second is refused at construction with a `ValueError` that says why.

## The problem

- **The second storage's first touch answers `unavailable`, "database schema is locked: main".** Two `DatabaseStorage` instances on `sqlite+aiosqlite:///file::memory:?cache=shared&uri=true` were built and first-touched; the second's first touch failed. Run by the review, at `e29630a5` and on a copy of `src/` at `bd9bc4d1`.
- **Of eight writes across the two at once, most failed.** Run by the review, on both trees.
- **The cause is shared-cache table locking, which `busy_timeout` does not wait on.** A shared-cache connection that finds a table or schema lock held by another connection of the same cache is answered `SQLITE_LOCKED` at once, not `SQLITE_BUSY`, so neither the busy handler nor the retry, which restarts on `SQLITE_BUSY` alone, waits for it. Read, SQLite's shared-cache documentation and `dialects.py`'s `retryable_sqlite_codes`.
- **Landing 1 neither causes nor cures it.** Each storage now holds its own one connection, and calls take turns within a storage, not across two. Run, the same probe on both trees.

## Choices

1. **Refuse the second storage on one shared-memory name at construction.** Cheap and honest; a process-wide registry of names, held by weak reference, as the pool mark of landing 1 is.
2. **Let two storages share one engine on such a name, through landing 2's shared engine.** One connection, one turn lock, so the two take turns; it waits on landing 2.
3. **Classify `SQLITE_LOCKED` (6) on a shared cache as retryable.** Serves today's shape, at the cost of retries that spin without a busy handler's wait.

## Recommended

Choice 2 once landing 2 is built, and choice 1 until then.

## Tests

A counted test builds two storages on one `file::memory:?cache=shared&uri=true` name and pins the chosen outcome: either both first touches succeed and eight writes across the two all succeed, or the second construction raises a `ValueError` naming the URL's database and opens no connection.

## One line

Two storages on one shared-memory SQLite database serve together or are refused, never left to lock each other out.
