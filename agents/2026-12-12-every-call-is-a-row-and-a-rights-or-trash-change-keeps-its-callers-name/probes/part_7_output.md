Output of `probes/part_7_what_a_calls_arguments_are_written_as.py`, run on 2026-12-12 at `dev` `e1a5c77f`, Python 3.13.18. The function it times is a stand-in written for the probe, not the tree's code. Long values are shown by their first 300 and last 100 characters.

### a read of one file

- 64 characters, clipped false, median 3.6 microseconds.
- `{"columns":{"length":2,"first":["content","vid"]},"verify":true}`

### a grep with a 20,000-character pattern

- 4,205 characters, clipped true, median 29.9 microseconds.
- `{"pattern":{"cut":"xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx … xxxxxxxxxx","chars":20000},"paths":{"length":1,"first":["/work"]},"ext":{"length":1,"first":["md"]}}`

### a write of 10,000 entries with 10,000 vids

- 726 characters, clipped false, median 8.4 microseconds.
- `{"if_vids":{"length":10000,"first":[["/etl/f-00000.md","v0000000000000000000"],["/etl/f-00001.md","v0000000000000000001"],["/etl/f-00002.md","v0000000000000000002"],["/etl/f-00003.md","v0000000000000000003"],["/etl/f-00004.md","v0000000000000000004"],["/etl/f-00005.md","v0000000000000000005"],["/etl … 000000013"],["/etl/f-00014.md","v0000000000000000014"],["/etl/f-00015.md","v0000000000000000015"]]}}`

### a write of one body of 107,500 characters

- 45 characters, clipped false, median 3.3 microseconds.
- `{"content":{"chars":107500},"if_absent":true}`

### an edit of three operations

- 221 characters, clipped false, median 6.1 microseconds.
- `{"edits":{"length":3,"first":[{"old":{"chars":900},"new":{"chars":1200},"replace_all":false},{"old":{"chars":900},"new":{"chars":1200},"replace_all":false},{"old":{"chars":900},"new":{"chars":1200},"replace_all":false}]}}`

### an exec with a megabyte argument, 50,000 items and a secret in its environment

- 4,360 characters, clipped true, median 38.7 microseconds.
- `{"arguments":{"length":4,"first":[["text",{"cut":"tttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttttt … "stdin":{"bytes":107500},"env":{"length":2,"first":[["API_KEY",{"chars":20}],["LANG",{"chars":1}]]}}`
