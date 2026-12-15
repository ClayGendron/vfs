# What a line does with a refused `stat`

The output of [the probe](what_a_line_does_with_a_refused_stat.py), run on 2026-12-15 on `dev` at `c279eb26`, on a SQLite file system in memory. The file `/work/f.txt` exists in every case.

```text
a line entered with no hop left, so each `stat`, `ls` and `glob` it asks is refused:
  cat /work/f.txt: status 0, out 'text\n', err '', []
  ls /work: status 2, out '', err "ls: cannot access '/work': No such file or directory\n", []
  [ -f /work/f.txt ]; echo $?: status 0, out '1\n', err '', []
  [ -e /work/f.txt ] || echo first-run: status 0, out 'first-run\n', err '', []
  test -d /work; echo $?: status 0, out '1\n', err '', []
  cd /work: status 1, out '', err 'bash: line 1: cd: /work: No such file or directory\n', []
  echo x > /work/o.txt: status 1, out '', err 'bash: line 1: /work/o.txt: Invalid argument\n', []
  echo /work/*.txt: status 0, out '/work/*.txt\n', err '', ['vfs.budget_exhausted/warning']

a refusal of each kind stood in for the answer of `stat`:
  vfs.unavailable, [ -f /work/f.txt ]; echo $?: status 0, out '1\n', err '', []
  vfs.unavailable, [ -e /work/f.txt ] || echo first-run: status 0, out 'first-run\n', err '', []
  vfs.unavailable, ls /work/f.txt: status 2, out '', err "ls: cannot access '/work/f.txt': No such file or directory\n", []
  vfs.timeout, [ -f /work/f.txt ]; echo $?: status 0, out '1\n', err '', []
  vfs.timeout, [ -e /work/f.txt ] || echo first-run: status 0, out 'first-run\n', err '', []
  vfs.timeout, ls /work/f.txt: status 2, out '', err "ls: cannot access '/work/f.txt': No such file or directory\n", []
  vfs.budget_exhausted, [ -f /work/f.txt ]; echo $?: status 0, out '1\n', err '', []
  vfs.budget_exhausted, [ -e /work/f.txt ] || echo first-run: status 0, out 'first-run\n', err '', []
  vfs.budget_exhausted, ls /work/f.txt: status 2, out '', err "ls: cannot access '/work/f.txt': No such file or directory\n", []
  vfs.permission_denied, [ -f /work/f.txt ]; echo $?: status 0, out '1\n', err '', []
  vfs.permission_denied, [ -e /work/f.txt ] || echo first-run: status 0, out 'first-run\n', err '', []
  vfs.permission_denied, ls /work/f.txt: status 2, out '', err "ls: cannot access '/work/f.txt': No such file or directory\n", []
Exception during reset or similar
Traceback (most recent call last):
  File "/home/user/vfs/.venv/lib/python3.13/site-packages/sqlalchemy/pool/base.py", line 986, in _finalize_fairy
    fairy._reset(
    ~~~~~~~~~~~~^
        pool,
        ^^^^^
    ...<2 lines>...
        asyncio_safe=can_manipulate_connection,
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    )
    ^
  File "/home/user/vfs/.venv/lib/python3.13/site-packages/sqlalchemy/pool/base.py", line 1441, in _reset
    pool._dialect.do_rollback(self)
    ~~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^
  File "/home/user/vfs/.venv/lib/python3.13/site-packages/sqlalchemy/engine/default.py", line 712, in do_rollback
    dbapi_connection.rollback()
    ~~~~~~~~~~~~~~~~~~~~~~~~~^^
  File "/home/user/vfs/.venv/lib/python3.13/site-packages/sqlalchemy/dialects/sqlite/aiosqlite.py", line 338, in rollback
    self.await_(self._connection.rollback())
    ~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/user/vfs/.venv/lib/python3.13/site-packages/sqlalchemy/util/_concurrency_py3k.py", line 132, in await_only
    return current.parent.switch(awaitable)  # type: ignore[no-any-return,attr-defined] # noqa: E501
           ~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^
  File "/home/user/vfs/.venv/lib/python3.13/site-packages/sqlalchemy/util/_concurrency_py3k.py", line 196, in greenlet_spawn
    value = await result
            ^^^^^^^^^^^^
  File "/home/user/vfs/.venv/lib/python3.13/site-packages/aiosqlite/core.py", line 197, in rollback
    await self._execute(self._conn.rollback)
  File "/home/user/vfs/.venv/lib/python3.13/site-packages/aiosqlite/core.py", line 160, in _execute
    return await future
           ^^^^^^^^^^^^
asyncio.exceptions.CancelledError
```
