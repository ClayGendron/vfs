# Cheaper tests halve the Postgres legs and save about a seventh of the Python legs, so shards are still needed for five minutes

Written on 2026-12-25. This study asks where the time of the tests goes, on SQLite and on Postgres, and what makes the tests themselves cheaper. [Study 01](01-the-suite-is-an-hour-of-processor-work-run-by-two-workers-on-one-machine.md) asked how to spread them. EXECUTED means run here, on a shared four-core machine at `cffd8588` with Python 3.13 and Postgres 19. READ means read in a file or in a named CI run. INFERRED means reasoned from the other two. Every figure is EXECUTED unless it says otherwise. The scripts, patches and raw tables are in [spikes/02](../spikes/02/README.md).

## 1. The answer

- **On Postgres, yes: the leg takes about half the time.** One leg fell from 1,403 s to 756 s, and the psycopg leg from 541 s to 277 s. Every test and every assertion was kept.
- **On SQLite, only in part.** The whole suite fell by 18% in one pair of runs and by 11% in another. Its time is spread over 17,504 tests with a median of 0.04 to 0.06 s, and most of it is the statements the tests are there to send.
- **Most of the saving is waste around the tests.** The same 34 tables are compiled again for each test. The same statements are compiled again for each engine. The garbage collector visits a million objects that never change. Files are seeded one write at a time.
- **Cheaper tests alone do not reach five minutes.** A pull request would wait about 26 to 28 minutes, against 31 (INFERRED). Shards remain the way to five, and fewer are needed for Postgres.

## 2. Where the time goes

### By phase

Seconds of all workers added together. The rows are apart and sum to the total. Both recordings are from the first boot of the machine.

| Phase | Whole suite, SQLite, 4 workers | Share | Postgres leg, 1 process | Share |
|---|---|---|---|---|
| Import | 8 | 0.2% | 1 | 0.1% |
| Collection, with bytecode present | 45 | 1.0% | 9 | 0.6% |
| Set-up of fixtures | 481 | 10.2% | 131 | 8.4% |
| The test's own call | 4,107 | 87.3% | 1,366 | 87.8% |
| Teardown | 65 | 1.4% | 49 | 3.1% |
| Sum | 4,707 | | 1,555 | |
| Wall | 1,197 | | 1,577 | |

Four workers for 1,197 s are 4,788 s, so xdist and the end of the run take at most 2%. Most tests make their file system inside the call, so the set-up row does not hold all the cost of making one.

### By what the time is spent on

The buckets of `results/ledger-*.txt` overlap: a first touch holds the making of its tables, and that holds its statements. They do not sum.

| Bucket | SQLite, times | SQLite, s | Postgres, times | Postgres, s |
|---|---|---|---|---|
| Statements sent | 4,548,302 | 2,281 | 519,202 | 769 |
| First touch of a store | 10,378 | 686 | 1,823 | 338 |
| Making the tables, within a first touch | 10,443 | 351 | 1,796 | 228 |
| Compiling statements | 1,272,297 | 376 | 208,761 | 141 |
| Full passes of the garbage collector | 373 | 410 | 103 | 224 |
| All passes of the garbage collector | | 548 | | 287 |
| Opening connections | 17,739 | 126 | 5,837 | 61 |
| Building the tables' model anew | 11,250 | 1 | 1,959 | 41 |
| Dropping schemas | | | 1,753 | 24 |

- On Postgres the server itself used 419 s of processor in the leg's 1,577 s. The client used 1,113 s. **The slow side is the client.**
- One `write` of one file sends 26 statements and takes 16 to 18 ms on SQLite. One `read` sends 8.
- Child processes (the grammar workers, the command line and the programs) took about 230 s inside the tests of the whole suite.
- Coverage cost nothing visible. The whole suite took 1,168 s with it and 1,197 s without it but with the ledger. CI uses `sysmon`, as `pyproject.toml` names it (READ).

### The costliest fixtures

| Whole suite, SQLite | s | Postgres leg | s |
|---|---|---|---|
| `history_fs`, each test | 144 | `plan_store`, once | 74 |
| `fs`, each test | 63 | `storage`, each test | 42 |
| `plan_store`, two builds | 51 | `place`, each test | 10 |
| `session`, each test | 44 | `built_run`, once | 2 |

