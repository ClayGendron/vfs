# A SQLite mount in an attached schema gets its own settings

A draft, written on 2026-12-04 from the review of `agents/2026-11-21-a-storage-owns-its-engine-well/spec.md`. It is not reviewed, and nothing is built.

## The outcome wanted

A mount whose tables live in an attached SQLite schema gets the page size, cache size and memory map its profile declares, on its own database, as a mount in `main` does.

## The problem

- **The settings name no schema, so the ones SQLite scopes to one database reach `main` alone.** A storage with `schema="tenant"` on a file, with `tenant` attached by a `connect` listener as the tests do, was first-touched; then `PRAGMA tenant.page_size` read 4096 and `PRAGMA tenant.cache_size` read -2000, where `main` read 16384 and -262144. `journal_mode` read `wal` and `synchronous` 2 on both. Run on 2026-12-04 at `bd9bc4d1`.
- **The page size is frozen once a WAL database has pages,** so a tenant file first touched today keeps 4096 for its life (read, the comment on `file_settings` in `dialects.py`).

## Decisions

1. **Each setting SQLite scopes to one database is sent with the mount's quoted schema,** `PRAGMA "tenant".page_size = 16384`, built with the dialect's own quoting, as the statistics listing already is.
2. **A setting that is the connection's, `busy_timeout` and `case_sensitive_like`, is sent without a schema.**

## Tests

A counted test on a mount in an attached schema reads each declared setting on its own database after first touch.

## Not checked

Whether `mmap_size` on an attached database changes what the measured 20% on body fetch was measured against.

## One line

A mount in an attached schema gets its profile's settings on its own database.
