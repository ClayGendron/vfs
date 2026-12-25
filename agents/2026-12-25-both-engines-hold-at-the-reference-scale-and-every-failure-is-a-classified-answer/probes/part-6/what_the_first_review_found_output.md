# What the first review of part 6 found, run again

EXECUTED on 2026-12-25 by [the probe](what_the_first_review_found.py), first on a copy of `0b0dbfda` with [the amended trial](the_amended_trial.patch) applied, then on `0b0dbfda` itself. The amended trial replaces the first trial's patch and applies to a clean tree. It is evidence and not code to land. The two older probes were run on it too: each of their answers and counts is as [the first trial](a_trial_of_the_decisions_output.md) gave it, on SQLite and on Postgres 16. Of the same 53 tests, run as 71 cases, 64 cases pass and 7 fail, and the 7 are those the first trial names.

With the step of decision 15 that drops a record behind the key taken out, `tree` drained at 1 tells a hidden name 3 times in place of 0. So the drop is needed and the probe sees it.

# On the amended trial

## H1. names beneath a mount that refuses the caller

- vfs.permission_denied, tree: success=True rows=['/a', '/b'] records=['vfs.permission_denied/warning at /a']
- vfs.permission_denied, glob: success=True rows=['/a', '/b'] records=['vfs.permission_denied/warning at /a']
- vfs.permission_denied, tree drained at 1: shows ['/a', '/b'], times a hidden name is told: 0
- vfs.permission_denied, tree drained at 50: shows ['/a', '/b'], times a hidden name is told: 0
- vfs.permission_denied, glob drained at 1: shows ['/a', '/b'], times a hidden name is told: 0
- vfs.permission_denied, glob drained at 50: shows ['/a', '/b'], times a hidden name is told: 0
- vfs.unauthenticated, tree: success=True rows=['/a', '/b'] records=['vfs.unauthenticated/warning at /a']
- vfs.unauthenticated, glob: success=True rows=['/a', '/b'] records=['vfs.unauthenticated/warning at /a']
- vfs.unauthenticated, tree drained at 1: shows ['/a', '/b'], times a hidden name is told: 0
- vfs.unauthenticated, tree drained at 50: shows ['/a', '/b'], times a hidden name is told: 0
- vfs.unauthenticated, glob drained at 1: shows ['/a', '/b'], times a hidden name is told: 0
- vfs.unauthenticated, glob drained at 50: shows ['/a', '/b'], times a hidden name is told: 0
- a mount that refuses nobody keeps the record of the one beneath: success=True rows=['/a', '/a/s'] records=['vfs.unsupported/info at /a/s']

## M1. a page of glob beside a named root that is missing

- unpaged: success=False next=None version of /m=[2]
- {'limit': 50}: success=False next=None version of /m=[2]
- {'limit': 1}: success=False next=None version of /m=[2]

## M2. the number a storage is sent for max_count, two mounts beneath it

- max_count=5, glob ceiling=None, row ceiling=None: sent [7]
- max_count=5, glob ceiling=5, row ceiling=None: sent [5]
- max_count=5, glob ceiling=6, row ceiling=None: sent [6]
- max_count=5, glob ceiling=None, row ceiling=6: sent [6]
- max_count=5, glob ceiling=9, row ceiling=6: sent [6]
- max_count=5, glob ceiling=9, row ceiling=9: sent [7]
- a storage that wraps a kernel, at the ceiling: success=True rows=['/w/x.md'] records=[]

## M3. a holder that fails and hands back a row for a road, and one that holds nothing

- vfs.unavailable.backend, /a/r/m gives no row, tree: success=True rows=['/a'] records=['vfs.unavailable.backend/warning at /a']
- vfs.unavailable.backend, /a/r/m gives no row, glob: success=True rows=['/a'] records=['vfs.unavailable.backend/warning at /a']
- vfs.unavailable.backend, /a/r/m gives a row, tree: success=True rows=['/a', '/a/r', '/a/r/m', '/a/r/m/f.md'] records=['vfs.unavailable.backend/warning at /a']
- vfs.unavailable.backend, /a/r/m gives a row, glob: success=True rows=['/a', '/a/r', '/a/r/m', '/a/r/m/f.md'] records=['vfs.unavailable.backend/warning at /a']
- vfs.permission_denied, /a/r/m gives no row, tree: success=True rows=['/a'] records=['vfs.permission_denied/warning at /a']
- vfs.permission_denied, /a/r/m gives no row, glob: success=True rows=['/a'] records=['vfs.permission_denied/warning at /a']
- vfs.permission_denied, /a/r/m gives a row, tree: success=True rows=['/a', '/a/r', '/a/r/m', '/a/r/m/f.md'] records=['vfs.permission_denied/warning at /a']
- vfs.permission_denied, /a/r/m gives a row, glob: success=True rows=['/a', '/a/r', '/a/r/m', '/a/r/m/f.md'] records=['vfs.permission_denied/warning at /a']
- vfs.not_found, /a/r/m gives no row, tree: success=True rows=['/a', '/a/r', '/a/r/m'] records=[]
- vfs.not_found, /a/r/m gives no row, glob: success=True rows=['/a', '/a/r', '/a/r/m'] records=[]
- vfs.not_found, /a/r/m gives a row, tree: success=True rows=['/a', '/a/r', '/a/r/m', '/a/r/m/f.md'] records=[]
- vfs.not_found, /a/r/m gives a row, glob: success=True rows=['/a', '/a/r', '/a/r/m', '/a/r/m/f.md'] records=[]
- grep, a holder that holds nothing, over a mount that is down: success=True rows=[] records=['vfs.not_found/warning at /a', 'vfs.unavailable.backend/warning at /a/m']