### The tail

On SQLite the slowest 1% of tests take 1,669 s of 4,653 s. On Postgres they take 433 s of 1,546 s. The thirty longest of each are in `results/tables-sq-base.txt` and `results/tables-pg-base.txt`.

| Test | s | What it spends the time on | Same assertion for less |
|---|---|---|---|
| `test_a_step_with_a_list_is_one_call_of_its_verb`, 7 cases | 238 | 2,000 files seeded by 2,000 writes | Yes: one batch, 19 s (patch 1) |
| `test_the_roots_alone_plan_is_index_served` | 47 to 74 | Pays for building the shared `plan_store` | Not tried |
| `test_a_listing_names_the_children_and_the_roads…`, Postgres, 2 cases | 89 | Building and compiling the listing's statement for each `ls`: 600,000 `Column` objects in one case | Patch 5 took it to 83. The rest is in `src/` |
| `test_ten_thousand_tools_rights_and_page_counts` | 41 to 45 | About 20 s is `add_tool` called 10,000 times, and each copies the catalogue: 1.2 ms at first, 2.9 ms at the end | In `src/`: add many tools at once |
| `test_the_rows_change_no_answer` | 44 to 51 | 600 greps over 3,000 files, twice 300 patterns | No: the number of patterns is the test |
| `test_no_statement_grows_with_the_dirty_set…` | 26 | 17 refreshes and two batches of 10,000 | No: the size is the contract |
| `test_the_check_asks_one_rungs_at_for_every_tool` | 23 | Adding tools one by one | As above, in `src/` |
| `test_a_writer_that_never_landed…`, `test_a_mount_read_returns_while…` | 41 | Waiting for a lock four times 5 s | Yes: 5.6 s (patch 6) |
| `test_each_verbs_answers…`, `…statements_are_unchanged` | 33 | Each case run twice, once for each test | Yes: run once (patch 1) |

## 3. Postgres: what one test's schema costs

A test's schema is 75 statements for 34 tables. Each price is a median in milliseconds (`results/postgres-prices.txt`).

| Way to make or empty the tables | ms | What it would hide |
|---|---|---|
| As today: model built, compiled, 75 statements sent | 151 | |
| **The recorded text in one script** | 27 | Nothing a test sees, but for a test that counts the statements |
| The same with unlogged tables | 34 | Loses the log, gains nothing |
| `CREATE TABLE (LIKE … INCLUDING ALL)` | 27 | Loses every foreign key, so it hides real bugs |
| A database cloned from a template, `WAL_LOG` | 19 | Tests that share one database would no longer do so |
| A database cloned from a template, `FILE_COPY` | 10 | The same |
| `TRUNCATE` of every table | 15 | Keeps the mount's identity and the statistics of the test before |
| `DELETE` from every table, when empty | 1 | The same, and leaves dead rows |

| Way to make or drop the schema itself | ms |
|---|---|
| `CREATE SCHEMA` on an engine of its own, as today | 15 |
| `DROP SCHEMA` on an engine of its own, as today | 35 |
| `DROP SCHEMA` on a kept connection | 13 |
| Twenty schemas in one `DROP` | 19 each |

- **A template is not worth its price.** It would save about 17 ms more a test than the script, which is about 30 s of the leg. Each test would then need a database of its own, and `server_role` and the tests of `CONNECT` rest on one shared database.
- **Rolling back does not fit.** The code under test commits, and opens connections of its own.
- **Dropping later or in groups gains nothing.** The server does the same work for each table.
- **Settings for data that may be lost gain nothing here.** With `fsync`, `synchronous_commit` and `full_page_writes` off, and with 512 MB of shared buffers, a ninth of the leg took 136.3 s against 135.7 s. The data is already in memory (`docker/compose.test.yml`, READ). `TestDurability::test_a_postgres_mount_declares_what_synchronous_commit_says[on-full]` failed, because it reads the setting.
- **The address matters.** CI reaches the server through its published port on `localhost`, as this machine did (READ, `test-dialects.yml:85`). Each round trip then passes docker's user-land proxy: 0.141 ms against 0.071 ms by the container's own address. The leg sends half a million statements.

