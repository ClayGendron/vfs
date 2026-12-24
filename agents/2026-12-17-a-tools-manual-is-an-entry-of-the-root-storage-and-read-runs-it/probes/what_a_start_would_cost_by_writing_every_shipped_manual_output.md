## The texts

- shipped words: 50; builtins of bash: 63; overlap: []
- names in all: 113; bytes of text: 75957
- builtins with no manual from shell_manual: []
- names that are no lawful segment beneath /bin, or that the gate rewrites: [('.', '/bin', None)]
- special builtins of the crate as exported: not exported to Python; listed in crates/vfs-shell/src/machine/builtins/mod.rs SPECIAL

## A file system in memory, as the suite builds thousands of

| Step | Statements | Of them not transaction control | Wall ms, once |
|---|---|---|---|
| first call of the file system (schema made where it is new) | 155 | 80 | 104.9 |
| one batch write of 112 manuals | 34 | 13 | 80.5 |

First write: success True, 112 rows, changes {'file': 112}.

| the same batch again | 18 | 13 | 28.4 |

Second write: success True, 112 rows, changes {'file': 112}.

| one glob of the head reading each content_hash | 2 | 1 | 12.3 |

Glob: success True, 112 rows.

## A SQLite file, first process

| Step | Statements | Of them not transaction control | Wall ms, once |
|---|---|---|---|
| first call of the file system (schema made where it is new) | 156 | 80 | 96.8 |
| one batch write of 112 manuals | 32 | 12 | 108.2 |

First write: success True, 112 rows, changes {'file': 112}.

| the same batch again | 7 | 2 | 28.5 |

Second write: success True, 112 rows, changes {'file': 112}.

| one glob of the head reading each content_hash | 2 | 1 | 11.0 |

Glob: success True, 112 rows.

## The same SQLite file, a second process starting warm

| Step | Statements | Of them not transaction control | Wall ms, once |
|---|---|---|---|
| first call of the file system (schema made where it is new) | 14 | 5 | 30.4 |
| one batch write of 112 manuals | 18 | 2 | 35.3 |

First write: success True, 112 rows, changes {'file': 112}.

| the same batch again | 7 | 2 | 25.3 |

Second write: success True, 112 rows, changes {'file': 112}.

| one glob of the head reading each content_hash | 2 | 1 | 10.4 |

Glob: success True, 112 rows.
