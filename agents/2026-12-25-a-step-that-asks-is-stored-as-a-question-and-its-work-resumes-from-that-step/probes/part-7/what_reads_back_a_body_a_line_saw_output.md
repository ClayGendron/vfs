# Output of `what_reads_back_a_body_a_line_saw.py`

Captured on 2026-12-25 at `0b0dbfda`, with `uv run python`, once on a SQLite file and once on Postgres 16.16 in a schema of its own, dropped at the end.

### sqlite

traits: {'vid': 'entry_version', 'versions': 'kept', 'session_changes': 'recorded'} 

| What happened to the file since | By its path | By its id | The id's vid at the version seen is the vid seen |
|---|---|---|---|
| nothing, text | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| nothing, bytes | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| rewritten, text | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| rewritten, bytes | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| appended, text | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| chmodded, text | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| chmodded, bytes | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| chmod_then_read, text | the body seen, hash equal, vid differs | the body seen, hash equal, vid differs | True |
| chmod_then_read, bytes | the body seen, hash equal, vid differs | the body seen, hash equal, vid differs | True |
| moved, text | vfs.not_found | the body seen, hash equal, vid equal | True |
| moved, bytes | vfs.not_found | the body seen, hash equal, vid equal | True |
| deleted, text | vfs.not_found | the body seen, hash equal, vid equal | True |
| deleted, bytes | vfs.not_found | the body seen, hash equal, vid equal | True |
| made_again, text | ANOTHER BODY, hash differs, vid differs | the body seen, hash equal, vid equal | True |
| made_again, bytes | ANOTHER BODY, hash differs, vid differs | the body seen, hash equal, vid equal | True |
| replaced_by_move, text | ANOTHER BODY, hash differs, vid differs | the body seen, hash equal, vid equal | True |
| replaced_by_move, bytes | ANOTHER BODY, hash differs, vid differs | the body seen, hash equal, vid equal | True |
| replaced_by_copy, text | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| replaced_by_copy, bytes | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| destroyed, text | vfs.not_found | vfs.not_found | no such entry |
| destroyed, bytes | vfs.not_found | vfs.not_found | no such entry |

Statements, transaction control left out:

- 1 files: 3 to find ids by path, 2 to prove them by vid, 4 to read the bodies
- 1000 files: 2 to find ids by path, 2 to prove them by vid, 4 to read the bodies
- bob, with a grant at the folder: the body
- bob, after the revoke: ['vfs.not_found']

### postgres 16

traits: {'vid': 'entry_version', 'versions': 'kept', 'session_changes': 'recorded'} 

| What happened to the file since | By its path | By its id | The id's vid at the version seen is the vid seen |
|---|---|---|---|
| nothing, text | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| nothing, bytes | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| rewritten, text | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| rewritten, bytes | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| appended, text | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| chmodded, text | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| chmodded, bytes | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| chmod_then_read, text | the body seen, hash equal, vid differs | the body seen, hash equal, vid differs | True |
| chmod_then_read, bytes | the body seen, hash equal, vid differs | the body seen, hash equal, vid differs | True |
| moved, text | vfs.not_found | the body seen, hash equal, vid equal | True |
| moved, bytes | vfs.not_found | the body seen, hash equal, vid equal | True |
| deleted, text | vfs.not_found | the body seen, hash equal, vid equal | True |
| deleted, bytes | vfs.not_found | the body seen, hash equal, vid equal | True |
| made_again, text | ANOTHER BODY, hash differs, vid differs | the body seen, hash equal, vid equal | True |
| made_again, bytes | ANOTHER BODY, hash differs, vid differs | the body seen, hash equal, vid equal | True |
| replaced_by_move, text | ANOTHER BODY, hash differs, vid differs | the body seen, hash equal, vid equal | True |
| replaced_by_move, bytes | ANOTHER BODY, hash differs, vid differs | the body seen, hash equal, vid equal | True |
| replaced_by_copy, text | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| replaced_by_copy, bytes | the body seen, hash equal, vid equal | the body seen, hash equal, vid equal | True |
| destroyed, text | vfs.not_found | vfs.not_found | no such entry |
| destroyed, bytes | vfs.not_found | vfs.not_found | no such entry |

Statements, transaction control left out:

- 1 files: 3 to find ids by path, 3 to prove them by vid, 5 to read the bodies
- 1000 files: 3 to find ids by path, 3 to prove them by vid, 5 to read the bodies
- bob, with a grant at the folder: the body
- bob, after the revoke: ['vfs.not_found']
