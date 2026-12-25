# Output of `what_a_purge_reports_when_a_row_leaves_its_set.py`

Run on 2026-12-25 against `0b0dbfda`, on Postgres 16.16.

### 1. a destroy of the root /a, and its member /a/x is restored to /k/x

- the restore answered: True
- the purge answered: True, and reported as destroyed: ['/.vfs/trash/a', '/.vfs/trash/a/x', '/.vfs/trash/a/y']
- live afterwards: ['/k/x']

### 2. a retention slice over the roots /a and /k/z, and /k/z is restored

- the restore answered: True
- the purge answered: True, and reported as destroyed: ['/.vfs/trash/a', '/.vfs/trash/k/z']
- live afterwards: ['/k/z']
