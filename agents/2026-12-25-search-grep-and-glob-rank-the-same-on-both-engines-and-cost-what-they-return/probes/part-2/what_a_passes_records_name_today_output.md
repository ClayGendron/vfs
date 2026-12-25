# What a pass's records name today

Output of this probe at `0b0dbfda`, in memory and on a SQLite file.

- ann reads /kb/hr/pay.md: ['vfs.not_found']
- the pass: success=True

## The records of rebuild on a mount at /kb, after with_mount
- vfs.internal warning path=/kb/hr/pay.md source=/kb
  - message: Internal error: rebuild repaired segment postings for entry 01MANKZAWEKNGG8PZE1HESW5QW: 1 missing, 0 excess
  - data: {'entry_id': '01MANKZAWEKNGG8PZE1HESW5QW', 'missing': ['hr'], 'excess': []}
- vfs.internal warning path=None source=/kb
  - message: Internal error: rebuild reclaimed 1 orphaned segment posting(s) for entry 01MANKZB64AY7QAT9PQFK6JCRF: no entry row
  - data: {'entry_id': '01MANKZB64AY7QAT9PQFK6JCRF', 'excess': ['gone-name']}
- vfs.internal warning path=None source=/kb
  - message: Internal error: rebuild repaired the fs mirror for entry 01MANKZAWEKNGG8PZE1HESW5QW: 0 wrong row(s), 1 missing
  - data: {'entry_id': '01MANKZAWEKNGG8PZE1HESW5QW', 'wrong': 0, 'missing': True}
- vfs.invalid warning path=/kb/hr/pay.md source=/kb
  - message: Invalid: the provider refused 1 chunks; they stay unembedded until their text, the model or its declared caps change: InputRefusedError: input refused near: 'ZEBRA salary 90000'
  - data: {'provider': 'hash/blake2b-tokens-bigrams@64', 'refused': 1, 'paths': ['/hr/pay.md']}

- rungs_at for ann at the named paths: {'/hr/pay.md': 'none'}

## The record of rebuild over a body the driver cannot decode
- vfs.unavailable error path=None source=None
  - message: Unavailable: rebuild failed: Could not decode to UTF-8 column 'content' with text 'salary 90000�'
  - data: None

## A stored chunk the driver cannot decode, met by the embed step

- RAISED OperationalError: (sqlite3.OperationalError) Could not decode to UTF-8 column 'content' with text 'salary 90000�'
[SQL: SELECT v
