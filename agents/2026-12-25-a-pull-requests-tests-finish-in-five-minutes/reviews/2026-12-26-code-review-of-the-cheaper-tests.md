# Code review of the cheaper tests

This review was made independently of the build, from the diff and the spec. The declared contract is decisions 20, 21 and 22 of [the spec](../spec.md) and its section "As built: the cheaper tests"; the evidence it rests on is [study 02](../studies/02-cheaper-tests-halve-the-postgres-legs-and-save-a-seventh-of-the-python-legs.md) and `spikes/02/`. The range is `97974fc51..233cf7bf8`, 14 commits, 0 behind `origin/dev`; the tree was clean at the tip. The first 13 commits were reviewed at `90ad375aa`, and `233cf7bf8` was added while the review ran and is part of it. The method is one reviewer, lenses in order, by the procedure of the code review skill; the separate skill file of each lens was not opened. EXECUTED means a command was run for this review; READ means the cited file was read; INFERRED means reasoning. Every fault was planted from a copy kept outside the repository and restored by `cp`; `git status --short` was empty after each group.

## Scope

- `64f654331` Reach the Postgres server of a CI job by its container's own address
- `21b059840` Seed four test files' worlds in batches
- `8222005b9` Set what collection made aside from the garbage collector
- `86db2c958` Use a dropped schema's name again, and make schemas on one connection
- `e729744e6` Make a family of tables from the text its first making sent
- `d03eebd25` Share one store of compiled statements among the engines of a process
- `3b4f166c6` Name the short wait in the two tests that sat through the suite's long one
- `8cbba1ccb` Seed the two worlds of the shell programs' tests in one batch each
- `f4a81d197` Write down two costs the tests' measurements found in the product
- `8b69fe44b` Say what the tests of one process share, and correct a count
- `46b76a641` Tell a dialect by its facts and not by the marks its use leaves
- `52eea8333` Compare a failed drop's names where the comparison can fail
- `90ad375aa` Say what the cheaper tests became and what CI's run must show
- `233cf7bf8` Count the listing beside a hidden directory in a known state of the planner's statistics
- `git diff --shortstat`: 26 files, +1,441/-69. EXECUTED: `git diff --stat 97974fc51..HEAD -- src crates` is empty.
- EXECUTED: one line that holds `assert` was removed from an existing test file, the seeding loop's own `assert (await fs.write(...)).success` in `tests/mcp/test_reply.py`, and its batch form asserts the same. No test was removed or renamed; three signatures gained a fixture. No assertion of an existing test changed, in `233cf7bf8` too.

## Acceptance criteria against evidence

1. Decision 20a, "the Postgres job reaches the server by the container's own address": met, EXECUTED. All six legs printed `172.18.0.2:5432`. Pinned by `tests/scripts/test_postgres_url.py`.
2. Decision 20b, "four files seed their worlds in batches": met, EXECUTED; the worlds were compared table by table, with the differences named under Scale. One sentence about it is inexact (L5).
3. Decision 20c, "what collection made is set aside from the garbage collector, and full passes are made rarer": met, EXECUTED on 3.13, and by CI on 3.11 to 3.15. Pinned by the two tests in `tests/test_suite_guards.py`.
4. Decision 20d, "a dropped schema's name is used again, and one kept connection makes and drops schemas": met, EXECUTED. Pinned by `tests/test_server_schemas.py`.
5. Decision 20e, "the tables are compiled once a process and sent as recorded text after that": met, EXECUTED, for every family the suite makes. The module's own promise is wider than its code (L1). Pinned by `tests/test_replayed_tables.py`.
6. Decision 20f, "the engines of a process share one cache of compiled statements": met, EXECUTED on SQLite, asyncpg and psycopg. Pinned by `tests/test_shared_statements.py`, but for the parts of the key named in L2.
7. Decision 21: not built, as declared, and kept out by its own rule.
8. Decision 22, "name the wait they mean, and still assert the same answer": met, EXECUTED. The assertions are unchanged; the two tests take 6.2 s where they took 42.6 s.
9. "Counts of `dev` and the new tests: 1,746 on each asyncpg leg and 1,158 on psycopg, with 11 skipped": met, EXECUTED by CI, exactly those counts in both runs.

