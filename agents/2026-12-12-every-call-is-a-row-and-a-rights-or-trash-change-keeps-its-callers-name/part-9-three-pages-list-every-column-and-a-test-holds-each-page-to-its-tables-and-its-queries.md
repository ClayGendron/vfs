# Three pages list every column, and a test holds each page to its tables and its queries

A draft, written on 2026-12-12. It holds no open choice: three were asked and ruled that day, and every other is decided below with its reason. It is not reviewed by a second reader, and nothing is built. It was checked against `dev` at `e1a5c77f`. It is part 9 of [the plan for spec 2](plan.md), and the last. It is written out from decision 20 of [the action log's spec](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md) and decision 12 of [the rights history's spec](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md).

## The outcome wanted

Parts 3 to 8 make nine tables that an operator reads with SQL and with nothing else. This part says where they are written down and what keeps the writing true.

- Three reference pages: the call log, the rights history and the trash history. Each lists every column of its tables.
- A test fails when a page and a table disagree: a column missing, extra, out of order, or with another type, key or null rule.
- Every query on a page is run by a test, on SQLite and on each server engine.
- A query whose answer can be exact is followed on the page by its rows, and the test compares them.

The key idea, said twice. **A page is written by hand and held by a test.** Nothing on a page is generated. A change to a table that the page does not follow turns a test red, and so does a query that stops giving the answer the page shows.

## Builds on

- **Parts 3 to 8.** Each writes its own section of its page as it lands, under ruling 4 of the plan. Each part's "What the docs must say" lists what its section holds.
- **The published documentation.** Pages live under `documentation/`, the docs app builds them, and `documentation/navigation.json` lists every page once (`docs-app/tests/build.test.ts:80-82`, `:262`).
- **The rules for a page.** A page is prose; a table is for things with the same parts (`documentation/maintainers/how-we-document.md:5-9`).
- **A page already held by a test.** `tests/shell/test_page_counts.py` fails when `documentation/reference/shell.md` states a count the corpus does not have (`scripts/shell_page_counts.py:1-11`).
- **The width of a code line.** No line of a fenced block on a page is wider than 64 characters, except in a `text` block (`tests/scripts/test_docs_site.py:39-44`, `:70`).

## Terms

- **Page.** One of the three reference pages of decision 1.
- **Column table.** The Markdown table on a page that lists the columns of one database table.
- **Fence.** A fenced block of a page, with its language: `sql`, `text` or `python`.
- **The run.** One short scripted use of a file system, whose rows every example on the three pages reads.
- **Shown result.** A `text` fence that follows a `sql` fence and holds the rows the query returns over the run.

## What the code does today

Read at `dev` `e1a5c77f`.

- **No page lists a table's columns.** `documentation/reference/` holds six children, none about a stored table.
- **One `sql` fence is published, and no test runs it** (`documentation/how-to/take-vfs-to-production.md:65-68`).
- **No test runs any fence under `documentation/`.** The gate runs the `python` fences of `README.md` and of the retired `docs/` tree only (`conftest.py:39-45`; `scripts/ci.sh:79-80`). [An earlier spec](../2026-11-25-binary-bodies-are-documented-on-the-docs-site/spec.md) records this, and [another](../2026-12-04-the-first-tutorial-shows-what-a-notebook-prints/spec.md) joins the tutorials to that runner.
- **The docs build cannot read a table.** The export reads the package's source with Griffe and never imports it (`scripts/docs_export.py:1-7`), and a table's columns exist only once the package is imported.
- **A mount's times cannot be pinned.** The database storage reads `datetime.now(UTC)` in 19 places. The kernel store's times come from one `clock`, which a test replaces (`src/vfs/kernel_store/store.py:48-50`, `:166`).

## The problem

1. **Each of parts 3 to 8 promises "the reference page"**, and no part says how many pages, where, or in what shape.
2. **A promise of columns is only as good as the page.** From the first release no column is renamed or removed (part 4, decision 10). A page that drifts from the table breaks the promise silently.
3. **A query on a page is code nobody runs.** The two engines differ in how they cut a time to a day, compare an id and count a percentile. A query written for one fails on the other.
4. **A query that runs can still answer wrongly.** Running is not enough to hold a replay of the rights or a count of lost calls.

## Decisions

### 1. Three pages in one group of the Reference tab

Ruled on 2026-12-12. Each record has its own page:

| Page | File | Tables |
|---|---|---|
| Call Log | `documentation/reference/call-log.md` | `vfs_calls`, `vfs_call_subjects`, `vfs_call_writers`, `vfs_call_losses` |
| Rights History | `documentation/reference/rights-history.md` | `vfs_rights_history`, `vfs_rights_history_subjects` |
| Trash History | `documentation/reference/trash-history.md` | `vfs_trash_history`, `vfs_trash_history_entries`, `vfs_trash_history_subjects` |

