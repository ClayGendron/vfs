# The suite asks each question once

Built on 2026-12-26 on top of `97974fc5`, the commit that holds the study. It serves no roadmap story. It rests on [the verification study](studies/01-the-verdicts-that-hold-save-a-sixth-of-the-python-step-and-little-on-postgres.md), which tried the verdicts of eight readings by running them, and on [the account of how the tests were judged](reviews/2026-12-25-00-how-the-tests-were-judged.md).

## The outcome wanted

A test that repeats another is gone from `tests/`, and nothing else changes. The suite collects about 4,000 fewer tests on SQLite, still covers every line of `src/vfs`, and still fails for each fault that the study showed the remaining tests to catch.

## Builds on

- The study's section 4. It names each row, what goes, the condition under which it may go, and the seconds recorded for it.
- [A pull request's tests finish in five minutes](../2026-12-25-a-pull-requests-tests-finish-in-five-minutes/spec.md). Its cheaper tests change how a test builds its world. They are built apart, and no file they own is touched here.

## The problem

17,504 tests are collected on SQLite. The study found 4,018 of them that can go: 602 of 3,993 recorded seconds. Each repeated test costs its run on every pull request and its reading on every change.

## Decisions

1. **Only a row the study verified is acted on.** A row verified with a condition is acted on where the condition is stated exactly and is a small edit to a test. The judgement of an unverified row is a reading's word alone.
2. **A moved assertion moves whole.** Where a condition names an assertion that must stay, it joins the test that stays, in the same words where the test allows it.
3. **A fold runs every case still.** One test loops over the cases and its failure names the case or the seed. Only the set-up of each id is saved.
4. **A thinned list says why it holds what it holds.** A comment of at most two lines gives the reason in words.
5. **The in-memory class asks the contract tests marked for it.** The mark is on the contract side, beside the test, and holds the reason: `@asked_again_on(Leg.ONE_CONNECTION, "...")` in `tests/support/legs.py`. A list kept in the leg's file was rejected, since whoever adds a contract test does not open that file.
6. **A new contract test cannot miss the in-memory class unseen.** A test that sends calls at once, closes a storage or stages a seam, in its own body or in a helper of its module, must carry the mark or `@left_to_the_file("...")`, which says why it is not asked there. `tests/storage/test_legs.py` reads each contract's source and fails with the names of those that say neither.
7. **The psycopg class uses the same mechanism.** It asks six contracts whole and, of the rest, the tests marked `Leg.SECOND_DRIVER`. The SQLite file class and the asyncpg class ask every contract test, and the same test file holds that.
8. **A hidden test is set to `None` on the class.** pytest does not collect it, so nothing is reported as skipped, and the contract's fixtures and helpers stay.

## What was removed

Tests and seconds are the study's, by the reading that made the claim. Seconds are of one worker, recorded with four running. The rows of one reading overlap a little with another's, so the lines sum to more than the total.

| Area | Rows | SQLite tests | SQLite seconds | Largest rows |
|---|---|---|---|---|
| The conformance classes | 20 | 1,037 | 248 | the in-memory class, 885 tests and 192 s; the plan-store nodes asked again on SQLite, 44 s |
| The database, first half | 62 | 121 | 64 | the pointwise grants oracles on SQLite, 29 s; the judgement tables, two tests in one, 16 s |
| The database, second half | 26 | 199 | 45 | 170 of 188 traverse seeds, 19 s; the refresh's selection reads, 12 s |
| The mount and its verbs | 43 | 224 | 30 | the write formula, two tests in one, 9 s |
| Single modules at the top of `tests/` | 30 | 332 | 9 | the 200 listing seeds in one test; repeated bad arguments |
| MCP, both sides | 40 | 470 | 115 | text-only revisions of the versions pages, 52 s; two files in one page, 47 s |
| The shell and the programs | 12 | 386 | 70 | the whole language asked again of a store, 31 s; the greps asked of a library, 20 s |
| Results, patterns, ranking, models, lint | 32 | 1,310 | 11 | the 1,000 paging seeds in one test |

- **All of it:** 4,016 SQLite tests and 595 recorded seconds; 136 tests and 37 s on asyncpg; 303 tests and 120 s on psycopg.
- **Helpers that only removed tests used are gone too:** `tests/ranking/controls.py`, the merge floors, and the matching budget of the pattern oracle.
- **New files:** `tests/support/legs.py`, `tests/storage/test_legs.py`, and `tests/shell/host_cases.txt`, which names the language cases still asked of a store.

## Left as it is

- **Two rows whose condition is more than a small edit.** `08-verb-for` needs branches deleted from `src/`. `08-bm25-gate` needs the ranking metrics written again in Python.
- **The five refuted rows and the refuted parts of six more.** Each test there was the only one to fail for a fault, or the only cover of a line.
- **The rows not checked.** Ten are cases on a server for which no fault was tried; three are rows on SQLite. Where the same test goes on SQLite, its server case stays: a word that no pending file holds, and a verb that returns before its call's row is sent.
- **The faults no test catches.** The study lists eight. They were gaps before and are gaps still.

## Tests

- `tests/storage/test_legs.py`: the whole legs ask every contract test; the in-memory leg asks the marked tests and no other; the psycopg leg asks its six contracts and its marked tests; a contract test that one connection may answer differently says so.
- The replayed faults and the coverage figure are under As built.

## Scope

- In: `tests/`, the rows of `context/standards/mutant-ledger.md` that name a test removed or renamed here, `context/standards/testing.md` and `context/standards/how-we-code.md`.
- Out: `src/`, `crates/`, the workflows, `tests/conftest.py`, `tests/support/server_schemas.py`, and how any test seeds its world.

## Not checked

- No Postgres server was at hand. The server legs were collected and not run.
- Python versions other than 3.13.

## One line

A test that repeats another is gone, and a conformance test asked of the in-memory backend says why it is asked there.

## As built

- **Counts.** SQLite collects 13,517 tests where it collected 17,504. The asyncpg leg collects 1,606 where it collected 1,739, and the psycopg leg 863 where it collected 1,165. The conformance suite asks 16 tests of the in-memory class where it asked 901. The drop on SQLite is 3,987 and not the study's 4,016, since a fold leaves one test for its many ids and `tests/storage/test_legs.py` adds 15.
- **The mechanism was seen to fail.** With the thinning taken off the in-memory class, the test that compares it with the marks fails. With one `@left_to_the_file` mark taken away, the test of its contract fails and names the contract test.
- **The faults put back.** 52 faults were put, one at a time, into a copy of the tree with the removals made. All were caught: 51 by a failing test, and one, a close whose gate stays open, by the in-memory close test, which hangs. They are the 20 faults of the ledger rows that name a test touched here, the three behind the text-only revisions, the four behind two files in one page, five of the traverse walk, two of the refresh's reads, one of a caller's own grants, six of the shell's host, five of the grants oracles, and six of the in-memory store.
- **Where only one test catches a fault.** A traverse walk that compares a low point with the wrong sign, leaves out a back edge, or removes the wrong leaf first is caught by one seed each, which is why those three seeds stay. The shared connection and the lock of the in-memory store are each caught by one test of `tests/storage/database/test_oneconnection.py`, and by no conformance test.
- **No fault was tried for two of the largest rows,** the judgement tables and the write formula. The same assertions run in fewer tests. The psycopg class was thinned with no server at hand.
- **Coverage and the checks.** One run of the whole suite on Python 3.13 with two workers read 100.00% of `src/vfs`, with 13,505 passed and 12 skipped. `ruff check`, `ruff format --check` and `ty check` are at zero over `src/` and `tests/`, and the 42 tests of `tests/lint` pass.
