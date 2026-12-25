# What the README's claims do

Captured at `0b0dbfda` on 2026-12-25 by `timeout 240 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-10/what_the_readmes_claims_do.py`.

- version of the probe's tree: 0.0.22
- ops: accept_body add_member chmod copy delete destroy edit exec glob grant grants grep ls mkdir mkedge move read remove_member restore revoke rmedge search set_posture stat traverse tree versions write
- ops that take a request key: copy delete edit grant mkdir mkedge move restore revoke rmedge write
- a file copied across mounts: success=True; rows=['/b/x.md']; errors=['vfs.cross_mount info']
- a directory copied across mounts: success=False; rows=[]; errors=['vfs.cross_mount error']
- a file moved across mounts: success=False; rows=[]; errors=['vfs.cross_mount error']
- a directory moved across mounts: success=False; rows=[]; errors=['vfs.cross_mount error']
- a write outside every mount: success=True; rows=['/note.md']; errors=[]
- `ls /` by the system actor: success=True; rows=['/a', '/b', '/bin', '/dev', '/home', '/mcp', '/note.md', '/trash']; errors=[]
- `ls /proc`: success=False; rows=[]; errors=['vfs.not_found error'] ; `ls /dev`: success=True; rows=['/dev/null', '/dev/stderr', '/dev/stdin', '/dev/stdout']; errors=[]
- an anonymous write beneath `/bin`: success=False; rows=[]; errors=['vfs.permission_denied error']
- an anonymous write beneath `/mcp`: success=False; rows=[]; errors=['vfs.invalid error']
- `edit` of a binary body: success=False; rows=[]; errors=['vfs.wrong_kind error']
- a delete, then the trash: success=True; rows=['/a/d/x.md']; errors=[] | success=True; rows=['/trash/a/d/x.md']; errors=[]
- its restore: success=True; rows=['/a/d/x.md']; errors=[]
- an answer read back from its payload is equal: True
- the async face mounted: TypeError, AsyncVirtualFileSystem is a kernel, not a storage; mount its storages 
- the sync face mounted: TypeError, VirtualFileSystem is a kernel, not a storage; mount its storages inste
- search, in memory, no provider named: success=True; rows=['/a.md']; errors=[] []
- search, SQLite file, no provider named: success=True; rows=['/a.md']; errors=['vfs.unavailable info'] ['Unavailable: no embedding provider is configured; the lexical leg alone answered']
this file system keeps its sessions, jobs and call log in memory, because its root storage names no database for them; they end with this process and no other process sees them. A mount beneath the root is a database: make the root storage a database to keep them there.
- a write through a face that mounts read-only: success=False; rows=[]; errors=['vfs.read_only error']
this file system keeps its sessions, jobs and call log in memory, because its root storage names no database for them; they end with this process and no other process sees them. A mount beneath the root is a database: make the root storage a database to keep them there.
- the same write through a second face, same file: success=True; rows=['/k/a.md']; errors=[]
- a grant and a posture made on the second, read on the first: success=True; rows=['/k/a.md']; errors=[]
- the same read by anonymous: success=False; rows=[]; errors=['vfs.unauthenticated error']
- a mount added with posture none, anonymous `ls`: success=False; rows=[]; errors=['vfs.unauthenticated error']
