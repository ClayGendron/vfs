# Output of `what_the_suite_loads_from_an_installed_copy.py`

Run on 2026-12-25 at `0b0dbfda`, with Postgres 16.16. "src/ on sys.path before the copy" is whether the checkout's package would be found first.

```
== the checkout's own environment
exit 0
in src/ True
the file the distribution names False
native beside it True
direct_url.json {"url":"file:///home/user/vfs","dir_info":{"editable":true}}

== the copy first on the path
exit 0
in src/ False
the file the distribution names True
native beside it True
direct_url.json {"url":"file:///home/user/vfs","dir_info":{"editable":true}}

== pytest, sqlite
exit 0
vfs in src/: False
src/ on sys.path before the copy: False
35 passed, 866 deselected
== pytest, postgres
exit 0
vfs in src/: False
src/ on sys.path before the copy: False
11 passed, 11 deselected
== pytest, package
exit 0
vfs in src/: False
src/ on sys.path before the copy: False
37 passed
probe exit 0
```

An earlier run of the same probe, with about twenty other jobs on the machine, had one failure among the Postgres tests, `test_chmod_lands_on_each_engine[postgres]`. The cause was not printed. The test passed alone against the copy straight after, and in this run. Nothing is concluded from it.
