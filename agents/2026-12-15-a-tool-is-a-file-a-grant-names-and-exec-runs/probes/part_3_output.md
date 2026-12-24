# What `holds` costs for one path and for many: the output

Run on 2026-12-15 at `a85fe65f`, whose `src/` and `crates/` are those of `dev` at `c279eb26`, by [the probe](part_3_what_holds_costs_for_one_path_and_for_many.py). Each count of statements includes the `BEGIN` of the read session.

```
## What one `holds` issues, after one warm call

- as the system: success=True, 2 statements, reads=['SELECT vfs_grants']
- as ann: success=True, 4 statements, reads=['SELECT vfs_principal_revisions', 'SELECT vfs_relabels', 'SELECT vfs_grants']
- as no name: success=True, 7 statements, reads=['SELECT vfs_meta', 'SELECT vfs_principal_revisions', 'SELECT vfs_relabels', 'SELECT vfs_grants', 'SELECT vfs_meta', 'SELECT vfs_grants']

## What asking once a name costs

- 1 names as ann: 4 statements, 3 of them reads
- 10 names as ann: 40 statements, 30 of them reads
- 200 names as ann: 800 statements, 600 of them reads

## The distinct posture keys of many names beneath one directory

- 3 names beneath /.vfs/bin: 6 distinct keys
- 1000 names beneath /.vfs/bin: 1003 distinct keys
- 10000 names beneath /.vfs/bin: 10003 distinct keys
- 10000 tools of 64 servers beneath /.vfs/mcp/<server>/tools: 10131 distinct keys
- the membership budget of this storage: 32668

## The highest rung read by repeated `holds`, for a name with a row and names with none

- /.vfs/bin/publish: the system=read_write, ann=contribute, no name=list
- /.vfs/bin/report: the system=read_write, ann=read, no name=list
- /.vfs/bin/other: the system=read_write, ann=list, no name=list
- /.vfs/mcp/x/tools/t: the system=read_write, ann=none, no name=none
- /docs/a.md: the system=read_write, ann=read, no name=none
- /docs/b.md: the system=read_write, ann=none, no name=none
- ann asked for read at /.vfs/bin/other, where ann holds list: ['vfs.permission_denied']
- ann asked for read at /docs/b.md, where ann holds none: ['vfs.not_found']
- no name asked for read at /docs/b.md: ['vfs.unauthenticated']
- the storage has holds_all: False; rungs_at: False
```
