# What frees a dropped storage

EXECUTED on 2026-12-25 on the tree at `0b0dbfda`, by [the probe](what_frees_a_dropped_storage.py). SQLite, a named shared-memory database, with automatic garbage collection off.

```text
never_used: used=False mounted=False: storage gone, host alive; before a collection the second writes: True, and lists ['/b.txt']; after a collection: storage gone, host gone
    the second still writes: True
used: used=True mounted=False: storage gone, host alive; before a collection the second writes: True, and lists ['/a.txt', '/b.txt']; after a collection: storage gone, host gone
    the second still writes: True
mounted: used=True mounted=True: storage alive, host alive; before a collection the second writes: True, and lists ['/a.txt', '/b.txt']; after a collection: storage gone, host gone
    the second still writes: True
dropped_in_a_pass: a pass runs: True; host alive after one collection; the second's write: Unavailable: First touch failed: database schema is locked: main, and it lists []
dropped_after_the_pass: a pass runs: False; host gone after one collection; the second's write: served, and it lists ['/b.txt']
```
