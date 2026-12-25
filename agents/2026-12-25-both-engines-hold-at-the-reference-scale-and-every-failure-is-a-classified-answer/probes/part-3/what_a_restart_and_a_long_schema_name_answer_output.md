# What a restart and a long schema name answer

EXECUTED on 2026-12-25 on the tree at `0b0dbfda`, against Postgres 16.16, by [the probe](what_a_restart_and_a_long_schema_name_answer.py).

## today

```text
asyncpg  idle 5, ended 5; the next three calls:
    [('vfs.unavailable.backend', True, "Backend unavailable: stat failed: <class 'asyncpg.exceptions._base.InterfaceError'>: connection is closed")]
    served
    served
asyncpg  a schema name of 64 characters: [('vfs.unavailable', True, "Unavailable: First touch failed: Identifier 'vvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvv'")]
psycopg  idle 5, ended 5; the next three calls:
    [('vfs.unavailable.backend', True, 'Backend unavailable: stat failed: terminating connection due to administrator command')]
    served
    served
psycopg  a schema name of 64 characters: [('vfs.unavailable', True, "Unavailable: First touch failed: Identifier 'vvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvv'")]
```

## prototype

```text
asyncpg  idle 5, ended 5; the next three calls:
    served
    served
    served
asyncpg  a schema name of 64 characters: [('vfs.unavailable', True, "Unavailable: First touch failed: Identifier 'vvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvv'")]
psycopg  idle 5, ended 5; the next three calls:
    served
    served
    served
psycopg  a schema name of 64 characters: [('vfs.unavailable', True, "Unavailable: First touch failed: Identifier 'vvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvvv'")]
```