## Findings, most severe first

No High and no Medium stands.

- L1 (Contract, breach; shared scale `minor`, downgraded from `major` because no test in the tree reaches it). A family changed in place is made from its old text, `tests/support/replayed_tables.py:111` (`_parts`). The docstring says "A family changed in any of them is made by SQLAlchemy again", of tables, columns, indexes, constraints and DDL events. EXECUTED on both Postgres drivers: with 14 single changes that alter the DDL made between two makings of one `MetaData`, 8 handed the second making the first's tables: an index made unique, an index given `USING hash`, the text of a check constraint, the value inside a server default, a numeric scale, a collation, a table prefix, and a DDL listener whose own state changed. The six that replace or add an object, or change a length, a name or a comment, were seen. Failure scenario: a test sets `index.unique = True` on a family already made in its process and asserts on the store; the store lacks the change and nothing says so. EXECUTED by search: no test mutates a table that way, and two product families, with and without vectors and with two dimensions, were each given their own shape. Fix text for the docstring: "The text is kept with the objects it was made from. A family that gains, loses or replaces a table, column, type, index, constraint, server default or DDL event is made by SQLAlchemy again. An object edited in place is not seen, but for a name, a comment, a column's nullability and a type's length: a test that edits one builds a new `MetaData`." The same limit belongs in the bullet of `context/standards/testing.md` on the kept text.
- L2 (Tests, survived mutants of the harness; `minor`). Seven faults planted in the two harness modules leave their own tests green, and five of them would matter. In `tests/support/shared_statements.py:99` (`_shared_key`), the flag for many rows, the column keys, or the flag for a translated schema can leave the key (`key[1:-1]`, `key[1], *key[3:]`, `key[1:3], *key[4:]`), and `_is_left_by_use` can skip every attribute whose name begins with `_`. The first two also pass `test_bulk.py` and `test_writes.py`, 151 tests (EXECUTED). In `replayed_tables.py` the server default can leave the shape. The code at the tip is right: it passes the rest of SQLAlchemy's key whole. The other two, a text kept with no driver in its key and parts not held, had no effect that could be observed. Fix text: in `test_shared_statements.py`, one test that writes through `SharedStatements` two keys that differ in one later element, for each of elements 1 to 4, and reads each back; in the parametrised facts, a name that begins with `_`; in `test_replayed_tables.py`, a change `table.c.name.server_default = DefaultClause("z")`.
- L3 (Tests, gap; `minor`). The new test of `233cf7bf8` does not say whether statistics were there, `tests/storage/database/test_rights.py:1404`. EXECUTED: on SQLite 3.55 both worlds hold 19 statistics rows for the entries table in 6 of 6 makings and cost 329 steps each; on SQLite 3.45.1 neither world holds any, because `STATISTICS_VERSION` is 3.46, so the test repeats the older one there. EXECUTED: with the product's request for a pass removed from `backend.py`, the test stays green. The road check is still held, so nothing is held less than before; only the test's name and docstring can become untrue unseen. Fix text: after `settle_statistics()`, `assert storage._host.statistics_enabled is False or await _statistics_rows(storage) > 0`, where the helper counts `sqlite_stat1` for the entries table, or a skip below `STATISTICS_VERSION` and a plain assertion above it.
- L4 (Contract, decay; `minor`). `tests/support/shared_statements.py:15` says two engines share a statement "only where every one of those is equal", of class, version, budgets, flags and hooks, and the helper objects of a dialect are told by class alone. EXECUTED: a dialect whose identifier preparer was given another quote character was served the first engine's statement. No test in the tree changes a helper object. Fix text, added to that paragraph: "A helper object, such as the identifier preparer or the type compiler, is told by its class, so a test that changes one takes `statements_of_one_engine`."
- L5 (Contract, decay; `minor`). "As built" in the spec is out of date in three places. "The worlds of `test_reply.py`, `test_host.py` and `test_programs.py` are written in one call each" is untrue of `test_reply.py`, which makes 40 calls, one a round of versions. "No assertion changed" and the list of what was built do not mention `233cf7bf8`, which patches one test and adds one. "What CI's run must show" can now be answered from the table below. Fix text: "`test_reply.py` in one call for each round of versions, 40 in all", and one bullet for the statistics test with its cause.
- L6 (Contract, gap; `minor`). In [the draft on listings](../../2026-12-26-a-listing-that-settles-roads-keeps-its-compiled-statement/spec.md), the section "What the code does today" carries no READ or EXECUTED mark. "Not checked" names psycopg, and it holds there too (EXECUTED: one statement of five has no key). One more case has no key: a caller with no grant, whose `ls` answers no row, sends one statement with no key on each call, on Postgres and on SQLite. Fix text: mark the four bullets READ, drop psycopg from "Not checked", and add "The `ls` of a caller with no grant at all, which answers no row, also sends one statement with no key, on both engines."

