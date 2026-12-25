Captured on 2026-12-25 by `timeout 280 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-5/what_each_case_answers.py`: first on the tree at `0b0dbfda`, then with `PYTHONPATH` naming a copy of that tree with [the change this part describes](the_change_tried_in_a_copy.diff). Lines are cut at 330 characters.

# The tree at 0b0dbfda

## cli

- fs line=3: RAISED TypeError: 'int' object is not an instance of 'str'
- fs line=None: RAISED TypeError: 'None' is not an instance of 'str'
- fs cwd=3: RAISED TypeError: 'int' object is not an instance of 'str'
- fs cwd=None: RAISED TypeError: 'None' is not an instance of 'str'
- fs stdin='x': RAISED TypeError: Can't extract `str` to `Vec`
- fs stdin=bytearray: success, rows=0
- fs limits=3: vfs.invalid: Invalid: the budgets are a mapping of names to counts, not int
- fs limits={'verb_calls': 'x'}: vfs.invalid: Invalid: no such budget, or no count: verb_calls; the budgets are deadline_ms, depth, fuel, fuel_slice, function_depth, loop_iterations, memory_bytes, nesting, output_bytes, pipeline_stages, slice, source_bytes, tokens, verb_calls
- session line=3: RAISED TypeError: 'int' object is not an instance of 'str'
- session line=None: RAISED TypeError: 'None' is not an instance of 'str'
- session cwd=3: RAISED TypeError: 'int' object is not an instance of 'str'
- session cwd=None: success, rows=0
- session stdin='x': RAISED TypeError: Can't extract `str` to `Vec`
- session stdin=bytearray: success, rows=0
- session limits=3: vfs.invalid: Invalid: the budgets are a mapping of names to counts, not int
- session limits={'verb_calls': 'x'}: vfs.invalid: Invalid: no such budget, or no count: verb_calls; the budgets are deadline_ms, depth, fuel, fuel_slice, function_depth, loop_iterations, memory_bytes, nesting, output_bytes, pipeline_stages, slice, source_bytes, tokens, verb_calls
- fs authority='ada': RAISED AttributeError: 'str' object has no attribute 'actor'
- fs line=3 as SYSTEM: vfs.invalid: Invalid: a line never runs as the system actor; name the caller's authority

## sequences

- stat paths=list: success, rows=2
- stat paths=deque: vfs.invalid: Invalid: stat paths must be a tuple of strings, got deque
- stat paths=UserList: vfs.invalid: Invalid: stat paths must be a tuple of strings, got UserList
- stat paths=dict.keys(): vfs.invalid: Invalid: stat paths must be a tuple of strings, got dict_keys
- stat paths=set: vfs.invalid: Invalid: stat paths must be a tuple of strings, got set
- stat paths=generator: vfs.invalid: Invalid: stat paths must be a tuple of strings, got generator
- stat paths=str: vfs.invalid: Invalid: stat paths must be a tuple of strings, got str
- stat paths=bytes: vfs.invalid: Invalid: stat paths must be a tuple of strings, got bytes
- stat paths=deque with an int: vfs.invalid: Invalid: stat paths must be a tuple of strings, got deque
- stat paths=range: vfs.invalid: Invalid: stat paths must be a tuple of strings, got range
- stat paths=empty deque: vfs.invalid: Invalid: stat paths must be a tuple of strings, got deque
- grep ext=deque(['md']): vfs.invalid: Invalid: grep ext must be a tuple of strings, got deque
- glob ext and ext_not share a deque item: vfs.invalid: Invalid: glob ext must be a tuple of strings, got deque
- exec args=deque: vfs.invalid: Invalid: exec args must be a tuple of strings, got deque
- the call log's (path, target, count, paths) of a stat of a list: (None, None, 2, '["/a.md","/b.md"]')
- the call log's (path, target, count, paths) of a stat of a deque: (None, None, 0, None)
- the call log's (path, target, count, paths) of a stat of a UserList: (None, None, 0, None)

## keywords built in code

