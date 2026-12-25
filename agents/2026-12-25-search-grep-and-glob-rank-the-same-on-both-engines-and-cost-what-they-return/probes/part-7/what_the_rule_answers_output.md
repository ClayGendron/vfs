# What part 7's rule answers, patched in memory

Output of [what_the_rule_answers.py](what_the_rule_answers.py) with [the_rule_in_memory.py](the_rule_in_memory.py) at `0b0dbfda`, run on 2026-12-25, first with no argument and then with `pg`.

# SQLite

## A folder past the ceiling, better files outside it

- /pub/low, ceiling 10000, whole: 10 rows, records []; narrow, depths [1000], ranks resolved 600, chunk ids 600, windows []
- /pub/low, ceiling 10000, partial: 10 rows, records []; narrow, depths [1000], ranks resolved 600, chunk ids 600, windows []
- /pub/low, ceiling 20, whole: 10 rows, records []; wide, depths [1000, 4000, 16000], ranks resolved 5101, chunk ids 0, windows []
- /pub/low, ceiling 20, partial: 10 rows, records []; wide, depths [1000, 4000, 16000], ranks resolved 5101, chunk ids 0, windows []
- /pub/low: one order on every rung and for both callers: True
- /one, ceiling 10000, whole: 1 rows, records []; narrow, depths [1000], ranks resolved 1, chunk ids 32, windows []
- /one, ceiling 10000, partial: 1 rows, records []; narrow, depths [1000], ranks resolved 1, chunk ids 32, windows []
- /one, ceiling 20, whole: 1 rows, records []; wide, depths [1000, 4000, 16000], ranks resolved 5101, chunk ids 0, windows []
- /one, ceiling 20, partial: 1 rows, records []; wide, depths [1000, 4000, 16000], ranks resolved 5101, chunk ids 0, windows []
- /one: one order on every rung and for both callers: True

## A list of twelve files, one of which fills the vector window

- the folder, limit 10: 10 rows, records []; narrow, depths [1000], ranks resolved 300, chunk ids 311, windows [(100, 1), (400, 1)]
- the one file: 1 rows, records []; narrow, depths [1000], ranks resolved 300, chunk ids 300, windows [(100, 1)]

## One folder, 20 readable files, hidden files added beside them (ceiling 100)

- 0 hidden: 10 rows, records []; narrow, depths [1000], ranks resolved 20, chunk ids 20, windows [(100, 1)]; hits 20 and 20
- 60 hidden: 10 rows, records []; narrow, depths [1000], ranks resolved 20, chunk ids 20, windows [(100, 1)]; hits 20 and 20
- 160 hidden: 10 rows, records []; narrow, depths [1000], ranks resolved 20, chunk ids 20, windows [(100, 1)]; hits 20 and 20
- rows, scores, region counts and legs equal in all three: True

# Postgres 16

## A folder past the ceiling, better files outside it

- /pub/low, ceiling 10000, whole: 10 rows, records []; narrow, depths [1000], ranks resolved 600, chunk ids 600, windows []
- /pub/low, ceiling 10000, partial: 10 rows, records []; narrow, depths [1000], ranks resolved 600, chunk ids 600, windows []
- /pub/low, ceiling 20, whole: 10 rows, records []; wide, depths [1000, 4000, 16000], ranks resolved 5101, chunk ids 0, windows []
- /pub/low, ceiling 20, partial: 10 rows, records []; wide, depths [1000, 4000, 16000], ranks resolved 5101, chunk ids 0, windows []
- /pub/low: one order on every rung and for both callers: True
- /one, ceiling 10000, whole: 1 rows, records []; narrow, depths [1000], ranks resolved 1, chunk ids 32, windows []
- /one, ceiling 10000, partial: 1 rows, records []; narrow, depths [1000], ranks resolved 1, chunk ids 32, windows []
- /one, ceiling 20, whole: 1 rows, records []; wide, depths [1000, 4000, 16000], ranks resolved 5101, chunk ids 0, windows []
- /one, ceiling 20, partial: 1 rows, records []; wide, depths [1000, 4000, 16000], ranks resolved 5101, chunk ids 0, windows []
- /one: one order on every rung and for both callers: True

## A list of twelve files, one of which fills the vector window

- the folder, limit 10: 10 rows, records []; narrow, depths [1000], ranks resolved 300, chunk ids 311, windows [(100, 1), (400, 1)]
- the one file: 1 rows, records []; narrow, depths [1000], ranks resolved 300, chunk ids 300, windows [(100, 1)]

## One folder, 20 readable files, hidden files added beside them (ceiling 100)

- 0 hidden: 10 rows, records []; narrow, depths [1000], ranks resolved 20, chunk ids 20, windows [(100, 1)]; hits 20 and 20
- 60 hidden: 10 rows, records []; narrow, depths [1000], ranks resolved 20, chunk ids 20, windows [(100, 1)]; hits 20 and 20
- 160 hidden: 10 rows, records []; narrow, depths [1000], ranks resolved 20, chunk ids 20, windows [(100, 1)]; hits 20 and 20
- rows, scores, region counts and legs equal in all three: True
