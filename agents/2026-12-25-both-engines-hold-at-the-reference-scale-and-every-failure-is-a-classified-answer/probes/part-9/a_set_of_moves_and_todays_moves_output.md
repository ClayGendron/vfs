# A set of moves and today's moves

Output of `a_set_of_moves_and_todays_moves.py`, run on 2026-12-25 against `0b0dbfda`, Postgres 16.16.

| Engine | files | today | the set form | the same rows |
|---|---|---|---|---|
| SQLite | 200 | 2805 | 10 | True |
| SQLite | 2,000 | | 10 | |
| SQLite | 10,000 | | 11 | |
| SQLite | 10,000, chunks of 1,000 keys | | 85 | |
| Postgres | 200 | 2605 | 9 | True |
| Postgres | 2,000 | | 9 | |
| Postgres | 10,000 | | 11 | |
| Postgres | 10,000, chunks of 1,000 keys | | 83 | |
