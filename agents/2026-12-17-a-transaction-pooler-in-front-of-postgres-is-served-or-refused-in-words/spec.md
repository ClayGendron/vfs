# A transaction pooler in front of Postgres is served, or refused in words

A draft, written on 2026-12-17 against `dev` at `29591618`. It is not reviewed, and nothing is built. It is a design question found by the code review of the scale performance changes and left open there. Its evidence is in the work directory `agents/2026-12-16-google-drive-scale-performance/`, which is on the open branch `perf/google-drive-scale-performance` at `8ec2fb58` and not yet on `dev`; paths below that begin `reviews/` are in that directory. The build waits for the ruling named under Choices to confirm.

## The outcome wanted

A host that runs vfs against a Postgres server reached through a transaction pooler knows what it gets. Either every verb is correct there under concurrency and an engine leg proves it, or the documentation says the arrangement is not served and what to use in its place.

How it is seen: either a conformance leg that connects through a pooler in transaction mode passes, or `PostgresStorage`'s docstring and the Postgres page of the documentation name the supported ways to connect.

## Terms

- **Transaction pooler.** A proxy that hands one server connection to a client for the length of one transaction and to another client for the next. PgBouncer in transaction mode is the common one; the managed proxies of hosted Postgres services behave the same way. Anything a client leaves on the connection outside a transaction (a setting, a prepared statement, a session-level lock) is met by the next client.

## What the code does today

- Run on `dev` at `29591618` and recorded in `reviews/2026-12-16-code-review.md`, "Remote PostgreSQL": the asyncpg driver behind a transaction pooler fails under concurrency. The scripts are `reviews/repro/remote-pg/pgbleak.py` and `reviews/repro/remote-pg/pgbconverse.py`. The failure is older than the scale performance changes.
- The same review found that one of those changes had moved the planner settings (`jit = off`, `plan_cache_mode = force_custom_plan`) from the transaction to the connection: through a transaction pooler 20 of 20 foreign clients inherited them on asyncpg and 4 of 20 on psycopg, and 11 of 30 of vfs's own transactions ran without them after a reconnect. The repair put them back in the transaction (`src/vfs/storage/backends/database/dialects.py`, the `range_settings` paragraph of the `DialectProfile` docstring on that branch), and a pooled connection then read the server's defaults after a partial `stat`, a `grep`, a system call, an error and a rollback (`reviews/2026-12-17-code-review-repair-of-the-first-change.md`).
- Nothing in `src/vfs` names a pooler apart from that docstring, and no test leg connects through one. READ at `29591618`.

## The problem

The reference deployment is Postgres in production, and production Postgres is commonly reached through a transaction pooler: it is how a server of a few hundred connections serves many host processes. A host that puts vfs behind one today gets failures under concurrency on asyncpg, with nothing in the documentation that says so. Whether vfs is correct there on psycopg has not been established either. The question is not a defect to fix in place: serving a pooler constrains every later design (no state on the connection outside a transaction), so it is ruled before it is built.

## Decisions

1. **Every use of connection state is listed before anything is built.** A probe reads the tree and the drivers for each thing vfs or its drivers leave on a connection outside a transaction: prepared statements and their cache (asyncpg names them per connection), settings issued with `SET` and not `SET LOCAL`, session-level advisory locks, `LISTEN`, temporary tables, and the extension loading of the vector leg. For each it records whether a transaction pooler breaks it and what the remedy is. Reason: the failure on asyncpg was observed and not traced, and the size of the work depends on this list.
2. **The ruling is taken on that list.** See Choices to confirm.
3. **Whichever way it is ruled, the answer is tested or stated.** If served: a conformance leg runs through PgBouncer in transaction mode, on both drivers, with concurrent callers, and a counted test shows that a connection handed back carries no setting and no prepared statement of the last call. If not served: the docstring of `PostgresStorage` and the Postgres page say so, and name session pooling or a direct connection as what is served.

## Tests

Written first, each seen failing:

- The probe of decision 1, kept in this work directory with its output.
- If served: the conformance leg of decision 3 and the counted test of a returned connection, on every supported Postgres version in CI.
- If not served: none in `tests/`; the documentation gate reads the page.

## Scope

In: the probe; then, by the ruling, either the database backend's connection handling and a CI leg, or two documentation changes. Out: the size of vfs's own pool and what a burst beyond it gets, which is [its own spec](../2026-12-04-postgres-storage-states-its-pool-and-what-a-burst-beyond-it-gets/spec.md).

## Not checked

- The cause of the failure on asyncpg. The review recorded that it fails and did not trace it.
- Whether psycopg behind a transaction pooler is correct under concurrency.
- Which PgBouncer version was used, and whether its support for protocol-level prepared statements changes the result.
- A managed proxy of any hosted service.

## Choices to confirm

- **Is a transaction pooler served?** The options: (a) served on both drivers, with a CI leg, and every later design holds to "nothing on the connection outside a transaction"; (b) served on psycopg alone, if the probe shows asyncpg's prepared statements are the whole of the failure and cannot be turned off at an acceptable cost; (c) not served, and said so in the documentation. No side is taken: (a) and (b) bind every later design and (c) turns away a common production arrangement, so neither is the cheaper to reverse. The probe of decision 1 is built first and the rest waits for the ruling.

## One line

vfs fails under concurrency behind a transaction pooler on asyncpg and says nothing about it; list what vfs leaves on a connection, then rule whether a pooler is served and tested or refused in the documentation.
