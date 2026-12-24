Run on 2026-12-17 at `a3277be2`, Postgres 16 with pgvector, from the repository root. A second run; the first printed the same answers.

112 manuals, 5 rounds each.

## Two versions writing at once, four file systems

| Run | Round | What the writes answered | Live rows | Versions | Distinct hashes |
|---|---|---|---|---|---|
| both sorted | 0 | {'ok, 112 rows': 4} | 112 | 224 | 112 |
| both sorted | 1 | {'ok, 112 rows': 4} | 112 | 448 | 112 |
| both sorted | 2 | {'ok, 112 rows': 4} | 112 | 560 | 112 |
| both sorted | 3 | {'ok, 112 rows': 4} | 112 | 784 | 112 |
| both sorted | 4 | {'ok, 112 rows': 4} | 112 | 1008 | 112 |
| second pair reversed | 0 | {'ok, 112 rows': 4} | 112 | 1232 | 112 |
| second pair reversed | 1 | {'ok, 112 rows': 4} | 112 | 1456 | 112 |
| second pair reversed | 2 | {'ok, 112 rows': 4} | 112 | 1568 | 112 |
| second pair reversed | 3 | {'ok, 112 rows': 4} | 112 | 1792 | 112 |
| second pair reversed | 4 | {'ok, 112 rows': 4} | 112 | 2016 | 112 |

## Four connections updating one column of the same 112 rows at once

| Statement | Round | Set to | What the updates answered |
|---|---|---|---|
| plain UPDATE, list shuffled | 0 | False | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| plain UPDATE, list shuffled | 0 | True | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| plain UPDATE, list shuffled | 1 | False | {'ok, 0 updated': 3, 'ok, 112 updated': 1} |
| plain UPDATE, list shuffled | 1 | True | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| plain UPDATE, list shuffled | 2 | False | {'ok, 0 updated': 3, 'ok, 112 updated': 1} |
| plain UPDATE, list shuffled | 2 | True | {'ok, 0 updated': 3, 'ok, 112 updated': 1} |
| plain UPDATE, list shuffled | 3 | False | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| plain UPDATE, list shuffled | 3 | True | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| plain UPDATE, list shuffled | 4 | False | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| plain UPDATE, list shuffled | 4 | True | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| UPDATE of ids taken ORDER BY path FOR UPDATE | 0 | False | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| UPDATE of ids taken ORDER BY path FOR UPDATE | 0 | True | {'ok, 0 updated': 3, 'ok, 112 updated': 1} |
| UPDATE of ids taken ORDER BY path FOR UPDATE | 1 | False | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| UPDATE of ids taken ORDER BY path FOR UPDATE | 1 | True | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| UPDATE of ids taken ORDER BY path FOR UPDATE | 2 | False | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| UPDATE of ids taken ORDER BY path FOR UPDATE | 2 | True | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| UPDATE of ids taken ORDER BY path FOR UPDATE | 3 | False | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| UPDATE of ids taken ORDER BY path FOR UPDATE | 3 | True | {'ok, 0 updated': 3, 'ok, 112 updated': 1} |
| UPDATE of ids taken ORDER BY path FOR UPDATE | 4 | False | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
| UPDATE of ids taken ORDER BY path FOR UPDATE | 4 | True | {'ok, 112 updated': 1, 'ok, 0 updated': 3} |
