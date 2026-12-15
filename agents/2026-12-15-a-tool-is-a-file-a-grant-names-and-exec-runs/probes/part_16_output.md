# Output of the probe for part 16

Run on 2026-12-15 on the work branch at `b314ac02`, whose `src/` and `crates/` are those of `dev` at `c279eb26`, with `uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_16_what_the_edge_verbs_answer_at_a_path_beneath_the_meta_root.py`, on Python 3.13 and SQLite in memory. No Postgres leg was run. Nothing is asserted: the output is the finding.

wrote three files: success=True

## What a face answers

- mkedge between two files of the root: success=True, rows=[('/docs/a.md', '/docs/a.md', 'uses', '/docs/b.md', 'created')]
- mkedge to a file that is not there: success=False, errors=[('vfs.not_found', 'error', '/docs/absent.md', 'Not found')], rows=[]
- mkedge from the root to a file of /data: success=False, errors=[('vfs.cross_mount', 'error', '/docs/a.md', "Crosses a mount boundary: the edge's endpoints resolve to different mounts")], rows=[]
- mkedge to /.vfs/bin/publish: success=False, errors=[('vfs.invalid', 'error', 'None', 'Invalid: Value error, target must not be a reserved metadata path: /.vfs/bin/publish')], rows=[]
- rmedge of the same: success=False, errors=[('vfs.invalid', 'error', 'None', 'Invalid: Value error, target must not be a reserved metadata path: /.vfs/bin/publish')], rows=[]
- traverse outbound from /docs/a.md: success=True, nodes=[('/docs/a.md', 'file', 0), ('/docs/b.md', 'file', 1)], edges=[('/docs/a.md', 'uses', '/docs/b.md')]
- traverse inbound from /.vfs/bin/publish: success=False, errors=[('vfs.invalid', 'error', '/.vfs/bin/publish', 'Invalid: traverse seeds must be live paths outside /.vfs')], nodes=[], edges=[]
- traverse outbound from /.vfs/bin: success=False, errors=[('vfs.invalid', 'error', '/.vfs/bin', 'Invalid: traverse seeds must be live paths outside /.vfs')], nodes=[], edges=[]
- traverse outbound from /docs/a.md with the fs type named: success=True, nodes=[('/docs/a.md', 'file', 0), ('/docs/b.md', 'file', 1)], edges=[('/docs/a.md', 'uses', '/docs/b.md')]
- traverse inbound from /docs/a.md by fs alone, depth 3: success=True, nodes=[('/docs/a.md', 'file', 0), ('/docs', 'directory', 1), ('/', 'directory', 2)], edges=[('/', 'fs', '/docs'), ('/docs', 'fs', '/docs/a.md')]

## What the root storage answers when it is called itself

- write of an empty file at /.vfs/bin/publish on the storage itself: success=True, rows=[('/.vfs/bin/publish', 'file', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855', '0', '1', '5ebe472ae74f5c1cd14c', "frozenset({'path', 'size_bytes', 'version', 'status', 'kind', 'content_hash', 'vid'})", 'created')]
- the Edge model itself refuses the end: Value error, target must not be a reserved metadata path: /.vfs/bin/publish [type=value_error, input_value={'source': '/docs/a.md', ...h', 'edge_type': 'uses'}, input_type=dict]
- mkedge /docs/a.md -> /.vfs/bin/publish on the storage itself, the model's check passed by: success=True, rows=[('/docs/a.md', '/docs/a.md', 'uses', '/.vfs/bin/publish', 'created')]
- the storage's own traverse outbound from /docs/a.md: success=True, nodes=[('/docs/a.md', 'file', 0), ('/docs/b.md', 'file', 1)], edges=[('/docs/a.md', 'uses', '/docs/b.md')]
- a face's traverse outbound from /docs/a.md: success=True, nodes=[('/docs/a.md', 'file', 0), ('/docs/b.md', 'file', 1)], edges=[('/docs/a.md', 'uses', '/docs/b.md')]
- the storage's own traverse inbound from /.vfs/bin/publish: success=False, errors=[('vfs.invalid', 'error', '/.vfs/bin/publish', 'Invalid: traverse seeds must be live paths outside /.vfs')], nodes=[], edges=[]
- a face's traverse inbound from /.vfs/bin/publish: success=False, errors=[('vfs.invalid', 'error', '/.vfs/bin/publish', 'Invalid: traverse seeds must be live paths outside /.vfs')], nodes=[], edges=[]
- a face's stat /.vfs/bin/publish once the row is stored: success=True, rows=[('/.vfs/bin/publish', 'file', 'text', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855', '0', 'False', '1', '5ebe472ae74f5c1cd14c', '2026-12-15 17:55:03.910976', '2026-12-15 17:55:03.910976', "frozenset({'path', 'render_status', 'size_bytes', 'deleted_at', 'version', 'executable', 'created_at', 'mime_type', 'source', 'updated_at', 'kind', 'content_hash', 'vid'})")]
- a face's ls /.vfs once the row is stored: success=True, rows=[('/.vfs/bin', 'directory', 'text', '1', '7a359e1f0922e474a66e', '2026-12-15 17:55:03.910976', '2026-12-15 17:55:03.910976', "frozenset({'path', 'render_status', 'size_bytes', 'deleted_at', 'version', 'executable', 'created_at', 'mime_type', 'source', 'updated_at', 'kind', 'content_hash', 'vid'})"), ('/.vfs/trash', 'directory', "frozenset({'path', 'kind'})")]
- a face's ls /.vfs/bin once the row is stored: success=True, rows=[('/.vfs/bin/publish', 'file', 'text', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855', '0', 'False', '1', '5ebe472ae74f5c1cd14c', '2026-12-15 17:55:03.910976', '2026-12-15 17:55:03.910976', "frozenset({'path', 'render_status', 'size_bytes', 'deleted_at', 'version', 'executable', 'created_at', 'mime_type', 'source', 'updated_at', 'kind', 'content_hash', 'vid'})")]
- an unscoped glob of every name: ['/data', '/docs', '/docs/a.md', '/docs/b.md', '/data/c.md']

## Who the storage admits to an edge at the stored row

- mkedge /docs/b.md -> /.vfs/bin/publish as ann, who holds contribute at both ends: success=True, rows=[('/docs/b.md', '/docs/b.md', 'uses', '/.vfs/bin/publish', 'created')]
- mkedge /docs/b.md -> /.vfs/bin/publish as ben, who holds it at the file alone: success=False, errors=[('vfs.not_found', 'error', '/.vfs', 'Not found')], rows=[]
- the stored row as ann is shown it: success=True, rows=[('/.vfs/bin/publish', 'file', '1', '5ebe472ae74f5c1cd14c', 'True', 'True', "frozenset({'path', 'kind', 'version', 'can_write', 'can_read', 'vid'})")]

## What one edge and one walk cost the root storage, as a named caller

- one mkedge between two files: 18 statements (BEGIN SELECT SELECT SELECT SELECT SELECT SELECT SELECT SELECT SAVEPOINT INSERT RELEASE SELECT SAVEPOINT SELECT PRAGMA RELEASE BEGIN)
- one traverse outbound at the default depth: 11 statements (SELECT PRAGMA ANALYZE SELECT BEGIN SELECT SELECT SELECT WITH SELECT SELECT)
- one stat of one path: 4 statements (BEGIN SELECT SELECT SELECT)
