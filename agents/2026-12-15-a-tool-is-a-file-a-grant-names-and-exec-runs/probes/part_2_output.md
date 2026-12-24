# What `dev` answers at the meta root and beneath `/.agents`: the output

Run on 2026-12-15 at `2d86fac5`, whose `src/` and `crates/` are those of `dev` at `c279eb26`, by [the probe](part_2_what_dev_answers_at_the_meta_root_and_beneath_agents.py).

```
## What the read verbs answer at a meta root that stores nothing

- stat /.vfs as the system: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- stat /data/.vfs as the system: success=False, failures=[('vfs.not_found', '/data/.vfs')], rows=[]
- stat /.vfs/trash as the system: success=True, rows=[('/.vfs/trash', 'directory')]
- stat /.vfs/sessions as the system: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- ls /.vfs as the system: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- tree /.vfs as the system: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- ls /data/.vfs as the system: success=False, failures=[('vfs.not_found', '/data/.vfs')], rows=[]
- tree /data/.vfs as the system: success=False, failures=[('vfs.not_found', '/data/.vfs')], rows=[]
- ls /.vfs limit=1 as the system: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- read /.vfs as the system: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- glob * scoped to /.vfs as the system: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- stat /.vfs as ann: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- stat /data/.vfs as ann: success=False, failures=[('vfs.not_found', '/data/.vfs')], rows=[]
- stat /.vfs/trash as ann: success=True, rows=[('/.vfs/trash', 'directory')]
- stat /.vfs/sessions as ann: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- ls /.vfs as ann: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- tree /.vfs as ann: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- ls /data/.vfs as ann: success=False, failures=[('vfs.not_found', '/data/.vfs')], rows=[]
- tree /data/.vfs as ann: success=False, failures=[('vfs.not_found', '/data/.vfs')], rows=[]
- ls /.vfs limit=1 as ann: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- read /.vfs as ann: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- glob * scoped to /.vfs as ann: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]

## The same under a root posture of `none`, for a caller who holds nothing and a caller with no name

- set_posture / none: success=True
- stat /.vfs as ann: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- ls /.vfs as ann: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- stat /.vfs/trash as ann: success=True, rows=[('/.vfs/trash', 'directory')]
- ls /.vfs/trash as ann: success=True, rows=[]
- stat /.vfs as no name: success=False, failures=[('vfs.unauthenticated', '/.vfs')], rows=[]
- ls /.vfs as no name: success=False, failures=[('vfs.unauthenticated', '/.vfs')], rows=[]
- stat /.vfs/trash as no name: success=False, failures=[('vfs.unauthenticated', '/')], rows=[]
- ls /.vfs/trash as no name: success=False, failures=[('vfs.unauthenticated', '/')], rows=[]

## Whether a face still stores a row beneath a meta root, and whether the storage itself does

- write /.vfs/bin/x through the face: success=False, failures=[('vfs.invalid', '/.vfs/bin/x')], rows=[]
- write /data/.vfs/bin/x through the face: success=False, failures=[('vfs.invalid', '/data/.vfs/bin/x')], rows=[]
- mkdir /.vfs/other through the face: success=False, failures=[('vfs.invalid', '/.vfs/other')], rows=[]
- write /.vfs/bin/x on the mounted storage itself: success=True, rows=[('/.vfs/bin/x', 'file')]
- stat /data/.vfs once a row is stored beneath it: success=True, rows=[('/data/.vfs', 'directory')]
- ls /data/.vfs once a row is stored beneath it: success=True, rows=[('/data/.vfs/bin', 'directory'), ('/data/.vfs/trash', 'directory')]
- tree /data/.vfs once a row is stored beneath it: success=True, rows=[('/data/.vfs/bin', 'directory'), ('/data/.vfs/bin/x', 'file')]
- ls /data/.vfs limit=1: success=True, rows=[('/data/.vfs/bin', 'directory')], next_after='/data/.vfs/bin'
- ls /data: success=True, rows=[]

## What a WebAssembly header is sniffed as

- sniff_mime of a core module's eight bytes: 'application/octet-stream'
- sniff_mime of a component's eight bytes: 'application/octet-stream'
- write a core module as bytes at /m.wasm: success=True, rows=[('/m.wasm', 'file')]
- /m.wasm reads back the media type: ['application/octet-stream']

## What `/.agents` still reserves

- /.agents: is_reserved_directory=True, parse_kind='directory'
- /.agents/tools: is_reserved_directory=True, parse_kind='directory'
- /.agents/tools/word_count: is_reserved_directory=True, parse_kind='directory'
- /.agents/skills/pdf: is_reserved_directory=True, parse_kind='directory'
- /.agents/x: is_reserved_directory=False, parse_kind='directory'
- write /.agents/tools/word_count/TOOL.md with parents: success=True, rows=[('/.agents/tools/word_count/TOOL.md', 'file')]
- write a file at /.agents/tools: success=False, failures=[('vfs.invalid', 'None')], rows=[]
- check_session_id('.agents'): refused, Invalid: a session id may not be '.agents', the name of a mount's tools and skills
- check_session_id('.vfs'): refused, Invalid: a session id may not be '.vfs', the name of a mount's reserved tree
- check_session_id('.git'): lawful

## Where a skill's entries are projected

- /.agents/skills/pdf-processing (directory)
- /.agents/skills/pdf-processing/SKILL.md (file)
```
