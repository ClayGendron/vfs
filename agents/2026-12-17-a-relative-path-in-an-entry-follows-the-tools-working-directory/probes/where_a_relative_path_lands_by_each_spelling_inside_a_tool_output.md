# Output of the probe of where a relative path lands by each spelling inside a tool

Run on 2026-12-17 on the work branch `build/B1` at `be4169d3`, with `vx python agents/2026-12-17-a-relative-path-in-an-entry-follows-the-tools-working-directory/probes/where_a_relative_path_lands_by_each_spelling_inside_a_tool.py`, on Python 3.13 and SQLite in memory. No Postgres leg was run. Nothing is asserted: the output is the finding. The second exec of the statement count costs 24 statements whichever spelling it runs, once, after the first destroy; every later exec of either spelling costs 18.

## Two spellings inside a tool run at /work/a/b

exec success=True stderr=''
- string: ['/work/a/b/x.md']
- entry: ['/y.md']
- cwd_entry: ['/work/a/b/z.md']
- edge_by_string: [['/work/a/b/x.md', 'created']]
- edge_by_model: ['vfs.not_found /x.md', 'vfs.not_found /z.md']
- climb_string: ['/c1.md']
- climb_entry: ['/c2.md']
- entry_with_if_vids_key: [['vfs.invalid', 'Invalid: each key of if_vids must be the path of a file in entries']]

## Outside a tool

- fs.write(path='o1.md'): ['/o1.md'] []
- fs.write([Entry(path='o2.md')]): ['/o2.md']

## Statements of one exec whose tool writes one new file at /work

- one_by_cwd_entry: wrote=True statements=18 destroyed=True
- one_by_string: wrote=True statements=24 destroyed=True
- one_by_cwd_entry: wrote=True statements=18 destroyed=True
- one_by_string: wrote=True statements=18 destroyed=True
- one_by_cwd_entry: wrote=True statements=18 destroyed=True
- one_by_string: wrote=True statements=18 destroyed=True

## What the string join answers, and what a marker alone would rebuild

- cwd /work/a/b, spelling '../x.md': string join '/work/a/x.md' gated '/work/a/x.md'; built value '/x.md'; cwd + built value '/work/a/b/x.md'
- cwd /work, spelling '../../x.md': string join '/x.md' gated '/x.md'; built value '/x.md'; cwd + built value '/work/x.md'
- cwd /work/a, spelling 'x/../..': string join '/work' gated '/work'; built value '/'; cwd + built value '/work/a'
- cwd /work, spelling ' ../x.md': string join '/work/ ../x.md' gated '/x.md'; built value '/x.md'; cwd + built value '/work/x.md'

## What construction answers for a relative spelling today

- Entry(path=''): built, {'path': '/', 'source': 'text', 'kind': 'directory', 'name': ''}
- Entry(path='', content='x'): ValueError, Value error, content conflicts with the root path: '/' carries no content [type=value_error, input_value={'path': '', 'content': 'x'}, input_type=dict]
- Entry(path='..'): built, {'path': '/', 'source': 'text', 'kind': 'directory', 'name': ''}
- Entry(path='..', content='x'): ValueError, Value error, content conflicts with the root path: '/' carries no content [type=value_error, input_value={'path': '..', 'content': 'x'}, input_type=dict]
- Entry(path='.vfs', content='x'): ValueError, Value error, content conflicts with reserved path '/.vfs': it is structurally a directory [type=value_error, input_value={'path': '.vfs', 'content': 'x'}, input_type=dict]
- Entry(path='.vfs/n.md', content='x'): built, {'path': '/.vfs/n.md', 'source': 'text', 'kind': 'file', 'name': 'n.md'}
- Entry(path='bin/n.md', content='x'): built, {'path': '/bin/n.md', 'source': 'text', 'kind': 'file', 'name': 'n.md'}
- Entry(path=Path('x.md')): built, {'path': '/x.md', 'source': 'text', 'kind': 'file', 'name': 'x.md'}
- Edge(source='..', target='b.md'): ValueError, Value error, source must not be the root [type=value_error, input_value={'source': '..', 'target'...b.md', 'edge_type': 't'}, input_type=dict]
- Edge(source='.vfs', target='b.md'): ValueError, Value error, source must not be a reserved metadata path: /.vfs [type=value_error, input_value={'source': '.vfs', 'targe...b.md', 'edge_type': 't'}, input_type=dict]
- Edge(source='.vfs/trash/a.md', target='b.md'): ValueError, Value error, source must not be a reserved metadata path: /.vfs/trash/a.md [type=value_error, input_value={'source': '.vfs/trash/a....b.md', 'edge_type': 't'}, input_type=dict]

## Facts the design rests on

- a str subclass with a non-empty __slots__: allowed
- Path('x') has a __dict__: False
- two models equal but for a private attribute compare equal: False
- model_copy(update=...) keeps the private attribute: 'x'
- model_dump shows the private attribute: False
