Captured on 2026-12-25 by `timeout 300 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-5/what_a_read_over_mcp_loads.py`: first on the tree at `0b0dbfda`, then with `PYTHONPATH` naming a copy of that tree with [the first change](the_change_tried_in_a_copy.diff) and, on top of it, [the amended read](the_amended_read_tried_in_a_copy.diff). A read of a version is fetched by another road, so its bytes show in the row and not under "bytes loaded".

# The tree at 0b0dbfda

## over MCP

- ten documents, no columns: rows=10, with text=10, bytes in the rows=0, bytes loaded=0, statements naming vfs_blobs=0, blocks=['text'], errors=[]
- one document, no columns: rows=1, with text=1, bytes in the rows=0, bytes loaded=0, statements naming vfs_blobs=0, blocks=['text'], errors=[]
- ten documents, data named: rows=3, with text=0, bytes in the rows=393243, bytes loaded=393243, statements naming vfs_blobs=2, blocks=['text'], errors=['vfs.budget_exhausted.truncated']
- an image, no columns: rows=1, with text=0, bytes in the rows=0, bytes loaded=0, statements naming vfs_blobs=0, blocks=['text'], errors=['vfs.unavailable']
- an image, data named: rows=1, with text=0, bytes in the rows=64, bytes loaded=64, statements naming vfs_blobs=1, blocks=['text', 'image'], errors=[]
- an image at version 1, no columns: rows=1, with text=0, bytes in the rows=64, bytes loaded=0, statements naming vfs_blobs=1, blocks=['text'], errors=[]

## in process

- one document, no columns: data=None, content='page text'
- a tool called under the wire's ceilings reads one document: 'no bytes', []

## a range with no columns, on a profile with no body_slice

- ten documents under a program's kind of ceiling: rows=10, bytes loaded=0
- a document whose bytes are damaged: [('page', False)], errors=[]

## a storage of another kind, through read_through

- in process, whole: columns handed=none, content='text', data=b'\x80'
- in process, a range: columns handed=none, content='text', data=b'\x80'
- over MCP, whole: columns handed=none, content='text', data=b'\x80'
- over MCP, version 1: columns handed=none, content='text', data=b'\x80'

## how often a caller's sequence is walked

- AsyncSession.edit: walks=1, errors=['vfs.invalid']
- AsyncVirtualFileSystem.edit: walks=0, errors=['vfs.invalid']
- AsyncSession.delete: walks=1, errors=['vfs.invalid']
- traverse with a deque of edge_types: the storage is handed [], errors=['vfs.invalid']

## when the guard on unreadable bodies stops

- 150 readable and 150 not, 1 body tables: guard on=True, its binds=152
- 150 readable and 150 not, 2 body tables: guard on=False, its binds=0
- 100 readable and 150 not, 1 body tables: guard on=True, its binds=102
- 100 readable and 150 not, 2 body tables: guard on=True, its binds=204
- 150 not, 1 body tables: guard on=True, its binds=2
- 150 not, 2 body tables: guard on=True, its binds=4

# The copy with the change

## over MCP

- ten documents, no columns: rows=10, with text=10, bytes in the rows=0, bytes loaded=0, statements naming vfs_blobs=0, blocks=['text'], errors=[]
- one document, no columns: rows=1, with text=1, bytes in the rows=0, bytes loaded=0, statements naming vfs_blobs=0, blocks=['text'], errors=[]
- ten documents, data named: rows=3, with text=0, bytes in the rows=393243, bytes loaded=393243, statements naming vfs_blobs=2, blocks=['text'], errors=['vfs.budget_exhausted.truncated']
- an image, no columns: rows=1, with text=0, bytes in the rows=0, bytes loaded=0, statements naming vfs_blobs=0, blocks=['text'], errors=['vfs.unavailable']
- an image, data named: rows=1, with text=0, bytes in the rows=64, bytes loaded=64, statements naming vfs_blobs=1, blocks=['text', 'image'], errors=[]
- an image at version 1, no columns: rows=1, with text=0, bytes in the rows=64, bytes loaded=0, statements naming vfs_blobs=1, blocks=['text'], errors=[]

## in process

- one document, no columns: data=131081, content='page text'
- a tool called under the wire's ceilings reads one document: '131081 bytes', []

## a range with no columns, on a profile with no body_slice

- ten documents under a program's kind of ceiling: rows=10, bytes loaded=0
- a document whose bytes are damaged: [('page', False)], errors=[]

## a storage of another kind, through read_through

- in process, whole: columns handed=none, content='text', data=b'\x80'
- in process, a range: columns handed=14 names, data=False, content='te', data=None
- over MCP, whole: columns handed=14 names, data=False, content='text', data=None
- over MCP, version 1: columns handed=none, content='text', data=b'\x80'

## how often a caller's sequence is walked

- AsyncSession.edit: walks=1, errors=[]
- AsyncVirtualFileSystem.edit: walks=1, errors=[]
- AsyncSession.delete: walks=1, errors=[]
- traverse with a deque of edge_types: the storage is handed ['tuple'], errors=[]

## when the guard on unreadable bodies stops

- 150 readable and 150 not, 1 body tables: guard on=True, its binds=152
- 150 readable and 150 not, 2 body tables: guard on=False, its binds=0
- 100 readable and 150 not, 1 body tables: guard on=True, its binds=102
- 100 readable and 150 not, 2 body tables: guard on=True, its binds=204
- 150 not, 1 body tables: guard on=True, its binds=2
- 150 not, 2 body tables: guard on=True, its binds=4
