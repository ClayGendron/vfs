# Probe outputs on `dev` at `4cfbc4a`

All four probes below were executed on 2026-12-10 against `dev` at `4cfbc4a26de59701f7433f63fc6595655225bd0d` using `uv run python`.

## 1. `probes/verb_surface_and_statements.py`

Command: `timeout 30 uv run python agents/2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/probes/verb_surface_and_statements.py`

```text
=== 1. WRITE_GATED_OPS surface at 4cfbc4a ===
MUTATING_OPS (11): ['chmod', 'copy', 'delete', 'destroy', 'edit', 'mkdir', 'mkedge', 'move', 'restore', 'rmedge', 'write']
MODE_OPS (1): ['chmod']
GRANT_WRITE_OPS (5): ['add_member', 'grant', 'remove_member', 'revoke', 'set_posture']
WRITE_GATED_OPS (16): ['add_member', 'chmod', 'copy', 'delete', 'destroy', 'edit', 'grant', 'mkdir', 'mkedge', 'move', 'remove_member', 'restore', 'revoke', 'rmedge', 'set_posture', 'write']

=== 2. All 16 mutating verbs: passing vs refused statements & refusal shapes ===
write(ok)                  total=15 pre_write= 8 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'INSERT', 'INSERT', 'INSERT', 'INSERT', 'UPDATE', 'SELECT', 'SELECT'] -> OK
write(denied)              total= 6 pre_write= 6 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied')
write(bodiless+denied)     total= 0 pre_write= 0 verbs=[] -> error:vfs.invalid(path=/work/a.md, target=None, data_keys=[], message='Invalid: a file write needs a body: content or data')
write(append 2 files)      total= 0 pre_write= 0 verbs=[] -> error:vfs.invalid(path=None, target=None, data_keys=[], message='Invalid: an append takes one file')
write(append+executable)   total= 0 pre_write= 0 verbs=[] -> error:vfs.invalid(path=None, target=None, data_keys=[], message="Invalid: an append keeps the file's executable bit; chmod sets it")
write(append+ABSENT)       total= 0 pre_write= 0 verbs=[] -> error:vfs.invalid(path=None, target=None, data_keys=[], message='Invalid: an append takes no ABSENT: an append to an absent path already creates it')
edit(ok)                   total=14 pre_write= 6 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'UPDATE', 'SELECT', 'INSERT', 'INSERT', 'DELETE', 'DELETE', 'INSERT', 'SELECT'] -> OK
edit(denied)               total= 6 pre_write= 6 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied')
chmod(ok)                  total= 8 pre_write= 6 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'UPDATE', 'SELECT'] -> OK
chmod(denied)              total= 7 pre_write= 7 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied')
delete(ok)                 total=10 pre_write= 7 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'UPDATE', 'UPDATE', 'SELECT'] -> OK
delete(denied)             total= 7 pre_write= 7 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied')
restore(ok)                total=11 pre_write= 6 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'WITH', 'UPDATE', 'UPDATE', 'UPDATE', 'SELECT', 'SELECT'] -> OK
restore(hidden)            total=11 pre_write=11 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'WITH', 'WITH', 'SELECT', 'SELECT', 'WITH', 'WITH'] -> error:vfs.not_found(path=/work/del.md, target=None, data_keys=[], message='Not found')
destroy(trash ok)          total=18 pre_write= 7 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'WITH', 'SELECT', 'SELECT', 'DELETE', 'DELETE', 'DELETE', 'DELETE', 'DELETE', 'DELETE', 'DELETE', 'DELETE', 'DELETE', 'SELECT', 'SELECT'] -> OK
destroy(trash hidden)      total= 5 pre_write= 5 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'WITH'] -> error:vfs.not_found(path=/.vfs/trash/work/del.md, target=None, data_keys=[], message='Not found')
destroy(bad addr)          total= 0 pre_write= 0 verbs=[] -> error:vfs.invalid(path=/work/a.md, target=None, data_keys=[], message='Invalid: destroy acts on the trash: delete the entry, then destroy `/.vfs/trash/<path>`')
mkdir(ok)                  total=14 pre_write= 8 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'INSERT', 'INSERT', 'INSERT', 'UPDATE', 'SELECT', 'SELECT'] -> OK
mkdir(denied)              total= 6 pre_write= 6 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.permission_denied(path=/work/sub, target=None, data_keys=[], message='Permission denied')
move(ok)                   total=24 pre_write=16 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'UPDATE', 'UPDATE', 'SELECT', 'UPDATE', 'UPDATE', 'SELECT', 'SELECT', 'SELECT'] -> OK
move(denied)               total= 9 pre_write= 9 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied'); error:vfs.permission_denied(path=/work/a2.md, target=None, data_keys=[], message='Permission denied')
copy(ok)                   total=23 pre_write=14 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'INSERT', 'INSERT', 'INSERT', 'SELECT', 'INSERT', 'UPDATE', 'SELECT', 'SELECT', 'SELECT'] -> OK
copy(denied)               total= 8 pre_write= 8 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.permission_denied(path=/work/a2.md, target=None, data_keys=[], message='Permission denied')
mkedge(ok)                 total=10 pre_write= 8 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'INSERT', 'SELECT'] -> OK
mkedge(denied)             total= 8 pre_write= 8 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'WITH'] -> error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied'); error:vfs.not_found(path=/work/b.md, target=None, data_keys=[], message='Not found')
rmedge(ok)                 total=10 pre_write= 8 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'DELETE', 'SELECT'] -> OK
rmedge(denied)             total= 6 pre_write= 6 verbs=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied')
grant(ok)                  total=12 pre_write= 0 verbs=['UPDATE', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'UPDATE', 'INSERT', 'UPDATE', 'INSERT'] -> OK
grant(denied)              total= 8 pre_write= 0 verbs=['UPDATE', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied')
grant(bad principal)       total= 7 pre_write= 0 verbs=['UPDATE', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.invalid(path=None, target=None, data_keys=[], message="Invalid: grant: '*' is not a grantable principal id")
revoke(ok)                 total=10 pre_write= 0 verbs=['UPDATE', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'DELETE', 'UPDATE'] -> OK
revoke(denied)             total= 8 pre_write= 0 verbs=['UPDATE', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied')
set_posture(ok)            total=27 pre_write= 0 verbs=['UPDATE', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'UPDATE', 'UPDATE', 'INSERT', 'UPDATE', 'INSERT', 'UPDATE', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'UPDATE', 'UPDATE', 'DELETE', 'UPDATE', 'SELECT', 'UPDATE', 'SELECT', 'SELECT'] -> OK
set_posture(denied)        total= 8 pre_write= 0 verbs=['UPDATE', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT'] -> error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied')
add_member(denied)         total= 0 pre_write= 0 verbs=[] -> error:vfs.permission_denied(path=None, target=None, data_keys=[], message='Permission denied: add_member is reserved to the system actor')
remove_member(denied)      total= 0 pre_write= 0 verbs=[] -> error:vfs.permission_denied(path=None, target=None, data_keys=[], message='Permission denied: remove_member is reserved to the system actor')
add_member(anon)           total= 0 pre_write= 0 verbs=[] -> error:vfs.permission_denied(path=None, target=None, data_keys=[], message='Permission denied: add_member is reserved to the system actor')

=== 3. Detailed SQL sequences: chmod, refused restore (1 target), mixed restore, destroy head ===
chmod(ok) (8 stmts, success=True):
   1. [SELECT] SELECT vfs_meta.grant_revision FROM vfs_meta WHERE vfs_meta.id = ?
   2. [SELECT] SELECT max(vfs_principal_revisions.revision) AS max_1 FROM vfs_principal_revisions WHERE vfs_principal_revisio
   3. [SELECT] SELECT vfs_relabels.path_prefix, vfs_relabels.revision FROM vfs_relabels ORDER BY vfs_relabels.path_prefix
   4. [SELECT] SELECT vfs_entries.entry_id, vfs_entries.path, vfs_entries.kind, vfs_entries.version, vfs_entries.executable, 
   5. [SELECT] SELECT vfs_entries.path, vfs_entries.kind, vfs_entries.deleted_at, vfs_entries.everyone_level, vfs_entries.own
   6. [SELECT] SELECT vfs_grants.path_prefix, vfs_grants.level FROM vfs_grants WHERE vfs_grants.principal_id = ? AND vfs_gran
   7. [UPDATE] UPDATE vfs_entries SET version=(vfs_entries.version + ?), executable=?, updated_at=? WHERE vfs_entries.entry_i
   8. [SELECT] SELECT max(vfs_principal_revisions.revision) AS max_1 FROM vfs_principal_revisions WHERE vfs_principal_revisio
chmod(denied) (7 stmts, error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied')):
   1. [SELECT] SELECT vfs_meta.grant_revision FROM vfs_meta WHERE vfs_meta.id = ?
   2. [SELECT] SELECT max(vfs_principal_revisions.revision) AS max_1 FROM vfs_principal_revisions WHERE vfs_principal_revisio
   3. [SELECT] SELECT vfs_relabels.path_prefix, vfs_relabels.revision FROM vfs_relabels ORDER BY vfs_relabels.path_prefix
   4. [SELECT] SELECT vfs_entries.entry_id, vfs_entries.path, vfs_entries.kind, vfs_entries.version, vfs_entries.executable, 
   5. [SELECT] SELECT vfs_entries.path, vfs_entries.kind, vfs_entries.deleted_at, vfs_entries.everyone_level, vfs_entries.own
   6. [SELECT] SELECT vfs_entries.path FROM vfs_entries WHERE vfs_entries.path IN (?) AND vfs_entries.deleted_at IS NULL
   7. [SELECT] SELECT vfs_grants.path_prefix, vfs_grants.level FROM vfs_grants WHERE vfs_grants.principal_id = ? AND vfs_gran
restore(1 hidden target) (12 stmts, error:vfs.not_found(path=/work, target=/work/b.md, data_keys=['vfs.target'], message='Not found')):
   1. [SELECT] SELECT vfs_lock.id FROM vfs_lock WHERE vfs_lock.id = ?
   2. [SELECT] SELECT vfs_meta.grant_revision FROM vfs_meta WHERE vfs_meta.id = ?
   3. [SELECT] SELECT max(vfs_principal_revisions.revision) AS max_1 FROM vfs_principal_revisions WHERE vfs_principal_revisio
   4. [SELECT] SELECT vfs_relabels.path_prefix, vfs_relabels.revision FROM vfs_relabels ORDER BY vfs_relabels.path_prefix
   5. [SELECT] SELECT vfs_entries.entry_id, vfs_entries.parent_id, vfs_entries.path, vfs_entries.name, vfs_entries.kind, vfs_
   6. [WITH] WITH targets(p) AS (VALUES (?), (?)) SELECT vfs_entries.entry_id, vfs_entries.parent_id, vfs_entries.path, vfs
   7. [WITH] WITH targets(p) AS (VALUES (?)) SELECT vfs_entries.entry_id, vfs_entries.parent_id, vfs_entries.path, vfs_entr
   8. [SELECT] SELECT vfs_entries.path, vfs_entries.kind, vfs_entries.deleted_at, vfs_entries.everyone_level, vfs_entries.own
   9. [SELECT] SELECT vfs_entries.path FROM vfs_entries WHERE vfs_entries.path IN (?) AND vfs_entries.deleted_at IS NULL
  10. [WITH] WITH doors(p) AS (VALUES (?)) SELECT doors.p FROM doors WHERE EXISTS (SELECT r.id FROM vfs_entries AS r WHERE 
  11. [WITH] WITH doors(p) AS (VALUES (?)) SELECT doors.p FROM doors WHERE EXISTS (SELECT r.id FROM vfs_entries AS r WHERE 
  12. [WITH] WITH targets(p) AS (VALUES (?)) SELECT vfs_entries.path, vfs_entries.deleted_at, vfs_entries.owner_id, vfs_ent
mixed restore (denied-then-stale): error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied'); error:vfs.conflict(path=/work/mine.md, target=None, data_keys=['version', 'vid'], message='Conflict: the vid required is not the vid of what is stored')
mixed restore (stale-then-denied): error:vfs.conflict(path=/work/mine.md, target=None, data_keys=['version', 'vid'], message='Conflict: the vid required is not the vid of what is stored'); error:vfs.permission_denied(path=/work/a.md, target=None, data_keys=[], message='Permission denied')
destroy(TRASH_ROOT, expired row label<read_write) (7 stmts, error:vfs.permission_denied(path=/.vfs/trash, target=None, data_keys=[], message='Permission denied')):
   1. [SELECT] SELECT vfs_lock.id FROM vfs_lock WHERE vfs_lock.id = ?
   2. [SELECT] SELECT vfs_meta.grant_revision FROM vfs_meta WHERE vfs_meta.id = ?
   3. [SELECT] SELECT max(vfs_principal_revisions.revision) AS max_1 FROM vfs_principal_revisions WHERE vfs_principal_revisio
   4. [SELECT] SELECT vfs_relabels.path_prefix, vfs_relabels.revision FROM vfs_relabels ORDER BY vfs_relabels.path_prefix
   5. [SELECT] SELECT vfs_grants.path_prefix FROM vfs_grants WHERE vfs_grants.principal_id = ? AND vfs_grants.level != ? LIMI
   6. [SELECT] SELECT vfs_entries.entry_id, vfs_entries.parent_id, vfs_entries.path, vfs_entries.name, vfs_entries.kind, vfs_
   7. [SELECT] SELECT vfs_entries.entry_id, vfs_entries.everyone_level FROM vfs_entries WHERE vfs_entries.trash_root_id IN (?
```

