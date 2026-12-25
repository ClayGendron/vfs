# What grep can say of pending binaries

## SQLite
- no pending binary: statements 8 before, 8 with the column; grep []; search []
- five pending, the system actor: statements 9 before, 9 with the column; grep [{'reason': 'pending_rendering', 'unrendered': 5, 'exact': True}]; search [{'reason': 'pending_rendering', 'unrendered': 5, 'exact': True}]
- five pending, beneath /pub: statements 9 before, 9 with the column; grep [{'reason': 'pending_rendering', 'unrendered': 2, 'exact': True}]; search [{'reason': 'pending_rendering', 'unrendered': 2, 'exact': True}]
- five pending, three hidden from ada: statements 10 before, 10 with the column; grep [{'reason': 'pending_rendering', 'unrendered': 2, 'exact': True}]; search [{'reason': 'pending_rendering', 'unrendered': 2, 'exact': True}]
- after a pass: statements 9 before, 9 with the column; grep []; search []

## Postgres 16
- no pending binary: statements 7 before, 7 with the column; grep []; search []
- five pending, the system actor: statements 8 before, 8 with the column; grep [{'reason': 'pending_rendering', 'unrendered': 5, 'exact': True}]; search [{'reason': 'pending_rendering', 'unrendered': 5, 'exact': True}]
- five pending, beneath /pub: statements 8 before, 8 with the column; grep [{'reason': 'pending_rendering', 'unrendered': 2, 'exact': True}]; search [{'reason': 'pending_rendering', 'unrendered': 2, 'exact': True}]
- five pending, three hidden from ada: statements 10 before, 10 with the column; grep [{'reason': 'pending_rendering', 'unrendered': 2, 'exact': True}]; search [{'reason': 'pending_rendering', 'unrendered': 2, 'exact': True}]
- after a pass: statements 8 before, 8 with the column; grep []; search []
