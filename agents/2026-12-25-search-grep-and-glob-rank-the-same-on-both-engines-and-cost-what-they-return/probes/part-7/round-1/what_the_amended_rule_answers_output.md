# What the amended rule answers

Output of [what_the_amended_rule_answers.py](what_the_amended_rule_answers.py) with [the_amended_rule_in_memory.py](the_amended_rule_in_memory.py) at `0b0dbfda`, run on 2026-12-25, first with no argument and then with `pg`. A window is shown with the rows its statements answered.

# SQLite

## 20 readable files in one folder, hidden files beside them, a ceiling of 100

- a caller with no name, 0 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with no name, 60 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with no name, 160 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with no name: rows, scores, region counts, legs, statistics and records equal: True
- a caller with grants, 0 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with grants, 60 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with grants, 160 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with grants: rows, scores, region counts, legs, statistics and records equal: True

## 201 folders with one readable file in each, 1,200 readable files elsewhere, a ceiling of 500

- a caller with no name, 0 hidden: exact, 3 statements for the ids, depths [1000], windows [(200, 200)], 20 rows, records []
- a caller with no name, 400 hidden: exact, 3 statements for the ids, depths [1000], windows [(200, 200)], 20 rows, records []
- a caller with no name: the two answers are equal: True
- a caller with grants, 0 hidden: exact, 3 statements for the ids, depths [1000], windows [(200, 200)], 20 rows, records []
- a caller with grants, 400 hidden: exact, 3 statements for the ids, depths [1000], windows [(200, 200)], 20 rows, records []
- a caller with grants: the two answers are equal: True

## A glob of five folder names, which of them is rarest set by hidden files, a ceiling of 30

- 200 hidden files beneath a folder named 'e': exact, 2 statements for the ids, depths [1000], windows [(300, 20)], 20 rows, records []
- 200 hidden files beneath a folder named 'a': exact, 2 statements for the ids, depths [1000], windows [(300, 20)], 20 rows, records []
- the two answers are equal: True

## Where a deeper probe is stopped, and a query of zeros

- second deadline passes after None readings: wide, 1 statements for the ids, depths [100, 400, 1600], windows [(10, 10)], 10 rows, records []; 8 statements for ranks; the pending file answers: True; a chunk twice: False
- second deadline passes after 0 readings: wide, 1 statements for the ids, depths [100], windows [(10, 10)], 10 rows, records ['Truncated: at the wall-time budget; narr']; 2 statements for ranks; the pending file answers: True; a chunk twice: False
- second deadline passes after 2 readings: wide, 1 statements for the ids, depths [100, 400], windows [(10, 10)], 10 rows, records ['Truncated: at the wall-time budget; narr']; 3 statements for ranks; the pending file answers: True; a chunk twice: False
- second deadline passes after 5 readings: wide, 1 statements for the ids, depths [100, 400], windows [(10, 10)], 10 rows, records ['Truncated: at the wall-time budget; narr']; 6 statements for ranks; the pending file answers: True; a chunk twice: False

The vector leg on the exact rung, 20 ids to a statement, an exclusion that refuses 50 of the 61 files:

- second deadline passes after None readings: exact, 1 statements for the ids, depths [100], windows [(20, 60), (80, 60)], 10 rows, records []; vector hits 10
- second deadline passes after 0 readings: exact, 1 statements for the ids, depths [100], windows [(20, 60), (80, 0)], 10 rows, records ['Truncated: at the wall-time budget; narr']; vector hits 4
- second deadline passes after 1 readings: exact, 1 statements for the ids, depths [100], windows [(20, 60), (80, 20)], 10 rows, records ['Truncated: at the wall-time budget; narr']; vector hits 4
- second deadline passes after 2 readings: exact, 1 statements for the ids, depths [100], windows [(20, 60), (80, 40)], 10 rows, records ['Truncated: at the wall-time budget; narr']; vector hits 5
- a query of zeros: wide, 0 statements for the ids, depths [100], windows [], 10 rows, records []

# Postgres 16

## 20 readable files in one folder, hidden files beside them, a ceiling of 100

- a caller with no name, 0 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with no name, 60 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with no name, 160 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with no name: rows, scores, region counts, legs, statistics and records equal: True
- a caller with grants, 0 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with grants, 60 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with grants, 160 hidden: exact, 2 statements for the ids, depths [1000], windows [(100, 20)], 10 rows, records []
- a caller with grants: rows, scores, region counts, legs, statistics and records equal: True

## 201 folders with one readable file in each, 1,200 readable files elsewhere, a ceiling of 500

- a caller with no name, 0 hidden: exact, 3 statements for the ids, depths [1000], windows [(200, 200)], 20 rows, records []
- a caller with no name, 400 hidden: exact, 3 statements for the ids, depths [1000], windows [(200, 200)], 20 rows, records []
- a caller with no name: the two answers are equal: True
- a caller with grants, 0 hidden: exact, 3 statements for the ids, depths [1000], windows [(200, 200)], 20 rows, records []
- a caller with grants, 400 hidden: exact, 3 statements for the ids, depths [1000], windows [(200, 200)], 20 rows, records []
- a caller with grants: the two answers are equal: True

## A glob of five folder names, which of them is rarest set by hidden files, a ceiling of 30

- 200 hidden files beneath a folder named 'e': exact, 2 statements for the ids, depths [1000], windows [(300, 20)], 20 rows, records []
- 200 hidden files beneath a folder named 'a': exact, 2 statements for the ids, depths [1000], windows [(300, 20)], 20 rows, records []
- the two answers are equal: True

## Where a deeper probe is stopped, and a query of zeros

- second deadline passes after None readings: wide, 1 statements for the ids, depths [100, 400, 1600], windows [(10, 10)], 10 rows, records []; 8 statements for ranks; the pending file answers: True; a chunk twice: False
- second deadline passes after 0 readings: wide, 1 statements for the ids, depths [100], windows [(10, 10)], 10 rows, records ['Truncated: at the wall-time budget; narr']; 2 statements for ranks; the pending file answers: True; a chunk twice: False
- second deadline passes after 2 readings: wide, 1 statements for the ids, depths [100, 400], windows [(10, 10)], 10 rows, records ['Truncated: at the wall-time budget; narr']; 3 statements for ranks; the pending file answers: True; a chunk twice: False
- second deadline passes after 5 readings: wide, 1 statements for the ids, depths [100, 400], windows [(10, 10)], 10 rows, records ['Truncated: at the wall-time budget; narr']; 6 statements for ranks; the pending file answers: True; a chunk twice: False

The vector leg on the exact rung, 20 ids to a statement, an exclusion that refuses 50 of the 61 files:

- second deadline passes after None readings: exact, 1 statements for the ids, depths [100], windows [(20, 60), (80, 60)], 10 rows, records []; vector hits 10
- second deadline passes after 0 readings: exact, 1 statements for the ids, depths [100], windows [(20, 60), (80, 0)], 10 rows, records ['Truncated: at the wall-time budget; narr']; vector hits 4
- second deadline passes after 1 readings: exact, 1 statements for the ids, depths [100], windows [(20, 60), (80, 20)], 10 rows, records ['Truncated: at the wall-time budget; narr']; vector hits 4
- second deadline passes after 2 readings: exact, 1 statements for the ids, depths [100], windows [(20, 60), (80, 40)], 10 rows, records ['Truncated: at the wall-time budget; narr']; vector hits 5
- a query of zeros: wide, 0 statements for the ids, depths [100], windows [], 10 rows, records []
