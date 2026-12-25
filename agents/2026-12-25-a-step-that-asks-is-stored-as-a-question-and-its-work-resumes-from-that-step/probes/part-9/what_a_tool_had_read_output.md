# Output of `what_a_tool_had_read.py`

Run on 2026-12-25 at `0b0dbfda` with `uv run --no-sync python`, Python 3.13.

```text
== a call made again with the arguments the policy was shown
  statuses 0 0 0 
  the body was handed equal values each time: True
  the policy was shown equal arguments each time: True
  a default left out stays left out: True
== SQLite in memory
  nothing changed: whole payload moved: none | named moved: none
  the same text written again: whole: none
    named: none
  a file beside it made: whole: stat of a folder, ls, tree, glob
    named: stat of a folder, ls, tree, glob
  the file changed: whole: read, stat, ls, tree, glob, grep, versions, traverse, cli of a read
    named: read, stat, ls, tree, glob, grep, versions, traverse, cli of a read
  the file put back as it was: whole: read, stat, ls, tree, glob, grep, versions, traverse, cli of a read
    named: read, stat, ls, tree, glob, grep, versions, traverse, cli of a read
== Postgres 16
  nothing changed: whole payload moved: none | named moved: none
  the same text written again: whole: none
    named: none
  a file beside it made: whole: stat of a folder, ls, tree, glob
    named: stat of a folder, ls, tree, glob
  the file changed: whole: read, stat, ls, tree, glob, grep, versions, traverse, cli of a read
    named: read, stat, ls, tree, glob, grep, versions, traverse, cli of a read
  the file put back as it was: whole: read, stat, ls, tree, glob, grep, versions, traverse, cli of a read
    named: read, stat, ls, tree, glob, grep, versions, traverse, cli of a read
```
