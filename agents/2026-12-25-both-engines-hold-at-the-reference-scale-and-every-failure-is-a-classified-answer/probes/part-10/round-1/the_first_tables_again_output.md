# The first tables, measured again with the amended read

The output of [the_first_tables_again.py](the_first_tables_again.py), run on 2026-12-25 at `0b0dbfda`. Work is steps on SQLite, to the nearest 20, and entry rows visited on Postgres 16.16.

| engine | store | rows | work |
|---|---|---|---|
| sqlite | 3,000 files | 11 | 300 |
| sqlite | 100 files and 6,000 deleted at one path | 11 | 300 |
| sqlite | 100 files and 3,000 three folders down | 11 | 300 |
| sqlite | the last, max_depth=1 | 11 | 340 |
| pg | 3,000 files | 11 | 11 |
| pg | 100 files and 6,000 deleted at one path | 11 | 11 |
| pg | 100 files and 3,000 three folders down | 11 | 11 |
| pg | the last, max_depth=1 | 11 | 12 |
| pg | 60 folders, never analyzed, whole | 5 | 5 |
| pg | 60 folders, never analyzed, a page | 5 | 5 |
| pg | 120 folders, never analyzed, whole | 5 | 5 |
| pg | 120 folders, never analyzed, a page | 5 | 5 |
| pg | 240 folders, never analyzed, whole | 5 | 5 |
| pg | 240 folders, never analyzed, a page | 5 | 5 |
