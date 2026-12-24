112 manuals in one batch, sorted by path.

## Postgres, one schema per run

| Run | File systems | What the writes answered | Live rows after | Versions after |
|---|---|---|---|---|
| fresh rows | 2 | {'ok, 112 rows': 2} | 112 | 112 |
| rows present | 2 | {'ok, 112 rows': 2} | 112 | 112 |
| fresh rows | 4 | {'ok, 112 rows': 4} | 112 | 112 |
| rows present | 4 | {'ok, 112 rows': 4} | 112 | 112 |
| fresh rows | 8 | {'ok, 112 rows': 8} | 112 | 112 |
| rows present | 8 | {'ok, 112 rows': 8} | 112 | 112 |

## A SQLite file shared by four file systems

| Run | File systems | What the writes answered | Live rows after | Versions after |
|---|---|---|---|---|
| fresh rows | 4 | {'ok, 112 rows': 4} | 112 | 112 |
| rows present | 4 | {'ok, 112 rows': 4} | 112 | 112 |