`documentation/navigation.json` gains one group in the Reference tab, titled "Records Read with SQL", after "Planned API", with the three pages in the order above. `documentation/reference/` then holds nine children, under its limit of sixteen.

Reason: each record needs an opening of its own that says who can read it and what it keeps, before any column (part 3, part 4 and part 7 each require one). A reader who wants to know who deleted a file does not scroll past the call log.

The part that lands first makes its page. Part 3 makes the rights history's, part 4 the trash history's, and part 5 the call log's, to which parts 6, 7 and 8 add. Each writes in the shape of decisions 2 to 6, so this spec is read before part 3 is built.

### 2. One order for every page

1. **The opening.** In prose: what the record is, what it keeps that a reader might not expect, and who can read it. The call log's opening is part 7's, in its order. Nothing is listed before it.
2. **The run.** Three to five sentences that tell the run of decision 5 as far as this page's examples need it.
3. **One section for each table**, headed by the table's name in code type: what one row is, then the column table.
4. **Indexes.** One table for all of the page's tables.
5. **How values are stored.** What each type word of decision 3 is on each engine, and how an id is written and compared.
6. **Queries.** One third-level heading for each, unique on the page.
7. **What the record does not say.** For the call log: the rows it can lose and the two cases that read complete (part 6), and the three reasons an id has no row (part 8).
8. **How long rows are kept, and how they are removed.**
9. **The promise.** Until the first release a column may change, and a store or a mount of another format is refused whole. From the first release no column is renamed, removed or changed in meaning, and columns may be added.

A page stays prose outside its tables and its fences.

### 3. A column table has four cells, and six words for a type

Ruled on 2026-12-12: the column tables are written by hand, and a test compares them with the tables of the code.

A column table has one row for each column, in the table's own order:

| Cell | Holds |
|---|---|
| Column | The column's name, in code type. |
| Type | One of six words, and ", key" for a column of the primary key. |
| Null | "yes" or "no". |
| What it holds | Prose. It may not be empty. |

The six words, and what the test maps to each:

| Word | The column's type in the code | On Postgres | On SQLite |
|---|---|---|---|
| id | `ULIDKey` | `uuid` | a blob of 16 bytes |
| text | `String`, `BytewiseString`, `Text` | text | text |
| integer | `Integer` | `integer` | integer |
| big integer | `BigInteger` | `bigint` | integer |
| time | `DateTime(timezone=True)` | `timestamp with time zone` | text, in UTC |
| boolean | `Boolean` | `boolean` | 0 or 1 |

A column of any other type fails the test until the page has a word for it. A column that holds JSON is `text`, and its description says so. A column's length is not on the page and is not compared.

Reason for by hand: the docs build cannot read a table, so a generated list would be text that a script writes into a page, and a column's meaning would be written in the table's definition and not where its reader is. Reason for words and not SQL types: one page serves both engines, and the reader's question is how to compare a value, which decision 2's fifth section answers once.

### 4. What the test compares

For each page, against the live tables (`src/vfs/models/rows.py`, `src/vfs/models/kernel_rows.py:54`):

- Every table of decision 1 has a column table on its page, under a heading that is its name.
- Every column of the table is on the page, and every row of the page is a column, in the same order.
- Each row's type word, its key and its null rule are the column's.
- No description is empty.
- The page's index table lists each table's key by its columns, and each index by name and columns, and nothing else.
- Every table of a mount whose name begins `vfs_rights_history` or `vfs_trash_history`, and every table of the kernel whose name begins `vfs_call`, is on exactly one page. A tenth table is therefore a red test until a page holds it.

A working model was run over a stand-in page. It found no disagreement in 11 columns and 5 indexes as written, and named each of eight changes made one at a time: a row taken off the page, a column renamed, a type changed, a null rule changed, a key dropped, an index's columns changed, a description emptied, and a column added to the table.

What the test cannot hold: that a description is true. A column whose meaning changes under the same name and type is caught by review, and by a shown result where a query reads it.

### 5. One run feeds every example

The examples of the three pages read one run: a short scripted use of one file system, kept once in `tests/support/records_run.py`. Each page tells in its own words the part of it that page reads.

- **Its root is a database**, so the kernel's tables and the root mount's tables are in one place and a query may join them.
- **It is small.** Three people, one agent that acts for one of them, and one group; a handful of files under `/reports` and `/drafts`.
- **It makes every kind of row the pages describe.** Reads, searches, a write of several files in one call, a shell line with two verbs, and a refusal. A grant, a revoke, a posture change and a membership change. A delete, a restore, a destroy and a file the retention pass expires. One record of a call dropped at a seam, as part 6's tests drop one, so the query for a complete window has a loss to name.
- **The kernel store's clock is pinned**, so a call's `started_at` and its day are exact. A mount's times are not pinned.
- **It is made once for each engine in a test session**, and each fence runs inside a savepoint that is rolled back.