- EntryRow(flavour=): built, extras=None
- Change(flavour=): built, extras=None
- GrepHit(flavour=): built, extras=None
- GrepLine(flavour=): built, extras=None
- SearchHit(flavour=): RAISED ValidationError: score /   Field required [type=missing, input_value={'path': '/a', 'flavour':...d': frozenset({'path'})}, input_type=dict]
- SavedStream(flavour=): RAISED ValidationError: characters_removed /   Field required [type=missing, input_value={'stream': 'stdout', 'pat...bytes': 1, 'flavour': 1}, input_type=dict]
- Entry(entry_id=): built, extras=None
- Entry(content= and flavour=): built, extras=None
- Entry(parent_dir=): built, extras=None
- Entry from its own dump: built, extras=None
- Edge(flavour=): RAISED ValidationError: edge_type /   Field required [type=missing, input_value={'source': '/a', 'type': ...et': '/b', 'flavour': 1}, input_type=dict]
- Run(flavour=): built, extras={'flavour': 1}
- Rows(row=): built, extras={'row': []}
- Rows(success=False): built, extras={}
- Rows holding a mapping with flavour: built, extras={}

## keywords read from a payload

- strict=False: rows=1 extras={'vfs.new': 2} errors=0
- strict=True: rows=1 extras={'vfs.new': 2} errors=0
- an answer kept for a request key, read back: extras={'vfs.new': 2}

## a count

```text
[count, every file]
/a.md
/b.md
[count, one file]
/a.md
[count, projection=('path',)]
/a.md
/b.md
[count, projection=('lines',)]
NOTE: lines not populated for any observations.
[count, projection=('path', 'count')]
| path  | count |
| ----- | ----: |
| /a.md |     2 |
| /b.md |     1 |
[files]
/a.md
/b.md
```

## a read of bytes

- /raw.bin, no columns: data=None content=None 'data' in populated=False text=['[binary /raw.bin application/octet-stream 2B v1]'] errors=['vfs.unavailable']
- /a.md, no columns: data=None content='ship it\nship again\n' 'data' in populated=False text=['ship it'] errors=[]
- /raw.bin, columns={'data'}: data=b'\x80\x81' content=None 'data' in populated=True text=['[binary /raw.bin ? ?B v1]'] errors=[]
- /a.md, columns={'data'}: data=None content=None 'data' in populated=True text=[] errors=[]
- /raw.bin, range, no columns: data=None content=None 'data' in populated=False text=['[binary /raw.bin application/octet-stream 2B v1]'] errors=['vfs.unavailable']
- /a.md, range, no columns: data=None content='sh' 'data' in populated=False text=['sh'] errors=[]
- /raw.bin, version=1: data=b'\x80\x81' content=None 'data' in populated=True text=['[binary /raw.bin ? 2B v1]'] errors=[]
- /a.md, version=1: data=None content='ship it\nship again\n' 'data' in populated=False text=['ship it'] errors=[]
- batch: [('/raw.bin', None, None), ('/a.md', None, 'ship it\nship again\n')]
- the payload's rows hold data: [False, False]

# The copy with the change

## cli

- fs line=3: vfs.invalid: Invalid: cli line must be a string, got int
- fs line=None: vfs.invalid: Invalid: cli line is required
- fs cwd=3: vfs.invalid: Invalid: cli cwd must be a string, got int
- fs cwd=None: vfs.invalid: Invalid: cli cwd must be a string, got NoneType
- fs stdin='x': vfs.invalid: Invalid: cli stdin must be bytes, got str
- fs stdin=bytearray: vfs.invalid: Invalid: cli stdin must be bytes, got bytearray
- fs limits=3: vfs.invalid: Invalid: the budgets are a mapping of names to counts, not int
- fs limits={'verb_calls': 'x'}: vfs.invalid: Invalid: no such budget, or no count: verb_calls; the budgets are deadline_ms, depth, fuel, fuel_slice, function_depth, loop_iterations, memory_bytes, nesting, output_bytes, pipeline_stages, slice, source_bytes, tokens, verb_calls
- session line=3: vfs.invalid: Invalid: cli line must be a string, got int
- session line=None: vfs.invalid: Invalid: cli line is required
- session cwd=3: vfs.invalid: Invalid: cli cwd must be a string, got int
- session cwd=None: success, rows=0
- session stdin='x': vfs.invalid: Invalid: cli stdin must be bytes, got str
- session stdin=bytearray: vfs.invalid: Invalid: cli stdin must be bytes, got bytearray
- session limits=3: vfs.invalid: Invalid: the budgets are a mapping of names to counts, not int
- session limits={'verb_calls': 'x'}: vfs.invalid: Invalid: no such budget, or no count: verb_calls; the budgets are deadline_ms, depth, fuel, fuel_slice, function_depth, loop_iterations, memory_bytes, nesting, output_bytes, pipeline_stages, slice, source_bytes, tokens, verb_calls
- fs authority='ada': vfs.invalid: Invalid: cli authority must be an Authority, got str
- fs line=3 as SYSTEM: vfs.invalid: Invalid: cli line must be a string, got int

## sequences

- stat paths=list: success, rows=2
- stat paths=deque: success, rows=2
- stat paths=UserList: success, rows=2
- stat paths=dict.keys(): vfs.invalid: Invalid: stat paths must be a sequence of strings, got dict_keys
- stat paths=set: vfs.invalid: Invalid: stat paths must be a sequence of strings, got set
- stat paths=generator: vfs.invalid: Invalid: stat paths must be a sequence of strings, got generator
- stat paths=str: vfs.invalid: Invalid: stat paths must be a sequence of strings, got str
- stat paths=bytes: vfs.invalid: Invalid: stat paths must be a sequence of strings, got bytes
- stat paths=deque with an int: vfs.invalid: Invalid: stat paths items must be strings, got int
- stat paths=range: vfs.invalid: Invalid: stat paths items must be strings, got int
- stat paths=empty deque: success, rows=0
- grep ext=deque(['md']): success, rows=2
- glob ext and ext_not share a deque item: success, rows=0
- exec args=deque: success, rows=0
- the call log's (path, target, count, paths) of a stat of a list: (None, None, 2, '["/a.md","/b.md"]')
- the call log's (path, target, count, paths) of a stat of a deque: (None, None, 2, '["/a.md","/b.md"]')
- the call log's (path, target, count, paths) of a stat of a UserList: (None, None, 2, '["/a.md","/b.md"]')

## keywords built in code

- EntryRow(flavour=): RAISED ValidationError:   Value error, EntryRow has no field named 'flavour'; it has can_read, can_write, content, content_hash, created_at, data, deleted_at, executable, kind, mime_type, path, populated, range_length, range_start, range_verified, render_status, size_bytes, source, updated_at, version, vid 
- Change(flavour=): RAISED ValidationError:   Value error, Change has no field named 'flavour'; it has can_read, can_write, content, content_hash, created_at, data, deleted_at, executable, kind, mime_type, path, populated, range_length, range_start, range_verified, render_status, size_bytes, source, status, updated_at, version, 
- GrepHit(flavour=): RAISED ValidationError:   Value error, GrepHit has no field named 'flavour'; it has can_read, can_write, content, content_hash, count, created_at, data, deleted_at, executable, kind, lines, mime_type, path, populated, range_length, range_start, range_verified, render_status, size_bytes, source, updated_at, v
- GrepLine(flavour=): RAISED ValidationError:   Value error, GrepLine has no field named 'flavour'; it has content, end, number, start [type=value_error, input_value={'number': 1, 'start': 1,...ent': 'x', 'flavour': 1}, input_type=dict] /     For further information visit https://errors.pydantic.dev/2.14/v/value_error
- SearchHit(flavour=): RAISED ValidationError:   Value error, SearchHit has no field named 'flavour'; it has can_read, can_write, content, content_hash, created_at, data, deleted_at, executable, kind, mime_type, path, populated, range_length, range_start, range_verified, region_count, regions, render_status, score, size_bytes, s
- SavedStream(flavour=): RAISED ValidationError:   Value error, SavedStream has no field named 'flavour', 'size_bytes'; it has characters_removed, path, rows_remaining, stream [type=value_error, input_value={'stream': 'stdout', 'pat...bytes': 1, 'flavour': 1}, input_type=dict] /     For further information visit https://errors.p
- Entry(entry_id=): RAISED ValidationError:   Value error, Entry has no field named 'entry_id'; it has content, content_hash, created_at, data, deleted_at, executable, ext, external_id, kind, lines, mime_type, name, owner_id, path, render_status, size_bytes, source, updated_at [type=value_error, input_value={'path': '/a', 'entry
- Entry(content= and flavour=): RAISED ValidationError:   Value error, Entry has no field named 'flavour'; it has content, content_hash, created_at, data, deleted_at, executable, ext, external_id, kind, lines, mime_type, name, owner_id, path, render_status, size_bytes, source, updated_at [type=value_error, input_value={'path': '
- Entry(parent_dir=): built, extras=None
- Entry from its own dump: built, extras=None
- Edge(flavour=): RAISED ValidationError:   Value error, Edge has no field named 'flavour', 'type'; it has distance, edge_type, source, target, weight [type=value_error, input_value={'source': '/a', 'type': ...et': '/b', 'flavour': 1}, input_type=dict] /     For further information visit https://errors.pydantic.dev/2.14/v/value_
- Run(flavour=): RAISED ValidationError:   Value error, Run has no field named 'flavour'; it has errors, exit_code, fuel_used, ops, saved, statuses, stderr, stdout [type=value_error, input_value={'flavour': 1}, input_type=dict] /     For further information visit https://errors.pydantic.dev/2.14/v/value_error
- Rows(row=): RAISED ValidationError:   Value error, Rows[EntryRow] has no field named 'row'; it has errors, next_after, ops, rows [type=value_error, input_value={'row': []}, input_type=dict] /     For further information visit https://errors.pydantic.dev/2.14/v/value_error
- Rows(success=False): built, extras={}
- Rows holding a mapping with flavour: RAISED ValidationError: rows.0 /   Value error, EntryRow has no field named 'flavour'; it has can_read, can_write, content, content_hash, created_at, data, deleted_at, executable, kind, mime_type, path, populated, range_length, range_start, range_verified, render_status, size_bytes, source,

## keywords read from a payload

- strict=False: rows=1 extras={'vfs.new': 2} errors=0
- strict=True: rows=1 extras={'vfs.new': 2} errors=0
- an answer kept for a request key, read back: extras={'vfs.new': 2}

## a count

```text
[count, every file]
/a.md:2
/b.md:1
[count, one file]
/a.md:2
[count, projection=('path',)]
/a.md
/b.md
[count, projection=('lines',)]
2
1
[count, projection=('path', 'count')]
| path  | count |
| ----- | ----: |
| /a.md |     2 |
| /b.md |     1 |
[files]
/a.md
/b.md
```

## a read of bytes

- /raw.bin, no columns: data=b'\x80\x81' content=None 'data' in populated=True text=['[binary /raw.bin application/octet-stream 2B v1]'] errors=['vfs.unavailable']
- /a.md, no columns: data=None content='ship it\nship again\n' 'data' in populated=False text=['ship it'] errors=[]
- /raw.bin, columns={'data'}: data=b'\x80\x81' content=None 'data' in populated=True text=['[binary /raw.bin ? ?B v1]'] errors=[]
- /a.md, columns={'data'}: data=None content=None 'data' in populated=True text=[] errors=[]
- /raw.bin, range, no columns: data=None content=None 'data' in populated=False text=['[binary /raw.bin application/octet-stream 2B v1]'] errors=['vfs.unavailable']
- /a.md, range, no columns: data=None content='sh' 'data' in populated=False text=['sh'] errors=[]
- /raw.bin, version=1: data=b'\x80\x81' content=None 'data' in populated=True text=['[binary /raw.bin ? 2B v1]'] errors=[]
- /a.md, version=1: data=None content='ship it\nship again\n' 'data' in populated=False text=['ship it'] errors=[]
- batch: [('/raw.bin', b'\x80\x81', None), ('/a.md', None, 'ship it\nship again\n')]
- the payload's rows hold data: [False, False]