## Lenses

### Contract

- EXECUTED: the script fails with exit 1 and no URL for a service that does not exist and for one that runs no container, and an assignment under `bash -e`, as the workflow writes it, stops the step. No fallback to the published port exists. `actionlint` answers 0 on `test-dialects.yml`; `bash -n` is clean and the script is executable.
- EXECUTED: the listing claim of the first draft. Twenty calls a caller after three to warm, on asyncpg and psycopg: the system and a caller whose grant covers the directory found every statement compiled; a caller whose grant lies beneath it sent five statements a call, one of them with no key every time. Client processor time was 2.2 ms against 20.3 ms on asyncpg, inside the draft's ranges. On SQLite the same listing sent seven, all found.
- READ: the draft's `VALUES` count, 17 places in 14 modules, is right, as are its cited lines and the words of SQLAlchemy 2.0.52 ("simply not cacheable right now"). READ: the second draft's cited lines and the four whole copies in `with_added` are right. Both drafts are impersonal, hold one line per paragraph, ask no open question and leave the choice open.
- Decision 22, EXECUTED: a `glob` made to wait for the kernel store's writer hangs both tests past their deadline, in the old form and the new, so what they hold is what they held.
- Clean: the docstrings of `server_schemas.py`, the collector's docstring, `docker/README.md` and the `db_test` skill. Not reached: the study's own figures were not measured again.

### Scale

- The shared store is bounded. EXECUTED: 12,000 entries leave 6,012; SQLAlchemy's `LRUCache` drops down to its capacity of 6,000 when it passes half as much again. A Postgres slice of 94 tests left 653 entries and 8 sets of facts. EXECUTED: a kept statement holds its dialect and its tables, and not its engine or its pool, on asyncpg as well as SQLite. The sets of facts are not bounded, and grow by one for each dialect a test alters.
- Batches, EXECUTED: the old and the new seeding of all five worlds were run into two stores each and every table compared; a second run of the old seeding showed no difference by the same comparison. The files, bodies, file versions, version rows, grants and index rows are equal. What differs: a directory's version is 1 and not one for each write beneath it (`/many` was 2,000), files share one creation time, the entry ids of the shell's world follow another order, and the 2,000 files of the list test keep no counted words, as a batch of that size does in the product. READ and by search: no test over these worlds asserts on any of the four.
- Clean: the replay sends one script a family and grows with nothing a test passes.

### Tests

