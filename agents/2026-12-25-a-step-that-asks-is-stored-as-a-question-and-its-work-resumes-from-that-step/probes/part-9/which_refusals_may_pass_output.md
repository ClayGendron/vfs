# Output of `which_refusals_may_pass.py`

Run on 2026-12-25 at `0b0dbfda` with `uv run --no-sync python`, Python 3.13.

```text
== a commit of the kernel's store that fails
  SQLite, the folder is gone: vfs.unavailable, retryable True, class transient, may pass True
  SQLite, another writer holds the file: vfs.unavailable, retryable True, class transient, may pass True
  SQLite, a table is gone: vfs.unavailable, retryable True, class transient, may pass True
  the store is closed: vfs.unavailable.backend, retryable False, class transient, may pass True
  another release of vfs made the tables: vfs.unavailable.schema, retryable False, class never, may pass False
  Postgres, nothing listens: vfs.unavailable, retryable True, class transient, may pass True
== an exec of a tool of a server that acts as its caller
  the host holds no credential (requests sent 0): vfs.permission_denied, retryable False, class never, may pass False
```