## 4. The levers, by saving for effort

The slices are every ninth Postgres test, one process, and every twelfth test of the suite, four workers. A slice's noise is about 5% either way: three equal runs on one boot took 195, 207 and 214 s. The savings overlap and must not be added; the last two rows are the sum as measured. The seconds for CI apply the share to a `Tests` step of 1,300 s and a Postgres step of 1,000 s (INFERRED).

| Lever | Measured | Python leg | Postgres leg | Risk | Changes | Effort |
|---|---|---|---|---|---|---|
| **A. The container's own address** | Ninth of the leg, two pairs: 198 to 166 s, 16% | none | 160 s | Low. The job must read the address after the server starts | One step of `test-dialects.yml` | An hour |
| **B. Batched seeds** (patch 1) | 708 tests: 572 to 217 s of worker time; 355 of the suite's 4,653 s, 8% | 100 s | none | Low. A world written in one batch has the same files and versions | Four test files | Written |
| **C. The heap set aside** (patch 2) | Full collector passes: 254 to 65 s of worker time in the suite, 6%. On a ninth of the Postgres leg about 6%, near the noise | 75 s | 60 s | Low. A cycle alive at the end of collection is never freed | 6 lines of `tests/conftest.py` | Written |
| **D. Names and connection kept** (patch 3) | Ninth of the Postgres leg: 8%. The model is no longer built anew for each test | none | 80 s | Low. A drop that fails now shows in a later test | `tests/support/server_schemas.py` | Written |
| **E. Tables replayed** (patch 4) | Slices: 9% of worker time on SQLite, 7% on Postgres. Making the tables: 34 to 4 ms on SQLite, 127 to 33 ms on Postgres | up to 115 s | 70 s | Middle. The key is the tables' shape; a change of the DDL that the shape does not show within one process would replay old text | A new support module, two tests that count statements | Written |
| **F. Statements shared** (patch 5) | Whole suite without it and with it: 751 and 688 s, 8%. On Postgres it was not told from the noise alone | up to 105 s | not told apart | Middle. It sets a private attribute of SQLAlchemy, and it could hide a statement cached under too weak a key | A new support module | Written |
| **G. A named wait** (patch 6) | Two tests: 41 to 5.6 s, under 1% | 10 s | none | None. The shipped bound is 1 s; the suite lifts it to infinity | Two tests | Written |
| **H. Bytecode made before the run** | To the first test with four workers: 60 s cold; 27 s to collect the four quarters at once, then 21 s | 11 s | about 20 s, INFERRED | Low | One step of each workflow | An hour |
| **B to G together, SQLite** | Whole suite: 819 to 669 s, 18%, on one boot. An earlier pair with coverage and without G: 1,168 to 1,042 s, 11% | **140 to 240 s** | | | | |
| **A to G together, Postgres** | Whole leg: 1,403 to 756 s, 46%, on two boots. Ninth of the leg, two pairs on one boot: 198 to 110 s, 45%; without A 131 s, 34% | | **about 450 s** | | | |

The psycopg leg fell from 541 to 277 s with A to G, 49%, on one boot.

- **Every whole run of the final patches was green:** 17,484 passed on SQLite, 1,739 on Postgres and 1,154 on psycopg, the same counts as before. Patches 1 to 5 were run whole under the coverage gate: 48,144 lines, 100%.
- **What the patches change in what a test proves.** The first mount of each process still goes through SQLAlchemy's `create_all`, and so does each mount in a schema that vfs makes itself or that a test's own role opens. Later mounts trust that the same shape gives the same text. Nothing else changes.
- **Study 01 set replayed DDL aside as noise.** It compared the wall time of slices whose two base runs lay 9% apart. Counted by bucket, making the tables is 351 s of the SQLite suite and 228 s of the Postgres leg. Two tests that count statements failed there; here they take SQLAlchemy's own road by a fixture.

### Prior art

READ, in clones refreshed on 2026-12-25, for study alone.