## M5. the most calls in flight on mounted storages, 10 directories of 20 mounts each

- ls of 10 paths in 2 mounts: rows=200, most in flight=16
- tree: most in flight=16
- glob: most in flight=16

## L6. a miss beneath a road, live and in the trash

- stat /a/nope: success=False ['vfs.not_found at /a/nope']
- read /a/nope: success=False ['vfs.not_found at /a/nope']
- ls /a/nope: success=False ['vfs.not_found at /a/nope']
- stat /trash/a: success=True []
- read /trash/a: success=False ['vfs.wrong_kind at /trash/a']
- ls /trash/a: success=True []
- stat /trash/a/nope: success=False ['vfs.not_found at /trash/a/nope']
- read /trash/a/nope: success=False ['vfs.not_found at /trash/a/nope']
- ls /trash/a/nope: success=False ['vfs.not_found at /trash/a/nope']
- stat /trash/a/nope/deep: success=False ['vfs.not_found at /trash/a/nope']
- read /trash/a/nope/deep: success=False ['vfs.not_found at /trash/a/nope']
- ls /trash/a/nope/deep: success=False ['vfs.not_found at /trash/a/nope']
- stat /trash/nope: success=False ['vfs.not_found at /trash/nope']
- read /trash/nope: success=False ['vfs.not_found at /trash/nope']
- ls /trash/nope: success=False ['vfs.not_found at /trash/nope']

## L3. the records of a head and of a tree

- two warnings of one kind: 2 whole, 2 on a page
- tree, down, its stat says vfs.unavailable.backend: 1 whole, 1 on a page
- glob, down, its stat says vfs.unavailable.backend: 1 whole, 1 on a page
- tree, down, its stat says vfs.timeout: 1 whole, 1 on a page
- glob, down, its stat says vfs.timeout: 1 whole, 1 on a page

# On `dev`

## H1. names beneath a mount that refuses the caller

- vfs.permission_denied, tree: success=True rows=['/a', '/b'] records=['vfs.permission_denied/warning at /a', 'vfs.unavailable.backend/warning at /a/secretdown', 'vfs.unsupported/info at /a/secretskip']
- vfs.permission_denied, glob: success=True rows=['/a', '/b'] records=['vfs.permission_denied/warning at /a', 'vfs.unavailable.backend/warning at /a/secretdown', 'vfs.unsupported/info at /a/secretskip']
- vfs.permission_denied, tree drained at 1: shows ['/a', '/b'], times a hidden name is told: 10
- vfs.permission_denied, tree drained at 50: shows ['/a', '/b'], times a hidden name is told: 2
- vfs.permission_denied, glob drained at 1: shows ['/a', '/b'], times a hidden name is told: 4
- vfs.permission_denied, glob drained at 50: shows ['/a', '/b'], times a hidden name is told: 2
- vfs.unauthenticated, tree: success=True rows=['/a', '/b'] records=['vfs.unauthenticated/warning at /a', 'vfs.unavailable.backend/warning at /a/secretdown', 'vfs.unsupported/info at /a/secretskip']
- vfs.unauthenticated, glob: success=True rows=['/a', '/b'] records=['vfs.unauthenticated/warning at /a', 'vfs.unavailable.backend/warning at /a/secretdown', 'vfs.unsupported/info at /a/secretskip']
- vfs.unauthenticated, tree drained at 1: shows ['/a', '/b'], times a hidden name is told: 10
- vfs.unauthenticated, tree drained at 50: shows ['/a', '/b'], times a hidden name is told: 2
- vfs.unauthenticated, glob drained at 1: shows ['/a', '/b'], times a hidden name is told: 4
- vfs.unauthenticated, glob drained at 50: shows ['/a', '/b'], times a hidden name is told: 2
- a mount that refuses nobody keeps the record of the one beneath: success=True rows=['/a', '/a/s'] records=['vfs.unsupported/info at /a/s']

## M1. a page of glob beside a named root that is missing

