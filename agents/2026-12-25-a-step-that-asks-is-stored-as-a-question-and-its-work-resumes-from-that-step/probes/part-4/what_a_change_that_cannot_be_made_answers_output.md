# Output of `what_a_change_that_cannot_be_made_answers.py`

Run on 2026-12-25 at `0b0dbfda` with `PYTHONPATH=. uv run --no-sync python`, Python 3.13. The vids differ from run to run.

```text
SQLite, at the root
   differs in {'data': (None, {'dest': {'kind': 'file', 'version': 2, 'vid': '10ae2cd41fd643505973', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e'}, 'vfs.target': '/f.txt'})}
  move, nothing there and a target that stands: the preview: ('vfs.not_found', '/none.txt', 'Not found', None)
  move, nothing there and a target that stands: the storage: ('vfs.not_found', '/none.txt', 'Not found', {'dest': {'kind': 'file', 'version': 2, 'vid': '10ae2cd41fd643505973', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e'}, 'vfs.target': '/f.txt'})
  edit of a directory: the preview: None
  edit of a directory: the storage: ('vfs.wrong_kind', '/d', 'Wrong kind: directory', {'kind': 'directory'})
  edit of a bytes file: the preview: None
  edit of a bytes file: the storage: ('vfs.wrong_kind', '/b.bin', 'Wrong kind: binary body; replace the bytes through write', None)
  write over a directory: the preview: None
  write over a directory: the storage: ('vfs.wrong_kind', '/d', 'Wrong kind: directory', {'kind': 'directory'})
  write with no folder there: the preview: None
  write with no folder there: the storage: ('vfs.not_found', '/no', 'Not found', {'vfs.target': '/no/such/f.txt'})
  delete of a full folder without cascade: the preview: None
  delete of a full folder without cascade: the storage: ('vfs.not_empty', '/d', 'Directory not empty', None)
  move onto a file without replace: the preview: None
  move onto a file without replace: the storage: ('vfs.exists', '/f.txt', 'Already exists', {'kind': 'file', 'version': 2, 'vid': '10ae2cd41fd643505973', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e', 'vfs.target': '/b.bin'})
  equal in every field: 28 of 35
Postgres 16, at the root
   differs in {'data': (None, {'dest': {'kind': 'file', 'version': 2, 'vid': '3f2c7d3360f798da7925', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e'}, 'vfs.target': '/f.txt'})}
  move, nothing there and a target that stands: the preview: ('vfs.not_found', '/none.txt', 'Not found', None)
  move, nothing there and a target that stands: the storage: ('vfs.not_found', '/none.txt', 'Not found', {'dest': {'kind': 'file', 'version': 2, 'vid': '3f2c7d3360f798da7925', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e'}, 'vfs.target': '/f.txt'})
  edit of a directory: the preview: None
  edit of a directory: the storage: ('vfs.wrong_kind', '/d', 'Wrong kind: directory', {'kind': 'directory'})
  edit of a bytes file: the preview: None
  edit of a bytes file: the storage: ('vfs.wrong_kind', '/b.bin', 'Wrong kind: binary body; replace the bytes through write', None)
  write over a directory: the preview: None
  write over a directory: the storage: ('vfs.wrong_kind', '/d', 'Wrong kind: directory', {'kind': 'directory'})
  write with no folder there: the preview: None
  write with no folder there: the storage: ('vfs.not_found', '/no', 'Not found', {'vfs.target': '/no/such/f.txt'})
  delete of a full folder without cascade: the preview: None
  delete of a full folder without cascade: the storage: ('vfs.not_empty', '/d', 'Directory not empty', None)
  move onto a file without replace: the preview: None
  move onto a file without replace: the storage: ('vfs.exists', '/f.txt', 'Already exists', {'kind': 'file', 'version': 2, 'vid': '3f2c7d3360f798da7925', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e', 'vfs.target': '/b.bin'})
  equal in every field: 28 of 35
SQLite, on a mount
this file system keeps its sessions, jobs and call log in memory, because its root storage names no database for them; they end with this process and no other process sees them. A mount beneath the root is a database: make the root storage a database to keep them there.
   differs in {'data': (None, {'dest': {'kind': 'file', 'version': 2, 'vid': 'ba46d0e8674eed26b423', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e'}, 'vfs.target': '/m/f.txt'})}
  move, nothing there and a target that stands: the preview: ('vfs.not_found', '/m/none.txt', 'Not found', None)
  move, nothing there and a target that stands: the storage: ('vfs.not_found', '/m/none.txt', 'Not found', {'dest': {'kind': 'file', 'version': 2, 'vid': 'ba46d0e8674eed26b423', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e'}, 'vfs.target': '/m/f.txt'})
  edit of a directory: the preview: None
  edit of a directory: the storage: ('vfs.wrong_kind', '/m/d', 'Wrong kind: directory', {'kind': 'directory'})
  edit of a bytes file: the preview: None
  edit of a bytes file: the storage: ('vfs.wrong_kind', '/m/b.bin', 'Wrong kind: binary body; replace the bytes through write', None)
  write over a directory: the preview: None
  write over a directory: the storage: ('vfs.wrong_kind', '/m/d', 'Wrong kind: directory', {'kind': 'directory'})
  write with no folder there: the preview: None
  write with no folder there: the storage: ('vfs.not_found', '/m/no', 'Not found', {'vfs.target': '/m/no/such/f.txt'})
  delete of a full folder without cascade: the preview: None
  delete of a full folder without cascade: the storage: ('vfs.not_empty', '/m/d', 'Directory not empty', None)
  move onto a file without replace: the preview: None
  move onto a file without replace: the storage: ('vfs.exists', '/m/f.txt', 'Already exists', {'kind': 'file', 'version': 2, 'vid': 'ba46d0e8674eed26b423', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e', 'vfs.target': '/m/b.bin'})
  equal in every field: 28 of 35
Postgres 16, on a mount
this file system keeps its sessions, jobs and call log in memory, because its root storage names no database for them; they end with this process and no other process sees them. A mount beneath the root is a database: make the root storage a database to keep them there.
   differs in {'data': (None, {'dest': {'kind': 'file', 'version': 2, 'vid': '2154586e4d811baee429', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e'}, 'vfs.target': '/m/f.txt'})}
  move, nothing there and a target that stands: the preview: ('vfs.not_found', '/m/none.txt', 'Not found', None)
  move, nothing there and a target that stands: the storage: ('vfs.not_found', '/m/none.txt', 'Not found', {'dest': {'kind': 'file', 'version': 2, 'vid': '2154586e4d811baee429', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e'}, 'vfs.target': '/m/f.txt'})
  edit of a directory: the preview: None
  edit of a directory: the storage: ('vfs.wrong_kind', '/m/d', 'Wrong kind: directory', {'kind': 'directory'})
  edit of a bytes file: the preview: None
  edit of a bytes file: the storage: ('vfs.wrong_kind', '/m/b.bin', 'Wrong kind: binary body; replace the bytes through write', None)
  write over a directory: the preview: None
  write over a directory: the storage: ('vfs.wrong_kind', '/m/d', 'Wrong kind: directory', {'kind': 'directory'})
  write with no folder there: the preview: None
  write with no folder there: the storage: ('vfs.not_found', '/m/no', 'Not found', {'vfs.target': '/m/no/such/f.txt'})
  delete of a full folder without cascade: the preview: None
  delete of a full folder without cascade: the storage: ('vfs.not_empty', '/m/d', 'Directory not empty', None)
  move onto a file without replace: the preview: None
  move onto a file without replace: the storage: ('vfs.exists', '/m/f.txt', 'Already exists', {'kind': 'file', 'version': 2, 'vid': '2154586e4d811baee429', 'content_hash': 'c45d3a272228cc542168164ba961fa622e95260bfd107eb1276940cb5209433e', 'vfs.target': '/m/b.bin'})
  equal in every field: 28 of 35
```
