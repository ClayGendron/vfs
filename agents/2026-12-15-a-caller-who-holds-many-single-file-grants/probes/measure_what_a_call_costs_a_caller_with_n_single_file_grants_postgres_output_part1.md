N=0 stat shared file: cold 14.89 ms (11 st, 34 binds, 264 B, compile 5.3 road 5.6) | warm 7.99 ms (7 st, 30 binds, road 3.33) rows=0
N=0 read shared file: cold 11.45 ms (11 st, 34 binds, 264 B, compile 3.59 road 4.48) | warm 9.2 ms (7 st, 30 binds, road 2.85) rows=0
N=0 ls dir holding it: cold 17.3 ms (13 st, 49 binds, 339 B, compile 3.98 road 7.59) | warm 14.32 ms (9 st, 45 binds, road 7.24) rows=0
N=0 ls its project dir: cold 19.79 ms (13 st, 46 binds, 285 B, compile 3.04 road 9.45) | warm 13.42 ms (9 st, 42 binds, road 7.47) rows=0
N=0 ls /home: cold 30.21 ms (11 st, 626 binds, 6131 B, compile 4.15 road 17.56) | warm 24.83 ms (7 st, 622 binds, road 16.58) rows=1
N=0 ls /home/ben: cold 7.23 ms (8 st, 12 binds, 65 B, compile 6.34 road 0.0) | warm 4.04 ms (4 st, 8 binds, road 0.0) rows=5
N=0 glob **/s3/f0.md: cold 150.11 ms (7 st, 12 binds, 58 B, compile 2.72 road 0.0) | warm 144.39 ms (3 st, 8 binds, road 0.0) rows=0
N=0 grep needle: cold 33.14 ms (13 st, 1134 binds, 9050 B, compile 2.6 road 0.0) | warm 30.07 ms (9 st, 1130 binds, road 0.0) rows=50
N=0 search needle: cold 298.78 ms (16 st, 1146 binds, 9145 B, compile 3.14 road 0.0) | warm 304.27 ms (12 st, 1142 binds, road 0.0) rows=10
N=0 search needle lantern: cold 2726.31 ms (28 st, 412879 binds, 3303007 B, compile 3.51 road 0.0) | warm 2613.5 ms (24 st, 412875 binds, road 0.0) rows=10
N=0 write own home: cold 19.69 ms (22 st, 64 binds, 654 B, compile 2.67 road 0.48) | warm 11.52 ms (18 st, 60 binds, road 0.32) rows=1
N=0 grant {'ms': 6.19, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 299, 'sql_bytes': 1301, 'max_sql': 425, 'db_ms': 3.45} | next stat {'ms': 3.83, 'compile_ms': 2.51, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1453, 'max_sql': 522, 'db_ms': 1.69} | revoke {'ms': 4.13, 'success': True, 'statements': 7, 'binds': 31, 'max_binds': 15, 'bind_bytes': 274, 'sql_bytes': 1191, 'max_sql': 425, 'db_ms': 1.79} | next stat {'ms': 8.02, 'compile_ms': 2.22, 'statements': 13, 'binds': 35, 'max_binds': 14, 'bind_bytes': 267, 'sql_bytes': 2852, 'max_sql': 522, 'db_ms': 2.88} | cache weight 2842
N=10 stat shared file: cold 4.71 ms (7 st, 11 binds, 93 B, compile 4.23 road 0.0) | warm 2.86 ms (3 st, 7 binds, road 0.0) rows=1
N=10 read shared file: cold 5.56 ms (7 st, 11 binds, 93 B, compile 4.35 road 0.0) | warm 3.18 ms (3 st, 7 binds, road 0.0) rows=1
N=10 ls dir holding it: cold 8.7 ms (9 st, 25 binds, 332 B, compile 4.08 road 0.83) | warm 5.51 ms (5 st, 21 binds, road 0.56) rows=1
N=10 ls its project dir: cold 17.29 ms (11 st, 106 binds, 1840 B, compile 4.53 road 8.59) | warm 11.76 ms (7 st, 102 binds, road 6.01) rows=1
N=10 ls /home: cold 33.06 ms (11 st, 666 binds, 7329 B, compile 6.74 road 21.72) | warm 27.01 ms (7 st, 662 binds, road 18.44) rows=11
N=10 ls /home/ben: cold 6.23 ms (8 st, 12 binds, 65 B, compile 3.5 road 0.0) | warm 4.94 ms (4 st, 8 binds, road 0.0) rows=6
N=10 glob **/s3/f0.md: cold 150.64 ms (7 st, 12 binds, 58 B, compile 2.91 road 0.0) | warm 151.92 ms (3 st, 8 binds, road 0.0) rows=0
N=10 grep needle: cold 26.34 ms (14 st, 1245 binds, 11145 B, compile 2.67 road 0.0) | warm 21.52 ms (10 st, 1241 binds, road 0.0) rows=50
N=10 search needle: cold 501.53 ms (19 st, 1272 binds, 13234 B, compile 3.16 road 0.0) | warm 501.32 ms (15 st, 1268 binds, road 0.0) rows=10
N=10 search needle lantern: cold 2834.89 ms (31 st, 413011 binds, 3307144 B, compile 3.26 road 0.0) | warm 2894.39 ms (27 st, 413007 binds, road 0.0) rows=10
N=10 write own home: cold 17.52 ms (22 st, 74 binds, 888 B, compile 2.58 road 0.5) | warm 14.52 ms (18 st, 70 binds, road 0.39) rows=1
N=10 grant {'ms': 3.56, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 299, 'sql_bytes': 1301, 'max_sql': 425, 'db_ms': 1.43} | next stat {'ms': 4.02, 'compile_ms': 2.72, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1453, 'max_sql': 522, 'db_ms': 1.69} | revoke {'ms': 3.3, 'success': True, 'statements': 7, 'binds': 31, 'max_binds': 15, 'bind_bytes': 274, 'sql_bytes': 1191, 'max_sql': 425, 'db_ms': 1.37} | next stat {'ms': 3.96, 'compile_ms': 2.63, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1453, 'max_sql': 522, 'db_ms': 1.65} | cache weight 16718
N=100 stat shared file: cold 5.41 ms (7 st, 11 binds, 93 B, compile 4.2 road 0.0) | warm 2.57 ms (3 st, 7 binds, road 0.0) rows=1
N=100 read shared file: cold 5.51 ms (7 st, 11 binds, 93 B, compile 3.77 road 0.0) | warm 2.32 ms (3 st, 7 binds, road 0.0) rows=1
N=100 ls dir holding it: cold 7.05 ms (9 st, 115 binds, 2376 B, compile 3.4 road 1.11) | warm 4.58 ms (5 st, 111 binds, road 1.01) rows=1
N=100 ls its project dir: cold 35.65 ms (17 st, 718 binds, 15268 B, compile 4.59 road 28.06) | warm 32.85 ms (13 st, 714 binds, road 24.92) rows=1
N=100 ls /home: cold 74.6 ms (17 st, 2356 binds, 31213 B, compile 3.9 road 56.61) | warm 71.05 ms (13 st, 2352 binds, road 67.03) rows=87
N=100 ls /home/ben: cold 8.86 ms (8 st, 12 binds, 65 B, compile 5.25 road 0.0) | warm 3.7 ms (4 st, 8 binds, road 0.0) rows=6
N=100 glob **/s3/f0.md: cold 159.84 ms (7 st, 12 binds, 58 B, compile 4.01 road 0.0) | warm 145.56 ms (3 st, 8 binds, road 0.0) rows=0
N=100 grep needle: cold 38.71 ms (14 st, 1987 binds, 28093 B, compile 3.61 road 0.0) | warm 30.83 ms (10 st, 1983 binds, road 0.0) rows=51
N=100 search needle: cold 137.82 ms (19 st, 2029 binds, 47104 B, compile 3.75 road 0.0) | warm 2788.07 ms (15 st, 2025 binds, road 0.0) rows=10
N=100 search needle lantern: cold 5443.87 ms (31 st, 413799 binds, 3341262 B, compile 4.76 road 0.0) | warm 5260.25 ms (27 st, 413795 binds, road 0.0) rows=10
N=100 write own home: cold 21.94 ms (22 st, 164 binds, 2932 B, compile 4.41 road 1.45) | warm 18.36 ms (18 st, 160 binds, road 1.24) rows=1
N=100 grant {'ms': 6.29, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 295, 'sql_bytes': 1301, 'max_sql': 425, 'db_ms': 3.95} | next stat {'ms': 6.88, 'compile_ms': 4.82, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1453, 'max_sql': 522, 'db_ms': 3.15} | revoke {'ms': 4.37, 'success': True, 'statements': 7, 'binds': 31, 'max_binds': 15, 'bind_bytes': 270, 'sql_bytes': 1191, 'max_sql': 425, 'db_ms': 2.35} | next stat {'ms': 6.57, 'compile_ms': 4.58, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1453, 'max_sql': 522, 'db_ms': 2.91} | cache weight 122940
N=1000 stat shared file: cold 16.02 ms (7 st, 11 binds, 93 B, compile 13.65 road 0.0) | warm 3.28 ms (3 st, 7 binds, road 0.0) rows=1
N=1000 read shared file: cold 15.2 ms (7 st, 11 binds, 93 B, compile 13.93 road 0.0) | warm 2.94 ms (3 st, 7 binds, road 0.0) rows=1
N=1000 ls dir holding it: cold 23.73 ms (9 st, 1015 binds, 22828 B, compile 13.39 road 7.62) | warm 11.45 ms (5 st, 1011 binds, road 6.79) rows=1
N=1000 ls its project dir: cold 251.32 ms (71 st, 6766 binds, 148726 B, compile 13.53 road 276.97) | warm 237.1 ms (67 st, 6762 binds, road 220.71) rows=1
N=1000 ls /home: cold 247.31 ms (71 st, 6764 binds, 145355 B, compile 13.29 road 288.42) | warm 235.43 ms (67 st, 6760 binds, road 218.9) rows=292
N=1000 ls /home/ben: cold 15.7 ms (8 st, 12 binds, 65 B, compile 13.03 road 0.0) | warm 2.86 ms (4 st, 8 binds, road 0.0) rows=6
N=1000 glob **/s3/f0.md: cold 169.09 ms (7 st, 12 binds, 58 B, compile 13.32 road 0.0) | warm 160.74 ms (3 st, 8 binds, road 0.0) rows=3
N=1000 grep needle: cold 207.38 ms (18 st, 9288 binds, 196659 B, compile 13.58 road 0.0) | warm 122.39 ms (14 st, 9284 binds, road 0.0) rows=51
N=1000 search needle: cold 34677.52 ms (16 st, 1142 binds, 195913 B, compile 13.15 road 0.0) | warm 30636.54 ms (12 st, 1138 binds, road 0.0) rows=10
N=1000 search needle lantern: cold 50000.09 ms (28 st, 413283 binds, 3493039 B, compile 15.32 road 0.0) | warm 27247.33 ms (24 st, 413279 binds, road 0.0) rows=10
N=1000 write own home: cold 32.47 ms (22 st, 1064 binds, 23384 B, compile 11.86 road 6.16) | warm 20.83 ms (18 st, 1060 binds, road 9.39) rows=1
N=1000 grant {'ms': 8.13, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 299, 'sql_bytes': 1301, 'max_sql': 425, 'db_ms': 6.28} | next stat {'ms': 19.44, 'compile_ms': 14.28, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1453, 'max_sql': 522, 'db_ms': 5.06} | revoke {'ms': 4.41, 'success': True, 'statements': 7, 'binds': 31, 'max_binds': 15, 'bind_bytes': 274, 'sql_bytes': 1191, 'max_sql': 425, 'db_ms': 2.74} | next stat {'ms': 15.87, 'compile_ms': 13.95, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1453, 'max_sql': 522, 'db_ms': 4.29} | cache weight 1185316
