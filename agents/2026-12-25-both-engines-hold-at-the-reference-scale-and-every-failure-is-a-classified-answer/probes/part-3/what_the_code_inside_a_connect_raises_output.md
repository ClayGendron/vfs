# What the code inside a connect raises

EXECUTED on 2026-12-25 on the tree at `0b0dbfda`, by [the probe](what_the_code_inside_a_connect_raises.py). Postgres 16.16, asyncpg 0.32.0, psycopg 3.3.9. The kind at the end of each line is the one decision 2 of the part gives; the tree gives none of them.

```text
-- settings and arguments
asyncpg  a setting with an unknown name: asyncpg.exceptions.UndefinedObjectError, code 42704, raised in asyncpg: deployment
asyncpg  a setting with a wrong value: asyncpg.exceptions.InvalidParameterValueError, code 22023, raised in asyncpg: deployment
psycopg  a setting with an unknown name: psycopg.OperationalError, code None, raised in psycopg: backend_unavailable, retryable
psycopg  a setting with a wrong value: psycopg.OperationalError, code None, raised in psycopg: backend_unavailable, retryable
asyncpg  an argument the driver does not know: builtins.TypeError, code None, raised in sqlalchemy: deployment
psycopg  an argument the driver does not know: psycopg.ProgrammingError, code None, raised in psycopg: deployment
asyncpg  a value the driver refuses: asyncpg.exceptions._base.ClientConfigurationError, code None, raised in asyncpg: deployment
asyncpg  a value of the wrong type: builtins.TypeError, code None, raised in asyncio: backend_unavailable, retryable
psycopg  a value the driver refuses: psycopg.OperationalError, code None, raised in psycopg: backend_unavailable, retryable
asyncpg  a certificate no authority signed: ssl.SSLCertVerificationError, code None, raised in ssl: deployment
-- the application's own code
asyncpg  a password function gets an error page: json.decoder.JSONDecodeError, code None, raised in json: backend_unavailable, retryable
asyncpg  an async password function gets an error page: json.decoder.JSONDecodeError, code None, raised in json: backend_unavailable, retryable
asyncpg  a password function gets null: builtins.TypeError, code None, raised in __main__: backend_unavailable, retryable
asyncpg  a password function returns None: asyncpg.exceptions.InvalidPasswordError, code 28P01, raised in asyncpg: deployment
asyncpg  a password function returns a number: asyncpg.exceptions._base.InternalClientError, code None, raised in asyncpg: backend_unavailable, retryable
asyncpg  a do_connect hook gets an error page: json.decoder.JSONDecodeError, code None, raised in json: backend_unavailable, retryable
psycopg  a do_connect hook gets an error page: json.decoder.JSONDecodeError, code None, raised in json: backend_unavailable, retryable
asyncpg  a connect listener raises a TypeError: builtins.TypeError, code None, raised in __main__: backend_unavailable, retryable
asyncpg  an async_creator gets an error page: json.decoder.JSONDecodeError, code None, raised in json: backend_unavailable, retryable
psycopg  an async_creator gets null: builtins.TypeError, code None, raised in __main__: backend_unavailable, retryable
```
