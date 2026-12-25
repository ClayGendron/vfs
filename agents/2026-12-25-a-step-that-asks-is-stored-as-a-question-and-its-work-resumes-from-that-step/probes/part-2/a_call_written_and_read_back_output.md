# The output of `a_call_written_and_read_back.py`

Run on 2026-12-25 at `0b0dbfda` with `timeout 200 uv run python a_call_written_and_read_back.py`, on SQLite in memory.

```text
calls 34 over 28 verbs of 28: read back equal 34, same digest 34, made again on a second file system with the same answer 34
== the digest
a batch built twice, other stamps: True
one body changed: False
/a and a/ : True
text and the same bytes: False
another request_key: False
1 and 1.0 in arguments: False
== exact types
{'path': ('Path', '/w'), 'limit': ('int', 2)}
== what cannot be saved
a set UnsavableCallError set at ['s']
a tuple UnsavableCallError tuple at ['t']
a key UnsavableCallError a dict key of type int at ['k']
nesting RecursionError maximum recursion depth exceeded
== damage
empty refused by ValueError
cut refused by ValueError
longer refused by ValueError
another format refused by ValueError
another verb refused by KeyError
a bad path refused by JSONDecodeError
a wrong type refused by ValueError
a changed body read; same digest False
== a write of 10,000 files of 4 KiB
bytes 43946767 of which bodies 40960000 head for each file 298
read back equal True
```
