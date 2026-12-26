# The suite asks each question once

Built on 2026-12-26 on top of `97974fc5`, the commit that holds the study. It serves no roadmap story. It rests on [the verification study](studies/01-the-verdicts-that-hold-save-a-sixth-of-the-python-step-and-little-on-postgres.md), which tried the verdicts of eight readings by running them, and on [the account of how the tests were judged](reviews/2026-12-25-00-how-the-tests-were-judged.md).

## The outcome wanted

A test that repeats another is gone from `tests/`, and nothing else changes. The suite collects about 3,200 fewer tests on SQLite, still covers every line of `src/vfs`, and still fails for each fault that the study showed the remaining tests to catch.

## Builds on

- The study's section 4. It names each row, what goes, the condition under which it may go, and the seconds recorded for it.
- [A pull request's tests finish in five minutes](../2026-12-25-a-pull-requests-tests-finish-in-five-minutes/spec.md). Its cheaper tests change how a test builds its world. They are built apart, and no file they own is touched here.

## The problem

17,504 tests are collected on SQLite. The study found 4,018 of them that can go: 602 of 3,993 recorded seconds. Each repeated test costs its run on every pull request and its reading on every change.

## Decisions

1. **Only a row the study verified is acted on, and coverage alone is not proof.** A row the study verified by coverage alone is left out only where a fault, planted in what its tests held, is caught by a test that stays. Every other such row is put back. A row verified with a condition is acted on where the condition is stated exactly and is a small edit to a test. The judgement of an unverified row is a reading's word alone.
2. **A moved assertion moves whole.** Where a condition names an assertion that must stay, it joins the test that stays, in the same words where the test allows it.
3. **A fold runs every case still.** One test loops over the cases and its failure names the case or the seed. Only the set-up of each id is saved.
4. **A thinned list is not proven by coverage.** Coverage cannot tell two cases of one shared body apart. A list drops a case only where a reading of the code with its line, or a planted fault that a remaining test catches, shows that the case asks nothing of its own. Every other list asks every case again, by one test that loops or by the parameters it had. A thinned list says in a comment of at most two lines why it holds what it holds.
5. **The in-memory class asks the contract tests marked for it.** The mark is on the contract side, beside the test, and holds the reason: `@asked_again_on(Leg.ONE_CONNECTION, "...")` in `tests/support/legs.py`. A list kept in the leg's file was rejected, since whoever adds a contract test does not open that file.
6. **A new contract test cannot miss the in-memory class unseen.** A test that sends calls at once, closes a storage, stages a seam or calls the storage while it holds a session of it must carry the mark or `@left_to_the_file("...")`, which says why it is not asked there. `tests/storage/test_legs.py` reads the source of each test, of the contract's methods it calls and of the functions under `tests` it names, to any depth, and fails with the names of those that say neither. Source does not show a fixture, a function reached through a value, a method of another object, a session opened by other means than `session_factory()`, or a difference with no name of its own. A review looks for those, and the module says so.
7. **The psycopg class uses the same mechanism.** It asks six contracts whole and, of the rest, the tests marked `Leg.SECOND_DRIVER`. The SQLite file class and the asyncpg class ask every contract test, and the same test file holds that.
8. **A lint test stays while its rule is written down.** A rule stated in `AGENTS.md`, `context/` or `documentation/` keeps the test that holds it. Two lint tests stay out, each folded into another.
9. **A hidden test is set to `None` on the class.** pytest does not collect it, so nothing is reported as skipped, and the contract's fixtures and helpers stay.

## What was removed

Tests and seconds are the study's, by the reading that made the claim, less the rows put back. Seconds are of one worker, recorded with four running. The rows of one reading overlap a little with another's, so the lines sum to more than the total.

| Area | Rows | SQLite tests | SQLite seconds | Largest rows |
|---|---|---|---|---|
| The conformance classes | 14 | 1,015 | 246 | the in-memory class, 885 tests and 192 s; the plan-store nodes asked again on SQLite, 44 s |
| The database, first half | 28 | 40 | 30 | the judgement tables, two tests in one, 16 s; the read verbs compared on SQLite with themselves, 10 s |
| The database, second half | 10 | 11 | 24 | the refresh's selection reads, 12 s |
| The mount and its verbs | 14 | 105 | 16 | the write formula, two tests in one, 9 s |
| Single modules at the top of `tests/` | 10 | 136 | 7 | the 200 listing seeds in one test |
| MCP, both sides | 16 | 299 | 104 | text-only revisions of the versions pages, 52 s; two files in one page, 47 s |
| The shell and the programs | 9 | 383 | 68 | the whole language asked again of a store, 31 s; the greps asked of a library, 20 s |
| Results, patterns, ranking, models, lint | 12 | 1,239 | 4 | the 1,000 paging seeds in one test |

- **All of it:** 3,165 SQLite tests and 502 recorded seconds; 131 tests and 36 s on asyncpg; 298 tests and 119 s on psycopg.
- **A helper that only removed tests used is gone too:** the matching budget of the pattern oracle. The engine's own budget is still tested.
- **New files:** `tests/support/legs.py`, `tests/support/restarts.py`, `tests/storage/test_legs.py`, and `tests/shell/host_cases.txt`, which names the language cases still asked of a store.

## Left as it is

- **Two rows whose condition is more than a small edit.** `08-verb-for` needs branches deleted from `src/`. `08-bm25-gate` needs the ranking metrics written again in Python.
- **The five refuted rows and the refuted parts of six more.** Each test there was the only one to fail for a fault, or the only cover of a line.
- **The 138 rows put back, and the 12 thinned lists asked in full again.** As built lists what became of the rows tried by coverage alone.
- **The rows not checked.** Ten are cases on a server for which no fault was tried; three are rows on SQLite. Where the test of a word that no pending file holds goes on SQLite, its server case stays.
- **The faults no test catches.** The study lists eight. They were gaps before and are gaps still.

## Tests

- `tests/storage/test_legs.py`: the whole legs ask every contract test; the in-memory leg asks the marked tests and no other; the psycopg leg asks its six contracts and its marked tests; a contract test that one connection may answer differently says so, whether the difference is in its body, in a helper of any depth or module, or in a method of the contract; a thinned class keeps a test of its own.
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

- **Counts.** SQLite collects 14,348 tests where it collected 17,504. The asyncpg leg collects 1,618 where it collected 1,739, and the psycopg leg 867 where it collected 1,165. The conformance suite asks 16 tests of the in-memory class where it asked 901. `tests/lint` holds 53 tests where it held 61. The drop on SQLite is 3,156 and not 3,165, since a fold leaves one test for its many ids and `tests/storage/test_legs.py` adds 26.
- **Coverage alone was not proof, and one removal showed it.** The study tried 148 small rows, 49 recorded seconds, by reading the coverage of the tests that stay and planting no fault. The code review found that one of them, a mount beneath `/bin`, had been the only test of its refusal. Each of the 148 was then either proven by a planted fault or put back.
- **138 of the 148 rows are put back,** 448 tests on SQLite and 29.7 recorded seconds, and five tests on each server driver. Five of these are contract tests, which come back on the file and the servers and carry no mark for the in-memory class. They are the default: a fault that is not quick to plant is not worth the seconds saved.
- **Ten of the 148 stay out,** 144 tests and 19.5 seconds on SQLite. Each has a fault that a test that stays catches. The table below names them.
- **The 76 folds and merges the study verified by coverage and with a condition are not in the 148.** Their assertions moved into a test that stays, 69 recorded seconds, and the code review read the moves and found them whole. No fault was planted for each one.
- **The mechanism was seen to fail.** With the thinning taken off the in-memory class, the test that compares it with the marks fails. With one `@left_to_the_file` mark taken away, the test of its contract fails and names the contract test. The three tests of the code review that passed the first form of the check, and two more of the same kind, were seen to pass it and are now named.
- **The tells differ from the review's list in two ways.** `first_touch` is left out: it changes nothing on a storage that was not closed, and a close is already named. A bare `session_factory` is left out too: it would name about 100 tests that only read rows through a session. What is named is a call of the storage inside such a session, which is what hangs in memory.
- **The mount beneath `/bin`.** The test of the reserved names at the root now asks for the words of the reserved-name refusal, and the removed test is back. A refusal that lets `/bin` through fails both paths of both tests. A refusal of the names alone, with every path beneath let through, fails `/bin/x` in both.
- **The lint tests.** Every removed lint test whose rule is stated in `context/` or `AGENTS.md` is back, with its helpers and its allowance, so the pages that say what the lint holds are true as written. Two stay out, since each repeated another lint test. The eight cases of the ladder of layers are one test that names the layer that fails. The test that a review skill writes its file under `context/reviews/` is asked by the test of the reviews' rubric, in the same words.
- **The faults put back.** 52 faults were put, one at a time, into a copy of the tree with the removals made, before the code review. All were caught: 51 by a failing test, and one, a close whose gate stays open, by the in-memory close test, which hangs. They are the 20 faults of the ledger rows that name a test touched here, the three behind the text-only revisions, the four behind two files in one page, five of the traverse walk, two of the refresh's reads, one of a caller's own grants, six of the shell's host, five of the grants oracles, and six of the in-memory store.
- **Where only one test catches a fault.** A traverse walk that compares a low point with the wrong sign, leaves out a back edge, removes the wrong leaf first, or stops a low point from travelling up is caught by one seed each, which is one reason all 200 seeds stay. The shared connection and the lock of the in-memory store are each caught by one test of `tests/storage/database/test_oneconnection.py`, and by no conformance test.
- **No fault was tried for two of the largest rows,** the judgement tables and the write formula. The same assertions run in fewer tests. The psycopg class was thinned with no server at hand.
- **Coverage and the checks.** Before the code review, one run of the whole suite on Python 3.13 with two workers read 100.00% of `src/vfs`, with 13,505 passed and 12 skipped. After the 138 rows were put back, the test files this work touches and the whole of `tests/lint` ran on SQLite with two workers: 9,740 passed and 11 skipped. After the thinned lists were asked in full again, the files changed for that, `tests/lint` and the conformance classes ran on SQLite: 2,551 passed and 5 skipped. After the second re-read, the three files changed for it, `tests/lint` and `tests/storage/test_legs.py` ran: 555 passed. The whole suite was not run again, and the coverage gate of the pull request reads it. `ruff check`, `ruff format --check` and `ty check` are at zero over `src/` and `tests/`.

- **A thinned list was not proven by coverage either, and three showed it.** The re-read of the change planted a fault for one dropped case in each of three lists, and nothing failed: a posture set at `/tmp` itself, the hints of `exec` on one revision, and the schema of `cli` handed out without a copy. Every case of the three is asked again, and each fault now fails the test it should.
- **16 thinned lists ask every case again,** 434 cases. 12 have their parameters back, 229 tests and 15.4 recorded seconds: `04-tmp-rights`, `04-keys-faces`, `04-policy-trash`, `06-undecodable`, `05-garbage`, `05-claims`, `05-turn-ids`, `05-members`, `01-pool-spellings`, `01-autocommit`, `03-cancel-hosts` and `02-transfer-sqlite`. Four are one loop each, 205 cases in four tests. Each asks every case and then lists all that failed, with the verb and, where there are several, the revision: `06-hints`, `06-schema-copies`, `06-no-schema` and `06-no-annotations`. The first three rows are the only thinned lists among the 76 with a condition and no fault. The other 13 had some faults, but not one for each case dropped, and cost little.
- **The other folds and moved assertions of the 76 stay.** A loop over every case and an assertion that moved whole are proof by construction.
- **The ledger was replayed for the lists that came back.** Nine of its rows name the tests of the destinations, the pool, autocommit and the two hosts, and their counts are those of the lists as they now stand.

- **Two of the large thinned rows let a fault through as well, and are whole again.** The second re-read planted a low point that no longer travels up the walk, and only seed 116 of the full list caught it. It planted two lower bounds of SQLite's own range reads, and only the two oracles over random worlds, asked of SQLite in the layout of sibling names, caught them. `02-traverse-seeds` asks its 200 seeds again, and `01-grants-oracle-sqlite` its four tests. They give back 174 tests and 47.4 recorded seconds. Each of the three faults now fails one test.
- **`03q-psycopg`, about 274 tests on a Postgres server, was cleared by faults on a server.** EXECUTED on Postgres 19: no `DialectProfile` field, isolation or connection option, cast or type adapter differs for psycopg; the places where vfs does differ by driver were tabled with their lines and the tests that guard each; the base's psycopg leg, run once with a recorder, showed every row-count line, error code and bound type a removed test exercises also exercised by one that stays; of 96 faults planted, 76 were caught, 20 were missed before the change as well, and none was missed only after it. What remains is small and of two kinds: 78 of 1,455 kinds of statement are now sent on asyncpg alone, and vfs has no branch on the driver for any of them; and what no psycopg test held before is still not held, which is the 20 faults, `versions.py:1111`, the lost-connection check, and the codes for a missing schema, a missing right and a value too large.

The 21 thinned rows that stay, as the second re-read sorted them:

| Row | How it was cleared |
|---|---|
| `03-memory` | by reading: no verb has a branch on the in-memory store, and the tests that stay call all 37 verbs it was asked |
| `07-language` | by reading: one dropped case of 226 sends the host a request, for the time, which another test pins |
| `07-occupied` | by reading: the shell's host has no branch on the engine |
| `01-grants-self` | by reading: SQLite reads no grants, so the test compared it with itself |
| `01-destination-1000`, `02-name-glob-20000` | by reading: a size alone, with a smaller one kept |
| `03-edit-equals` | by reading: the edit does not ask whether its caller is the system; two faults are in the table below |
| `01p-loosened`, `01p-member`, `01p-ranged`, `01p-isolation`, `01p-synchronous` | by reading, and not run by the re-read, since they need a Postgres server |
| `03-plan-store` | by faults: seven of the plans, one or more for each of its five tests |
| `06-versions-text`, `06-two-files`, `06-version-lines` | by a fault each: a key dropped, a structured answer for a text-only revision, a page of one row with no key |
| `07-grep-cases` | by a fault: the read of an empty file |
| `02-unrendered` | by a fault: the hint of the count |
| `03-destroy-rungs` | by a fault: the middle rung `read` let through |
| `04-page-sizes` | by a fault at the limit 1,000, and by reading for the dropped limit 100, which no line tells from another |
| `03q-psycopg` | by faults on a Postgres 19 server: 76 of 96 caught, 20 missed before the change as well, none missed only after it |

The rows tried by coverage alone that stay out, each with its fault and what fails for it:

| Row | What went | The fault planted | What fails for it |
|---|---|---|---|
| `03-edit-equals` | the edit composition asked again as the system actor, 15 of 33 cases | the required version of the file is ignored; only the first edit of a sequence is applied | `test_edit_equals_read_then_a_guarded_write`: three cases; four cases |
| `02-name-glob-20000` | a page of a name glob at 20,000 files | the live name index leads with the path | `test_a_page_of_a_name_glob_is_one_seek_of_the_name_index` at 1,000 files, and two more of `test_statistics.py` |
| `03-destroy-rungs` | the destroy of a deleted file at three middle postures | the check of rows below `read_write` is dropped; `contribute` passes for `read_write` | `test_only_the_system_actor_destroys_below_read_write`, `none` and `contribute`, for each |
| `08-oracle-budget` | the budget of the pattern oracle, 70 tests of test code | the engine is handed no budget, for counts and for hits | `test_exhausted_budget_reports_incomplete`, for each |
| `05-import-mcp` | two imports of the package in a fresh interpreter | the package imports `mcp_types`; it imports `vfs.mcp.serve` | `test_core_import_does_not_load_the_mcp_stack` and `test_cli_core_commands_do_not_load_mcp_stack`, for each |
| `06-serve-stated` | a keyword that a transport value already states, and the words of a refusal | a stated keyword is overwritten; the refusal beside a value has other words than beside a name | `test_serve_reads_a_keyword_passed_at_its_default_as_stated_beside_a_name_and_beside_a_value`: 12 cases; six cases |
| `06-serve-cannot` | a keyword that a transport value has no field for | the keyword is accepted; it is dropped in silence beside a name | the same test, with `test_serve_with_a_named_transport_honours_or_refuses_every_keyword`: 17 failures; six |
| `04-page-sizes` | four page sizes of `ls` and `tree` across a mount | a page repeats its key; a page loses the row at the frontier; a page loses its last row | `tests/base/test_listing_cursor.py`: 21, 44 and 39 failures |
| `06-version-lines` | the page of versions at three of five revisions | the keys of a cut page name files it dropped; a text-only revision is given no keys; no room is kept for the widest key line | the versions tests of `tests/mcp/test_reply.py`, at the two revisions that stay |
| `03-same-bases` | the two server classes hold the same contracts | the psycopg class loses a contract | `test_the_psycopg_leg_asks_six_contracts_whole_and_the_marked_tests_of_the_rest` |
