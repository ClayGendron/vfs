N=0 stat shared file: cold 7.87 ms (11 st, 35 binds, 272 B, compile 1.83 road 3.64) | warm 7.11 ms (7 st, 31 binds, road 4.4) rows=0
N=0 read shared file: cold 7.89 ms (11 st, 35 binds, 272 B, compile 2.32 road 4.91) | warm 6.64 ms (7 st, 31 binds, road 4.02) rows=0
N=0 ls dir holding it: cold 10.04 ms (13 st, 50 binds, 347 B, compile 2.06 road 5.54) | warm 9.02 ms (9 st, 46 binds, road 5.72) rows=0
N=0 ls its project dir: cold 11.09 ms (13 st, 47 binds, 293 B, compile 2.23 road 6.27) | warm 8.52 ms (9 st, 43 binds, road 6.46) rows=0
N=0 ls /home: cold 572.55 ms (11 st, 626 binds, 6131 B, compile 2.45 road 566.59) | warm 562.45 ms (7 st, 622 binds, road 554.25) rows=1
N=0 ls /home/ben: cold 3.82 ms (8 st, 12 binds, 65 B, compile 1.83 road 0.0) | warm 2.36 ms (4 st, 8 binds, road 0.0) rows=6
N=0 glob **/s3/f0.md: cold 116.16 ms (7 st, 12 binds, 58 B, compile 2.54 road 0.0) | warm 114.15 ms (3 st, 8 binds, road 0.0) rows=0
N=0 grep needle: cold 16.17 ms (14 st, 1196 binds, 9519 B, compile 2.3 road 0.0) | warm 14.75 ms (10 st, 1192 binds, road 0.0) rows=50
N=0 search needle: cold 535.67 ms (19 st, 1259 binds, 10069 B, compile 2.23 road 0.0) | warm 527.26 ms (15 st, 1255 binds, road 0.0) rows=10
N=0 search needle lantern: cold 1826.01 ms (31 st, 412992 binds, 3303931 B, compile 2.36 road 0.0) | warm 1824.71 ms (27 st, 412988 binds, road 0.0) rows=10
N=0 write own home: cold 13.86 ms (22 st, 99 binds, 1025 B, compile 1.94 road 0.31) | warm 8.96 ms (18 st, 95 binds, road 0.32) rows=1
N=0 grant {'ms': 3.89, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 335, 'sql_bytes': 895, 'max_sql': 257, 'db_ms': 1.06} | next stat {'ms': 3.75, 'compile_ms': 2.73, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1333, 'max_sql': 462, 'db_ms': 1.46} | revoke {'ms': 14.96, 'success': True, 'statements': 13, 'binds': 31, 'max_binds': 15, 'bind_bytes': 292, 'sql_bytes': 1331, 'max_sql': 257, 'db_ms': 13.03} | next stat {'ms': 10.55, 'compile_ms': 3.62, 'statements': 16, 'binds': 36, 'max_binds': 14, 'bind_bytes': 275, 'sql_bytes': 2615, 'max_sql': 462, 'db_ms': 5.5} | cache weight 2842
N=10 stat shared file: cold 4.03 ms (7 st, 11 binds, 93 B, compile 2.04 road 0.0) | warm 1.73 ms (3 st, 7 binds, road 0.0) rows=1
N=10 read shared file: cold 3.08 ms (7 st, 11 binds, 93 B, compile 2.72 road 0.0) | warm 1.76 ms (3 st, 7 binds, road 0.0) rows=1
N=10 ls dir holding it: cold 4.53 ms (9 st, 25 binds, 332 B, compile 2.14 road 0.54) | warm 2.9 ms (5 st, 21 binds, road 0.32) rows=1
N=10 ls its project dir: cold 8.1 ms (11 st, 106 binds, 1840 B, compile 2.09 road 4.37) | warm 6.65 ms (7 st, 102 binds, road 3.82) rows=1
N=10 ls /home: cold 1045.87 ms (11 st, 666 binds, 7329 B, compile 2.7 road 1036.61) | warm 1046.6 ms (7 st, 662 binds, road 1025.73) rows=11
N=10 ls /home/ben: cold 3.99 ms (8 st, 12 binds, 65 B, compile 2.43 road 0.0) | warm 2.69 ms (4 st, 8 binds, road 0.0) rows=6
N=10 glob **/s3/f0.md: cold 116.2 ms (7 st, 12 binds, 58 B, compile 2.18 road 0.0) | warm 115.54 ms (3 st, 8 binds, road 0.0) rows=0
N=10 grep needle: cold 18.83 ms (14 st, 1291 binds, 11513 B, compile 2.52 road 0.0) | warm 16.84 ms (10 st, 1287 binds, road 0.0) rows=50
N=10 search needle: cold 548.95 ms (19 st, 1369 binds, 14437 B, compile 2.34 road 0.0) | warm 545.7 ms (15 st, 1365 binds, road 0.0) rows=10
N=10 search needle lantern: cold 1870.88 ms (31 st, 413108 binds, 3308347 B, compile 2.41 road 0.0) | warm 1866.99 ms (27 st, 413104 binds, road 0.0) rows=10
N=10 write own home: cold 13.36 ms (28 st, 109 binds, 1259 B, compile 1.67 road 0.36) | warm 9.0 ms (24 st, 105 binds, road 0.58) rows=1
N=10 grant {'ms': 3.73, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 335, 'sql_bytes': 895, 'max_sql': 257, 'db_ms': 0.82} | next stat {'ms': 5.08, 'compile_ms': 3.67, 'statements': 13, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1663, 'max_sql': 462, 'db_ms': 7.41} | revoke {'ms': 4.51, 'success': True, 'statements': 9, 'binds': 31, 'max_binds': 15, 'bind_bytes': 292, 'sql_bytes': 1001, 'max_sql': 257, 'db_ms': 1.42} | next stat {'ms': 5.06, 'compile_ms': 3.96, 'statements': 12, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1566, 'max_sql': 462, 'db_ms': 3.12} | cache weight 16718
N=100 stat shared file: cold 3.49 ms (7 st, 11 binds, 93 B, compile 2.85 road 0.0) | warm 1.58 ms (3 st, 7 binds, road 0.0) rows=1
N=100 read shared file: cold 3.75 ms (7 st, 11 binds, 93 B, compile 2.77 road 0.0) | warm 1.64 ms (3 st, 7 binds, road 0.0) rows=1
N=100 ls dir holding it: cold 5.4 ms (9 st, 115 binds, 2376 B, compile 2.97 road 0.73) | warm 2.98 ms (5 st, 111 binds, road 0.98) rows=1
N=100 ls its project dir: cold 24.0 ms (17 st, 718 binds, 15268 B, compile 3.18 road 19.07) | warm 22.26 ms (13 st, 714 binds, road 19.34) rows=1
N=100 ls /home: cold 3992.66 ms (17 st, 2356 binds, 31213 B, compile 3.66 road 4000.61) | warm 3947.34 ms (13 st, 2352 binds, road 3937.71) rows=87
N=100 ls /home/ben: cold 4.3 ms (8 st, 12 binds, 65 B, compile 2.77 road 0.0) | warm 2.26 ms (4 st, 8 binds, road 0.0) rows=6
N=100 glob **/s3/f0.md: cold 118.73 ms (7 st, 12 binds, 58 B, compile 3.67 road 0.0) | warm 114.31 ms (3 st, 8 binds, road 0.0) rows=0
N=100 grep needle: cold 34.56 ms (14 st, 2033 binds, 28461 B, compile 3.36 road 0.0) | warm 28.52 ms (10 st, 2029 binds, road 0.0) rows=51
N=100 search needle: cold 580.87 ms (19 st, 2126 binds, 51727 B, compile 2.93 road 0.0) | warm 577.66 ms (15 st, 2122 binds, road 0.0) rows=10
N=100 search needle lantern: cold 1927.48 ms (31 st, 413896 binds, 3345885 B, compile 3.28 road 0.0) | warm 1956.31 ms (27 st, 413892 binds, road 0.0) rows=10
N=100 write own home: cold 14.32 ms (22 st, 199 binds, 3303 B, compile 2.87 road 0.87) | warm 10.36 ms (18 st, 195 binds, road 0.7) rows=1
N=100 grant {'ms': 4.18, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 331, 'sql_bytes': 895, 'max_sql': 257, 'db_ms': 1.14} | next stat {'ms': 5.38, 'compile_ms': 3.97, 'statements': 10, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1430, 'max_sql': 462, 'db_ms': 141.28} | revoke {'ms': 9.09, 'success': True, 'statements': 12, 'binds': 31, 'max_binds': 15, 'bind_bytes': 288, 'sql_bytes': 1234, 'max_sql': 257, 'db_ms': 7.16} | next stat {'ms': 6.12, 'compile_ms': 5.03, 'statements': 12, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1566, 'max_sql': 462, 'db_ms': 3.09} | cache weight 122940
N=1000 stat shared file: cold 13.29 ms (7 st, 11 binds, 93 B, compile 11.82 road 0.0) | warm 1.68 ms (3 st, 7 binds, road 0.0) rows=1
N=1000 read shared file: cold 13.31 ms (7 st, 11 binds, 93 B, compile 11.97 road 0.0) | warm 1.75 ms (3 st, 7 binds, road 0.0) rows=1
N=1000 ls dir holding it: cold 18.54 ms (9 st, 1015 binds, 22828 B, compile 11.94 road 4.0) | warm 6.43 ms (5 st, 1011 binds, road 3.69) rows=1
N=1000 ls its project dir: cold 181.56 ms (71 st, 6766 binds, 148726 B, compile 12.57 road 170.0) | warm 170.77 ms (67 st, 6762 binds, road 223.02) rows=1
N=1000 ls /home: cold 1776.12 ms (71 st, 6764 binds, 145355 B, compile 11.84 road 1747.24) | warm 1749.42 ms (67 st, 6760 binds, road 1789.79) rows=292
N=1000 ls /home/ben: cold 13.58 ms (8 st, 12 binds, 65 B, compile 11.18 road 0.0) | warm 2.03 ms (4 st, 8 binds, road 0.0) rows=6
N=1000 glob **/s3/f0.md: cold 124.0 ms (7 st, 12 binds, 58 B, compile 12.08 road 0.0) | warm 115.26 ms (3 st, 8 binds, road 0.0) rows=3
N=1000 grep needle: cold 356.87 ms (18 st, 9338 binds, 197059 B, compile 12.01 road 0.0) | warm 268.29 ms (14 st, 9334 binds, road 0.0) rows=51
N=1000 search needle: cold 955.54 ms (23 st, 9446 binds, 422761 B, compile 11.66 road 0.0) | warm 894.17 ms (19 st, 9442 binds, road 0.0) rows=10
N=1000 search needle lantern: cold 2321.99 ms (35 st, 421587 binds, 3719887 B, compile 11.87 road 0.0) | warm 2346.6 ms (31 st, 421583 binds, road 0.0) rows=10
N=1000 write own home: cold 28.41 ms (22 st, 1099 binds, 23755 B, compile 12.19 road 4.52) | warm 12.71 ms (18 st, 1095 binds, road 4.28) rows=1
N=1000 grant {'ms': 3.39, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 335, 'sql_bytes': 895, 'max_sql': 257, 'db_ms': 0.97} | next stat {'ms': 14.49, 'compile_ms': 13.04, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1333, 'max_sql': 462, 'db_ms': 2.1} | revoke {'ms': 4.42, 'success': True, 'statements': 7, 'binds': 31, 'max_binds': 15, 'bind_bytes': 292, 'sql_bytes': 865, 'max_sql': 257, 'db_ms': 1.29} | next stat {'ms': 14.63, 'compile_ms': 13.33, 'statements': 9, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1333, 'max_sql': 462, 'db_ms': 2.15} | cache weight 1185316
N=5000 stat shared file: cold 56.85 ms (7 st, 11 binds, 93 B, compile 55.48 road 0.0) | warm 1.74 ms (3 st, 7 binds, road 0.0) rows=1
N=5000 read shared file: cold 55.5 ms (7 st, 11 binds, 93 B, compile 54.19 road 0.0) | warm 1.92 ms (3 st, 7 binds, road 0.0) rows=1
N=5000 ls dir holding it: cold 76.17 ms (9 st, 5015 binds, 113618 B, compile 58.26 road 18.38) | warm 21.49 ms (5 st, 5011 binds, road 19.0) rows=1
N=5000 ls its project dir: cold 941.37 ms (311 st, 33042 binds, 731562 B, compile 56.29 road 901.36) | warm 867.02 ms (307 st, 33038 binds, road 772.6) rows=3
N=5000 ls /home: cold 87.7 ms (9 st, 5012 binds, 113579 B, compile 60.38 road 23.58) | warm 29.55 ms (5 st, 5008 binds, road 23.13) rows=301
N=5000 ls /home/ben: cold 59.56 ms (8 st, 12 binds, 65 B, compile 128.66 road 0.0) | warm 2.12 ms (4 st, 8 binds, road 0.0) rows=6
N=5000 glob **/s3/f0.md: cold 170.87 ms (7 st, 12 binds, 58 B, compile 54.59 road 0.0) | warm 116.03 ms (3 st, 8 binds, road 0.0) rows=16
N=5000 grep needle: cold 2690.0 ms (34 st, 41738 binds, 945027 B, compile 228.22 road 0.0) | warm 2521.53 ms (30 st, 41734 binds, road 0.0) rows=52
N=5000 search needle: cold 3748.01 ms (39 st, 41861 binds, 2069169 B, compile 239.48 road 0.0) | warm 3637.72 ms (35 st, 41857 binds, road 0.0) rows=10
N=5000 search needle lantern: cold 5276.18 ms (51 st, 454542 binds, 5370615 B, compile 55.54 road 0.0) | warm 5197.69 ms (47 st, 454538 binds, road 0.0) rows=10
N=5000 write own home: cold 91.58 ms (22 st, 5099 binds, 114545 B, compile 58.49 road 20.48) | warm 31.79 ms (18 st, 5095 binds, road 20.0) rows=1
N=5000 grant {'ms': 3.49, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 335, 'sql_bytes': 895, 'max_sql': 257, 'db_ms': 0.94} | next stat {'ms': 57.98, 'compile_ms': 56.26, 'statements': 10, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1430, 'max_sql': 462, 'db_ms': 707.68} | revoke {'ms': 14.05, 'success': True, 'statements': 12, 'binds': 31, 'max_binds': 15, 'bind_bytes': 292, 'sql_bytes': 1234, 'max_sql': 257, 'db_ms': 12.13} | next stat {'ms': 62.66, 'compile_ms': 61.19, 'statements': 12, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1566, 'max_sql': 462, 'db_ms': 7.94} | cache weight 5905586
N=10000 stat shared file: cold 106.29 ms (7 st, 11 binds, 93 B, compile 103.53 road 0.0) | warm 1.71 ms (3 st, 7 binds, road 0.0) rows=1
N=10000 read shared file: cold 107.41 ms (7 st, 11 binds, 93 B, compile 103.01 road 0.0) | warm 1.72 ms (3 st, 7 binds, road 0.0) rows=1
N=10000 ls dir holding it: cold 143.64 ms (9 st, 10015 binds, 227108 B, compile 106.27 road 33.99) | warm 37.16 ms (5 st, 10011 binds, road 34.92) rows=1
N=10000 ls its project dir: cold 1949.51 ms (611 st, 64838 binds, 1443338 B, compile 115.54 road 1831.03) | warm 1873.82 ms (607 st, 64834 binds, road 1666.3) rows=5
N=10000 ls /home: cold 166.59 ms (9 st, 10012 binds, 227069 B, compile 114.53 road 44.83) | warm 54.07 ms (5 st, 10008 binds, road 46.69) rows=301
N=10000 ls /home/ben: cold 115.76 ms (8 st, 12 binds, 65 B, compile 112.14 road 0.0) | warm 2.12 ms (4 st, 8 binds, road 0.0) rows=6
N=10000 glob **/s3/f0.md: cold 232.39 ms (7 st, 12 binds, 58 B, compile 114.59 road 0.0) | warm 116.24 ms (3 st, 8 binds, road 0.0) rows=28
N=10000 grep needle: cold 9058.15 ms (55 st, 82245 binds, 1880041 B, compile 109.02 road 0.0) | warm 5140.85 ms (51 st, 82241 binds, road 0.0) rows=55
N=10000 search needle: cold 6999.1 ms (60 st, 82383 binds, 4127223 B, compile 111.9 road 0.0) | warm 7007.94 ms (56 st, 82379 binds, road 0.0) rows=10
N=10000 search needle lantern: cold 8444.43 ms (72 st, 495061 binds, 7428645 B, compile 115.49 road 0.0) | warm 8645.67 ms (68 st, 495057 binds, road 0.0) rows=10
N=10000 write own home: cold 160.44 ms (22 st, 10099 binds, 228035 B, compile 111.78 road 37.77) | warm 47.44 ms (18 st, 10095 binds, road 38.11) rows=1
N=10000 grant {'ms': 3.67, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 335, 'sql_bytes': 895, 'max_sql': 257, 'db_ms': 0.94} | next stat {'ms': 113.66, 'compile_ms': 112.17, 'statements': 10, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1430, 'max_sql': 462, 'db_ms': 660.82} | revoke {'ms': 14.9, 'success': True, 'statements': 12, 'binds': 31, 'max_binds': 15, 'bind_bytes': 292, 'sql_bytes': 1234, 'max_sql': 257, 'db_ms': 12.55} | next stat {'ms': 122.37, 'compile_ms': 120.74, 'statements': 12, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1566, 'max_sql': 462, 'db_ms': 10.85} | cache weight 11805956
N=50000 stat shared file: cold 633.65 ms (7 st, 11 binds, 93 B, compile 621.13 road 0.0) | warm 1.94 ms (3 st, 7 binds, road 0.0) rows=1
N=50000 read shared file: cold 655.61 ms (7 st, 11 binds, 93 B, compile 653.97 road 0.0) | warm 2.33 ms (3 st, 7 binds, road 0.0) rows=1
N=50000 ls dir holding it: cold 861.92 ms (10 st, 50015 binds, 1135045 B, compile 646.54 road 544.61) | warm 192.99 ms (6 st, 50011 binds, road 189.13) rows=1
N=50000 ls its project dir: cold 8978.17 ms (3012 st, 312030 binds, 7022832 B, compile 973.67 road 10976.05) | warm 8096.09 ms (3008 st, 312026 binds, road 8091.33) rows=9
N=50000 ls /home: cold 859.19 ms (10 st, 50012 binds, 1135006 B, compile 630.9 road 220.77) | warm 248.0 ms (6 st, 50008 binds, road 240.49) rows=301
N=50000 ls /home/ben: cold 631.95 ms (8 st, 12 binds, 65 B, compile 629.78 road 0.0) | warm 2.43 ms (4 st, 8 binds, road 0.0) rows=6
N=50000 glob **/s3/f0.md: cold 726.17 ms (7 st, 12 binds, 58 B, compile 592.07 road 0.0) | warm 117.03 ms (3 st, 8 binds, road 0.0) rows=153
N=50000 grep needle: cold 12279.43 ms (207 st, 236257 binds, 5456829 B, compile 628.82 road 0.0) | warm 10432.04 ms (203 st, 236253 binds, road 0.0) rows=0
N=50000 search needle: cold 11676.21 ms (16 st, 1188 binds, 11239064 B, compile 621.35 road 0.0) | warm 10773.25 ms (12 st, 1184 binds, road 0.0) rows=10
N=50000 search needle lantern: cold 13419.01 ms (28 st, 413830 binds, 14540198 B, compile 658.42 road 0.0) | warm 12407.48 ms (24 st, 413826 binds, road 0.0) rows=10
N=50000 write own home: cold 902.42 ms (23 st, 50099 binds, 1135972 B, compile 678.73 road 584.77) | warm 213.19 ms (19 st, 50095 binds, road 202.68) rows=1
N=50000 grant {'ms': 3.61, 'success': True, 'statements': 7, 'binds': 35, 'max_binds': 15, 'bind_bytes': 331, 'sql_bytes': 895, 'max_sql': 257, 'db_ms': 0.91} | next stat {'ms': 682.72, 'compile_ms': 681.09, 'statements': 10, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1430, 'max_sql': 462, 'db_ms': 4142.44} | revoke {'ms': 15.38, 'success': True, 'statements': 12, 'binds': 31, 'max_binds': 15, 'bind_bytes': 288, 'sql_bytes': 1234, 'max_sql': 257, 'db_ms': 13.13} | next stat {'ms': 677.83, 'compile_ms': 676.13, 'statements': 12, 'binds': 12, 'max_binds': 6, 'bind_bytes': 96, 'sql_bytes': 1566, 'max_sql': 462, 'db_ms': 48.67} | cache weight 59009137

wrote <PROBE_SCRATCH>/baseline_sqlite_many_grants_1m.json
