# Output of `what_an_upsert_compiled_on_a_worker_writes.py`

Run on 2026-12-25 against the tree at `0b0dbfda`, with Postgres 16.16.

```
## sqlite
  loop      1 rows: written=1 older written=0 in the table as sent=1 calls on the loop's thread=2222
  loop     16 rows: written=16 older written=0 in the table as sent=16 calls on the loop's thread=9020
  loop   1024 rows: written=1024 older written=0 in the table as sent=1024 calls on the loop's thread=505964
  worker    1 rows: written=1 older written=0 in the table as sent=1 calls on the loop's thread=360
  worker   16 rows: written=16 older written=0 in the table as sent=16 calls on the loop's thread=1469
  worker 1024 rows: written=1024 older written=0 in the table as sent=1024 calls on the loop's thread=76061
## asyncpg
  loop      1 rows: written=1 older written=0 in the table as sent=1 calls on the loop's thread=2136
  loop     16 rows: written=16 older written=0 in the table as sent=16 calls on the loop's thread=12367
  loop   1024 rows: written=1024 older written=0 in the table as sent=1024 calls on the loop's thread=713964
  worker    1 rows: written=1 older written=0 in the table as sent=1 calls on the loop's thread=382
  worker   16 rows: written=16 older written=0 in the table as sent=16 calls on the loop's thread=1477
  worker 1024 rows: written=1024 older written=0 in the table as sent=1024 calls on the loop's thread=75061
## psycopg
  loop      1 rows: written=1 older written=0 in the table as sent=1 calls on the loop's thread=2127
  loop     16 rows: written=16 older written=0 in the table as sent=16 calls on the loop's thread=12359
  loop   1024 rows: written=1024 older written=0 in the table as sent=1024 calls on the loop's thread=713927
  worker    1 rows: written=1 older written=0 in the table as sent=1 calls on the loop's thread=448
  worker   16 rows: written=16 older written=0 in the table as sent=16 calls on the loop's thread=1914
  worker 1024 rows: written=1024 older written=0 in the table as sent=1024 calls on the loop's thread=98758
```
