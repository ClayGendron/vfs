# A listing that settles roads keeps its compiled statement

A draft, written on 2026-12-26 against `dev` at `0b0dbfda`. It is not reviewed, and nothing is built. It serves no roadmap story; it records a cost found while the test suite's slowest tests were measured, and corrects the wording of [study 02 of the pull-request test spec](../2026-12-25-a-pull-requests-tests-finish-in-five-minutes/studies/02-cheaper-tests-halve-the-postgres-legs-and-save-a-seventh-of-the-python-legs.md).

## The outcome wanted

A named caller whose grants lie beneath a directory lists it on Postgres for about what a caller whose grant covers it pays.

## Builds on

- A listing that settles its roads in the statement that reads the children, built on `dev`: `children_with_roads` in `src/vfs/storage/backends/database/roads.py:134`, reached through `Visibility.listing_read` in `rights.py:914`.
- It waits for nothing.

## Terms

- **Road**: a hidden directory that a caller sees by its bare name, because a row the caller may see lies beneath it.
- **Compiled statement**: the SQL text SQLAlchemy makes from a statement. It is kept by a key made from the statement's parts, so the next statement with the same key is not compiled again.

## What the code does today

- READ: on Postgres, a listing by one named caller whose grants do not cover the directory reads the children and their roads in one statement. Every other listing sends a plain read.
- READ: that one statement is built from about ten subqueries on each call, and it has no key: `Select._generate_cache_key()` answers `None` for it. SQLAlchemy therefore compiles it on every call.
- READ: the cause is one element. The levels to walk are a `VALUES` list (`roads.py:197`), and SQLAlchemy 2.0.52 gives no key to a statement that holds one: its cache key's rule for the rows of `VALUES` is "not cacheable right now".

## The facts

EXECUTED on 2026-12-26 on Postgres 19 with asyncpg, on a shared four-core machine: a directory of four hidden or shown directories and 16 files, the median of 60 calls after the first.

| Listing | Wall | Processor, client |
|---|---|---|
| By the system, or by a caller whose grant covers the directory | 2.4 to 2.6 ms | 2.0 ms |
| By a caller whose grant lies beneath it, as the code stands | 23.6 to 34.5 ms | 20.2 to 30.8 ms |
| The same, with the levels written as a `UNION ALL` of selects | 14.9 ms | 12.4 ms |

- Under a profiler the slow listing makes 629 proxy columns, spends about a third of its time compiling, about two fifths building the statement, and the rest on its key and its rows.
- The five statements of the slow listing are four found compiled and one with no key. On SQLite the same listing sends seven, all found, in about the time of the plain one.
- EXECUTED by [the code review of the cheaper tests](../2026-12-25-a-pull-requests-tests-finish-in-five-minutes/reviews/2026-12-26-code-review-of-the-cheaper-tests.md): on psycopg, too, one statement of the five has no key. The `ls` of a caller with no grant at all, which answers no row, also sends one statement with no key, on both engines.
- READ: `VALUES` lists are built at 17 places in 14 modules under `src/vfs/storage/backends/database/`, among them the reads of `descent.py`, `history.py`, `rights.py`, `membership.py`, `version_reads.py` and `listings.py`. Each statement that holds one is compiled on every call that sends it. What each costs was not measured.
- Study 02 says that `ls` on Postgres builds its statement anew for each call. That is so for this listing alone. A listing by the system, or by a caller whose grant covers the directory, found every statement compiled.

## The problem

A caller whose grants name directories further down meets this listing at the mount's root and at each directory on the way to its own. How often agents do so was not measured. Reads, lists, globs and greps are about three calls in four of 150,000 a day, at about 20 calls a second at peak. Each such listing holds a client's processor for 20 ms where the plain one holds it for 2, and in an asyncio server that time stops every other call of the process.

## Choices this leaves

- **The levels as a union of selects.** It is a change of one expression, and it was tried: the statement gets a key and the compile goes, a third to a half of the call. The plan the server chooses must be read again, since the walk joins the levels laterally.
- **The statement built once and sent with its values bound.** It takes the rest, the building. The statement depends on the columns asked for, the count of levels, whether a page has a key and a limit, and the mount's tables, so it is kept by those. Its values (the parent, the directory, the subject, the key, the limit) become named parameters.
- **SQLAlchemy's `lambda_stmt`,** which keeps a built statement by the code that built it. It is the library's own answer, and its rules for what a lambda may close over are strict.
- **The other 16 places.** An array parameter read by `unnest` has a key and one parameter for any number of rows. Whether they are worth it is asked of a measurement of each.

## Tests

- A count of compiled statements: the second listing of one directory by one caller compiles nothing. It is asserted on the engine's own compile events and not by a clock, on every server leg.
- The oracle test of the roads, `tests/storage/database/test_grants_read.py::test_a_listing_names_the_children_and_the_roads_the_pointwise_oracle_names`, unchanged.
- The tests that hold the plan of the walks, unchanged.

## Not checked

- The plan of the statement with a `UNION ALL` in place of `VALUES`. Its answers were not compared either; only its time was taken.
- Any Postgres other than 19.
- The cost at the reference deployment's directory sizes, where the server's part is larger.

## One line

One `VALUES` list denies the road-settling listing its place among the compiled statements, so an agent's `ls` at a mount's root costs ten times a plain one on the client.
