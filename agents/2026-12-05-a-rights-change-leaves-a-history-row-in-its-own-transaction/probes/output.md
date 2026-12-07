# What the probes printed

The first two probes were run on 2026-12-05 on macOS (arm64) with Python 3.13.11, SQLAlchemy 2.0.52 and SQLite 3.50.4, from the branch `the-rights-history-spec-is-written-out` at `a9867c86`, against the tree's built environment. No Postgres server was reached.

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

## `what_an_unstorable_name_does_today.py`

Run on 2026-12-05 for the answer to the spec review, on macOS (arm64) with Python 3.13.11, SQLAlchemy 2.0.52 and SQLite 3.50.4, from the branch `the-rights-history-spec-answers-its-review` at `4ae38934`, against the tree's built environment, whose `src/` was the same. No Postgres server was reached. It builds authorities through the in-process doors whose actor, subject, kind or source identity holds a NUL, an unpaired surrogate or more characters than the column, and has each make a grant, a posture change, a create and an overwrite on a SQLite file mount; it calls the storage directly, as the kernel's `_storage_answer` does. One line of 300 characters is shortened below; nothing else is changed.

```text
-- 1. which in-process doors build such an authority
build Authority.of(Principal(sub with NUL)): built
build Authority.of(Principal(sub with unpaired surrogate)): built
build Authority.of(Principal(sub of 300 characters)): built
build Authority.of(Principal(kind of 25 characters)): built
build Authority.of(source_identity with NUL): built
build Authority.of(source_identity with surrogate): built
build Authority.of(source_identity of 300): built
build on_behalf_of(subject with NUL): built
build on_behalf_of(subject with surrogate): built
build on_behalf_of(subject of 300): built
posture at /: [('*', '/', 'read_write')]

-- 2. a grant by each, under the open posture every caller holds read_write by
grant by Authority.of(Principal(sub with NUL)): success=True errors=[]
grant by Authority.of(Principal(sub with unpaired surrogate)): RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 4: surrogates not allowed
grant by Authority.of(Principal(sub of 300 characters)): success=True errors=[]
grant by Authority.of(Principal(kind of 25 characters)): success=True errors=[]
grant by Authority.of(source_identity with NUL): success=True errors=[]
grant by Authority.of(source_identity with surrogate): success=True errors=[]
grant by Authority.of(source_identity of 300): success=True errors=[]
grant by on_behalf_of(subject with NUL): success=True errors=[]
grant by on_behalf_of(subject with surrogate): RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 4: surrogates not allowed
grant by on_behalf_of(subject of 300): success=True errors=[]
grant rows on /g (grantee, length of granted_by, granted_by):
    ('grantee-0', 3, 'nul\x00name')
    ('grantee-2', 300, 'aaa…' (300 characters, shortened here))
    ('grantee-3', 6, 'kinder')
    ('grantee-4', 6, 'si-nul')
    ('grantee-5', 6, 'si-sur')
    ('grantee-6', 7, 'si-long')
    ('grantee-7', 3, 'bot')
    ('grantee-9', 3, 'bot')

-- 3. a grant to a grantee whose own name is unstorable, by the system actor
grant to a grantee with NUL: success=True errors=[]
grant to a grantee with surrogate: RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 4: surrogates not allowed

-- 4. a posture change by each
set_posture by Authority.of(Principal(sub with NUL)): success=True errors=[]
set_posture by Authority.of(Principal(sub with unpaired surrogate)): RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 4: surrogates not allowed

-- 5. a create, then an overwrite that mints a version, by each
create by Authority.of(Principal(sub with NUL)): success=True errors=[]
overwrite by Authority.of(Principal(sub with NUL)): success=True errors=[]
create by Authority.of(Principal(sub with unpaired surrogate)): RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 4: surrogates not allowed
overwrite by Authority.of(Principal(sub with unpaired surrogate)): RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 4: surrogates not allowed
create by Authority.of(Principal(sub of 300 characters)): success=True errors=[]
overwrite by Authority.of(Principal(sub of 300 characters)): success=True errors=[]
create by Authority.of(Principal(kind of 25 characters)): success=True errors=[]
overwrite by Authority.of(Principal(kind of 25 characters)): success=True errors=[]
create by Authority.of(source_identity with NUL): success=True errors=[]
overwrite by Authority.of(source_identity with NUL): success=True errors=[]
create by Authority.of(source_identity with surrogate): success=True errors=[]
overwrite by Authority.of(source_identity with surrogate): RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 4: surrogates not allowed
create by Authority.of(source_identity of 300): success=True errors=[]
overwrite by Authority.of(source_identity of 300): success=True errors=[]
create by on_behalf_of(subject with NUL): success=True errors=[]
overwrite by on_behalf_of(subject with NUL): success=True errors=[]
create by on_behalf_of(subject with surrogate): RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 4: surrogates not allowed
overwrite by on_behalf_of(subject with surrogate): RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 4: surrogates not allowed
create by on_behalf_of(subject of 300): success=True errors=[]
overwrite by on_behalf_of(subject of 300): success=True errors=[]
version rows (actor length, source_identity length): [(3, None), (300, None), (6, None), (6, 3), (7, 300), (3, None), (3, None)]
version subjects (length): [(3,), (300,), (6,), (6,), (7,), (3,), (5,), (300,), (5,)]
owner_id lengths: [(300,), (6,), (3,), (7,), (6,), (6,)]

-- 6. which statements of a grant and a revoke carry the caller's names as binds
grant by the marked authority: success=True errors=[]
revoke by the marked authority: success=True errors=[]
    SELECT vfs_memberships.principal_id, vfs_memberships.group_id ... carries ['subject-marker']
    SELECT max(vfs_principal_revisions.revision) AS ... carries ['subject-marker']
    SELECT vfs_grants.principal_id, vfs_grants.path_prefix, ... carries ['subject-marker']
    UPDATE vfs_grants SET ... carries ['actor-marker']
    INSERT INTO vfs_grants ... carries ['actor-marker']
    SELECT vfs_memberships.principal_id, vfs_memberships.group_id ... carries ['subject-marker']
    SELECT max(vfs_principal_revisions.revision) AS ... carries ['subject-marker']
    SELECT vfs_grants.principal_id, vfs_grants.path_prefix, ... carries ['subject-marker']

-- 7. what the decided subjects encoding makes of each name
   NUL: '["nul\\u0000name"]', NUL character present=False, encodes as UTF-8
   surrogate: '["lone\ud800name"]', NUL character present=False, does not encode as UTF-8
```

