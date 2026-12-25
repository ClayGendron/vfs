# What a drain loses beneath a failed mount

EXECUTED on 2026-12-25 by [the probe](what_a_drain_loses_beneath_a_failed_mount.py), on storage doubles and in-memory SQLite, on three trees: a copy of `0b0dbfda` with [the amended trial](the_amended_trial.patch) and then [the fix](the_fix_after_the_second_review.patch) applied, the same copy without the fix, and `0b0dbfda` itself. The fix goes on top of the amended trial. Both are evidence and not code to land.

The three older probes were run again on the fixed trial. Each answer and count is as the amended trial gave it, on SQLite and on Postgres 16. Of the same 53 tests, run as 71 cases, 64 cases pass and the same 7 fail.

Each half of the rule for a told point was taken out of the fixed trial alone, and 400 random tables of each kind were drained:

- without the key as a row already given: 4 of 1,600 drains lose a row where no storage lists its own root, and 12 of 1,600 where some do. The case of a silent mount after the last row of its holder loses `/a/b/c` at limits 1 and 2.
- without the rows as the storage gave them: 14 of 1,600 and 8 of 1,600. The two cases of a dropped first row lose `/a/b` at limit 1.

"A hidden name told" counts the records that name a mount beneath one that refuses the caller, with no mount between them that a row shows. "Records as whole" compares the kinds and sources of all pages with those of the listing that is not paged.

# On the fixed trial

## Live mounts beneath a mount that fails