- **Django** (`bb4be85f`, BSD-3) clones one test database for each worker with `CREATE DATABASE … TEMPLATE`, and `--keepdb` keeps it between runs (`django/db/backends/postgresql/creation.py:57`). It then rolls back each test, which does not fit here.
- **pytest-postgresql** (`5f831860`, LGPL and GPL-3) makes each test's database from a template and lets the caller choose the copy strategy (`pytest_postgresql/janitor.py:124`).
- **SQLAlchemy** (`2f22510e`, MIT) gives each xdist worker one database and drops the objects in it between tests (`lib/sqlalchemy/dialects/postgresql/provision.py:42`).
- **Postgres** (`0035d011`, PostgreSQL licence) lists the settings for data that may be lost, a RAM disk first (`doc/src/sgml/perform.sgml`, "Non-Durable Settings"). Its own tests turn `fsync` off (`src/test/perl/PostgreSQL/Test/Cluster.pm:714`) and copy one ready cluster (`INITDB_TEMPLATE`). With the data on a RAM disk the other settings found nothing left to save.

## 5. The predicted steps

All INFERRED: the measured shares applied to CI's own times.

| Step | Now | With every lever |
|---|---|---|
| `Tests` of a Python leg, middle | about 1,300 s | 1,065 to 1,160 s |
| `Tests` of the slowest leg in the third run, on `40492304` | 1,783 s | 1,460 to 1,590 s |
| Postgres step on asyncpg | about 1,000 s | about 540 s |
| Postgres step on psycopg | 469 s | about 240 s |
| A pull request's wait, no shards and no leg moved | 31 min | 26 to 28 min |

The slowest Python leg sets the wait, so the Postgres saving does not show in it until the Python legs are split. It shows then: the Postgres legs need 8 shards of one process each and not 15.

## 6. What was tried and did not help

- Postgres settings for data that may be lost, unlogged tables, `LIKE`, and dropping in groups (section 3).
- A higher threshold for the youngest generation of the collector, 20,000 for 2,000: 129 s against 128 s on SQLite with the other patches, and 145 s against 136 s on Postgres.
- `python -m compileall` over the packages: it saves about 8 s of the cold start and takes 8 s. The rest is pytest's rewriting of the tests' own assertions, which only a collection makes.
- Lowering the wait on the lock itself for the two tests of lever G. The wait was not the lock's: the first `grep` or `ls` starts the writing of the tools' entries, which the product awaits for at most 1 s.

## 7. Found on the way

- **A test that fails by chance today.** `tests/storage/database/test_closing.py::TestACloseBesideACall::test_a_close_cut_short_leaves_the_dispose_to_the_last_session` failed once in 800 runs on the tree as it stands, twelve at a time, once in 800 with the patches, and once in a whole run. It asserts that every connection is closed without awaiting the task that closes them.
- **`add_tool` copies the whole catalogue,** so adding tools one by one is quadratic (`src/vfs/catalogue.py`, `Catalogue.with_added`).
- **`ls` on Postgres builds its statement anew for each call.** In a profile of one listing test, 14 of 71 s went to building the columns of its subqueries, and 19 s to compiling. This is a cost of each production listing too.

## 8. Not checked

- No lever has run in CI. Docker's proxy is INFERRED to be on the road there too, from the same address and the same Compose file.
- Only Python 3.13 was used. Python 3.14 and later may collect garbage in another way, so lever C may save less there.
- Only Postgres 19 was used. The recorded text is that of the version the process speaks to.
- The levers were not tried with four workers on Postgres, nor beside the three conditions of the spec for `-n 4`.
- Wall time moves with the machine: one boot was 1.5 times as fast as another, and the 1,403 and 756 s are from two boots. The slices on one boot give the same share.
- The scheduler of pytest-xdist was not compared with others, and neither was the number of workers. Tests that prove one thing on two engines were not reviewed one by one.
- Lever H was measured on SQLite alone and in no whole run.
- The time of `plan_store` was not broken down.
- Whether a shared statement store has hidden a fault was not tried by a mutation.

## Sources

CI: run of `40492304`, jobs 159888155755, 159888155763, 159888155751, 159888155730 and 159888155681 for Python 3.11 to 3.15, 159888160966 for Postgres 19 and 159888161074 for psycopg. The clones are named under "Prior art".