What it shows:

- `Authority.of` and `Authority.on_behalf_of` build an authority whose actor or subject holds a NUL, an unpaired surrogate or 300 characters, whose actor's `kind` is 25 characters, and whose source identity is any of the three. Only the token door refuses such names (`src/vfs/authority.py:416-424`).
- On SQLite a NUL and a name past the column's width are stored as given: `granted_by`, `owner_id`, `vfs_versions.actor`, `vfs_versions.source_identity` and `vfs_version_subjects.principal_id` each held a 300-character name, and `granted_by` held the NUL whole. SQLite enforces no width.
- On SQLite an unpaired surrogate does not answer with a Result: the driver cannot encode it, `UnicodeEncodeError` is raised out of the storage method, and the kernel's `_storage_answer` raises every exception that is not a `TransportError` (`src/vfs/base.py:3003-3004`). It happens wherever the name becomes a bind: an actor's name in `granted_by` and `owner_id`; a subject's name in the gate's reads, so for every gated verb; a source identity in a version row.
- A grant and a revoke by a named caller send each subject's name as a bind of three reads of the gate. A grant sends the actor's name as `granted_by`. A revoke sends neither the actor's name nor the source identity, and no rights verb sends the source identity or the actor's kind.
- The subjects as the spec encodes them, `json.dumps(..., ensure_ascii=False)`, write a NUL as the six characters `\u0000`, which any text column holds, and leave an unpaired surrogate as it is, which no engine's UTF-8 text holds.