- The three faults the build names, replayed on Postgres 19: a schema never dropped fails 2 of 4 in `test_server_schemas.py`; a shape not compared fails 7 of 19 in `test_replayed_tables.py`; a table told by its name fails 4 of 16 in `test_shared_statements.py`.
- Lever d, 5 faults of this review, 0 slipped: a name free inside its own test, a drop that empties the tables and keeps the schema, a name kept before its drop landed, tables truncated and not dropped, a drop rolled back.
- Lever e, 9 faults in the module: 6 red, among them a lost statement, a lost `ALTER`, a lost `DO` block and a replay for a role that does not own the schema; that last one is red only when `test_store.py` runs whole, since its first making alone sends SQLAlchemy's own statements. 3 slipped, one of them named in L2 and two with no effect. Of 14 changes to a family, 8 slipped (L1).
- Lever f, 8 faults: 4 red, 4 slipped (L2). A product fault, a cache key given to the signature test so that each pattern keeps a statement, turns `test_ten_patterns_take_no_more_of_the_statement_cache_than_one` red on SQLite and Postgres.
- Lever c, 4 leaks planted in `src/`, 0 slipped: an abandoned connection left open, a failed reconnect pinned, a table family pinned by its alias, an abandoned writer pinned. The three files that hold those tests also passed in CI on 3.14 and 3.15, whose collectors were not run here, since neither interpreter is installed.
- `233cf7bf8`, EXECUTED on SQLite 3.55 and 3.45.1. The patched test and the new one pass clean, 6 of 6 on each, and three more times on 3.55 with two workers. Both fail 6 of 6 when the live side is always true. A fault of this review, a live side that no index answers, fails `ls` and `glob` of both tests on both versions. `live_generation` changed alone slips on SQLite in every form, and it slips in the old test as well: only the Postgres road uses it.
- The cause given for the red run holds. EXECUTED: the same test failed twice on 2026-12-19 on another branch, `perf/arch-3-path-ordered-search`, by the same 205 steps (387 to 592), before any lever existed; and 80 countings with levers e and f and 80 without them gave the same two costs and the same spread, none over 10.
- Not reached: no whole Postgres leg was run here, since CI ran all six twice.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; allowlist unchanged.

- Each lever is one plugin with one owner, and `server_schemas.OWNERS` is the one fact two of them share: the replay reads who made a schema and nothing else. No logic is held twice. Clean.

### Adversarial

- Order, EXECUTED: `tests/storage` and `tests/base` ran whole in reverse order with two workers, 7,408 passed and 13 skipped, the count the spec gives for the usual order. Five files of the Postgres legs ran on both drivers in one process in the usual order, in reverse and shuffled: 168 passed each time. No result depended on order. No plugin was installed; the order came from a scratch hook.
- Lever d, EXECUTED: nothing of a schema's grants, default privileges or comment reaches the next user of the name. A statement prepared on a connection left open does read the next user's tables, and a storage left open writes into them. The suite closes that road: `_dispose_test_local_storages` closes every storage a test made before the name is free again. A kept connection ended by the server costs the next test one error, is then made again, and the name whose drop failed is not given back. No test ends that connection. Withdrawing `CONNECT` from `PUBLIC` does not touch it. No schema was left behind by a clean run: 20 stood before and after one, all from this review's own faults and runs cut short. Two workers never share a name, since each process makes its own.
- Lever e, EXECUTED: with the product's serialization point removed, two first touches at once still fail `test_two_stores_touch_one_place_first_together` on both drivers. READ: a replay raises the driver's own error and not SQLAlchemy's, which can turn a test red and not green.
- Lever f, EXECUTED on three drivers: values, `IN` lists of two lengths and literal binds are each engine's own after a statement is found; a changed budget compiles again; two schemas behind one translate map each read their own row. asyncpg, psycopg and SQLite in one process share nothing with each other.
- Not reached: two servers in one run, and a free-threaded interpreter.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder, and kept brief. The blocks of `ATTACK-CLASSES.md` were not opened for this diff, which touches no product code; the traces below cover access control and data isolation.

