# Output of `what_a_worker_forked_after_a_call_gets_on_postgres.py`

Run on 2026-12-25 against the tree at `0b0dbfda`, with Postgres 16.16 over TLS. The first lines of a warning about `os.fork` are left out.

```
## asyncpg
child calls: ["RAISED RuntimeError: Task <Task pending name='Task-17' coro=<one() running at ...", '[(\'vfs.unavailable\', True, "Unavailable: read failed: <class \'asyncpg.exceptions._base.InterfaceError\'>: cannot perform operation: another")]']
child ended by signal: 0
parent afterwards: [('vfs.unavailable.backend', True, "Backend unavailable: read failed: <class 'asyncpg.exceptions._base.InterfaceError'>: connection is closed")], served
parent close: returned
## psycopg
child calls: ['served', 'served']
child ended by signal: 0
parent afterwards: [('vfs.unavailable.backend', True, 'Backend unavailable: read failed: consuming input failed: SSL error: decryption failed or bad record mac')], served
parent close: returned
```
