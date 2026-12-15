# What a named caller's retention pass meets beneath `/tmp`

What [the probe](part_3_what_a_named_callers_retention_meets_beneath_tmp.py) printed on 2026-12-13, run with `uv run --no-sync python <the file>` against `src/` at `63e83d8d`, on SQLite in memory and on Postgres 16 in the schema `amend_part_3_retention`, which it dropped. It ended with exit status 0 in 4 seconds. The trash retention is 0 days, so every deleted row is expired at once. The system authority's `set_posture` at `/tmp` stands in for the posture row `make_session_folder` writes, and its delete of `/tmp/ann/s1/cut.txt` for a session's own delete. The two fixes are patches of the probe's own process.

What it showed, in four sentences. On `dev`, one posture row of `none` at `/tmp` turns a named caller's retention pass on an open root from success to `vfs.permission_denied`, on both engines. With the review's fix, `posture_below_open` leaving out the row at `/tmp`, the pass runs again until a file deleted beneath `/tmp` has passed the retention period, and from then it is refused again, since the slice reaches that file's set, whose label is `none`. With the fix decided, which also leaves a root beneath `/tmp` out of the two reads of expired roots a named caller's pass sends, the pass destroys what is expired outside `/tmp` and leaves the file beneath `/tmp` in the trash, and the system authority's pass then destroys that file. Both engines printed the same lines.

### SQLite in memory, dev as it is

- before any session, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/a.md']
- the system sets everyone at none at /tmp: True
- after the posture row, ann's retention pass: vfs.permission_denied
- in the trash before the pass: ['/docs/b.md', '/docs/c.md', '/tmp/ann/s1/cut.txt']
- after a deleted file beneath /tmp, ann's retention pass: vfs.permission_denied
- in the trash after it: ['/docs/b.md', '/docs/c.md', '/tmp/ann/s1/cut.txt']
- then the system's retention pass: success, 3 rows destroyed: ['/.vfs/trash/docs/b.md', '/.vfs/trash/docs/c.md', '/.vfs/trash/tmp/ann/s1/cut.txt']
- in the trash after it: []

### SQLite in memory, the review's fix

- before any session, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/a.md']
- the system sets everyone at none at /tmp: True
- after the posture row, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/b.md']
- in the trash before the pass: ['/docs/c.md', '/tmp/ann/s1/cut.txt']
- after a deleted file beneath /tmp, ann's retention pass: vfs.permission_denied
- in the trash after it: ['/docs/c.md', '/tmp/ann/s1/cut.txt']
- then the system's retention pass: success, 2 rows destroyed: ['/.vfs/trash/docs/c.md', '/.vfs/trash/tmp/ann/s1/cut.txt']
- in the trash after it: []

### SQLite in memory, the fix decided

- before any session, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/a.md']
- the system sets everyone at none at /tmp: True
- after the posture row, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/b.md']
- in the trash before the pass: ['/docs/c.md', '/tmp/ann/s1/cut.txt']
- after a deleted file beneath /tmp, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/c.md']
- in the trash after it: ['/tmp/ann/s1/cut.txt']
- then the system's retention pass: success, 1 rows destroyed: ['/.vfs/trash/tmp/ann/s1/cut.txt']
- in the trash after it: []

### Postgres 16, dev as it is

- before any session, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/a.md']
- the system sets everyone at none at /tmp: True
- after the posture row, ann's retention pass: vfs.permission_denied
- in the trash before the pass: ['/docs/b.md', '/docs/c.md', '/tmp/ann/s1/cut.txt']
- after a deleted file beneath /tmp, ann's retention pass: vfs.permission_denied
- in the trash after it: ['/docs/b.md', '/docs/c.md', '/tmp/ann/s1/cut.txt']
- then the system's retention pass: success, 3 rows destroyed: ['/.vfs/trash/docs/b.md', '/.vfs/trash/docs/c.md', '/.vfs/trash/tmp/ann/s1/cut.txt']
- in the trash after it: []

### Postgres 16, the review's fix

- before any session, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/a.md']
- the system sets everyone at none at /tmp: True
- after the posture row, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/b.md']
- in the trash before the pass: ['/docs/c.md', '/tmp/ann/s1/cut.txt']
- after a deleted file beneath /tmp, ann's retention pass: vfs.permission_denied
- in the trash after it: ['/docs/c.md', '/tmp/ann/s1/cut.txt']
- then the system's retention pass: success, 2 rows destroyed: ['/.vfs/trash/docs/c.md', '/.vfs/trash/tmp/ann/s1/cut.txt']
- in the trash after it: []

### Postgres 16, the fix decided

- before any session, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/a.md']
- the system sets everyone at none at /tmp: True
- after the posture row, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/b.md']
- in the trash before the pass: ['/docs/c.md', '/tmp/ann/s1/cut.txt']
- after a deleted file beneath /tmp, ann's retention pass: success, 1 rows destroyed: ['/.vfs/trash/docs/c.md']
- in the trash after it: ['/tmp/ann/s1/cut.txt']
- then the system's retention pass: success, 1 rows destroyed: ['/.vfs/trash/tmp/ann/s1/cut.txt']
- in the trash after it: []