- unpaged: success=False next=None version of /m=[2]
- {'limit': 50}: success=False next=None version of /m=[2]
- {'limit': 1}: success=False next=None version of /m=[2]

## M2. the number a storage is sent for max_count, two mounts beneath it

- max_count=5, glob ceiling=None, row ceiling=None: sent [5]
- max_count=5, glob ceiling=5, row ceiling=None: sent [5]
- max_count=5, glob ceiling=6, row ceiling=None: sent [5]
- max_count=5, glob ceiling=None, row ceiling=6: sent [5]
- max_count=5, glob ceiling=9, row ceiling=6: sent [5]
- max_count=5, glob ceiling=9, row ceiling=9: sent [5]
- a storage that wraps a kernel, at the ceiling: success=True rows=['/w/x.md'] records=[]

## M3. a holder that fails and hands back a row for a road, and one that holds nothing

- vfs.unavailable.backend, /a/r/m gives no row, tree: success=True rows=['/a', '/a/r'] records=['vfs.unavailable.backend/warning at /a']
- vfs.unavailable.backend, /a/r/m gives no row, glob: success=True rows=['/a', '/a/r'] records=['vfs.unavailable.backend/warning at /a']
- vfs.unavailable.backend, /a/r/m gives a row, tree: success=True rows=['/a', '/a/r', '/a/r/m/f.md'] records=['vfs.unavailable.backend/warning at /a']
- vfs.unavailable.backend, /a/r/m gives a row, glob: success=True rows=['/a', '/a/r', '/a/r/m/f.md'] records=['vfs.unavailable.backend/warning at /a']
- vfs.permission_denied, /a/r/m gives no row, tree: success=True rows=['/a', '/a/r'] records=['vfs.permission_denied/warning at /a']
- vfs.permission_denied, /a/r/m gives no row, glob: success=True rows=['/a', '/a/r'] records=['vfs.permission_denied/warning at /a']
- vfs.permission_denied, /a/r/m gives a row, tree: success=True rows=['/a', '/a/r', '/a/r/m/f.md'] records=['vfs.permission_denied/warning at /a']
- vfs.permission_denied, /a/r/m gives a row, glob: success=True rows=['/a', '/a/r', '/a/r/m/f.md'] records=['vfs.permission_denied/warning at /a']
- vfs.not_found, /a/r/m gives no row, tree: success=True rows=['/a', '/a/r', '/a/r/m'] records=[]
- vfs.not_found, /a/r/m gives no row, glob: success=True rows=['/a', '/a/r'] records=['vfs.not_found/warning at /a']
- vfs.not_found, /a/r/m gives a row, tree: success=True rows=['/a', '/a/r', '/a/r/m', '/a/r/m/f.md'] records=[]
- vfs.not_found, /a/r/m gives a row, glob: success=True rows=['/a', '/a/r', '/a/r/m/f.md'] records=['vfs.not_found/warning at /a']
- grep, a holder that holds nothing, over a mount that is down: success=True rows=[] records=['vfs.not_found/warning at /a', 'vfs.unavailable.backend/warning at /a/m']

## M5. the most calls in flight on mounted storages, 10 directories of 20 mounts each

- ls of 10 paths in 2 mounts: rows=200, most in flight=200
- tree: most in flight=200
- glob: most in flight=200

## L6. a miss beneath a road, live and in the trash

- stat /a/nope: success=False ['vfs.not_found at /a']
- read /a/nope: success=False ['vfs.not_found at /a']
- ls /a/nope: success=False ['vfs.not_found at /a']
- stat /trash/a: success=True []
- read /trash/a: success=False ['vfs.not_found at /trash/a']
- ls /trash/a: success=True []
- stat /trash/a/nope: success=False ['vfs.not_found at /trash/a']
- read /trash/a/nope: success=False ['vfs.not_found at /trash/a']
- ls /trash/a/nope: success=False ['vfs.not_found at /trash/a']
- stat /trash/a/nope/deep: success=False ['vfs.not_found at /trash/a']
- read /trash/a/nope/deep: success=False ['vfs.not_found at /trash/a']
- ls /trash/a/nope/deep: success=False ['vfs.not_found at /trash/a']
- stat /trash/nope: success=False ['vfs.not_found at /trash/nope']
- read /trash/nope: success=False ['vfs.not_found at /trash/nope']
- ls /trash/nope: success=False ['vfs.not_found at /trash/nope']

## L3. the records of a head and of a tree

- two warnings of one kind: 2 whole, 2 on a page
- tree, down, its stat says vfs.unavailable.backend: 1 whole, 1 on a page
- glob, down, its stat says vfs.unavailable.backend: 1 whole, 1 on a page
- tree, down, its stat says vfs.timeout: 1 whole, 1 on a page
- glob, down, its stat says vfs.timeout: 1 whole, 1 on a page
