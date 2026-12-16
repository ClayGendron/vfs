# Baseline, postgres, many_grants_1m, shared file /home/u065/p4/s9/f28.md

Cells: cold ms / warm ms, then statements and bind values of one cold run; `!` marks a refusal or truncation.

| call | N=0 | N=10 | N=100 | N=1000 |
|---|---|---|---|---|
| stat shared file | 14.89 / 7.99 (11 st, 34 b) !vfs.not_found | 4.71 / 2.86 (7 st, 11 b) | 5.41 / 2.57 (7 st, 11 b) | 16.02 / 3.28 (7 st, 11 b) |
| read shared file | 11.45 / 9.2 (11 st, 34 b) !vfs.not_found | 5.56 / 3.18 (7 st, 11 b) | 5.51 / 2.32 (7 st, 11 b) | 15.2 / 2.94 (7 st, 11 b) |
| ls dir holding it | 17.3 / 14.32 (13 st, 49 b) !vfs.not_found | 8.7 / 5.51 (9 st, 25 b) | 7.05 / 4.58 (9 st, 115 b) | 23.73 / 11.45 (9 st, 1015 b) |
| ls its project dir | 19.79 / 13.42 (13 st, 46 b) !vfs.not_found | 17.29 / 11.76 (11 st, 106 b) | 35.65 / 32.85 (17 st, 718 b) | 251.32 / 237.1 (71 st, 6766 b) |
| ls /home | 30.21 / 24.83 (11 st, 626 b) | 33.06 / 27.01 (11 st, 666 b) | 74.6 / 71.05 (17 st, 2356 b) | 247.31 / 235.43 (71 st, 6764 b) |
| ls /home/ben | 7.23 / 4.04 (8 st, 12 b) | 6.23 / 4.94 (8 st, 12 b) | 8.86 / 3.7 (8 st, 12 b) | 15.7 / 2.86 (8 st, 12 b) |
| glob **/s3/f0.md | 150.11 / 144.39 (7 st, 12 b) | 150.64 / 151.92 (7 st, 12 b) | 159.84 / 145.56 (7 st, 12 b) | 169.09 / 160.74 (7 st, 12 b) |
| grep needle | 33.14 / 30.07 (13 st, 1134 b) | 26.34 / 21.52 (14 st, 1245 b) | 38.71 / 30.83 (14 st, 1987 b) | 207.38 / 122.39 (18 st, 9288 b) |
| search needle | 298.78 / 304.27 (16 st, 1146 b) | 501.53 / 501.32 (19 st, 1272 b) | 137.82 / 2788.07 (19 st, 2029 b) | 34677.52 / 30636.54 (16 st, 1142 b) !vfs.budget_exhausted.truncated |
| search needle lantern | 2726.31 / 2613.5 (28 st, 412879 b) | 2834.89 / 2894.39 (31 st, 413011 b) | 5443.87 / 5260.25 (31 st, 413799 b) | 50000.09 / 27247.33 (28 st, 413283 b) !vfs.budget_exhausted.truncated |
| write own home | 19.69 / 11.52 (22 st, 64 b) | 17.52 / 14.52 (22 st, 74 b) | 21.94 / 18.36 (22 st, 164 b) | 32.47 / 20.83 (22 st, 1064 b) |

## Rows answered (warm run)

| call | N=0 | N=10 | N=100 | N=1000 |
|---|---|---|---|---|
| stat shared file | 0 | 1 | 1 | 1 |
| read shared file | 0 | 1 | 1 | 1 |
| ls dir holding it | 0 | 1 | 1 | 1 |
| ls its project dir | 0 | 1 | 1 | 1 |
| ls /home | 1 | 11 | 87 | 292 |
| ls /home/ben | 5 | 6 | 6 | 6 |
| glob **/s3/f0.md | 0 | 0 | 0 | 3 |
| grep needle | 50 | 50 | 51 | 51 |
| search needle | 10 | 10 | 10 | 10 |
| search needle lantern | 10 | 10 | 10 | 10 |
| write own home | 1 | 1 | 1 | 1 |

