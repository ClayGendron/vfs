# Output of `what_an_upsert_sent_one_row_at_a_time_writes.py`

Run on 2026-12-25 against the tree at `0b0dbfda`, with Postgres 16.16.

```
## sqlite
  many    1 rows: statements=1 its characters=679 rows given to it=1 every row as sent=True rows in the table=1 calls on the loop's thread=1996
  many   16 rows: statements=1 its characters=679 rows given to it=16 every row as sent=True rows in the table=16 calls on the loop's thread=1482
  many 1024 rows: statements=1 its characters=679 rows given to it=1024 every row as sent=True rows in the table=1024 calls on the loop's thread=8536
  many 1024 rows: statements=1 its characters=679 rows given to it=1024 every row as sent=True rows in the table=1024 calls on the loop's thread=8536
## asyncpg
  many    1 rows: statements=1 its characters=955 rows given to it=1 every row as sent=True rows in the table=1 calls on the loop's thread=1921
  many   16 rows: statements=1 its characters=955 rows given to it=16 every row as sent=True rows in the table=16 calls on the loop's thread=1794
  many 1024 rows: statements=1 its characters=955 rows given to it=1024 every row as sent=True rows in the table=1024 calls on the loop's thread=7901
  many 1024 rows: statements=1 its characters=955 rows given to it=1024 every row as sent=True rows in the table=1024 calls on the loop's thread=7901
## psycopg
  many    1 rows: statements=1 its characters=1052 rows given to it=1 every row as sent=True rows in the table=1 calls on the loop's thread=1910
  many   16 rows: statements=1 its characters=1052 rows given to it=16 every row as sent=True rows in the table=16 calls on the loop's thread=2136
  many 1024 rows: statements=1 its characters=1052 rows given to it=1024 every row as sent=True rows in the table=1024 calls on the loop's thread=26659
  many 1024 rows: statements=1 its characters=1052 rows given to it=1024 every row as sent=True rows in the table=1024 calls on the loop's thread=26659
## sqlite, a pool of one worker with 20 jobs queued
    write answered while the jobs are held: False
  flush with a hop: queued jobs done when the flush ended=20 of 20, write answered=True
  flush of one-row statements: queued jobs done when the flush ended=0 of 20, write answered=True
```
