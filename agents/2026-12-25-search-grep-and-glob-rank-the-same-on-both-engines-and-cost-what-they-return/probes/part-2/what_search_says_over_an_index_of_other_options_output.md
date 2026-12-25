# What search says over an index of other options

Output of the probe at `0b0dbfda`, run once with `sqlite` and once with `postgres` (16.16).

## sqlite

- search 'user' over the index of the running code: 5 rows, errors [('vfs.unavailable', 'Unavailable: no embedding provider is co')]
- search 'user' over an index of another tokenizer: 0 rows, errors [('vfs.unavailable', 'Unavailable: no embedding provider is co')]
- grep 'user' over the same index: 5 rows, errors []
- refresh over the same index: [('vfs.unavailable', 'Unavailable: the published index was built under other index options (a format, gram-option or chunk-generation change); run rebuild')]
- search 'user' after one rebuild: 5 rows, errors [('vfs.unavailable', 'Unavailable: no embedding provider is co')]
- statements of one search: 9 today, 9 with the flag in the live set's statement
- prototype, index of the running code: 5 rows, current flags [1]
- prototype, the splitter's generation bumped: 5 rows, current flags [1]
- prototype, the tokenizer's version bumped: 5 rows, current flags [0]

## postgres

- search 'user' over the index of the running code: 5 rows, errors [('vfs.unavailable', 'Unavailable: no embedding provider is co')]
- search 'user' over an index of another tokenizer: 0 rows, errors [('vfs.unavailable', 'Unavailable: no embedding provider is co')]
- grep 'user' over the same index: 5 rows, errors []
- refresh over the same index: [('vfs.unavailable', 'Unavailable: the published index was built under other index options (a format, gram-option or chunk-generation change); run rebuild')]
- search 'user' after one rebuild: 5 rows, errors [('vfs.unavailable', 'Unavailable: no embedding provider is co')]
- statements of one search: 8 today, 8 with the flag in the live set's statement
- prototype, index of the running code: 5 rows, current flags [1]
- prototype, the splitter's generation bumped: 5 rows, current flags [1]
- prototype, the tokenizer's version bumped: 5 rows, current flags [0]
