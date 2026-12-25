# Eight calls by the system actor on one connection

The output of [the_sixth_call_by_the_system_actor.py](the_sixth_call_by_the_system_actor.py), run on 2026-12-25 at `0b0dbfda`. Postgres is 16.16. The calls run against `dev`.

| statistics | settings sent | verb | statements served generically | statements kept | generic runs | entry rows read by call 1, by call 8 |
|---|---|---|---|---|---|---|
| False | False | tree | 2 | 2 | 6 | 2093, 2093 |
| False | False | ls | 2 | 2 | 6 | 2093, 2093 |
| False | False | stat | 1 | 1 | 3 | 2082, 2082 |
| False | False | read | 1 | 1 | 3 | 2082, 2082 |
| False | False | glob | 1 | 1 | 3 | 40, 40 |
| False | False | grep | 4 | 4 | 12 | 2083, 2083 |
| False | True | tree | 0 | 2 | 0 | 2093, 2093 |
| False | True | ls | 0 | 2 | 0 | 2093, 2093 |
| False | True | stat | 0 | 1 | 0 | 2082, 2082 |
| False | True | read | 0 | 1 | 0 | 2082, 2082 |
| False | True | glob | 0 | 1 | 0 | 40, 40 |
| False | True | grep | 0 | 4 | 0 | 2083, 2083 |
| True | False | tree | 2 | 2 | 6 | 19, 13 |
| True | False | ls | 1 | 2 | 3 | 15, 15 |
| True | False | stat | 1 | 1 | 3 | 4, 4 |
| True | False | read | 1 | 1 | 3 | 5, 4 |
| True | False | glob | 1 | 1 | 3 | 74, 40 |
| True | False | grep | 4 | 4 | 12 | 43, 2083 |
| True | True | tree | 0 | 2 | 0 | 19, 19 |
| True | True | ls | 0 | 2 | 0 | 15, 15 |
| True | True | stat | 0 | 1 | 0 | 4, 4 |
| True | True | read | 0 | 1 | 0 | 5, 5 |
| True | True | glob | 0 | 1 | 0 | 74, 74 |
| True | True | grep | 0 | 4 | 0 | 43, 43 |
