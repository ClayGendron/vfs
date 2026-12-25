# What a timeout costs, and what a late call leaves, on the trial

## SQLite: statements of one call, no limit and a limit of 60 s

- ls /: 7 and 7
- tree /: 13 and 13
- tree / {'limit': 20}: 9 and 9
- glob **/*.md: 6 and 6
- glob *.md {'paths': ('/m', '/n/f0.md')}: 6 and 6
- grep hay: 15 and 15
- search hay: 15 and 15

## SQLite in memory: a mount whose one connection, or whose tables, another transaction holds

- grep: success=True rows=['/b.md'] errors=[('vfs.timeout', 'warning', '/m')]
- late calls still unwinding when the answer came: 1
- the next grep: errors=[('vfs.unavailable.backend', ['retry_after_ms', 'timeout_ms'])]
- after the lock is let go: late calls left=0, connections checked out=one shared
- a read that names the mount alone: success=True, the file is whole=True
- a grep after it, inside the timeout: errors=['vfs.unavailable.backend']
- a grep after update_mount(timeout=60): rows=['/b.md', '/m/a.md'] errors=0

## Postgres 16: statements of one call, no limit and a limit of 60 s

- ls /: 4 and 4
- tree /: 8 and 8
- tree / {'limit': 20}: 6 and 6
- glob **/*.md: 3 and 3
- glob *.md {'paths': ('/m', '/n/f0.md')}: 3 and 3
- grep hay: 12 and 12
- search hay: 12 and 12

## Postgres 16: a mount whose one connection, or whose tables, another transaction holds

- grep: success=True rows=['/b.md'] errors=[('vfs.timeout', 'warning', '/m')]
- late calls still unwinding when the answer came: 1
- the next grep: errors=[('vfs.unavailable.backend', ['retry_after_ms', 'timeout_ms'])]
- after the lock is let go: late calls left=0, connections checked out=0
- a read that names the mount alone: success=True, the file is whole=True
- a grep after it, inside the timeout: errors=['vfs.unavailable.backend']
- a grep after update_mount(timeout=60): rows=['/b.md', '/m/a.md'] errors=0
