# What the finding verbs do on dev, run on 2026-12-25

Output of [plan_what_dev_does_today.py](plan_what_dev_does_today.py) at `0b0dbfda`, on SQLite and the in-memory store.

## The faces and the index
- rebuild on the two faces: (False, False)
- refresh on the two faces: (False, False)
- asyncio.run(storage.rebuild()) beside the sync face, InMemoryStorage: no answer; stopped by the probe's deadline
- asyncio.run(storage.rebuild()) beside the sync face, SQLiteStorage(p: (0, 'built True\n', '')

## Ranking under the hash embedder
- search 'refunds invoice' (path, score): [('/pay.md', 1.0), ('/boats.md', 0.0), ('/cats.md', 0.0), ('/rust.md', 0.0)]
- search for words no file holds: [('/boats.md', 1.0), ('/cats.md', 0.554200923), ('/pay.md', 0.170935315), ('/rust.md', 0.0)]

## Patterns
- glob('/mine/../course/*.md'): success=True rows=[] errors=[]
- grep globs=('/mine/../course/*.md',): success=True rows=[] errors=[]
- search globs=('/mine/../course/*.md',): success=True rows=[] errors=[]
- glob('SECRET.MD', case_mode='insensitive'): success=True rows=['/course/secret.md'] errors=[]
- search globs=('{a',) over two mounts: success=False rows=[] errors=[(<ErrorKind.invalid: 'vfs.invalid'>, "Invalid: search glob '{a': unclosed '{' — every brace group needs its '}'", 'error')]
- grep globs=('{a',) over two mounts: success=False rows=[] errors=[(<ErrorKind.invalid: 'vfs.invalid'>, "Invalid: grep glob '{a': unclosed '{' — every brace group needs its '}'", 'error')]
- grep paths=['/']: success=True rows=['/course/secret.md', '/m/b.md'] errors=[]
- search paths=['/']: success=True rows=['/m/b.md', '/course/secret.md'] errors=[]
- grep paths=['/m']: success=True rows=['/m/b.md'] errors=[]
- search paths=['/m']: success=True rows=['/m/b.md'] errors=[]
- grep paths=['/trash']: success=True rows=[] errors=[]
- search paths=['/trash']: success=True rows=[] errors=[]
- delete: success=True rows=['/course/secret.md'] errors=[]
- trash view paths: ['/trash/course/secret.md']
- grep over those paths: success=True rows=['/trash/course/secret.md'] errors=[]
- search over those paths: success=True rows=['/trash/course/secret.md'] errors=[]
- grep p{L}: success=False rows=[] errors=[(<ErrorKind.invalid: 'vfs.invalid'>, "Invalid: grep pattern '\\\\p{L}_count': bad escape \\p at position 0", 'error'), (<ErrorKind.invalid: 'vfs.invalid'>, "Invalid: grep
-   warnings raised: []
- grep [[:alpha:]]: success=True rows=[] errors=[]
-   warnings raised: ['Possible nested set at position 1', 'Possible nested set at position 1']
- grep 500 groups: RAISED ExceptionGroup: impl errors during dispatch (2 sub-exceptions)
-   warnings raised: []
- grep huge repeat: RAISED ExceptionGroup: impl errors during dispatch (2 sub-exceptions)
-   warnings raised: []
- gram plan of [0-7][0-7] and about 34,000 characters (branches, grams): (1, 4096)

## Bodies a grep cannot read
- the binary is written: success=True rows=['/one.pdf'] errors=[]
- grep with one pending binary in scope: success=True rows=['/bad/b.txt', '/bin/break', '/bin/wait', '/ok/a.txt'] errors=[]
- search with one pending binary in scope: success=True rows=['/bad/b.txt', '/ok/a.txt', '/bin/break', '/bin/wait'] errors=[(<ErrorKind.unavailable: 'vfs.unavailable'>, 'Unavailable: no embedding provider is configured; the lexical leg alone answered', 'info'), (<ErrorKind.unavailable: 'vfs.unavailable'>, 'Unavailable: 1 binary in scope is still pending a rendering and not searched; run refresh', 'warning')]
- bodies planted: 1
- grep lines over planted bytes: RAISED UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 7: invalid start byte
- search over planted bytes: success=True rows=['/bad/b.txt', '/ok/a.txt', '/bin/break', '/bin/wait'] errors=[(<ErrorKind.unavailable: 'vfs.unavailable'>, 'Unavailable: no embedding provider is configured; the lexical leg alone answered', 'info'), (<ErrorKind.unavailable: 'vfs.unavailable'>, 'Unavailable: 1 binary in scope is still pending a rendering and not searched; run refresh', 'warning')]
EOF marker not found
- rebuild over planted bytes: success=False rows=[] errors=[(<ErrorKind.unavailable: 'vfs.unavailable'>, "Unavailable: rebuild failed: Could not decode to UTF-8 column 'content' with text 'needle �'", 'error')]

## A list of files, and a wide directory
- search beneath /tiny (rows, errors): (0, ['Unavailable: no embedding provider is configured; the lexical leg alone answered', 'Truncated: at the scope probe budget; narrow the query, add globs or ext filters, or scope'])
- search beneath /low/d1 (rows, errors): (10, ['Unavailable: no embedding provider is configured; the lexical leg alone answered'])
- search beneath /low (rows, errors): (0, ['Unavailable: no embedding provider is configured; the lexical leg alone answered', 'Truncated: at the scope probe budget; narrow the query, add globs or ext filters, or scope'])
- search over 100 listed files (statements, rows, errors): (15, 10, ['Unavailable: no embedding provider is configured; the lexical leg alone answered'])
- grep over 100 listed files (statements, rows, errors): (13, 100, [])
- glob over 100 listed files (statements, rows, errors): (4, 100, [])
- search over 300 listed files (statements, rows, errors): (14, 0, ['Unavailable: no embedding provider is configured; the lexical leg alone answered', 'Truncated: at the scope probe budget; narrow the query, add globs or ext filters, or scope with paths'])
- grep over 300 listed files (statements, rows, errors): (14, 300, [])
- glob over 300 listed files (statements, rows, errors): (5, 300, [])
- search over 1000 listed files (statements, rows, errors): (14, 0, ['Unavailable: no embedding provider is configured; the lexical leg alone answered', 'Truncated: at the scope probe budget; narrow the query, add globs or ext filters, or scope with paths'])
- grep over 1000 listed files (statements, rows, errors): (20, 1000, [])
- glob over 1000 listed files (statements, rows, errors): (8, 1000, [])
- search over 2000 listed files (statements, rows, errors): (14, 0, ['Unavailable: no embedding provider is configured; the lexical leg alone answered', 'Truncated: at the scope probe budget; narrow the query, add globs or ext filters, or scope with paths'])
- grep over 2000 listed files (statements, rows, errors): (30, 2000, [])
- glob over 2000 listed files (statements, rows, errors): (13, 2000, [])
- search over 4000 listed files (statements, rows, errors): (14, 0, ['Unavailable: no embedding provider is configured; the lexical leg alone answered', 'Truncated: at the scope probe budget; narrow the query, add globs or ext filters, or scope with paths'])
- grep over 4000 listed files (statements, rows, errors): (50, 4000, [])
- glob over 4000 listed files (statements, rows, errors): (23, 4000, [])
- search over 5500 listed files (statements, rows, errors): (14, 0, ['Unavailable: no embedding provider is configured; the lexical leg alone answered', 'Truncated: at the scope probe budget; narrow the query, add globs or ext filters, or scope with paths'])
- grep over 5500 listed files (statements, rows, errors): (66, 5500, [])
- glob over 5500 listed files (statements, rows, errors): (31, 5500, [])

## The library's grep in a line
- grep -E 'ab{,1} ' /d/a: ('', 'grep: Invalid preceding regular expression\n', 2)
- grep --include='*.md' ab /d/b.md: ('', "grep: option '--include=*.md' is not supported\n", 2)
- grep -r ab /d/a: ('/d/a:ab x\n/d/a:abb x\n', '', 0)
- grep -rq ab /d/a /nope; echo $?: ('0\n', 'grep: /nope: No such file or directory\n', 0)
- grep -rq ab /nope /d/a; echo $?: ('0\n', 'grep: /nope: No such file or directory\n', 0)
- echo before; grep -rE '(((((((((((((((((((((((((((((((((((((: RAISED RecursionError: maximum recursion depth exceeded

## The same forms under GNU grep
- grep -E ab{,1}  a: ('a x\nab x\n', '', 0)
- grep --include=*.md ab a: ('', '', 1)
- grep -r ab a: ('ab x\nabb x\n', '', 0)
- grep -rq ab a nope: ('', '', 0)
- grep -rq ab nope a: ('', 'grep: nope: No such file or directory\n', 0)
