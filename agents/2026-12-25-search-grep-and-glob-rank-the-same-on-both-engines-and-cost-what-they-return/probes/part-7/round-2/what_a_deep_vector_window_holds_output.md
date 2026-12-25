# What a deep vector window holds

Output of [what_a_deep_vector_window_holds.py](what_a_deep_vector_window_holds.py) at `0b0dbfda`, run on 2026-12-25, on SQLite and then on Postgres 16 with `pg`. On Postgres a whole caller is walked by the code of `dev`, so the exact read is run there for the partial caller alone. The namespace holds two mounts, so each is asked for 30 rows and the first window is 300. The bytes of the first windows are noise from what else the call allocates.

## SQLite

a whole caller, every file refused, the window before is held whole: 0 rows answered

- window 300: 300 rows merged, 300 kept, 1277 bytes a row
- window 1200: 1500 rows merged, 1200 kept, 846 bytes a row
- window 4800: 5200 rows merged, 4000 kept, 875 bytes a row

a whole caller, every file refused, the admitted rows alone are held: 0 rows answered

- window 300: 300 rows merged, 300 kept, 678 bytes a row
- window 1200: 1200 rows merged, 1200 kept, 694 bytes a row
- window 4800: 4000 rows merged, 4000 kept, 951 bytes a row

The two answers are equal: True

a whole caller, all but five files refused, the window before is held whole: 5 rows answered

- window 300: 300 rows merged, 300 kept, 178 bytes a row
- window 1200: 1500 rows merged, 1200 kept, 610 bytes a row
- window 4800: 5200 rows merged, 4000 kept, 862 bytes a row

a whole caller, all but five files refused, the admitted rows alone are held: 5 rows answered

- window 300: 300 rows merged, 300 kept, 445 bytes a row
- window 1200: 1201 rows merged, 1200 kept, 620 bytes a row
- window 4800: 4001 rows merged, 4000 kept, 928 bytes a row

The two answers are equal: True

a caller of 20 grants, every file refused, the window before is held whole: 0 rows answered

- window 300: 300 rows merged, 300 kept, 1154 bytes a row
- window 1200: 1500 rows merged, 1200 kept, 853 bytes a row
- window 4800: 5200 rows merged, 4000 kept, 936 bytes a row

a caller of 20 grants, every file refused, the admitted rows alone are held: 0 rows answered

- window 300: 300 rows merged, 300 kept, 238 bytes a row
- window 1200: 1200 rows merged, 1200 kept, 631 bytes a row
- window 4800: 4000 rows merged, 4000 kept, 932 bytes a row

The two answers are equal: True

a caller of 20 grants, all but five files refused, the window before is held whole: 5 rows answered

- window 300: 300 rows merged, 300 kept, 744 bytes a row
- window 1200: 1500 rows merged, 1200 kept, 741 bytes a row
- window 4800: 5200 rows merged, 4000 kept, 890 bytes a row

a caller of 20 grants, all but five files refused, the admitted rows alone are held: 5 rows answered

- window 300: 300 rows merged, 300 kept, -86 bytes a row
- window 1200: 1201 rows merged, 1200 kept, 529 bytes a row
- window 4800: 4001 rows merged, 4000 kept, 888 bytes a row

The two answers are equal: True

## Postgres 16

a caller of 20 grants, every file refused, the window before is held whole: 0 rows answered

- window 300: 300 rows merged, 300 kept, 3157 bytes a row
- window 1200: 1500 rows merged, 1200 kept, 1696 bytes a row
- window 4800: 5200 rows merged, 4000 kept, 1299 bytes a row

a caller of 20 grants, every file refused, the admitted rows alone are held: 0 rows answered

- window 300: 300 rows merged, 300 kept, 1488 bytes a row
- window 1200: 1200 rows merged, 1200 kept, 1043 bytes a row
- window 4800: 4000 rows merged, 4000 kept, 1130 bytes a row

The two answers are equal: True

a caller of 20 grants, all but five files refused, the window before is held whole: 5 rows answered

- window 300: 300 rows merged, 300 kept, 1266 bytes a row
- window 1200: 1500 rows merged, 1200 kept, 930 bytes a row
- window 4800: 5200 rows merged, 4000 kept, 1044 bytes a row

a caller of 20 grants, all but five files refused, the admitted rows alone are held: 5 rows answered

- window 300: 300 rows merged, 300 kept, 961 bytes a row
- window 1200: 1201 rows merged, 1200 kept, 1151 bytes a row
- window 4800: 4001 rows merged, 4000 kept, 1099 bytes a row

The two answers are equal: True
