# PostgresStorage states its pool and what a burst beyond it gets, and the study's call measurement counts no refused call after the concurrent-writes build

A draft, written on 2026-12-04 from decisions 7 and 8 of `agents/2026-11-21-concurrent-writes-on-postgres-outlive-their-retries/spec.md`, which that spec carried and did not build (its "As built" item 7), as the spec's code review (`context/reviews/2026-12-04-concurrent-writes-on-postgres-outlive-their-retries-code-review.md`, L2) recorded. It was checked against the branch `concurrent-writes-on-postgres-outlive-their-retries` at `03cf565e`. It is not reviewed, nothing is measured, and nothing is built.

## The outcome wanted

A host reading `PostgresStorage`'s docstring learns the default pool size, what the call beyond it waits for and is answered, and how to size the pool; and the study's call measurement on the Postgres leg counts zero of 960 calls refused once file writes run at `READ COMMITTED`.

## The problem

- `PostgresStorage`'s docstring (`src/vfs/storage/backends/postgres.py:37-58`) says nothing of the pool: a host that runs more concurrent calls than the pool holds sees calls answered `vfs.unavailable` after a wait, and nothing tells it why or what to pass. READ.
- The concurrent-writes spec's draft measured 32 concurrent 10,000-file batches refused this way, beside the serialization failures that spec removed. Its source is the concurrent-writes spec's probes and decision 7's reason; not re-measured here.
- The study `agents/2026-11-21-what-a-log-row-per-call-costs/` counted refused calls on the Postgres leg before the concurrent-writes build; its script has not been re-run since, so whether a residue of refusals remains is unknown. Probe 01 of the concurrent-writes spec was re-run in its place (`probes/01_results_after_build.txt`), which is not the same measurement.

## Decisions

1. **`PostgresStorage`'s docstring states the pool's default and what a burst beyond it does.** The default pool is 5 connections and 10 overflow; a 16th concurrent call waits up to 30 s for a checkout and is then answered `vfs.unavailable`. A host that runs more concurrent calls passes `engine_arguments={"pool_size": ...}`. Reason: the draft's 32 concurrent 10,000-file batches were refused this way, and nothing tells a host. Sizing the pool from the host's concurrency is the host's decision, so no default changes.
2. **The study's own measurement is re-run after the build as a check, not a test.** `agents/2026-11-21-what-a-log-row-per-call-costs/scripts/measure_calls.py` on the Postgres leg should then count zero of 960 refused; a residue is reported as a new spec, with the losses probe 01's spy records.

## Tests

1. Decision 1 is prose in a docstring: `scripts/docs.sh check` builds the page it lands on, and no test asserts the sentence. The figures it states (5, 10, 30 s) are SQLAlchemy's `QueuePool` defaults read off the live engine; a test that reads `storage.engine.pool.size()`, `overflow` and `timeout()` on a default `PostgresStorage` and compares them to the stated figures keeps the sentence true if a default moves.
2. Decision 2 is a check, not a test: its count is written into this spec's "As built" with the date, the engine version and the commit.

## Scope

- In: the `PostgresStorage` docstring, one test pinning the stated pool figures, and one run of `measure_calls.py` on the Postgres leg.
- Out: any change to a pool default, any pool sizing done by vfs, and the SQLite storage, whose pool is not shared across callers in the same way.

## Not checked

- Whether the 30 s checkout wait surfaces as `vfs.unavailable` on every verb, or as another kind on some path. INFERRED from decision 1's text, NOT MEASURED.
- Whether the kernel's second pool, built from the same `engine_arguments`, needs its own sentence beside the one decision 1 adds.
- Whether `measure_calls.py` still runs against the current tree unchanged.

## One line

`PostgresStorage` should say its pool is 5 plus 10 overflow and that a call beyond it waits 30 s and is answered `vfs.unavailable`, and the study's call measurement should be re-run to show no refused call remains after the concurrent-writes build.
