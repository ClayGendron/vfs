# Which verbs reach a storage that lacks them, on the regrouped copy

## Every verb but `exec`, called at the paths of a storage of three methods, by the system

- write: success=False ['vfs.unsupported']; storage calls []
- mkdir: success=False ['vfs.unsupported']; storage calls []
- delete: success=False ['vfs.unsupported']; storage calls []
- move: success=False ['vfs.unsupported']; storage calls []
- copy: success=False ['vfs.unsupported']; storage calls []
- chmod: success=False ['vfs.unsupported']; storage calls []
- glob: success=False ['vfs.unsupported']; storage calls []
- grep: success=False ['vfs.unsupported']; storage calls []
- search: success=False ['vfs.unsupported']; storage calls []
- traverse: success=False ['vfs.unsupported']; storage calls []
- mkedge: success=False ['vfs.unsupported']; storage calls []
- rmedge: success=False ['vfs.unsupported']; storage calls []
- versions: success=False ['vfs.unsupported']; storage calls []
- accept_body: success=False ['vfs.unsupported']; storage calls []
- restore: success=False ['vfs.unsupported']; storage calls []
- destroy: success=False ['vfs.unsupported']; storage calls []
- grant: success=False ['vfs.unsupported']; storage calls []
- revoke: success=False ['vfs.unsupported']; storage calls []
- grants: success=False ['vfs.unsupported']; storage calls []
- set_posture: success=False ['vfs.unsupported']; storage calls []
- add_member: success=False ['vfs.unsupported']; storage calls []
- remove_member: success=False ['vfs.unsupported']; storage calls []
- tree: success=False ['vfs.unsupported']; storage calls []
- edit: success=False ['vfs.unsupported']; storage calls []

## Every verb but `exec`, called at the paths of a storage of three methods, by a named caller

- write: success=False ['vfs.unsupported']; storage calls []
- mkdir: success=False ['vfs.unsupported']; storage calls []
- delete: success=False ['vfs.unsupported']; storage calls []
- move: success=False ['vfs.unsupported']; storage calls []
- copy: success=False ['vfs.unsupported']; storage calls []
- chmod: success=False ['vfs.unsupported']; storage calls []
- glob: success=False ['vfs.unsupported']; storage calls []
- grep: success=False ['vfs.unsupported']; storage calls []
- search: success=False ['vfs.unsupported']; storage calls []
- traverse: success=False ['vfs.unsupported']; storage calls []
- mkedge: success=False ['vfs.unsupported']; storage calls []
- rmedge: success=False ['vfs.unsupported']; storage calls []
- versions: success=False ['vfs.unsupported']; storage calls []
- accept_body: success=False ['vfs.permission_denied']; storage calls []
- restore: success=False ['vfs.unsupported']; storage calls []
- destroy: success=False ['vfs.unsupported']; storage calls []
- grant: success=False ['vfs.unsupported']; storage calls []
- revoke: success=False ['vfs.unsupported']; storage calls []
- grants: success=False ['vfs.unsupported']; storage calls []
- set_posture: success=False ['vfs.unsupported']; storage calls []
- add_member: success=False ['vfs.unsupported']; storage calls []
- remove_member: success=False ['vfs.unsupported']; storage calls []
- tree: success=False ['vfs.unsupported']; storage calls []
- edit: success=False ['vfs.unsupported']; storage calls []

## The two verbs made of a read, and what stands beside them

- exec /docs/hello.sh by a named caller: exit=0 stdout='hello\n' success=True rows=[] errors=[]; calls of the thin storage {'read': 1}
- exec /docs/plain.sh, whose row has no executable bit: exit=126 stdout='' success=False rows=[] errors=[('vfs.permission_denied', '/docs/plain.sh', 'error', 'Permission denied: the file does not carry the executable bit')]; calls of the thin storage {'read': 1}
- copy of a file from /docs to /: success=True rows=['/copied.md'] errors=[('vfs.cross_mount', '/', 'info', 'Crosses a mount boundary: 1 of 1 pairs copied, each as a read of the source mount and a write of this one')]; calls of the thin storage {'read': 2}
- copy of a file from / into /other, which declares no copy: success=True rows=['/other/c.md'] errors=[('vfs.cross_mount', '/other', 'info', 'Crosses a mount boundary: 1 of 1 pairs copied, each as a read of the source mount and a write of this one')]; calls of the thin storage {}
- copy of a file within /other: success=False rows=[] errors=[('vfs.unsupported', '/other', 'error', "Unsupported: operation 'copy' is not declared by the storage mounted here")]; calls of the thin storage {}
- copy of a file from / into /docs: success=False rows=[] errors=[('vfs.unsupported', '/docs', 'error', "Unsupported: operation 'write' is not declared by the storage mounted here")]; calls of the thin storage {}
- copy of a directory from /docs to /: success=False rows=[] errors=[('vfs.cross_mount', '/docs/guide', 'error', 'Crosses a mount boundary: a directory does not cross a mount boundary; copy its files')]; calls of the thin storage {'read': 1}
- move of a file from /docs to /: success=False rows=[] errors=[('vfs.cross_mount', '/docs/notes.md', 'error', 'Crosses a mount boundary: a move stays within one mount; copy each file, then delete the source')]; calls of the thin storage {}

## `tree` where a mount lacks it

- a mount beneath the storage of three methods: Cannot mount at /docs/guide: Unsupported: operation 'mkdir' is not declared by the storage mounted here
- tree / at a depth of 1: success=True rows=['/bin', '/copied.md', '/dev', '/home', '/mcp', '/trash', '/docs', '/other', '/lying', '/flat'] errors=[]; thin ['stat']; declares it and lacks it ['stat']
- tree /: success=True rows=['/bin', '/copied.md', '/dev', '/home', '/mcp', '/trash', '/docs', '/other', '/other/c.md', '/other/deep', '/lying', '/flat', '/flat/inner', '/flat/inner/b.md'] errors=[('vfs.unsupported', '/lying', 'warning', "Unsupported: the storage does not implement 'tree'"), ('vfs.unsupported', '/docs', 'info', "Unsupported: skipped: operation 'tree' is not declared by the storage mounted here"), ('vfs.unsupported', '/flat', 'info', "Unsupported: skipped: operation 'tree' is not declared by the storage mounted here")]; thin ['stat']; declares it and lacks it ['stat']
- tree /flat: success=False rows=[] errors=[('vfs.unsupported', '/flat', 'error', "Unsupported: operation 'tree' is not declared by the storage mounted here")]; thin []; declares it and lacks it []
- tree /trash: success=True rows=['/trash/docs', '/trash/other', '/trash/lying', '/trash/flat', '/trash/flat/inner'] errors=[('vfs.unsupported', '/lying', 'warning', "Unsupported: the storage does not implement 'tree'"), ('vfs.unsupported', '/docs', 'info', "Unsupported: skipped: operation 'tree' is not declared by the storage mounted here"), ('vfs.unsupported', '/flat', 'info', "Unsupported: skipped: operation 'tree' is not declared by the storage mounted here")]; thin []; declares it and lacks it []
- tree /lying: success=False rows=[] errors=[('vfs.unsupported', '/lying', 'error', "Unsupported: the storage does not implement 'tree'")]; thin []; declares it and lacks it []
