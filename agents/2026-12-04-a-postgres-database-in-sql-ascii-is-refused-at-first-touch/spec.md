# A Postgres database in SQL_ASCII is refused at first touch

A draft, written on 2026-12-04. It is not reviewed, and nothing is built. It was checked against `dev` at `bd9bc4d1`, with the byte-slice builders of [unit 178-1](../2026-11-25-the-engine-cuts-a-byte-slice-of-a-body-on-every-tuned-dialect/spec.md) on their branch. It comes from finding M1 of [that unit's code review](../../context/reviews/2026-12-04-the-engine-cuts-a-byte-slice-of-a-body-on-every-tuned-dialect-code-review.md).

## The outcome wanted

A caller on a Postgres database whose server encoding is `SQL_ASCII` learns that vfs does not serve it, at first touch or from the docs, before a text slice raises mid-call.

## Builds on

- The `convert_to` form of `body_slice`, on the branch `the-engine-cuts-a-byte-slice-of-a-body-on-every-tuned-dialect` (`src/vfs/storage/backends/database/slices.py`), whose docstring and the `body_slice` paragraph of `DialectProfile` state the assumption that the database's encoding converts to UTF-8.
- The refusal of a UTF-16 SQLite file at first touch, through a profile field named `text_encoding_probe`, on the open branch `a-read-refuses-a-body-that-fails-its-recorded-hash` (commit `455fdcf0`), not on `dev`. It covers the SQLite half, so this draft is about Postgres alone, and a refusal here can reuse that field once it lands.

## What the code does today

- On Postgres 15, in a database created with encoding `SQL_ASCII`, `content_slice` with the `convert_to` form raises `invalid byte sequence for encoding "UTF8": 0xc3` for a window whose end falls inside a multi-byte character, because under `SQL_ASCII` `substr` counts bytes and the prefix ends mid-character (EXECUTED by the code review, 2026-12-04).
- In a `LATIN1` database on Postgres 16, 3,364 slices were exact (EXECUTED by the same review).
- Nothing under `src/vfs` reads `server_encoding` (READ, a search for `server_encoding`, `SQL_ASCII` and `client_encoding`).

## The problem

`SQL_ASCII` stores bytes with no declared encoding, so Postgres cannot transcode them, and a text slice there fails with a driver error rather than a classified refusal. No caller reaches a slice yet; the ranged read will.

## Decisions

1. **The probe is `SHOW server_encoding`, one statement per first touch, where a refusal is chosen.** Reason: the encoding is fixed when the database is created, so one read at first touch covers every later call, and it reuses `text_encoding_probe` once that field lands.

## Tests

- `tests/storage/database/test_engine.py::test_a_sql_ascii_postgres_database_is_refused_at_first_touch`, on the Postgres leg in a database created `SQL_ASCII`, if the refusal is chosen.

## Scope

In: the first-touch check or the docs sentence, by the owner's choice below. Out: the SQLite half, on the branch named above; transcoding a `SQL_ASCII` database.

## Not checked

- Postgres 16 to 19 under `SQL_ASCII`; the error was run on 15.
- Whether a managed Postgres service allows creating a `SQL_ASCII` database.

## Choices to confirm

1. **Refuse at first touch, or declare `SQL_ASCII` unsupported in the docs?** A refusal turns a mid-call driver error into one classified answer before any verb runs, at one statement per first touch. A docs sentence costs nothing at run time and leaves the error where it is. Not taken here: the choice is the owner's, since a refusal changes what a caller on such a database sees.

## One line

A Postgres database in `SQL_ASCII` is either refused at first touch or declared unsupported, so a text slice never raises mid-call there.