- The boundary is the one between two tests, where the lower-trust side is a caller of one mount and the sink is another test's rows, grants or statements. No boundary of the product changes, since no product code does.
- Rejected: a rights or visibility test that passes on another test's state. Grants live in tables that are dropped with the schema, and `test_a_name_used_again_shows_nothing_of_the_test_before` holds that for a named caller. A shared statement carries no caller: the values are bound for each call (EXECUTED). A statement that wrongly left a caller's rights out of its key would be shared more widely now than before, so the sharing shows such a fault more often and hides it no more (INFERRED).
- Rejected: a credential in a log. The URL written to `GITHUB_ENV` holds the test server's fixed password, and the log masks it (EXECUTED).

## Standards checks

- Tests first: one red was reproduced for each lever, as listed under Tests.
- The constitution: no article touched, since no product code changed.
- The production posture: not engaged; no statement of the product changed.
- The patterns standard: comments hold two lines at most, imports are at the top, and no comment cites a spec.
- Tooling, EXECUTED: `ruff check` and `ruff format --check` are clean over `src/` and `tests/`; `ty check` prints four warnings and no error, all in files this range does not touch; `tests/lint` passes, 61 tests at `90ad375aa`.

## CI

Read on 2026-12-26 for `233cf7bf8`: every job that ran is green and `extension-kept` is skipped, as on every pull request. The push took 23.3 minutes from creation to the last check.

| Job | First run, `90ad375aa` | Second run, `233cf7bf8` |
|---|---|---|
| `test (3.11)`, step `Tests` | 876 s | 1,068 s |
| `test (3.12)` | 849 s | 1,010 s |
| `test (3.13)`, with coverage | 1,215 s | 1,328 s |
| `test (3.14)` | 1,378 s, one failure | 881 s |
| `test (3.15)` | 1,302 s | 1,064 s |
| `conformance`, Postgres 15 | 688 s | 870 s |
| `conformance`, Postgres 16 | 941 s | 749 s |
| `conformance`, Postgres 17 | 601 s | 593 s |
| `conformance`, Postgres 18 | 752 s | 718 s |
| `conformance`, Postgres 19 | 752 s | 545 s |
| `conformance`, Postgres 19, psycopg | 322 s | 357 s |

- The one failure of the first run was `test_a_listing_beside_a_hidden_directory_reads_none_of_its_deleted_rows[glob-sqlite]`, `assert (614 - 409) < 200`, which `233cf7bf8` answers.
- The figures are single readings on shared runners; one leg moves by a third between two runs of the same tests, so they show the direction and not the size of the saving.

## Disposition

Answered on 2026-12-26, in the commit that carries this file. No finding is left open.

- L1, fixed in part and named for the rest. Six of the eight in-place edits are now seen: an index's `unique` and its options, a check constraint's text, a server default's value, a scale and a collation; a precision is seen too. Each of the six has a test that was red before the change. What the shape reads of the mount's family grew from 2,469 parts to 3,819 and from 0.17 ms to 0.42 ms, where a making costs about 41 ms. A table's prefixes and what a DDL listener itself holds are not seen. The docstring names both sides, and the standard's bullet on the kept text gives the limit.
- L2, fixed. `test_keys_that_differ_in_one_part_keep_two_statements` holds elements 1 to 4 of the key, a fact whose name begins with `_` joins the parametrised facts, and another server default joins the changes. The three key slices, the skipped `_` attributes and the lost server default each turn one or two tests red.
- L3, fixed with the assertion of the fix text. With the product's request for a pass removed, all three cases are red.
- L4, fixed with the sentence of the fix text.
- L5, fixed. The spec tells `test_reply.py`'s 40 calls and `233cf7bf8` with its cause, and answers the predictions from CI's two runs.
- L6, fixed. The section has three bullets and not four, and each is marked READ; psycopg has left "Not checked", and the caller with no grant is added.

## Verdict

Lands: no High or Medium stands, no result depended on test order, no isolation or rights test was found passing on another test's state, and CI is green on `233cf7bf8`.
