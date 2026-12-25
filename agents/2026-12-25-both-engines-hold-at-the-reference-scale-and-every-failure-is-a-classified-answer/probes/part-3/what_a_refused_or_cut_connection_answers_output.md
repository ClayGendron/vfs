# What a refused or cut connection answers

EXECUTED on 2026-12-25 on the tree at `0b0dbfda`, against Postgres 16.16, by [the probe](what_a_refused_or_cut_connection_answers.py), once on the tree as it is and once under [the prototype](prototype.py).

## Today

```text
asyncpg  a wrong password: RAISED asyncpg.exceptions.InvalidPasswordError: 'password authentication failed for user "vfs_r_8d4d8441"'
asyncpg  a wrong password, install_extensions: RAISED asyncpg.exceptions.InvalidPasswordError: 'password authentication failed for user "vfs_r_8d4d8441"'
asyncpg  a missing database: RAISED asyncpg.exceptions.InvalidCatalogNameError: 'database "vfs_absent" does not exist'
asyncpg  a port nobody listens on: vfs.unavailable retryable=True None "Unavailable: First touch failed: [Errno 111] Connect call failed ('127.0.0.1', 1)"
asyncpg  a host with no address: vfs.unavailable retryable=True None 'Unavailable: First touch failed: [Errno -2] Name or service not known'
asyncpg  an argument the driver does not know: RAISED builtins.TypeError: "connect() got an unexpected keyword argument 'nonsense'"
asyncpg  a value the driver refuses: RAISED asyncpg.exceptions._base.ClientConfigurationError: '`sslmode` parameter must be one of: disable, allow, prefer, require, v'
asyncpg  a wrong password in a pool the application made: RAISED asyncpg.exceptions.InvalidPasswordError: 'password authentication failed for user "vfs_r_8d4d8441"'
asyncpg  first write: served
asyncpg  an idle cut, then a read: vfs.unavailable.backend retryable=True None "Backend unavailable: stat failed: <class 'asyncpg.exceptions._base.InterfaceError'>: connection is closed", attempts 1
asyncpg  an idle cut, then a write: served, attempts 1
asyncpg  1 cut(s) before the statement: vfs.unavailable.backend retryable=True None "Backend unavailable: write failed: <class 'asyncpg.exceptions._base.InterfaceError'>: cannot call PreparedStat", attempts 1
asyncpg  9 cut(s) before the statement: vfs.unavailable.backend retryable=True None "Backend unavailable: write failed: <class 'asyncpg.exceptions._base.InterfaceError'>: connection is closed", attempts 1
asyncpg  a cut before the commit: vfs.unavailable.in_doubt retryable=False None "Outcome unknown: write failed at its commit: <class 'asyncpg.exceptions._base.InterfaceError'>: cannot call Tr", attempts 1
asyncpg  a cut inside the COPY of a bulk insert: vfs.unavailable.backend retryable=True None "Backend unavailable: write failed: <class 'asyncpg.exceptions._base.InterfaceError'>: cannot call Transaction.", attempts 1
asyncpg  a cut while a new connection is set up: RAISED asyncpg.exceptions._base.InterfaceError: 'connection is closed'
asyncpg  a table's rights withdrawn under a verb: vfs.internal retryable=False {'dialect': 'postgresql', 'sqlstate': '42501'} "Internal error: stat hit a permanent statement defect: <class 'asyncpg.exceptions.InsufficientPrivilegeError'>"
asyncpg  the login withdrawn, call 1: vfs.unavailable.backend retryable=True None "Backend unavailable: stat failed: <class 'asyncpg.exceptions._base.InterfaceError'>: connection is closed", attempts 1
asyncpg  the login withdrawn, call 2: RAISED asyncpg.exceptions.InvalidAuthorizationSpecificationError: 'role "vfs_r_8d4d8441" is not permitted to log in', attempts 1
psycopg  a wrong password: vfs.unavailable retryable=True None 'Unavailable: First touch failed: connection failed: connection to server at "127.0.0.1", port 15416 failed: FA'
psycopg  a wrong password, install_extensions: vfs.unavailable retryable=True None 'Unavailable: Install extensions failed: connection failed: connection to server at "127.0.0.1", port 15416 fai'
psycopg  a missing database: vfs.unavailable retryable=True None 'Unavailable: First touch failed: connection failed: connection to server at "127.0.0.1", port 15416 failed: FA'
psycopg  a port nobody listens on: vfs.unavailable retryable=True None 'Unavailable: First touch failed: connection failed: connection to server at "127.0.0.1", port 1 failed: Connec'
psycopg  a host with no address: vfs.unavailable retryable=True None "Unavailable: First touch failed: failed to resolve host 'no-such-host.invalid': [Errno -2] Name or service not"
psycopg  an argument the driver does not know: vfs.internal retryable=False None 'Internal error: First touch hit a permanent statement defect: invalid connection option "nonsense"\n'
psycopg  a value the driver refuses: vfs.unavailable retryable=True None 'Unavailable: First touch failed: connection is bad: invalid sslmode value: "sideways"'
psycopg  a wrong password in a pool the application made: vfs.unavailable retryable=True None 'Unavailable: First touch failed: connection failed: connection to server at "127.0.0.1", port 15416 failed: FA'
psycopg  first write: served
psycopg  an idle cut, then a read: vfs.unavailable.backend retryable=True {'dialect': 'postgresql', 'sqlstate': '57P01'} 'Backend unavailable: stat failed: terminating connection due to administrator command', attempts 1
psycopg  an idle cut, then a write: served, attempts 1
psycopg  1 cut(s) before the statement: vfs.unavailable.backend retryable=True {'dialect': 'postgresql', 'sqlstate': '57P01'} 'Backend unavailable: write failed: terminating connection due to administrator command', attempts 1
psycopg  9 cut(s) before the statement: vfs.unavailable.backend retryable=True {'dialect': 'postgresql', 'sqlstate': '57P01'} 'Backend unavailable: write failed: terminating connection due to administrator command', attempts 1
psycopg  a cut before the commit: vfs.unavailable.in_doubt retryable=False None 'Outcome unknown: write failed at its commit: terminating connection due to administrator command', attempts 1
psycopg  a cut while a new connection is set up: vfs.unavailable.backend retryable=True {'dialect': 'postgresql', 'sqlstate': '57P01'} 'Backend unavailable: First touch failed: terminating connection due to administrator command'
psycopg  a table's rights withdrawn under a verb: vfs.internal retryable=False {'dialect': 'postgresql', 'sqlstate': '42501'} 'Internal error: stat hit a permanent statement defect: permission denied for table vfs_entries'
psycopg  the login withdrawn, call 1: vfs.unavailable.backend retryable=True {'dialect': 'postgresql', 'sqlstate': '57P01'} 'Backend unavailable: stat failed: terminating connection due to administrator command', attempts 1
psycopg  the login withdrawn, call 2: vfs.unavailable retryable=True None 'Unavailable: stat failed: connection failed: connection to server at "127.0.0.1", port 15416 failed: FATAL:  r', attempts 1
```