- real stores, the first row of /a/b is a stored directory beneath a mount, tree: whole ['/a', '/a/b', '/a/b/x.md', '/a/b/y.md', '/a/b/z.md', '/a/b/c'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- real stores, the first row of /a/b is a stored directory beneath a mount, glob: whole ['/a', '/a/b', '/a/b/c', '/a/b/x.md', '/a/b/y.md', '/a/b/z.md'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.unavailable.backend, a silent mount after the last row of its holder, tree: whole ['/a', '/a/b', '/a/b/a.md', '/a/b/b.md', '/a/b/c'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.unavailable.backend, a silent mount after the last row of its holder, glob: whole ['/a', '/a/b', '/a/b/c', '/a/b/a.md', '/a/b/b.md'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.permission_denied, a silent mount after the last row of its holder, tree: whole ['/a', '/a/b', '/a/b/a.md', '/a/b/b.md', '/a/b/c'] [('vfs.permission_denied', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.permission_denied, a silent mount after the last row of its holder, glob: whole ['/a', '/a/b', '/a/b/c', '/a/b/a.md', '/a/b/b.md'] [('vfs.permission_denied', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- a file at a road is the first row, tree: whole ['/a', '/a/b', '/a/b/r', '/a/b/s.md', '/a/b/r/m'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- a file at a road is the first row, glob: whole ['/a', '/a/b', '/a/b/r', '/a/b/r/m', '/a/b/s.md'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True

## A key that names a hidden mount

- /a/b refuses, tree after /a/b/0: []
- /a/b refuses, glob after /a/b/0: []
- /a/b refuses, ls('/a/b'): []
- /a/b answers, tree after /a/b/0: ['/a/b/secret']
- /a/b answers, glob after /a/b/0: ['/a/b/secret']
- /a/b answers, ls('/a/b'): ['/a/b/secret']

## hop_budget=1, a mount that wraps a kernel

- ls whole: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- ls {'limit': 50}: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- tree whole: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- tree {'limit': 50}: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- glob whole: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- glob {'limit': 50}: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]

## A miss at a root that is recovered, beside a stat that fails

- /a, tree: whole ['/a', '/a/m'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- /a, glob: whole ['/a', '/a/m'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True

## 400 random tables, no storage lists its own root

- {'drains': 1600}
- drains whose key stood still: 0

## 400 random tables, some storages list their own root

- {'drains': 1600}
- drains whose key stood still: 0

# On the amended trial, without the fix

## Live mounts beneath a mount that fails

- real stores, the first row of /a/b is a stored directory beneath a mount, tree: whole ['/a', '/a/b', '/a/b/x.md', '/a/b/y.md', '/a/b/z.md', '/a/b/c'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=['/a/b', '/a/b/c'] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- real stores, the first row of /a/b is a stored directory beneath a mount, glob: whole ['/a', '/a/b', '/a/b/c', '/a/b/x.md', '/a/b/y.md', '/a/b/z.md'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=['/a/b', '/a/b/c'] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.unavailable.backend, a silent mount after the last row of its holder, tree: whole ['/a', '/a/b', '/a/b/a.md', '/a/b/b.md', '/a/b/c'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=['/a/b/c'] extra=[] records as whole=True
  - limit=2: lost=['/a/b/c'] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.unavailable.backend, a silent mount after the last row of its holder, glob: whole ['/a', '/a/b', '/a/b/c', '/a/b/a.md', '/a/b/b.md'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=['/a/b/c'] extra=[] records as whole=True
  - limit=2: lost=['/a/b/c'] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.permission_denied, a silent mount after the last row of its holder, tree: whole ['/a', '/a/b', '/a/b/a.md', '/a/b/b.md', '/a/b/c'] [('vfs.permission_denied', '/a')]
  - limit=1: lost=['/a/b/c'] extra=[] records as whole=True
  - limit=2: lost=['/a/b/c'] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.permission_denied, a silent mount after the last row of its holder, glob: whole ['/a', '/a/b', '/a/b/c', '/a/b/a.md', '/a/b/b.md'] [('vfs.permission_denied', '/a')]
  - limit=1: lost=['/a/b/c'] extra=[] records as whole=True
  - limit=2: lost=['/a/b/c'] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- a file at a road is the first row, tree: whole ['/a', '/a/b', '/a/b/r', '/a/b/s.md', '/a/b/r/m'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=['/a/b', '/a/b/r'] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- a file at a road is the first row, glob: whole ['/a', '/a/b', '/a/b/r', '/a/b/r/m', '/a/b/s.md'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=['/a/b', '/a/b/r'] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True

## A key that names a hidden mount

- /a/b refuses, tree after /a/b/0: []
- /a/b refuses, glob after /a/b/0: []
- /a/b refuses, ls('/a/b'): []
- /a/b answers, tree after /a/b/0: []
- /a/b answers, glob after /a/b/0: []
- /a/b answers, ls('/a/b'): ['/a/b/secret']

## hop_budget=1, a mount that wraps a kernel

- ls whole: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- ls {'limit': 50}: version of /w=[2] records=[]
- tree whole: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- tree {'limit': 50}: version of /w=[2] records=[('vfs.budget_exhausted', '/w')]
- glob whole: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- glob {'limit': 50}: version of /w=[2] records=[('vfs.budget_exhausted', '/w')]

## A miss at a root that is recovered, beside a stat that fails

- /a, tree: whole ['/a', '/a/m'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=False
  - limit=2: lost=[] extra=[] records as whole=False
  - limit=50: lost=[] extra=[] records as whole=False
- /a, glob: whole ['/a', '/a/m'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=False
  - limit=2: lost=[] extra=[] records as whole=False
  - limit=50: lost=[] extra=[] records as whole=False

## 200 random tables, no storage lists its own root

- {'a row lost': 10, 'drains': 800}
- drains whose key stood still: 0
- first, a row lost: (22, 'tree', 1, ['/a/b', '/a/b/a'], {'/a': ('vfs.unavailable.backend', [], True), '/a/a/a': ('vfs.unauthenticated', [], True), '/a/b': ('ok', ['/a', '/c/f', '/b'], True), '/a/b/a/b': ('silent', [], True)})

## 200 random tables, some storages list their own root

- {'a row lost': 172, 'drains': 800, 'other records': 8}
- drains whose key stood still: 172
- first, a row lost: (0, 'tree', 1, ['/a/a/a', '/a/a/a/b', '/a/a/a/b/b', '/a/a/a/b/c/f', '/a/a/a/b/x.md', '/a/a/b', '/a/a/b/a', '/a/a/b/a/a', '/a/a/b/a/c/f', '/a/a/b/a/x.md', '/b', '/b/a', '/b/b', '/b/b/b', '/b/b/b/a', '/b/b/b/c/f', '/b/b/b/x.md'], {'/a/a': ('vfs.permission_denied', [], True), '/a/a/a/b': ('ok', ['/x.md', '/b', '/c/f', '/'], True), '/a/a/b': ('vfs.permission_denied', [], True), '/a/a/b/a': ('ok', ['/x.md', '/c/f', '/a'], True), '/b/a': ('vfs.not_found', [], False), '/b/b/b': ('ok', ['/c/f', '/x.md', '/a', '/'], True)})
- first, other records: (64, 'tree', 1, {('vfs.permission_denied', '/b/b/a')}, {'/a/a': ('vfs.not_found', ['/'], False), '/a/b/a/a': ('ok', ['/b', '/c/f', '/'], False), '/b': ('vfs.permission_denied', ['/'], True), '/b/a/a/a': ('silent', [], True), '/b/b/a': ('vfs.permission_denied', ['/'], True), '/b/b/a/a': ('ok', ['/x.md', '/'], True)})

# On `dev`

## Live mounts beneath a mount that fails

- real stores, the first row of /a/b is a stored directory beneath a mount, tree: whole ['/a', '/a/b/x.md', '/a/b/y.md', '/a/b/z.md', '/a/b/c'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- real stores, the first row of /a/b is a stored directory beneath a mount, glob: whole ['/a', '/a/b/c', '/a/b/x.md', '/a/b/y.md', '/a/b/z.md'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.unavailable.backend, a silent mount after the last row of its holder, tree: whole ['/a', '/a/b/a.md', '/a/b/b.md', '/a/b/c'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.unavailable.backend, a silent mount after the last row of its holder, glob: whole ['/a', '/a/b/c', '/a/b/a.md', '/a/b/b.md'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.permission_denied, a silent mount after the last row of its holder, tree: whole ['/a', '/a/b/a.md', '/a/b/b.md', '/a/b/c'] [('vfs.permission_denied', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- vfs.permission_denied, a silent mount after the last row of its holder, glob: whole ['/a', '/a/b/c', '/a/b/a.md', '/a/b/b.md'] [('vfs.permission_denied', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- a file at a road is the first row, tree: whole ['/a', '/a/b/r', '/a/b/s.md', '/a/b/r/m'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- a file at a road is the first row, glob: whole ['/a', '/a/b/r', '/a/b/r/m', '/a/b/s.md'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True

## A key that names a hidden mount

- /a/b refuses, tree after /a/b/0: []
- /a/b refuses, glob after /a/b/0: []
- /a/b refuses, ls('/a/b'): []
- /a/b answers, tree after /a/b/0: ['/a/b/secret']
- /a/b answers, glob after /a/b/0: ['/a/b/secret']
- /a/b answers, ls('/a/b'): ['/a/b/secret']

## hop_budget=1, a mount that wraps a kernel

- ls whole: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- ls {'limit': 50}: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- tree whole: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- tree {'limit': 50}: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- glob whole: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]
- glob {'limit': 50}: version of /w=[None] records=[('vfs.budget_exhausted', '/w')]

## A miss at a root that is recovered, beside a stat that fails

- /a, tree: whole ['/a', '/a/m'] [('vfs.unavailable.backend', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True
- /a, glob: whole ['/a'] [('vfs.not_found', '/a')]
  - limit=1: lost=[] extra=[] records as whole=True
  - limit=2: lost=[] extra=[] records as whole=True
  - limit=50: lost=[] extra=[] records as whole=True

## 200 random tables, no storage lists its own root

- {'a hidden name told on a page': 176, 'a hidden name told whole': 88, 'drains': 800, 'other records': 10, 'tree and glob differ': 20}
- drains whose key stood still: 0
- first, a hidden name told whole: (0, 'tree', {'/a/a': ('vfs.permission_denied', [], True), '/a/a/a/b': ('vfs.unauthenticated', [], True), '/a/a/b': ('ok', ['/x.md', '/b', '/c/f'], True), '/a/a/b/a': ('ok', ['/a', '/x.md', '/b'], True), '/b/a': ('vfs.unauthenticated', [], False), '/b/b/b': ('vfs.not_found', [], True)})
- first, a hidden name told on a page: (0, 'tree', 1, {'/a/a': ('vfs.permission_denied', [], True), '/a/a/a/b': ('vfs.unauthenticated', [], True), '/a/a/b': ('ok', ['/x.md', '/b', '/c/f'], True), '/a/a/b/a': ('ok', ['/a', '/x.md', '/b'], True), '/b/a': ('vfs.unauthenticated', [], False), '/b/b/b': ('vfs.not_found', [], True)})
- first, other records: (5, 'glob', 1, {('vfs.unavailable.backend', '/a/a')}, {'/a': ('vfs.not_found', [], True), '/a/a': ('vfs.unavailable.backend', [], False), '/a/a/b/a': ('ok', ['/b'], True), '/b/a': ('vfs.permission_denied', [], True), '/b/b/b': ('vfs.permission_denied', [], True)})
- first, tree and glob differ: (5, {'tree': ['/b', '/b/b', '/a', '/a/a', '/a/a/b', '/a/a/b/a', '/a/a/b/a/b', '/b/a', '/b/b/b'], 'glob': ['/a', '/a/a/b', '/a/a/b/a', '/b', '/b/a', '/b/b', '/b/b/b', '/a/a/b/a/b']}, {'/a': ('vfs.not_found', [], True), '/a/a': ('vfs.unavailable.backend', [], False), '/a/a/b/a': ('ok', ['/b'], True), '/b/a': ('vfs.permission_denied', [], True), '/b/b/b': ('vfs.permission_denied', [], True)})

## 200 random tables, some storages list their own root

- {'a hidden name told on a page': 180, 'a hidden name told whole': 90, 'a row lost': 172, 'a row repeated or out of order': 64, 'drains': 800, 'other records': 3, 'tree and glob differ': 98}
- drains whose key stood still: 172
- first, a hidden name told whole: (0, 'tree', {'/a/a': ('vfs.permission_denied', [], True), '/a/a/a/b': ('ok', ['/x.md', '/b', '/c/f', '/'], True), '/a/a/b': ('vfs.permission_denied', [], True), '/a/a/b/a': ('ok', ['/x.md', '/c/f', '/a'], True), '/b/a': ('vfs.not_found', [], False), '/b/b/b': ('ok', ['/c/f', '/x.md', '/a', '/'], True)})
- first, a row lost: (0, 'tree', 1, ['/a/a/a/b/b', '/a/a/a/b/c/f', '/a/a/a/b/x.md', '/a/a/b/a/a', '/a/a/b/a/c/f', '/a/a/b/a/x.md', '/b', '/b/a', '/b/b', '/b/b/b', '/b/b/b/a', '/b/b/b/c/f', '/b/b/b/x.md'], {'/a/a': ('vfs.permission_denied', [], True), '/a/a/a/b': ('ok', ['/x.md', '/b', '/c/f', '/'], True), '/a/a/b': ('vfs.permission_denied', [], True), '/a/a/b/a': ('ok', ['/x.md', '/c/f', '/a'], True), '/b/a': ('vfs.not_found', [], False), '/b/b/b': ('ok', ['/c/f', '/x.md', '/a', '/'], True)})
- first, a hidden name told on a page: (0, 'tree', 1, {'/a/a': ('vfs.permission_denied', [], True), '/a/a/a/b': ('ok', ['/x.md', '/b', '/c/f', '/'], True), '/a/a/b': ('vfs.permission_denied', [], True), '/a/a/b/a': ('ok', ['/x.md', '/c/f', '/a'], True), '/b/a': ('vfs.not_found', [], False), '/b/b/b': ('ok', ['/c/f', '/x.md', '/a', '/'], True)})
- first, a row repeated or out of order: (0, 'tree', 2, {'/a/a': ('vfs.permission_denied', [], True), '/a/a/a/b': ('ok', ['/x.md', '/b', '/c/f', '/'], True), '/a/a/b': ('vfs.permission_denied', [], True), '/a/a/b/a': ('ok', ['/x.md', '/c/f', '/a'], True), '/b/a': ('vfs.not_found', [], False), '/b/b/b': ('ok', ['/c/f', '/x.md', '/a', '/'], True)})
- first, tree and glob differ: (0, {'tree': ['/a', '/b', '/b/b', '/a/a', '/a/a/a/b/x.md', '/a/a/a/b/b', '/a/a/a/b/c/f', '/a/a/a/b', '/a/a/b/a/x.md', '/a/a/b/a/c/f', '/a/a/b/a/a', '/b/a', '/b/b/b', '/b/b/b/c/f', '/b/b/b/x.md', '/b/b/b/a', '/b/b/b'], 'glob': ['/a', '/a/a', '/b', '/b/a', '/b/b', '/b/b/b', '/a/a/a/b/x.md', '/a/a/a/b/b', '/a/a/a/b/c/f', '/a/a/a/b', '/a/a/b/a/x.md', '/a/a/b/a/c/f', '/a/a/b/a/a', '/b/b/b/c/f', '/b/b/b/x.md', '/b/b/b/a']}, {'/a/a': ('vfs.permission_denied', [], True), '/a/a/a/b': ('ok', ['/x.md', '/b', '/c/f', '/'], True), '/a/a/b': ('vfs.permission_denied', [], True), '/a/a/b/a': ('ok', ['/x.md', '/c/f', '/a'], True), '/b/a': ('vfs.not_found', [], False), '/b/b/b': ('ok', ['/c/f', '/x.md', '/a', '/'], True)})
- first, other records: (34, 'glob', 1, {('vfs.unavailable.backend', '/a/a')}, {'/a': ('vfs.not_found', ['/'], True), '/a/a': ('vfs.unavailable.backend', [], False), '/a/a/a': ('vfs.permission_denied', [], False), '/a/b/b': ('silent', ['/'], True), '/b/a/a': ('silent', ['/'], True)})
