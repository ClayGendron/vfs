# What a storage of three methods is answered, on the checkout

- add_mount raises TypeError: storage must implement the read family (see vfs.storage), got SnapshotStorage

# What a storage of three methods is answered, on the regrouped copy

- add_mount: mounted; caps ['ls', 'read', 'stat']
- ls /docs: success=True rows=['/docs/guide', '/docs/notes.md'] errors=[]; storage calls ['ls']
- read /docs/guide/start.md: success=True rows=['/docs/guide/start.md'] errors=[]; storage calls ['read']
- stat /docs/none: success=False rows=[] errors=[(<ErrorKind.not_found: 'vfs.not_found'>, '/docs/none', 'error', 'Not found')]; storage calls ['stat']
- tree /docs: success=False rows=[] errors=[(<ErrorKind.unsupported: 'vfs.unsupported'>, '/docs', 'error', "Unsupported: operation 'tree' is not declared by the storage mounted here")]; storage calls []
- tree /: success=True rows=['/bin', '/dev', '/home', '/mcp', '/trash', '/docs'] errors=[(<ErrorKind.unsupported: 'vfs.unsupported'>, '/docs', 'info', "Unsupported: skipped: operation 'tree' is not declared by the storage mounted here")]; storage calls ['stat']
- glob **/*.md in /docs: success=False rows=[] errors=[(<ErrorKind.unsupported: 'vfs.unsupported'>, '/docs', 'error', "Unsupported: operation 'glob' is not declared by the storage mounted here")]; storage calls []
- write /docs/x.md: success=False rows=[] errors=[(<ErrorKind.unsupported: 'vfs.unsupported'>, '/docs', 'error', "Unsupported: operation 'write' is not declared by the storage mounted here")]; storage calls []
- cli 'cat /docs/notes.md': exit 0 stdout 'One note.\n' stderr '' errors []; {'stat': 1, 'read': 1}
- cli "find /docs -name '*.md'": exit 1 stdout '' stderr 'find: /docs: Operation not supported\n' errors ["Unsupported: operation 'glob' is not declared by the storage mounted here"]; {'stat': 1}
- cli 'ls -R /docs': exit 0 stdout '/docs:\nguide\nnotes.md\n\n/docs/guide:\nstart.md\n' stderr '' errors []; {'stat': 1, 'ls': 2}
- cli 'tree /docs': exit 0 stdout '/docs\n├── guide\n│   └── start.md\n└── notes.md\n\n1 directory, 2 files\n' stderr '' errors []; {'stat': 1, 'ls': 2}
- as the root storage: capabilities ['exec', 'ls', 'read', 'stat']
  ls /: success=True rows=['/dev', '/guide', '/mcp', '/notes.md', '/trash'] errors=[]
  tree /: success=False rows=[] errors=[(<ErrorKind.unsupported: 'vfs.unsupported'>, '/', 'error', "Unsupported: operation 'tree' is not declared by the storage mounted here")]
- declares every op and has three, tree /docs: success=False rows=[] errors=[(<ErrorKind.unsupported: 'vfs.unsupported'>, '/docs', 'error', "Unsupported: the storage does not implement 'tree'")] []