## 2. `probes/restore_statements.py`

Command: `timeout 15 uv run python agents/2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/probes/restore_statements.py`

```text
visible file      1 targets:    11 statements,     6 before the first write; success
visible file     10 targets:    11 statements,     6 before the first write; success
visible file    100 targets:    11 statements,     6 before the first write; success
hidden file       1 targets:    11 statements,    11 before the first write; 1 refusals
hidden file      10 targets:    47 statements,    47 before the first write; 10 refusals
hidden file     100 targets:   407 statements,   407 before the first write; 100 refusals
directory         1 targets:    12 statements,     7 before the first write; success
directory        10 targets:    12 statements,     7 before the first write; success
directory       100 targets:    12 statements,     7 before the first write; success
```

## 3. `probes/per_target_growth.py`

Command: `timeout 60 uv run python agents/2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/probes/per_target_growth.py`

```text
=== Write gate scaling (named caller with cached read_write grant on /work) ===
write     1 files: proof= 4 SELECTs, verb_total=15, verb_pre_write= 8
write    10 files: proof= 4 SELECTs, verb_total=15, verb_pre_write= 8
write   100 files: proof= 4 SELECTs, verb_total=15, verb_pre_write= 8
write  1000 files: proof= 4 SELECTs
write 10000 files: proof= 4 SELECTs

=== Per-target statement counts before first write: open_no_grant ===
  edit                     N=1: pre_write=6 (total=14), N=10: pre_write=6 (total=14), N=100: pre_write=6 (total=14)
  chmod                    N=1: pre_write=6 (total=8), N=10: pre_write=6 (total=8), N=100: pre_write=6 (total=8)
  delete_dir_cascade       N=1: pre_write=8 (total=14), N=10: pre_write=17 (total=32), N=100: pre_write=107 (total=212)
  delete_file_nocascade    N=1: pre_write=8 (total=11), N=10: pre_write=8 (total=11), N=100: pre_write=8 (total=11)
  restore_dir              N=1: pre_write=8 (total=13), N=10: pre_write=17 (total=22), N=100: pre_write=107 (total=112)
  restore_file             N=1: pre_write=6 (total=11), N=10: pre_write=6 (total=11), N=100: pre_write=6 (total=11)
  move                     N=1: pre_write=17 (total=28), N=10: pre_write=44 (total=163), N=100: pre_write=314 (total=1513)
  copy                     N=1: pre_write=15 (total=24), N=10: pre_write=42 (total=141), N=100: pre_write=312 (total=1311)
  mkedge                   N=1: pre_write=8 (total=10), N=10: pre_write=8 (total=10), N=100: pre_write=8 (total=10)
  rmedge                   N=1: pre_write=8 (total=10), N=10: pre_write=8 (total=10), N=100: pre_write=8 (total=10)

=== Per-target statement counts before first write: granted ===
  edit                     N=1: pre_write=6 (total=14), N=10: pre_write=6 (total=14), N=100: pre_write=6 (total=14)
  chmod                    N=1: pre_write=6 (total=8), N=10: pre_write=6 (total=8), N=100: pre_write=6 (total=8)
  delete_dir_cascade       N=1: pre_write=7 (total=12), N=10: pre_write=7 (total=12), N=100: pre_write=7 (total=12)
  delete_file_nocascade    N=1: pre_write=8 (total=11), N=10: pre_write=8 (total=11), N=100: pre_write=8 (total=11)
  restore_dir              N=1: pre_write=7 (total=12), N=10: pre_write=7 (total=12), N=100: pre_write=7 (total=12)
  restore_file             N=1: pre_write=6 (total=11), N=10: pre_write=6 (total=11), N=100: pre_write=6 (total=11)
  move                     N=1: pre_write=16 (total=27), N=10: pre_write=16 (total=153), N=100: pre_write=16 (total=1413)
  copy                     N=1: pre_write=14 (total=23), N=10: pre_write=14 (total=131), N=100: pre_write=14 (total=1211)
  mkedge                   N=1: pre_write=8 (total=10), N=10: pre_write=8 (total=10), N=100: pre_write=8 (total=10)
  rmedge                   N=1: pre_write=8 (total=10), N=10: pre_write=8 (total=10), N=100: pre_write=8 (total=10)
```

