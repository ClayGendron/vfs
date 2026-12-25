# What part_1_what_an_idle_cut_and_a_range_answer.py printed

Run on 2026-12-25 against `dev` at `0b0dbfda`, by [the probe beside this page](part_1_what_an_idle_cut_and_a_range_answer.py), on Postgres 16.16 with pgvector 0.8.0, asyncpg and psycopg.

```text
postgresql+asyncpg backends ended [2]
postgresql+asyncpg read 0 False [('vfs.unavailable.backend', True, None)]
postgresql+asyncpg read 1 True []
postgresql+asyncpg read 2 True []
postgresql+asyncpg backends ended [2]
postgresql+asyncpg write 0 False [('vfs.unavailable.backend', True, None)]
postgresql+asyncpg write 1 True []
postgresql+asyncpg write 2 True []
postgresql+asyncpg UTF8 range (0, 3) True []
postgresql+asyncpg UTF8 range (1, 3) True []
postgresql+asyncpg UTF8 range (0, 4) True []
postgresql+psycopg backends ended [2]
postgresql+psycopg read 0 False [('vfs.unavailable.backend', True, {'vfs.engine_error': {'dialect': 'postgresql', 'sqlstate': '57P01'}})]
postgresql+psycopg read 1 True []
postgresql+psycopg read 2 True []
postgresql+psycopg backends ended [2]
postgresql+psycopg write 0 False [('vfs.unavailable.backend', True, {'vfs.engine_error': {'dialect': 'postgresql', 'sqlstate': '57P01'}})]
postgresql+psycopg write 1 True []
postgresql+psycopg write 2 True []
postgresql+psycopg UTF8 range (0, 3) True []
postgresql+psycopg UTF8 range (1, 3) True []
postgresql+psycopg UTF8 range (0, 4) True []
```