Names on the pages are the run's: a query filters on `'alice@example.com'` and `'/reports/q3.md'` as written, so a reader reads the query whole and the test runs it as written.

### 6. A query is a `sql` fence, and the test runs every one

- **Its place.** Under a third-level heading of the Queries section. A fence under a heading takes its name from that heading.
- **Its width.** No line is wider than 64 characters, by the test that already holds every page.
- **Its tables.** Named without a schema. The page says that on Postgres the tables are in the schema of the root, for the call log, or of the mount, and that a query sets `search_path` or names the schema. The test sets `search_path`.
- **Its values.** A name or a path is written into the query, from the run. A value that the run cannot fix, an id or a time, is a parameter that begins with a colon, as `:since` and `:call_id`. The page says once that such a name is a value to supply. The test gives each parameter its value from the run; a parameter the run does not give fails the test.
- **One engine only.** A fence whose first line is `-- Postgres` or `-- SQLite` runs on that engine alone. Two such fences under one heading are the same query for each engine, and one shown result follows both. A fence for one engine with no twin is named in the test with its reason.
- **Its result, where it can be exact.** Ruled on 2026-12-12. A query whose result holds no id and no time of a mount is followed by a `text` fence with its rows over the run, and the test compares them exactly on every engine. The format is one the test's own function writes: the column names, a rule, and a line for each row, cells padded to the widest and joined by ` | `, with `NULL`, `true` and `false` written so.
- **Its result, where it cannot.** A query with no shown result is named in the test, by its heading, with a check of the rows it returns. A `sql` fence that has neither fails the test, and so does a check whose heading no fence has.
- **A statement that changes rows.** The `UPDATE` that ends a writer and the four `DELETE` statements run inside the savepoint, each with a check of the rows it changed.
- **Not run.** A fence that cannot run in the test, as a `GRANT` to a role, follows the marker `<!-- skip: next -->`, the marker the gate's runner already reads (`conftest.py:13-14`). The test names each one with its reason, and an unnamed one fails.

The model ran the stand-in page's five fences on SQLite and on Postgres with no failure, 17 ms and 13 ms with its run. It named a shown row that was changed, a query that named a column that is gone, a query whose order was reversed, a fence with no result and no check, and a fence marked as not run with no reason.

### 7. The queries each page holds

Each of parts 3 to 8 names its queries. This list fixes the headings, and says which show a result.

**Call Log.**

| Query | Result |
|---|---|
| Every call one actor made | shown |
| Every call made for one principal | shown |
| Calls for each actor on each day | shown; one fence for each engine |
| Refusals, by kind | shown |
| The slowest verbs, by mean and by longest | checked: a duration is measured, not fixed |
| The slowest verbs, by percentile | checked; Postgres only, since SQLite has no percentile function |
| Every call of one shell line | shown |
| The files one call wrote | shown |
| Who wrote each version of a file | shown |
| Changes whose call has no row | shown |
| Whether a window is complete | checked: it returns a writer's id |
| Ending a writer known to be gone | checked |
| Removing rows by hand | checked; four statements, in part 8's order |

**Rights History**, part 3's five: every change to one principal; every change made for one principal; the rights in force at a past revision; who granted a grant that stands today; the grants in force when a file version was written. Each shows its result, with the change's time left out of the select list.

**Trash History**, part 4's five: who deleted the file at a path; everything that happened to one file; every trash change one actor made; every trash change made for one principal; the files of one change. Each shows its result, likewise.

That is 23 headings. A query that joins the call log to a mount's table says that the root's database and the mount's must be the same one, and that otherwise it is two queries.

### 8. An id is converted in Python, and the page says how

An id is stored in 16 bytes and printed by vfs as 26 characters. No short SQL expression turns one into the other on SQLite. So the fifth section of each page gives:

- How each engine shows an id: Postgres as a `uuid`, SQLite through `hex(call_id)`. The 32 hexadecimal digits are the same on both.
- One `python` fence that turns the printed 26 characters into those digits and back, with the `ulid` package vfs already depends on, and the literal each engine takes: `'…'::uuid` and `x'…'`.
- That the first twelve digits are the millisecond the call began, so ids sort by start.

This is how part 5's promise of "the expression that turns a printed call id into the stored value on each engine" is kept. The test runs every `python` fence of the three pages, in one namespace a page, and a fence that raises fails it.

### 9. Where the test lives, and when it runs

