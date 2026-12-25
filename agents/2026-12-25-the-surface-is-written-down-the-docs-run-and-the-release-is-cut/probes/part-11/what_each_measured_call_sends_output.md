# Output of `what_each_measured_call_sends.py`

Run on 2026-12-25 at `0b0dbfda`, on SQLite and on Postgres 16.16 with pgvector 0.8.0, exit status 0. One batch is 2,000 files of about 4.6 KB. The first line of the raw output, a warning of uv about an environment variable, is left out.

```
== sqlite
bytes 9244286
one batch True 2000 22 statements {'INSERT': 12, 'SELECT': 9, 'UPDATE': 1}, 13 control, 0 COPY
rebuild True 221 statements {'ANALYZE': 24, 'DELETE': 24, 'INSERT': 23, 'SELECT': 106, 'UPDATE': 44}, 169 control, 0 COPY
first read True 4 statements {'ANALYZE': 1, 'SELECT': 3}, 2 control, 0 COPY
first grep True 10 10 statements {'SELECT': 10}, 3 control, 0 COPY
first write, new True 18 statements {'ANALYZE': 1, 'INSERT': 7, 'SELECT': 9, 'UPDATE': 1}, 6 control, 0 COPY
first write, replaced True 17 statements {'ANALYZE': 2, 'DELETE': 1, 'INSERT': 4, 'SELECT': 8, 'UPDATE': 2}, 8 control, 0 COPY
second read True 4 statements {'ANALYZE': 1, 'SELECT': 3}, 3 control, 0 COPY
second grep True 10 10 statements {'SELECT': 9, 'WITH': 1}, 1 control, 0 COPY
second write, new True 16 statements {'INSERT': 7, 'SELECT': 8, 'UPDATE': 1}, 6 control, 0 COPY
second write, replaced True 13 statements {'DELETE': 1, 'INSERT': 4, 'SELECT': 6, 'UPDATE': 2}, 7 control, 0 COPY
third read True 2 statements {'SELECT': 2}, 1 control, 0 COPY
third grep True 10 12 statements {'ANALYZE': 1, 'SELECT': 10, 'WITH': 1}, 2 control, 0 COPY
third write, new True 16 statements {'INSERT': 7, 'SELECT': 8, 'UPDATE': 1}, 7 control, 0 COPY
third write, replaced True 19 statements {'ANALYZE': 2, 'DELETE': 1, 'INSERT': 4, 'SELECT': 10, 'UPDATE': 2}, 9 control, 0 COPY
search True 3
line 0 ['1']
no grant False ['vfs.not_found']
document True [] []
restore True True []
reopened hello


== postgres 16
bytes 9244286
one batch True 2000 16 statements {'INSERT': 6, 'SELECT': 9, 'UPDATE': 1}, 8 control, 6 COPY
rebuild True 144 statements {'DELETE': 24, 'INSERT': 2, 'SELECT': 74, 'UPDATE': 44}, 0 control, 17 COPY
first read True 3 statements {'SELECT': 3}, 0 control, 0 COPY
first grep True 10 9 statements {'SELECT': 9}, 0 control, 0 COPY
first write, new True 11 statements {'INSERT': 2, 'SELECT': 8, 'UPDATE': 1}, 2 control, 5 COPY
first write, replaced True 10 statements {'DELETE': 1, 'INSERT': 1, 'SELECT': 6, 'UPDATE': 2}, 0 control, 3 COPY
second read True 3 statements {'SELECT': 3}, 0 control, 0 COPY
second grep True 10 10 statements {'SELECT': 9, 'WITH': 1}, 0 control, 0 COPY
second write, new True 11 statements {'INSERT': 2, 'SELECT': 8, 'UPDATE': 1}, 2 control, 5 COPY
second write, replaced True 10 statements {'DELETE': 1, 'INSERT': 1, 'SELECT': 6, 'UPDATE': 2}, 0 control, 3 COPY
third read True 3 statements {'SELECT': 3}, 0 control, 0 COPY
third grep True 10 10 statements {'SELECT': 9, 'WITH': 1}, 0 control, 0 COPY
third write, new True 11 statements {'INSERT': 2, 'SELECT': 8, 'UPDATE': 1}, 2 control, 5 COPY
third write, replaced True 10 statements {'DELETE': 1, 'INSERT': 1, 'SELECT': 6, 'UPDATE': 2}, 0 control, 3 COPY
search True 3
line 0 ['1']
no grant False ['vfs.not_found']
document True [] []
restore True True []
reopened hello

exit 0
```
