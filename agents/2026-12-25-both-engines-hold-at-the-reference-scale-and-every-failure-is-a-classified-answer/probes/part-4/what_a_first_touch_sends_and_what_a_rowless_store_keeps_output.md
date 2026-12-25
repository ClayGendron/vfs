# What a first touch sends, and what a store with no meta row is made into

- SQLite, a new store: 160 statements, 1 of them the read of the format number
- SQLite, the same store again: 10 statements, 1 of them the read of the format number
- Postgres, a new store: 128 statements, 1 of them the read of the format number
- Postgres, the same store again: 6 statements, 1 of them the read of the format number
- a store of one file whose single rows and root are gone: first touch success=True
- its identity is the one it had: False
- the file is read by its path: True; it is in the listing of /: []
