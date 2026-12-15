Output of `probes/part_9_a_page_held_to_its_tables_and_its_queries.py` over `probes/part_9_stand_in_page.md`, run on 2026-12-12 at `dev` `e1a5c77f`, Python 3.13.18, SQLite as the interpreter ships it and PostgreSQL 16.16 on the same machine.

## The page's tables against the live tables

- The page as written: 0 disagreements over 11 columns and 5 indexes.
- When a column's row is taken off the page: probe_calls.elapsed_ns: in the table and not on the page
- When a column is renamed on the page: probe_calls.verb: in the table and not on the page; probe_calls.op: on the page and not in the table
- When a type is changed on the page: probe_calls.elapsed_ns: the page says 'integer', the table is 'big integer'
- When a null rule is changed on the page: probe_calls.path: the page says null 'no', the table is 'yes'
- When a key is dropped from the page: probe_call_subjects.principal_id: the page says 'text', the table is 'text, key'
- When an index's columns are changed on the page: probe_calls: the page does not list ix_probe_calls_actor on ['actor', 'started_at']
- When a description is left empty: probe_calls.clipped: the page says nothing of what it holds
- When a column is added to the table: probe_calls.job_id: in the table and not on the page

## The page's queries on SQLite

- The page as written: 0 failures of 5 fences, 12 ms with the run.
- When a shown row is changed: Every call one actor made: on SQLite the rows are not the rows the page shows
- When a query names a column that is gone: Every call one actor made: did not run on SQLite: OperationalError
- When a query's order is reversed: Every call one actor made: on SQLite the rows are not the rows the page shows
- With no check and no reason named: Whether a window is complete: shows no result and no check is named for it; The slowest verbs, by percentile: marked as not run, and no reason is given for it

## The page's queries on Postgres

- The page as written: 0 failures of 5 fences, 13 ms with the run.
- When a shown row is changed: Every call one actor made: on Postgres the rows are not the rows the page shows
- When a query names a column that is gone: Every call one actor made: did not run on Postgres: ProgrammingError
- When a query's order is reversed: Every call one actor made: on Postgres the rows are not the rows the page shows
- With no check and no reason named: Whether a window is complete: shows no result and no check is named for it; The slowest verbs, by percentile: marked as not run, and no reason is given for it
