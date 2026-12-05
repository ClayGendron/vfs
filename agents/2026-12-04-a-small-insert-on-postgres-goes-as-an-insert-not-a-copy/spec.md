# A small insert on Postgres goes as an insert, not a copy

A draft, written on 2026-12-04 from a benchmark run while [the bulk insert path follows the driver on the connection](../2026-11-25-the-bulk-insert-path-follows-the-driver-on-the-connection/spec.md) was landed. The facts were read on `dev` at `cfd698dc`; the benchmark ran on the branch that landed that spec. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

A single-file write on Postgres pays for a single-row insert. A 10,000-file batch keeps the binary `COPY` it has today.

## Builds on

- [The bulk insert path follows the driver on the connection](../2026-11-25-the-bulk-insert-path-follows-the-driver-on-the-connection/spec.md), which gives every multi-row insert one owner, `bulk_insert`, and picks `COPY` on asyncpg.
- [The bulk insert path has a module of its own](../2026-12-04-the-bulk-insert-path-has-a-module-of-its-own/spec.md).

## What the code does today

- `bulk_insert` chooses its mode from the profile and the driver, never from the number of rows (`src/vfs/storage/backends/database/bulk.py:87`).
- On asyncpg every call is `copy_records_to_table`, one call per page of rows (`bulk.py:128-130`).
- Each copy is preceded by `SELECT 1`, sent to make sure the transaction is open (`bulk.py:59`).
- The copy is paged by the bind-parameter budget, a cap `COPY` does not have.

## The problem

Measured on 2026-12-04 on Postgres 19 through asyncpg, into the real entry table (35 columns, 15 indexes), each trial one insert call inside a transaction that is rolled back, the variants taking turns. Median milliseconds per call:

| Rows per call | As built (`COPY`) | `COPY` without `SELECT 1` | One `COPY`, not paged | SQLAlchemy batch |
|---|---|---|---|---|
| 1 | 1.41 | 1.12 | 1.41 | 0.45 |
| 10 | 2.05 | 1.54 | 1.94 | 0.93 |
| 100 | 4.68 | 4.28 | 4.77 | 5.19 |
| 1,000 | 28.7 | 28.4 | 29.0 | 40.7 |
| 10,000 | 320 | 316 | 275 | 429 |

A one-row copy costs about three times a one-row insert, and the two meet near 100 rows. At the reference deployment a single-file write is 50,000 calls a day, each calling `bulk_insert` once per table it touches, and an agent waits on each. On SQLite the two modes were within 0.1 ms at 1 and 10 rows and within 8% at 1,000 and 10,000, so nothing is wanted there.

The figures are wall-clock from one machine and one run. They are evidence for a decision, not a pin.

## Decisions to make

1. **The switch.** A row-count threshold below which the copy mode sends SQLAlchemy's batch instead. Where it sits (the curves cross between 10 and 100 rows), and whether it is a declared constant or a profile field.
2. **Whether the threshold counts rows or cells.** A two-column table and a 35-column table cross at different row counts; only the entry table was measured.
3. **Whether `SELECT 1` stays.** It costs 0.3 to 0.5 ms a call. Inside a write's transaction one is almost certainly open already.
4. **Whether `COPY` is paged at all.** One copy of 10,000 rows took 275 ms against 320 ms for six; the ranges overlapped.

## Tests

Not decided. A counted test, never a timed one: below the threshold the driver receives an `INSERT` and no copy, at and above it one copy, on the asyncpg leg. The parity of rows written is the conformance suite's.

## Scope

In: the mode choice inside `bulk_insert` on asyncpg. Out: the SQLite modes, psycopg, and any change to what a write sends besides its inserts.

## Not checked

- Tables narrower than the entry table.
- psycopg, which has no copy branch today.
- A server other than Postgres 19 on a local container, where a round trip is cheap; on a network the per-call cost of the prologue grows.

## One line

Below about a hundred rows an insert beats a copy on Postgres by up to three times, so a small write should send an insert.