## Under the prototype

```text
asyncpg  a wrong password: vfs.unavailable retryable=False {'dialect': 'postgresql', 'sqlstate': '28P01'} 'Unavailable: deployment: password authentication failed for user "vfs_r_b4991b49"'
asyncpg  a wrong password, install_extensions: RAISED prototype.ConnectRefused: 'password authentication failed for user "vfs_r_b4991b49"'
asyncpg  a missing database: vfs.unavailable retryable=False {'dialect': 'postgresql', 'sqlstate': '3D000'} 'Unavailable: deployment: database "vfs_absent" does not exist'
asyncpg  a port nobody listens on: vfs.unavailable.backend retryable=True None "Backend unavailable: [Errno 111] Connect call failed ('127.0.0.1', 1)"
asyncpg  a host with no address: vfs.unavailable.backend retryable=True None 'Backend unavailable: [Errno -2] Name or service not known'
asyncpg  an argument the driver does not know: RAISED builtins.TypeError: "connect() got an unexpected keyword argument 'nonsense'"
asyncpg  a value the driver refuses: vfs.unavailable retryable=False None 'Unavailable: deployment: `sslmode` parameter must be one of: disable, allow, prefer, require, verify-ca, verif'
asyncpg  a wrong password in a pool the application made: vfs.unavailable retryable=False {'dialect': 'postgresql', 'sqlstate': '28P01'} 'Unavailable: deployment: password authentication failed for user "vfs_r_b4991b49"'
asyncpg  first write: served
asyncpg  an idle cut, then a read: served, attempts 2
asyncpg  an idle cut, then a write: served, attempts 2
asyncpg  1 cut(s) before the statement: served, attempts 2
asyncpg  9 cut(s) before the statement: vfs.unavailable.backend retryable=True None "Backend unavailable: write failed: <class 'asyncpg.exceptions._base.InterfaceError'>: connection is closed", attempts 2
asyncpg  a cut before the commit: vfs.unavailable.in_doubt retryable=False None "Outcome unknown: <class 'asyncpg.exceptions._base.InterfaceError'>: cannot call Transaction.commit(): the unde", attempts 1
asyncpg  a cut inside the COPY of a bulk insert: served, attempts 2
asyncpg  a cut while a new connection is set up: vfs.unavailable.backend retryable=True None 'Backend unavailable: connection is closed'
asyncpg  a table's rights withdrawn under a verb: vfs.unavailable retryable=False {'dialect': 'postgresql', 'sqlstate': '42501'} "Unavailable: deployment: <class 'asyncpg.exceptions.InsufficientPrivilegeError'>: permission denied for table "
asyncpg  the login withdrawn, call 1: vfs.unavailable retryable=False {'dialect': 'postgresql', 'sqlstate': '28000'} 'Unavailable: deployment: role "vfs_r_b4991b49" is not permitted to log in', attempts 2
asyncpg  the login withdrawn, call 2: vfs.unavailable retryable=False {'dialect': 'postgresql', 'sqlstate': '28000'} 'Unavailable: deployment: role "vfs_r_b4991b49" is not permitted to log in', attempts 1
psycopg  a wrong password: vfs.unavailable.backend retryable=True None 'Backend unavailable: connection failed: connection to server at "127.0.0.1", port 15416 failed: FATAL:  passwo'
psycopg  a wrong password, install_extensions: RAISED prototype.ConnectRefused: 'connection failed: connection to server at "127.0.0.1", port 15416 fai'
psycopg  a missing database: vfs.unavailable.backend retryable=True None 'Backend unavailable: connection failed: connection to server at "127.0.0.1", port 15416 failed: FATAL:  databa'
psycopg  a port nobody listens on: vfs.unavailable.backend retryable=True None 'Backend unavailable: connection failed: connection to server at "127.0.0.1", port 1 failed: Connection refused'
psycopg  a host with no address: vfs.unavailable.backend retryable=True None "Backend unavailable: failed to resolve host 'no-such-host.invalid': [Errno -2] Name or service not known"
psycopg  an argument the driver does not know: vfs.unavailable.backend retryable=True None 'Backend unavailable: invalid connection option "nonsense"\n'
psycopg  a value the driver refuses: vfs.unavailable.backend retryable=True None 'Backend unavailable: connection is bad: invalid sslmode value: "sideways"'
psycopg  a wrong password in a pool the application made: vfs.unavailable.backend retryable=True None 'Backend unavailable: connection failed: connection to server at "127.0.0.1", port 15416 failed: FATAL:  passwo'
psycopg  first write: served
psycopg  an idle cut, then a read: served, attempts 2
psycopg  an idle cut, then a write: served, attempts 2
psycopg  1 cut(s) before the statement: served, attempts 2
psycopg  9 cut(s) before the statement: vfs.unavailable.backend retryable=True {'dialect': 'postgresql', 'sqlstate': '57P01'} 'Backend unavailable: write failed: terminating connection due to administrator command', attempts 2
psycopg  a cut before the commit: vfs.unavailable.in_doubt retryable=False {'dialect': 'postgresql', 'sqlstate': '57P01'} 'Outcome unknown: terminating connection due to administrator command', attempts 1
psycopg  a cut while a new connection is set up: served
psycopg  a table's rights withdrawn under a verb: vfs.unavailable retryable=False {'dialect': 'postgresql', 'sqlstate': '42501'} 'Unavailable: deployment: permission denied for table vfs_entries'
psycopg  the login withdrawn, call 1: vfs.unavailable.backend retryable=True None 'Backend unavailable: connection failed: connection to server at "127.0.0.1", port 15416 failed: FATAL:  role "', attempts 2
psycopg  the login withdrawn, call 2: vfs.unavailable.backend retryable=True None 'Backend unavailable: connection failed: connection to server at "127.0.0.1", port 15416 failed: FATAL:  role "', attempts 1
```

