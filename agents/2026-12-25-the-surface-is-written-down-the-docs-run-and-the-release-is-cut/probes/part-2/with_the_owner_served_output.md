# The owner served by the scratch copy, on in-memory SQLite

- the package asked is the checkout's: False

## Each read verb: the owner it reports, its statements, and a column selected twice

| Verb | Caller | columns=None | {owner_id} | {kind} | statements None/owner/kind | labels ending __1 |
|---|---|---|---|---|---|---|
| read | system | 'carol' | 'carol' | not in the mask | 2/2/2 | 0 |
| read | ada | 'carol' | 'carol' | not in the mask | 3/3/3 | 0 |
| stat | system | 'carol' | 'carol' | not in the mask | 2/2/2 | 0 |
| stat | ada | 'carol' | 'carol' | not in the mask | 3/3/3 | 0 |
| ls | system | 'carol' | 'carol' | not in the mask | 3/3/3 | 0 |
| ls | ada | 'carol' | 'carol' | not in the mask | 4/4/4 | 0 |
| tree | system | 'carol' | 'carol' | not in the mask | 3/3/3 | 0 |
| tree | ada | 'carol' | 'carol' | not in the mask | 4/4/4 | 0 |
| glob | system | 'carol' | 'carol' | not in the mask | 2/2/2 | 0 |
| glob | ada | 'carol' | 'carol' | not in the mask | 3/3/3 | 0 |
| grep | system | 'carol' | 'carol' | not in the mask | 8/8/8 | 0 |
| grep | ada | 'carol' | 'carol' | not in the mask | 9/9/9 | 0 |
| search | system | 'carol' | 'carol' | not in the mask | 12/12/12 | 0 |
| search | ada | 'carol' | 'carol' | not in the mask | 15/15/15 | 0 |
| traverse | system | 'carol' | 'carol' | not in the mask | 4/4/4 | 0 |
| traverse | ada | 'carol' | 'carol' | not in the mask | 5/5/5 | 0 |

## Rows that show less

- stat of a row ada may list, columns=None: not in the mask; 2 in the mask
- stat of a row ada may list, columns=['owner_id']: not in the mask; 2 in the mask
- stat of a road directory, columns=None: not in the mask; 2 in the mask
- stat of a road directory, columns=['owner_id']: not in the mask; 2 in the mask
- stat of the trash head, columns=None: not in the mask; 2 in the mask
- stat of the trash head, columns=['owner_id']: not in the mask; 2 in the mask
- stat of a file no one owns, columns=None: None; 14 in the mask
- stat of a file no one owns, columns=['owner_id']: None; 5 in the mask
- the row of a delete: not in the mask
- stat of the deleted file in the trash: 'carol'
- the row of a write: not in the mask
- the first row of versions: not in the mask

## A batch of 10,000 paths, stat as ada

- columns=None: 3 statements, 10000 rows, 10000 name carol
- columns=['owner_id']: 3 statements, 10000 rows, 10000 name carol
- columns=['kind']: 3 statements, 10000 rows, 0 name carol

## The router, the shell and MCP

- a mount point by stat: None
- a mount point by ls: None
- a mount point by tree: None
- a mount point by glob: None
- stat /bin: None
- stat /bin/ls: None
- stat /dev/null: not in the mask
- stat /trash: not in the mask
- stat /tmp: ['vfs.not_found']
- stat /mcp: not in the mask
- stat /home: not in the mask
- `ls -l /w`: (0, 'drwxrwxrwx directory b\n-rw-rw-rw- file      carol.md\n-rw-rw-rw- file      dash.md\ndrwxrwxrwx directory m\n-rw-rw-rw- file      mine.md\n-rw-rw-rw- file      nobody.md\n-rw-rw-rw- file      odd name.md\n-rw-rw-rw- file      root.md\n', '')
- `stat -c %U /w/carol.md`: (1, '', "stat: the format sequence %U is not supported: the host's stat carries no times or owners\n")
- `stat /w/carol.md`: (0, '  File: /w/carol.md\n  Size: 8         \tregular file\n', '')
- a row of ls over MCP, its keys: ['created_at', 'kind', 'path', 'populated', 'source', 'updated_at', 'version', 'vid']
- the owners it names: [None, 'carol', '-', None, 'ada', None, 'Ada Lovelace', 'root']
- bytes the owner adds to one such row, past the id itself: 25
- the text over MCP: '/w/b/\n/w/carol.md\n/w/dash.md\n/w/m/\n/w/mine.md\n/w/nobody.md\n/w/odd name.md\n/w/roo'

## A copy that loses every attempt

- attempts: 4
- the refusal: ('vfs.conflict', True)
- its message holds the id of a stored entry: False
- its message: Conflict: copy kept losing to concurrent changes: a rival write changed a file under the copy

## Ids in the payload of each routed verb, one success and one refusal, as ada

| stat | [True, False] | 0 |
| read | [True, False] | 0 |
| ls | [True, False] | 0 |
| tree | [True, False] | 0 |
| glob | [True, True] | 0 |
| grep | [True, False] | 0 |
| versions | [True, False] | 0 |
| copy | [True, False] | 0 |
| move | [True, False] | 0 |
| mkdir | [True, False] | 0 |
| delete | [True, False] | 0 |
| restore | [True, False] | 0 |
| chmod | [True, False] | 0 |
- ids found in all: 0

# The same without the one select list of the point fetch

## Each read verb: the owner it reports, its statements, and a column selected twice

| Verb | Caller | columns=None | {owner_id} | {kind} | statements None/owner/kind | labels ending __1 |
|---|---|---|---|---|---|---|
| read | system | 'carol' | 'carol' | not in the mask | 2/2/2 | 0 |
| read | ada | 'carol' | 'carol' | not in the mask | 3/3/3 | 2 |
| stat | system | 'carol' | 'carol' | not in the mask | 2/2/2 | 0 |
| stat | ada | 'carol' | 'carol' | not in the mask | 3/3/3 | 2 |
| ls | system | 'carol' | 'carol' | not in the mask | 3/3/3 | 0 |
| ls | ada | 'carol' | 'carol' | not in the mask | 4/4/4 | 2 |
| tree | system | 'carol' | 'carol' | not in the mask | 3/3/3 | 0 |
| tree | ada | 'carol' | 'carol' | not in the mask | 4/4/4 | 2 |
| glob | system | 'carol' | 'carol' | not in the mask | 2/2/2 | 0 |
| glob | ada | 'carol' | 'carol' | not in the mask | 3/3/3 | 0 |
| grep | system | 'carol' | 'carol' | not in the mask | 8/8/8 | 0 |
| grep | ada | 'carol' | 'carol' | not in the mask | 9/9/9 | 0 |
| search | system | 'carol' | 'carol' | not in the mask | 12/12/12 | 0 |
| search | ada | 'carol' | 'carol' | not in the mask | 15/15/15 | 0 |
| traverse | system | 'carol' | 'carol' | not in the mask | 4/4/4 | 0 |
| traverse | ada | 'carol' | 'carol' | not in the mask | 5/5/5 | 0 |
