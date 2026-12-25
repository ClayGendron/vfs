# Ids shown by dev, on in-memory SQLite

## A copy that loses every attempt

| Copy, and what the rival changes | Tries | The refusal | Ids in it | A path in it | Its message |
|---|---|---|---|---|---|
| to a new path, the source | 4 | vfs.conflict, retryable=True | 1 | False | Conflict: copy kept losing to concurrent changes: a rival write changed <26 characters> under the copy |
| replacing, the source | 4 | vfs.conflict, retryable=True | 1 | False | Conflict: copy kept losing to concurrent changes: a rival write changed <26 characters> under the replacing copy |
| replacing, the destination | 4 | vfs.conflict, retryable=True | 1 | False | Conflict: copy kept losing to concurrent changes: a rival write changed <26 characters> under the replacing copy |

## Every verb of AGENT_OPS, one plain call and one meant to be refused, as ada

- the table names each of the 23 and no other: True

| Verb | The plain call | The other call | Its first kind | Ids in both payloads |
|---|---|---|---|---|
| chmod | success | refused | vfs.not_found | 0 |
| copy | success | refused | vfs.exists | 0 |
| edit | success | refused | vfs.invalid | 0 |
| exec | success | refused | vfs.not_found | 0 |
| glob | success | refused | vfs.invalid | 0 |
| grant | success | refused | vfs.invalid | 0 |
| grants | success | refused | vfs.invalid | 0 |
| grep | success | refused | vfs.invalid | 0 |
| ls | success | refused | vfs.not_found | 0 |
| mkdir | success | refused | vfs.exists | 0 |
| mkedge | success | refused | vfs.not_found | 0 |
| move | success | refused | vfs.not_found | 0 |
| delete | success | refused | vfs.not_found | 0 |
| restore | success | refused | vfs.not_found | 0 |
| read | success | refused | vfs.not_found | 0 |
| revoke | success | refused | vfs.invalid | 0 |
| search | success | refused | vfs.invalid | 0 |
| stat | success | refused | vfs.not_found | 0 |
| traverse | success | refused | vfs.invalid | 0 |
| tree | success | refused | vfs.not_found | 0 |
| versions | success | refused | vfs.not_found | 0 |
| rmedge | success | refused | vfs.invalid | 0 |
| write | success | refused | vfs.not_found | 0 |

- ids found in all: 0

# Ids shown by the scratch copy with three new messages, on in-memory SQLite

## A copy that loses every attempt

| Copy, and what the rival changes | Tries | The refusal | Ids in it | A path in it | Its message |
|---|---|---|---|---|---|
| to a new path, the source | 4 | vfs.conflict, retryable=True | 0 | False | Conflict: copy kept losing to concurrent changes: a rival write changed a file under the copy |
| replacing, the source | 4 | vfs.conflict, retryable=True | 0 | False | Conflict: copy kept losing to concurrent changes: a rival write changed the source under the replacing copy |
| replacing, the destination | 4 | vfs.conflict, retryable=True | 0 | False | Conflict: copy kept losing to concurrent changes: a rival write changed the destination under the replacing copy |

## Every verb of AGENT_OPS, one plain call and one meant to be refused, as ada

- the table names each of the 23 and no other: True

| Verb | The plain call | The other call | Its first kind | Ids in both payloads |
|---|---|---|---|---|
| chmod | success | refused | vfs.not_found | 0 |
| copy | success | refused | vfs.exists | 0 |
| edit | success | refused | vfs.invalid | 0 |
| exec | success | refused | vfs.not_found | 0 |
| glob | success | refused | vfs.invalid | 0 |
| grant | success | refused | vfs.invalid | 0 |
| grants | success | refused | vfs.invalid | 0 |
| grep | success | refused | vfs.invalid | 0 |
| ls | success | refused | vfs.not_found | 0 |
| mkdir | success | refused | vfs.exists | 0 |
| mkedge | success | refused | vfs.not_found | 0 |
| move | success | refused | vfs.not_found | 0 |
| delete | success | refused | vfs.not_found | 0 |
| restore | success | refused | vfs.not_found | 0 |
| read | success | refused | vfs.not_found | 0 |
| revoke | success | refused | vfs.invalid | 0 |
| search | success | refused | vfs.invalid | 0 |
| stat | success | refused | vfs.not_found | 0 |
| traverse | success | refused | vfs.invalid | 0 |
| tree | success | refused | vfs.not_found | 0 |
| versions | success | refused | vfs.not_found | 0 |
| rmedge | success | refused | vfs.invalid | 0 |
| write | success | refused | vfs.not_found | 0 |

- ids found in all: 0

# Ids shown by dev, on Postgres

## A copy that loses every attempt

| Copy, and what the rival changes | Tries | The refusal | Ids in it | A path in it | Its message |
|---|---|---|---|---|---|
| to a new path, the source | 4 | vfs.conflict, retryable=True | 1 | False | Conflict: copy kept losing to concurrent changes: a rival write changed <26 characters> under the copy |
| replacing, the source | 4 | vfs.conflict, retryable=True | 1 | False | Conflict: copy kept losing to concurrent changes: a rival write changed <26 characters> under the replacing copy |
| replacing, the destination | 4 | vfs.conflict, retryable=True | 1 | False | Conflict: copy kept losing to concurrent changes: a rival write changed <26 characters> under the replacing copy |

## Every verb of AGENT_OPS, one plain call and one meant to be refused, as ada

- the table names each of the 23 and no other: True

| Verb | The plain call | The other call | Its first kind | Ids in both payloads |
|---|---|---|---|---|
| chmod | success | refused | vfs.not_found | 0 |
| copy | success | refused | vfs.exists | 0 |
| edit | success | refused | vfs.invalid | 0 |
| exec | success | refused | vfs.not_found | 0 |
| glob | success | refused | vfs.invalid | 0 |
| grant | success | refused | vfs.invalid | 0 |
| grants | success | refused | vfs.invalid | 0 |
| grep | success | refused | vfs.invalid | 0 |
| ls | success | refused | vfs.not_found | 0 |
| mkdir | success | refused | vfs.exists | 0 |
| mkedge | success | refused | vfs.not_found | 0 |
| move | success | refused | vfs.not_found | 0 |
| delete | success | refused | vfs.not_found | 0 |
| restore | success | refused | vfs.not_found | 0 |
| read | success | refused | vfs.not_found | 0 |
| revoke | success | refused | vfs.invalid | 0 |
| search | success | refused | vfs.invalid | 0 |
| stat | success | refused | vfs.not_found | 0 |
| traverse | success | refused | vfs.invalid | 0 |
| tree | success | refused | vfs.not_found | 0 |
| versions | success | refused | vfs.not_found | 0 |
| rmedge | success | refused | vfs.invalid | 0 |
| write | success | refused | vfs.not_found | 0 |

- ids found in all: 0
