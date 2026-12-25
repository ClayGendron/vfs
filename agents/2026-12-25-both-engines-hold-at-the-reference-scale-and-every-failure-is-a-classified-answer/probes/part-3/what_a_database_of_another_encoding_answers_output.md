# What a Postgres database of another encoding answers

EXECUTED on 2026-12-25 on the tree at `0b0dbfda`, against Postgres 16.16, by [the probe](what_a_database_of_another_encoding_answers.py).

## The run

```text
UTF8 ['UTF8']
SQL_ASCII SHOW server_encoding answers ['SQL_ASCII', None]
SQL_ASCII write of é served
SQL_ASCII range (1, 3) [('vfs.unavailable', True, {'vfs.engine_error': {'dialect': 'postgresql', 'sqlstate': '22021'}})]
SQL_ASCII write of a character LATIN1 has not served
LATIN1 SHOW server_encoding answers ['LATIN1', None]
LATIN1 write of é served
LATIN1 range (1, 3) served
LATIN1 write of a character LATIN1 has not [('vfs.unavailable', True, {'vfs.engine_error': {'dialect': 'postgresql', 'sqlstate': '22P05'}})]
MULE_INTERNAL no connection: FeatureNotSupportedError: conversion between UTF8 and MULE_INTERNAL is not supported
```

