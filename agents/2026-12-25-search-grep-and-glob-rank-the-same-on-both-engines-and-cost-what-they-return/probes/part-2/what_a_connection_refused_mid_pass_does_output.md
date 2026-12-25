# What a connection refused in the middle of a pass does

Output of this probe with `src/` as at `0b0dbfda`, on Postgres 16 with asyncpg.

## The server is starting up

- RAISED CannotConnectNowError: the database system is starting up
- a SQLAlchemyError or an OSError: False
- quotes the file: False
- the lease is still held: True

## The role may no longer connect

- RAISED InsufficientPrivilegeError: permission denied for database
- a SQLAlchemyError or an OSError: False
- quotes the file: False
- the lease is still held: True