## 4. `probes/chained_transfers.py`

Command: `timeout 20 uv run python agents/2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/probes/chained_transfers.py`

```text
Case A [memory copy]: gate_only=[], verb_success=False, writes_before_rollback=5, total_stmts=30, rolled_back=True, errors=[('vfs.permission_denied', '/work/c/sub', None, 'Permission denied')]
Case A [memory move]: gate_only=[], verb_success=False, writes_before_rollback=9, total_stmts=38, rolled_back=True, errors=[('vfs.permission_denied', '/work/c/sub', None, 'Permission denied')]
Case A [sqlite copy]: gate_only=[], verb_success=False, writes_before_rollback=5, total_stmts=30, rolled_back=True, errors=[('vfs.permission_denied', '/work/c/sub', None, 'Permission denied')]
Case A [sqlite move]: gate_only=[], verb_success=False, writes_before_rollback=9, total_stmts=38, rolled_back=True, errors=[('vfs.permission_denied', '/work/c/sub', None, 'Permission denied')]
Case B [interleaved exists + admit_created]: gate_only=[], verb_errors=[('vfs.exists', '/work/occ', '/work/a/sub/f.md'), ('vfs.permission_denied', '/work/c/sub', None)]
Case C [chained move lowering label -> admit()]: gate_only=[], verb_success=False, verb_errors=[('vfs.conflict', 'None', "Conflict: move kept losing to concurrent changes: a row it acts on is beyond the caller's rights as it now stands")]
```