## Inner timers of one cold run: compile ms / road ms

| call | N=0 | N=10 | N=100 | N=1000 |
|---|---|---|---|---|
| stat shared file | 5.3 / 5.6 | 4.23 / 0.0 | 4.2 / 0.0 | 13.65 / 0.0 |
| read shared file | 3.59 / 4.48 | 4.35 / 0.0 | 3.77 / 0.0 | 13.93 / 0.0 |
| ls dir holding it | 3.98 / 7.59 | 4.08 / 0.83 | 3.4 / 1.11 | 13.39 / 7.62 |
| ls its project dir | 3.04 / 9.45 | 4.53 / 8.59 | 4.59 / 28.06 | 13.53 / 276.97 |
| ls /home | 4.15 / 17.56 | 6.74 / 21.72 | 3.9 / 56.61 | 13.29 / 288.42 |
| ls /home/ben | 6.34 / 0.0 | 3.5 / 0.0 | 5.25 / 0.0 | 13.03 / 0.0 |
| glob **/s3/f0.md | 2.72 / 0.0 | 2.91 / 0.0 | 4.01 / 0.0 | 13.32 / 0.0 |
| grep needle | 2.6 / 0.0 | 2.67 / 0.0 | 3.61 / 0.0 | 13.58 / 0.0 |
| search needle | 3.14 / 0.0 | 3.16 / 0.0 | 3.75 / 0.0 | 13.15 / 0.0 |
| search needle lantern | 3.51 / 0.0 | 3.26 / 0.0 | 4.76 / 0.0 | 15.32 / 0.0 |
| write own home | 2.67 / 0.48 | 2.58 / 0.5 | 4.41 / 1.45 | 11.86 / 6.16 |

## Bind bytes and SQL text bytes of one cold run

| call | N=0 | N=10 | N=100 | N=1000 |
|---|---|---|---|---|
| stat shared file | 264 / 2601 | 93 / 1202 | 93 / 1202 | 93 / 1202 |
| read shared file | 264 / 2697 | 93 / 1298 | 93 / 1298 | 93 / 1298 |
| ls dir holding it | 339 / 3323 | 332 / 2103 | 2376 / 3365 | 22828 / 16867 |
| ls its project dir | 285 / 3279 | 1840 / 4324 | 15268 / 19334 | 148726 / 168016 |
| ls /home | 6131 / 12624 | 7329 / 13736 | 31213 / 46950 | 145355 / 167990 |
| ls /home/ben | 65 / 1828 | 65 / 1828 | 65 / 1828 | 65 / 1828 |
| glob **/s3/f0.md | 58 / 1401 | 58 / 1401 | 58 / 1401 | 58 / 1401 |
| grep needle | 9050 / 18178 | 11145 / 22141 | 28093 / 48765 | 196659 / 319788 |
| search needle | 9145 / 20114 | 13234 / 24415 | 47104 / 51206 | 195913 / 19886 |
| search needle lantern | 3303007 / 6468501 | 3307144 / 6472880 | 3341262 / 6500074 | 3493039 / 6473944 |
| write own home | 654 / 3615 | 888 / 3747 | 2932 / 5009 | 23384 / 18511 |

## One rights change

| N | grant ms | next stat ms (compile ms) | revoke ms | next stat ms (compile ms) | cache weight bytes |
|---|---|---|---|---|---|
| 0 | 6.19 | 3.83 (2.51) | 4.13 | 8.02 (2.22) | 2842 |
| 10 | 3.56 | 4.02 (2.72) | 3.3 | 3.96 (2.63) | 16718 |
| 100 | 6.29 | 6.88 (4.82) | 4.37 | 6.57 (4.58) | 122940 |
| 1000 | 8.13 | 19.44 (14.28) | 4.41 | 15.87 (13.95) | 1185316 |
