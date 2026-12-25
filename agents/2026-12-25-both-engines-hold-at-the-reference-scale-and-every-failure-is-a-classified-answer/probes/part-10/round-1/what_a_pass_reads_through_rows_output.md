# What an index pass reads through `_rows`

The output of [what_a_pass_reads_through_rows.py](what_a_pass_reads_through_rows.py), run on 2026-12-25 at `0b0dbfda` on SQLite, with no embedder. Each session is one transaction.

| verb | files | read sessions opened through `_rows`, by the label each passes |
|---|---|---|
| rebuild | 10 | {'rebuild': 6} |
| refresh | 5 | {'refresh': 2} |
| rebuild | 400 | {'rebuild': 6} |
| refresh | 200 | {'refresh': 2} |
