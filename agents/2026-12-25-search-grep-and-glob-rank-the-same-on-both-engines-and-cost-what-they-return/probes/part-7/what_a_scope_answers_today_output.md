# What `search` answers in a scope it does not read whole

Output of [what_a_scope_answers_today.py](what_a_scope_answers_today.py) at `0b0dbfda`, run on 2026-12-25, on SQLite.

## A folder past the budget, better files outside it

- whole caller, /pub/low: 0 rows, vector tier None, records ["Truncated: at the scope probe budget; narrow the query, add gl {'window': 16000, 'found': 0}"]
- partial caller, /pub/low: 0 rows, vector tier None, records ["Truncated: at the candidate window; narrow the query, add glob {'window': 1000, 'found': 0}"]
- whole caller, /pub/low scored exactly: 10 rows, vector tier None, records []
- partial caller, /pub/low scored exactly: 10 rows, vector tier None, records []

## A list of twelve files, one of which fills the vector window

- limit 3: 1 rows, vector tier native_exact, records []; files the vector leg found: 1 of 12
- limit 10: 1 rows, vector tier native_exact, records []; files the vector leg found: 1 of 12

## One folder, 20 readable files, hidden files added beside them (budget 100)

- 0 hidden: 10 rows, vector tier native_exact, records []
  legs lexical 20, vector 20; first [('/x/a/open/r0.txt', 1.0), ('/x/a/open/r1.txt', 0.6031), ('/x/a/open/r2.txt', 0.4246)], last [('/x/a/open/r13.txt', 0.2052)]
- 60 hidden: 10 rows, vector tier native_exact, records []
  legs lexical 20, vector 20; first [('/x/a/open/r0.txt', 1.0), ('/x/a/open/r1.txt', 0.6031), ('/x/a/open/r2.txt', 0.4246)], last [('/x/a/open/r13.txt', 0.2052)]
- 160 hidden: 10 rows, vector tier native_exact, records []
  legs lexical 20, vector 5; first [('/x/a/open/r0.txt', 1.0), ('/x/a/open/r1.txt', 0.722), ('/x/a/open/r2.txt', 0.597)], last [('/x/a/open/r4.txt', 0.0961)]
