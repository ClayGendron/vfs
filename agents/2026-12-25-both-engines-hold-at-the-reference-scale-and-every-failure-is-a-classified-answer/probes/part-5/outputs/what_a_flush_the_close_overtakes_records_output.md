# Output of `what_a_flush_the_close_overtakes_records.py`

Run on 2026-12-25 against the tree at `0b0dbfda`, with Postgres 16.16. The path and schema names are random.

```
the kernel store at <place> was closed with 3 records written behind that it could not write
sqlite, overtaken=False
   steps:  ['a try begins', 'a commit', 'cut short with 0 rows waiting and 0 in hand']
   writer: {'ended_at': 'None', 'rows_put': '1028', 'rows_written': '1025', 'rows_dropped': '0'}
   losses: []
   reader: [('unknown', None, None)]
the kernel store at <place> was closed with 3 records written behind that it could not write
sqlite, overtaken=True
   steps:  ['a try begins', 'cut short with 3 rows waiting and 1024 in hand', 'a commit']
   writer: {'ended_at': '2026-01-01 00:01:05', 'rows_put': '1028', 'rows_written': '1025', 'rows_dropped': '3'}
   losses: [('close', 3)]
   reader: [('lost', 'close', 3)]
the kernel store at <place> was closed with 3 records written behind that it could not write
asyncpg, overtaken=False
   steps:  ['a try begins', 'a commit', 'cut short with 0 rows waiting and 0 in hand']
   writer: {'ended_at': 'None', 'rows_put': '1028', 'rows_written': '1025', 'rows_dropped': '0'}
   losses: []
   reader: [('unknown', None, None)]
the kernel store at <place> was closed with 3 records written behind that it could not write
asyncpg, overtaken=True
   steps:  ['a try begins', 'cut short with 3 rows waiting and 1024 in hand', 'a commit']
   writer: {'ended_at': '2026-01-01 00:01:05+00:00', 'rows_put': '1028', 'rows_written': '1025', 'rows_dropped': '3'}
   losses: [('close', 3)]
   reader: [('lost', 'close', 3)]
```
