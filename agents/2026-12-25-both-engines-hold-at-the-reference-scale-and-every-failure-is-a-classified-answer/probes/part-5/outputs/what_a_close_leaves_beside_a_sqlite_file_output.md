# Output of `what_a_close_leaves_beside_a_sqlite_file.py`

Run on 2026-12-25 against the tree at `0b0dbfda`, on a file system in memory and a loaded machine. An earlier run of the second line gave 4 of 600, and an earlier run of the fourth gave none of 400 with 358 pairs met.

```
two plain connections one after another: {('.db',): 600}
two plain connections at one moment: {('.db',): 594, ('.db', '.db-shm', '.db-wal'): 6}
fs.close() today, 60 runs, (files, connections open): {(('.db',), 0): 60}
the same, with two driver closes let go at one moment, 200 runs: {(('.db',), 0): 200} pairs met: 184
fs.close() with the disposals in turn, 60 runs: {(('.db',), 0): 60} pairs met: 0
```
