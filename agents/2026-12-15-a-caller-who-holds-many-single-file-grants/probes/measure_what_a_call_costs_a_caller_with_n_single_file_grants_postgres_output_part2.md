N=5000 stat shared file: cold 74.95 ms (7 st, 11 binds, 93 B, compile 71.12 road 0.0) | warm 4.18 ms (3 st, 7 binds, road 0.0) rows=1
N=5000 read shared file: cold 98.88 ms (7 st, 11 binds, 93 B, compile 118.81 road 0.0) | warm 7.94 ms (3 st, 7 binds, road 0.0) rows=1
N=5000 ls dir holding it: cold 213.86 ms (9 st, 5015 binds, 113618 B, compile 55.71 road 30.33) | warm 36.17 ms (5 st, 5011 binds, road 31.3) rows=1
N=5000 ls its project dir: cold 1478.36 ms (311 st, 33042 binds, 731562 B, compile 108.39 road 1357.53) | warm 1356.09 ms (307 st, 33038 binds, road 1326.22) rows=3
N=5000 ls /home: cold 146.23 ms (9 st, 5012 binds, 113579 B, compile 62.77 road 51.23) | warm 56.46 ms (5 st, 5008 binds, road 42.99) rows=301
N=5000 ls /home/ben: cold 90.51 ms (8 st, 12 binds, 65 B, compile 109.69 road 0.0) | warm 3.74 ms (4 st, 8 binds, road 0.0) rows=6
N=5000 glob **/s3/f0.md: cold 221.0 ms (7 st, 12 binds, 58 B, compile 53.13 road 0.0) | warm 145.72 ms (3 st, 8 binds, road 0.0) rows=16
N=5000 grep needle: cold 1458.21 ms (34 st, 41672 binds, 944499 B, compile 56.2 road 0.0) | warm 1078.58 ms (30 st, 41668 binds, road 0.0) rows=52
N=5000 search needle: cold 1779.66 ms (39 st, 41744 binds, 1878186 B, compile 199.37 road 0.0) | warm 1558.65 ms (35 st, 41740 binds, road 0.0) rows=10
N=5000 search needle lantern: cold 127395.77 ms (28 st, 413824 binds, 4243687 B, compile 202.31 road 0.0) | warm 126778.31 ms (24 st, 413820 binds, road 0.0) rows=10
N=5000 write own home: cold 230.68 ms (22 st, 5064 binds, 114168 B, compile 61.24 road 28.64) | warm 44.39 ms (18 st, 5060 binds, road 28.74) rows=1
N=5000 grant {'ms': 7.06, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 299, 'sql_bytes': 1301, 'max_sql': 425, 'db_ms': 4.94} | next stat {'ms': 58.27, 'compile_ms': 53.91, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1453, 'max_sql': 522, 'db_ms': 5.94} | revoke {'ms': 7.03, 'success': True, 'statements': 7, 'binds': 31, 'max_binds': 15, 'bind_bytes': 274, 'sql_bytes': 1191, 'max_sql': 425, 'db_ms': 4.57} | next stat {'ms': 74.68, 'compile_ms': 67.83, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1453, 'max_sql': 522, 'db_ms': 18.61} | cache weight 5905586
N=10000 stat shared file: cold 117.96 ms (7 st, 11 binds, 93 B, compile 114.07 road 0.0) | warm 4.91 ms (3 st, 7 binds, road 0.0) rows=1
N=10000 read shared file: cold 142.08 ms (7 st, 11 binds, 93 B, compile 150.8 road 0.0) | warm 2.0 ms (3 st, 7 binds, road 0.0) rows=1
N=10000 ls dir holding it: cold 357.46 ms (9 st, 10015 binds, 227108 B, compile 106.86 road 64.42) | warm 88.11 ms (5 st, 10011 binds, road 110.66) rows=1
N=10000 ls its project dir: cold 3002.84 ms (611 st, 64838 binds, 1443338 B, compile 110.95 road 2582.6) | warm 2601.15 ms (607 st, 64834 binds, road 2527.07) rows=5
N=10000 ls /home: cold 269.43 ms (9 st, 10012 binds, 227069 B, compile 249.41 road 75.78) | warm 87.08 ms (5 st, 10008 binds, road 80.89) rows=301
N=10000 ls /home/ben: cold 112.69 ms (8 st, 12 binds, 65 B, compile 108.94 road 0.0) | warm 3.22 ms (4 st, 8 binds, road 0.0) rows=6
N=10000 glob **/s3/f0.md: cold 346.83 ms (7 st, 12 binds, 58 B, compile 249.06 road 0.0) | warm 157.64 ms (3 st, 8 binds, road 0.0) rows=28
N=10000 grep needle: cold 3110.52 ms (55 st, 82148 binds, 1879265 B, compile 106.36 road 0.0) | warm 2146.76 ms (51 st, 82144 binds, road 0.0) rows=55
- stopped by hand on 2026-12-15 during N=10000, call 'search needle', when the measurement was wrapped up; N=50000 was not reached on Postgres
