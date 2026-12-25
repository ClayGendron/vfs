# What a store of another format answers today

SQLite, a file.

## First touch

- one newer: success=False vfs.unavailable.schema retryable=False data={'found': 46, 'expected': 45}
  Schema mismatch: the database schema format is 46; this build expects 45; re-provision the mount
- one older: success=False vfs.unavailable.schema retryable=False data={'found': 44, 'expected': 45}
  Schema mismatch: the database schema format is 44; this build expects 45; re-provision the mount
- the text 'abc': success=False vfs.unavailable.schema retryable=False data={'found': 'abc', 'expected': 45}
  Schema mismatch: the database schema format is abc; this build expects 45; re-provision the mount
- the text '45': success=True 
- 45.5: success=False vfs.unavailable.schema retryable=False data={'found': 45.5, 'expected': 45}
  Schema mismatch: the database schema format is 45.5; this build expects 45; re-provision the mount
- a blob: success=False vfs.unavailable.schema retryable=False data={'found': b'\x00', 'expected': 45}
  Schema mismatch: the database schema format is b'\x00'; this build expects 45; re-provision the mount
- zero: success=False vfs.unavailable.schema retryable=False data={'found': 0, 'expected': 45}
  Schema mismatch: the database schema format is 0; this build expects 45; re-provision the mount
- minus one: success=False vfs.unavailable.schema retryable=False data={'found': -1, 'expected': 45}
  Schema mismatch: the database schema format is -1; this build expects 45; re-provision the mount
- null, the table rebuilt: success=True 
- two rows, the table rebuilt: success=False vfs.unavailable retryable=True data=None
  Unavailable: First touch failed: Multiple rows were found when one or none was required
- no row, every other row there: success=False vfs.unavailable retryable=False data=None
  Unavailable: the database is inconsistently provisioned: existing rows conflict with first touch but no schema-version row is present; repair or re-provision the mount
- no row, only a file left: success=True 
- no row, and an entries table of another shape: success=False vfs.unavailable retryable=False data=None
  Unavailable: the database is inconsistently provisioned: existing rows conflict with first touch but no schema-version row is present; repair or re-provision the mount
- no row, no entries table: success=False vfs.unavailable retryable=False data=None
  Unavailable: the database is inconsistently provisioned: existing rows conflict with first touch but no schema-version row is present; repair or re-provision the mount
- no number column: success=False vfs.unavailable retryable=True data={'vfs.engine_error': {'dialect': 'sqlite', 'code': 1, 'name': 'SQLITE_ERROR'}}
  Unavailable: First touch failed: no such column: vfs_meta.schema_format_version

## Who is judged where a store is older

- the root is older, the system actor calls install_extensions('/'): success=True
- the root is older, ada: MountError: Cannot install the extensions of /: Schema mismatch: the database schema format is 44; this build expects 45; re-provision the mount
  vfs.unavailable.schema retryable=False data={'found': 44, 'expected': 45}
  Schema mismatch: the database schema format is 44; this build expects 45; re-provision the mount
- the root is older, no authority: MountError: Cannot install the extensions of /: Schema mismatch: the database schema format is 44; this build expects 45; re-provision the mount
  vfs.unavailable.schema retryable=False data={'found': 44, 'expected': 45}
  Schema mismatch: the database schema format is 44; this build expects 45; re-provision the mount
- the root is older: add_mount raises MountError: Cannot mount at /data: Schema mismatch: the database schema format is 44; this build expects 45; re-provision the mount
- a mounted store is older: add_mount succeeds
- ada, judged by the root, calls install_extensions('/data'): success=True
- ada reads /data/a.txt: vfs.unavailable.schema retryable=False data={'found': 44, 'expected': 45}
  Schema mismatch: the database schema format is 44; this build expects 45; re-provision the mount
