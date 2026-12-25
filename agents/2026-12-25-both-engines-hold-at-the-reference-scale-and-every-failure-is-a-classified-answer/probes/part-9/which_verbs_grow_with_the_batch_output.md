# Which verbs grow with the batch

Output of `which_verbs_grow_with_the_batch.py`, run for each engine on 2026-12-25 against `0b0dbfda`. The append row says nothing: the call the probe makes gives a batch, and an append takes one file.

## sqlite

| Call | system 8 | system 24 | a pair or path more | open 8 | open 24 | a pair or path more | errors |
|---|---|---|---|---|---|---|---|
| read | 1 | 1 | 0 | 3 | 3 | 0 |  |
| stat | 1 | 1 | 0 | 3 | 3 | 0 |  |
| versions | 3 | 3 | 0 | 5 | 5 | 0 |  |
| ls of directories | 2 | 2 | 0 | 4 | 4 | 0 |  |
| traverse | 2 | 2 | 0 | 4 | 4 | 0 |  |
| write, new files | 14 | 14 | 0 | 19 | 19 | 0 |  |
| write, over files | 9 | 9 | 0 | 14 | 14 | 0 |  |
| write, append | 0 | 0 | 0 | 0 | 0 | 0 | ['vfs.invalid'] |
| edit | 8 | 8 | 0 | 13 | 13 | 0 |  |
| chmod | 2 | 2 | 0 | 7 | 7 | 0 |  |
| mkedge | 3 | 3 | 0 | 9 | 9 | 0 |  |
| rmedge | 3 | 3 | 0 | 9 | 9 | 0 |  |
| delete, files | 6 | 6 | 0 | 12 | 12 | 0 |  |
| delete, directories | 8 | 8 | 0 | 30 | 62 | 2 |  |
| restore, files | 8 | 8 | 0 | 13 | 13 | 0 |  |
| restore, directories | 10 | 10 | 0 | 23 | 39 | 1 |  |
| restore, one directory elsewhere | 18 | 18 | 0 | 26 | 26 | 0 |  |
| move, files | 117 | 341 | 14 | 124 | 348 | 14 |  |
| move, directories | 125 | 365 | 15 | 140 | 396 | 16 |  |
| move, files over files | 103 | 295 | 12 | 110 | 302 | 12 |  |
| move, one directory | 19 | 19 | 0 | 27 | 27 | 0 |  |
| copy, files | 124 | 364 | 15 | 131 | 371 | 15 |  |
| copy, directories | 124 | 364 | 15 | 139 | 395 | 16 |  |
| copy, files over files | 114 | 338 | 14 | 120 | 344 | 14 |  |
| copy, one file to many | 124 | 364 | 15 | 131 | 371 | 15 |  |
| copy, one directory | 19 | 19 | 0 | 27 | 27 | 0 |  |
| destroy, one directory | 17 | 17 | 0 | 26 | 26 | 0 |  |

## postgres (16.16)

| Call | system 8 | system 24 | a pair or path more | open 8 | open 24 | a pair or path more | errors |
|---|---|---|---|---|---|---|---|
| read | 1 | 1 | 0 | 4 | 4 | 0 |  |
| stat | 1 | 1 | 0 | 4 | 4 | 0 |  |
| versions | 3 | 3 | 0 | 6 | 6 | 0 |  |
| ls of directories | 2 | 2 | 0 | 5 | 5 | 0 |  |
| traverse | 2 | 2 | 0 | 5 | 5 | 0 |  |
| write, new files | 10 | 10 | 0 | 14 | 14 | 0 |  |
| write, over files | 7 | 7 | 0 | 11 | 11 | 0 |  |
| write, append | 0 | 0 | 0 | 0 | 0 | 0 | ['vfs.invalid'] |
| edit | 6 | 6 | 0 | 10 | 10 | 0 |  |
| chmod | 2 | 2 | 0 | 7 | 7 | 0 |  |
| mkedge | 2 | 2 | 0 | 8 | 8 | 0 |  |
| rmedge | 3 | 3 | 0 | 9 | 9 | 0 |  |
| delete, files | 5 | 5 | 0 | 10 | 10 | 0 |  |
| delete, directories | 7 | 7 | 0 | 28 | 60 | 2 |  |
| restore, files | 7 | 7 | 0 | 11 | 11 | 0 |  |
| restore, directories | 9 | 9 | 0 | 21 | 37 | 1 |  |
| restore, one directory elsewhere | 16 | 16 | 0 | 23 | 23 | 0 |  |
| move, files | 109 | 317 | 13 | 116 | 324 | 13 |  |
| move, directories | 125 | 365 | 15 | 140 | 396 | 16 |  |
| move, files over files | 102 | 294 | 12 | 108 | 300 | 12 |  |
| move, one directory | 19 | 19 | 0 | 27 | 27 | 0 |  |
| copy, files | 84 | 244 | 10 | 83 | 227 | 9 |  |
| copy, directories | 84 | 244 | 10 | 91 | 251 | 10 |  |
| copy, files over files | 98 | 290 | 12 | 96 | 272 | 11 |  |
| copy, one file to many | 84 | 244 | 10 | 83 | 227 | 9 |  |
| copy, one directory | 14 | 14 | 0 | 21 | 21 | 0 |  |
| destroy, one directory | 16 | 16 | 0 | 24 | 24 | 0 |  |
