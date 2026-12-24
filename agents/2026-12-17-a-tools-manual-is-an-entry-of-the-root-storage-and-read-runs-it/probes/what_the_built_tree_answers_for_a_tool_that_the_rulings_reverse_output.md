## Who runs a host's tool, and where a grant at /bin is kept

- posture read at /, a named caller, `exec /bin/shout`: status 126, vfs.permission_denied: Permission denied: requires contribute
- the same typed in a line: status 126, stderr 'bash: line 1: shout: Permission denied'
- grant contribute at /bin/shout: ok
- after it, `exec /bin/shout`: status 0, stdout 'X'
- grants at /bin/shout: ok; rows [{'principal_id': '*', 'path_prefix': '/', 'level': 'read', 'granted_by': 'system', 'granted_at': datetime.datetime(2026, 12, 17, 20, 37, 55, 617946), 'revision': None}, {'principal_id': 'ann', 'path_prefix': '/bin/shout', 'level': 'contribute', 'granted_by': 'system', 'granted_at': datetime.datetime(2026, 12, 17, 20, 37, 56, 488653), 'revision': None}]
- grants asked at the seam address /.vfs/bin/shout: vfs.invalid: Invalid: the meta root '/.vfs' is internal to each storage and is not addressed 
- grant at a shipped word's path /bin/grep: vfs.invalid: Invalid: a program vfs ships is held by every named caller
- the system writes /bin/mine: vfs.invalid: Invalid: Cannot write beneath '/bin': vfs serves what is there
- posture none at /, a named caller's line `echo a b | wc -w`: status 0, stdout '2\n'
- the same line by a caller with no name: status 127, stderr 'bash: line 1: wc: command not found'
- `ls /bin` by the named caller: ok, 51 rows

## A file written and searched with no index pass between

- `search "quantum zebra"` right after the write: ok, paths ['/notes/zebra.md']
- `search "count the lines of a file"`: paths ['/bin/wc', '/notes/zebra.md', '/bin/grep', '/bin/uniq', '/bin/tail', '/bin/nl']

## What one `rungs_at` of every path a line would ask costs

- paths asked: 112

| Root | Caller | Call | Statements not transaction control |
|---|---|---|---|
| no posture set | named | cold | 16 (rungs ['read_write']) |
| no posture set | named | warm | 3 (rungs ['read_write']) |
| no posture set | no name | cold | 6 (rungs ['read_write']) |
| no posture set | no name | warm | 3 (rungs ['read_write']) |
| posture none at /, grants beside | named | cold | 7 (rungs ['none']) |
| posture none at /, grants beside | named | warm | 3 (rungs ['none']) |
| posture none at /, grants beside | no name | cold | 6 (rungs ['none']) |
| posture none at /, grants beside | no name | warm | 3 (rungs ['none']) |