- **`tests/documentation/test_record_pages.py`, new.** The comparisons of decision 4 and the runner of decision 6, one test for each page and each kind of check, and the two lists that name a check or a reason by heading.
- **`tests/support/pages.py`, new.** Reading a page: its fences with their headings, its tables, and the function that writes a result as a page shows it.
- **`tests/support/records_run.py`, new.** The run of decision 5, and the values its parameters take.
- **It runs in the suite, on SQLite, and on each server engine's leg** (`tests/conftest.py` deselects a leg whose URL is unset). It is not marked `slow`.
- **It counts and compares; it reads no clock.**

Reason for `tests/` and not the gate's fence runner: that runner is SQLite alone and runs outside the engine legs, and these queries are promised on both engines.

### 10. What else the docs gain

- **Three glossary terms**: call log, rights history, trash history, each in `glossary.md` and `glossary.json` with no type, as the rules ask of a word with a specific meaning in vfs (`how-we-document.md:15-24`).
- **The production guide** links to the three pages from its steps on `destroy` and on the records.
- **`scripts/docs.sh check`** passes with the three pages in the navigation.

## Cost

| What | Multiplier | Cost |
|---|---|---|
| The comparison of pages and tables | per test run | No statement. It reads three files and the table definitions. |
| The run and the queries | per engine, per test run | One file system, a few dozen calls, and 23 queries. The model's five queries took 13 to 17 ms with its run of direct inserts; the real run goes through the file system and was not timed. |
| A change to a table | per change | One row of a page edited, or the test is red. |
| At the reference deployment | none | Nothing here runs in a deployment. |

## Left as it is

- **Parts 3 to 8's words.** What each page must say is theirs. This part fixes the order and the form.
- **The gate's fence runner.** It keeps its patterns; the three pages are not added to it.
- **The docs export.** It exports no table.

## Tests

In `tests/documentation/test_record_pages.py`, for each of the three pages:

- `::test_every_table_of_the_page_has_its_columns_in_order`.
- `::test_every_columns_type_key_and_null_rule_are_the_tables`.
- `::test_no_column_is_left_undescribed`.
- `::test_the_pages_indexes_are_the_tables`.
- `::test_every_sql_fence_runs_and_answers_as_shown_or_as_checked`, on SQLite and on each server engine.
- `::test_every_python_fence_runs`.

And once:

- `::test_every_table_of_the_three_records_is_on_one_page`.
- `::test_every_check_and_every_reason_names_a_fence_that_exists`.
- `::test_a_fence_for_one_engine_has_its_twin_or_a_reason`.

In `tests/support/` the reader of a page has its own tests in `tests/test_pages_support.py`: a table inside a fence is not read as a table, a heading inside a fence is not read as a heading, and a result is written as decision 6 says, with a null and a boolean among its cells.

## Scope

In: the three pages' names, order and form; the navigation group; the three glossary terms; the test and its two support modules.

Out:

- **Running the other fences of `documentation/`.** The 173 `python` fences and the production guide's `sql` fence stay as they are. [The earlier spec](../2026-12-04-the-first-tutorial-shows-what-a-notebook-prints/spec.md) owns the tutorials' fences.
- **The query of part 2** on `reference/python-api/authority.md`. Part 2 holds it with its own test.
- **A test that freezes the promised columns.** The promise begins at the first release, and until then a format change refuses the store whole. The spec that makes the first release decides how a removal is refused.
- **A table of columns generated from the code.** Ruled out on 2026-12-12.
- **A page for `vfs_versions`.** The call log's page says that a version row carries `call_id` and shows the join; the table's other columns are promised by no spec.

## Earlier decisions this changes

- **The plan's "the reference page"** is three pages (decision 1).
- **The action log's test `test_the_reference_pages_queries_run_on_sqlite`** becomes a test on every engine, and its percentile query, "marked as not run", runs on Postgres (decisions 6 and 7).
- **Part 5's "expression"** for an id is a Python expression and not a SQL one (decision 8).

## Not checked

- No test of the tree was run; nothing under `src/`, `tests/` or `documentation/` was changed.
- The model ran over a stand-in page and stand-in tables with 11 columns, not the nine tables, which are not built.
- Only four of the 23 queries were written and run, in stand-in form: one actor's calls, the calls made for one principal, calls for each actor on each day, and the query for a complete window. The other nineteen are named and not written.
- The replay of the rights as one SQL query that runs on both engines was not written.
- The docs app was not built with a page in this form; that a `text` fence wider than 64 characters and the skip marker render as wanted was read from the tests and not seen.
- Postgres versions other than 16 were not run.

Every figure is in [the probe's output](probes/part_9_output.md), from [the probe](probes/part_9_a_page_held_to_its_tables_and_its_queries.py) over [the stand-in page](probes/part_9_stand_in_page.md).

## One line

Three hand-written pages list every column of the nine tables, and one test fails when a page and a table differ or when a query on a page stops running on either engine or stops giving the rows the page shows.
