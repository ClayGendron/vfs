# A connection lost under psycopg is called lost as under asyncpg

A draft, written on 2026-12-04 from what [the bulk path spec](../2026-11-25-the-bulk-insert-path-follows-the-driver-on-the-connection/spec.md) leaves out after its review: its psycopg leg runs the conformance contract, and no leg runs a lost connection on psycopg. The facts were read on `dev` at `bd9bc4d1`, on the branch `origin/a-commit-whose-connection-drops-answers-in-doubt` at `3a6ba5a2`, and in the installed SQLAlchemy 2.0.52, and run on Postgres 19.0 with asyncpg 0.31.0 and psycopg 3.3.9. The probe is in [probes/](probes/). It is not reviewed, and nothing is built. It serves roadmap story K5, whose criterion 6 the in-doubt commit spec builds, on the second Postgres driver the bulk path spec admits.

## The outcome wanted

A mount or a kernel store on `postgresql+psycopg://` answers a lost connection with the same kind and the same `retryable` flag as one on asyncpg, inside a statement and at the commit. A leg proves it on psycopg, so a classifier written against asyncpg's errors is seen to miss psycopg's.

## Builds on

- [The in-doubt commit spec](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md), built on its open branch. Its decision 13 makes `is_disconnect(dialect, exc)` in `dialects.py` the one disconnect test: SQLAlchemy's `connection_invalidated` flag first, then `dialect.is_disconnect(origin, None, None)` with no connection. Its tests 29 and 30 pin a lost statement as `vfs.unavailable.backend` on the asyncpg leg only.
- [The bulk path spec](../2026-11-25-the-bulk-insert-path-follows-the-driver-on-the-connection/spec.md), amended and not built. It adds the psycopg leg, its marker `postgres_psycopg` and its variable `VFS_TEST_POSTGRES_PSYCOPG_URL`, and runs the store's tests on it.

## The problem

- **The no-connection check is never true on psycopg.** SQLAlchemy's psycopg dialect calls an error a lost connection only when a connection is given and is closed or broken (READ, `sqlalchemy/dialects/postgresql/psycopg.py:594-598`). Asked with `None`, as the in-doubt branch's fallback asks, it answers false for every error.
- **The flag carries both cuts on both drivers.** A backend ended while the connection was idle, then a statement sent, and a backend ended while a statement was in flight, each raised with `connection_invalidated` set on both drivers (EXECUTED, [p01](probes/p01_a_backend_ended_on_each_driver.py)). On psycopg both raised `OperationalError` over `psycopg.errors.AdminShutdown`, and the no-connection check answered false for both. On asyncpg the idle cut raised `InterfaceError`, which the check calls lost, and the in-flight cut raised the adapter's `Error`, which it does not.
- **So the fallback is the half that differs.** Wherever an error reaches the classifier with the flag set, the in-doubt branch answers alike on both drivers. Where it arrives without the flag, asyncpg's check still finds an `InterfaceError` "connection is closed" and psycopg's finds nothing. Which errors reach the classifier unflagged was not listed: a refused connect is one, since SQLAlchemy asks the dialect with no connection when none was made, and that case is owed to [the connect draft](../2026-12-04-a-connect-the-driver-refuses-is-answered-as-vfs-and-never-escapes-raw/spec.md) on the first-touch branch.

## Decisions to make

1. **Whether the fallback needs a psycopg check of its own.** Options: leave the flag as the only verdict on psycopg; or read a lost-connection SQLSTATE (class 08, `57P01`) off the driver's error on every driver, as `dialects.py` already reads SQLSTATEs.
2. **Which tests run on the psycopg leg.** The in-doubt spec's tests 29 and 30 parametrized over both Postgres legs, or one new test per cut.

## Tests

Not decided. Each cut of p01 becomes a test on both Postgres legs, counting answers and tries, never time: a mount's `write` and a store's `commit` with a backend ended in flight answer `vfs.unavailable.backend`, retryable, after one attempt, and a commit cut answers `vfs.unavailable.in_doubt`.

## Scope

In: `is_disconnect` in `src/vfs/storage/backends/database/dialects.py`, and the in-doubt tests in `tests/storage/database/test_commits.py` and `tests/kernel_store/test_store.py`. Out: a refused connect, the connect draft's; the bulk path and the psycopg leg, the bulk path spec's.

## Not checked

- No mount or store ran on psycopg with a backend ended; p01 ran plain SQLAlchemy engines.
- The commit cut on psycopg was not run.
- Which errors reach the classifier without the flag was not listed.

## One line

On psycopg only SQLAlchemy's flag calls a connection lost, since the dialect's check with no connection is always false, and whether that is enough, and which leg proves it, is not yet decided.
