# Output of what_a_scope_reads_today.py

Run on 2026-12-25, SQLite, `src/` as at `0b0dbfda`. Each pair is (statements, hundreds of virtual-machine steps).

| Call | 2,000 files outside: (statements, steps/100) | 20,000 files outside |
|---|---|---|
| glob, top-level folder /top | (2, 12) 20 rows | (2, 12) 20 rows |
| grep, top-level folder /top | (9, 906) 20 rows | (9, 8508) 20 rows, ['truncated'] |
| search, top-level folder /top | (10, 455) 10 rows | (13, 2358) 10 rows |
| glob, folder /app/[slug] | (2, 90) 5 rows | (2, 1540) 5 rows |
| grep, folder /app/[slug] | (11, 136) 5 rows | (11, 1252) 5 rows |
| search, folder /app/[slug] | (13, 53946) 5 rows | (12, 5218839) 0 rows, ['truncated', 'truncated'] |
| glob, 1,000 listed files | (6, 938) 1000 rows | (6, 670) 1000 rows |
| grep, 1,000 listed files | (18, 8533) 1000 rows | (7, 8857) 0 rows, ['truncated', 'truncated'] |
| search, 1,000 listed files | (10, 853) 10 rows | (12, 2619) 0 rows, ['truncated'] |
| glob('/src/comp*') | (17, 545) 10 rows | (17, 549) 10 rows |
| glob('comp*') | (2, 8) 13 rows | (2, 13) 13 rows |
| grep globs=('/src/comp*',) | (10, 33) 10 rows | (10, 213) 10 rows |
| grep, 1,000 listed files, as many rows pending as outside | (24, 135061) 0 rows, ['truncated'] | (9, 8598) 0 rows, ['truncated', 'truncated'] |
| search, 1,000 listed files, as many rows pending as outside | (20, 130250) 10 rows | (18, 247535) 0 rows, ['truncated', 'truncated'] |
| bob, glob at /hid/only.txt (statements) | 9 0 rows, ['not_found'] | 9 0 rows, ['not_found'] |
| bob, grep at /hid/only.txt (statements) | 14 0 rows, ['not_found'] | 14 0 rows, ['not_found'] |
| bob, search at /hid/only.txt (statements) | 18 0 rows, ['not_found'] | 18 0 rows, ['not_found'] |
| bob, glob at /hid/absent.txt (statements) | 7 0 rows, ['not_found'] | 7 0 rows, ['not_found'] |
| bob, grep at /hid/absent.txt (statements) | 12 0 rows, ['not_found'] | 12 0 rows, ['not_found'] |
| bob, search at /hid/absent.txt (statements) | 17 0 rows, ['not_found'] | 17 0 rows, ['not_found'] |
| bob, glob at /other/absent.txt (statements) | 5 0 rows, ['not_found'] | 5 0 rows, ['not_found'] |
| bob, grep at /other/absent.txt (statements) | 10 0 rows, ['not_found'] | 10 0 rows, ['not_found'] |
| bob, search at /other/absent.txt (statements) | 15 0 rows, ['not_found'] | 15 0 rows, ['not_found'] |
| bob, glob at /hid (statements) | 9 0 rows, ['not_found'] | 9 0 rows, ['not_found'] |
| bob, grep at /hid (statements) | 15 0 rows, ['not_found'] | 15 0 rows, ['not_found', 'truncated'] |
| bob, search at /hid (statements) | 18 0 rows, ['not_found', 'truncated'] | 18 0 rows, ['not_found', 'truncated'] |
