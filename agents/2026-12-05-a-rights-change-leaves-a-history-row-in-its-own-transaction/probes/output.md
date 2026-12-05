# What the probes printed

Both probes were run on 2026-12-05 on macOS (arm64) with Python 3.13.11, SQLAlchemy 2.0.52 and SQLite 3.50.4, from the branch `the-rights-history-spec-is-written-out` at `a9867c86`, against the tree's built environment. No Postgres server was reached.

## `what_a_rights_change_leaves.py`

It provisions a SQLite file mount, writes 2,500 files under `/eng`, then calls each rights verb, and prints the grant and membership rows, the mount's grant revision before and after each call, and the commits the engine saw during it. The commit count includes the planner-statistics pass the host runs in a task of its own after a write, so it is not the number of the verb's own transactions; the transaction trace in section 2 is. The traceback the run printed first was raised by the probe itself: it added an engine listener while the host's statistics task was dispatching that event. It is not a defect of vfs and is left out below.

```text
after first touch, grants: [('*', '/', 'read_write', 'system', 0)]

-- 1. a grant made again at another level
system grants alice read_write on /eng: success=True errors=[] commits=3 revision 0->1
system grants bob read on /eng: success=True errors=[] commits=1 revision 1->2
grants: [('*', '/', 'read_write', 'system', 0), ('alice-granter', '/eng', 'read_write', 'system', 1), ('bob', '/eng', 'read', 'system', 2)]
alice grants bob contribute on /eng: success=True errors=[] commits=1 revision 2->3
grants: [('*', '/', 'read_write', 'system', 0), ('alice-granter', '/eng', 'read_write', 'system', 1), ('bob', '/eng', 'contribute', 'alice-granter', 3)]
alice grants bob contribute again: success=True errors=[] commits=1 revision 3->4
grants: [('*', '/', 'read_write', 'system', 0), ('alice-granter', '/eng', 'read_write', 'system', 1), ('bob', '/eng', 'contribute', 'alice-granter', 4)]

-- 2. a posture change over 2,500 rows
system sets posture list on /eng: success=True errors=[] commits=3 revision 4->6
grants: [('*', '/', 'read_write', 'system', 0), ('alice-granter', '/eng', 'read_write', 'system', 1), ('bob', '/eng', 'contribute', 'alice-granter', 4), ('*', '/eng', 'list', 'system', 5)]
relabels pending: []
system sets posture read on /eng: success=True errors=[] commits=3 revision 6->8
grants: [('*', '/', 'read_write', 'system', 0), ('alice-granter', '/eng', 'read_write', 'system', 1), ('bob', '/eng', 'contribute', 'alice-granter', 4), ('*', '/eng', 'read', 'system', 7)]
the transactions of one posture change, each with the writes it sent:
system sets posture contribute on /eng: success=True errors=[] commits=3 revision 8->10
   transaction 1: ['UPDATE vfs_meta', 'UPDATE vfs_principal_revisions', 'UPDATE vfs_relabels', 'INSERT vfs_relabels', 'UPDATE vfs_grants']
   transaction 2: ['UPDATE vfs_meta', 'UPDATE vfs_entries', 'UPDATE vfs_entries', 'DELETE vfs_relabels', 'UPDATE vfs_meta']
   transaction 3: ['UPDATE vfs_meta']

-- 3. calls that change nothing
revoke of a grant nobody holds: success=True errors=[(<ErrorKind.not_found: 'vfs.not_found'>, <Severity.warning: 'warning'>)] commits=1 revision 10->11
add_member: success=True errors=[] commits=1 revision 11->12
add_member again: success=True errors=[] commits=1 revision 12->13
memberships: [('bob', 'group:eng', 'system')]
remove_member: success=True errors=[] commits=3 revision 13->14
remove_member again: success=True errors=[(<ErrorKind.not_found: 'vfs.not_found'>, <Severity.warning: 'warning'>)] commits=1 revision 14->15
a refused grant: success=False errors=[(<ErrorKind.permission_denied: 'vfs.permission_denied'>, <Severity.error: 'error'>)] commits=0 revision 15->15
revoke bob: success=True errors=[] commits=1 revision 15->16
grants: [('*', '/', 'read_write', 'system', 0), ('alice-granter', '/eng', 'read_write', 'system', 1), ('*', '/eng', 'contribute', 'system', 9)]

-- 4. delete, restore and destroy
carol delete: success=True errors=[] commits=1 revision 16->16
   columns that name carol after the delete: []
carol restore: success=True errors=[] commits=1 revision 16->16
   columns that name carol after the restore: []
carol delete again: success=True errors=[] commits=1 revision 16->16
   columns that name carol after the delete again: []
carol destroy: success=True errors=[] commits=1 revision 16->16
   columns that name carol after the destroy: []
```

What it shows:

- A grant made again replaces the row in place: `bob` on `/eng` went from `read`, by `system`, at revision 2, to `contribute`, by `alice-granter`, at revision 3. Nothing kept the earlier level or the earlier grantor. A grant made again at the same level rewrote `revision` (3 to 4) and `granted_by`.
- A posture change commits its posture row in the first transaction, with the revision bump, the stamp of `*` and the relabel mark; the labels are rewritten in a second; a third finds no mark. The second transaction bumps the revision again when it clears the mark, so each posture change uses two revision numbers and its posture row holds the first.
- A revoke of a grant nobody holds, an `add_member` of a membership that exists and a `remove_member` of one that does not each succeed, commit, and advance the revision with no row changed. A refused grant commits nothing and leaves the revision as it was.
- After a delete, a restore, a second delete and a destroy by `carol-deleter`, no column of any table of the mount holds that name.

## `what_a_history_table_costs_to_scan.py`

It writes the table of the spec's decision 3 as SQLite DDL by hand, keyed on `revision` alone with no other index, fills it with made-up changes spread over ten years, and times the operator's queries. Each time is the best of five after one warm run.

```text
   10,000 rows: 174 bytes a row, 1.7 MiB
   a month's window, no index: 0.91 ms, 82 rows
   one principal, no index: 0.42 ms, 9 rows
   one group's members, no index: 0.48 ms, 55 rows
   a revision range, the key: 0.02 ms, 1001 rows
   plan of the principal query: ['SCAN vfs_rights_history']
   one insert and its commit: 0.972 ms, mean of 200
1,000,000 rows: 183 bytes a row, 174.2 MiB
   a month's window, no index: 129.91 ms, 8219 rows
   one principal, no index: 87.03 ms, 796 rows
   one group's members, no index: 83.62 ms, 6652 rows
   a revision range, the key: 0.02 ms, 1001 rows
   plan of the principal query: ['SCAN vfs_rights_history']
   one insert and its commit: 0.535 ms, mean of 200
```

What it shows: at ten thousand rows, which is a few changes a day for several years, every query an operator asks is under a millisecond with no index. At a million rows, a hundred times the reference deployment's rate for ten years, a scan is about a tenth of a second. The values are made up, with paths of one to six segments and ids of about twenty characters, so the bytes a row will differ with real ones.
