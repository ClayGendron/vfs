# Baseline, postgres, many_grants_1m, shared file /home/u065/p4/s9/f28.md

Cells: cold ms / warm ms, then statements and bind values of one cold run; `!` marks a refusal or truncation.

| call | N=5000 |
|---|---|
| stat shared file | 74.95 / 4.18 (7 st, 11 b) |
| read shared file | 98.88 / 7.94 (7 st, 11 b) |
| ls dir holding it | 213.86 / 36.17 (9 st, 5015 b) |
| ls its project dir | 1478.36 / 1356.09 (311 st, 33042 b) |
| ls /home | 146.23 / 56.46 (9 st, 5012 b) |
| ls /home/ben | 90.51 / 3.74 (8 st, 12 b) |
| glob **/s3/f0.md | 221.0 / 145.72 (7 st, 12 b) |
| grep needle | 1458.21 / 1078.58 (34 st, 41672 b) |
| search needle | 1779.66 / 1558.65 (39 st, 41744 b) |
| search needle lantern | 127395.77 / 126778.31 (28 st, 413824 b) !vfs.budget_exhausted.truncated |
| write own home | 230.68 / 44.39 (22 st, 5064 b) |

## Rows answered (warm run)

| call | N=5000 |
|---|---|
| stat shared file | 1 |
| read shared file | 1 |
| ls dir holding it | 1 |
| ls its project dir | 3 |
| ls /home | 301 |
| ls /home/ben | 6 |
| glob **/s3/f0.md | 16 |
| grep needle | 52 |
| search needle | 10 |
| search needle lantern | 10 |
| write own home | 1 |

## Inner timers of one cold run: compile ms / road ms

| call | N=5000 |
|---|---|
| stat shared file | 71.12 / 0.0 |
| read shared file | 118.81 / 0.0 |
| ls dir holding it | 55.71 / 30.33 |
| ls its project dir | 108.39 / 1357.53 |
| ls /home | 62.77 / 51.23 |
| ls /home/ben | 109.69 / 0.0 |
| glob **/s3/f0.md | 53.13 / 0.0 |
| grep needle | 56.2 / 0.0 |
| search needle | 199.37 / 0.0 |
| search needle lantern | 202.31 / 0.0 |
| write own home | 61.24 / 28.64 |

## Bind bytes and SQL text bytes of one cold run

| call | N=5000 |
|---|---|
| stat shared file | 93 / 1202 |
| read shared file | 93 / 1298 |
| ls dir holding it | 113618 / 80867 |
| ls its project dir | 731562 / 822752 |
| ls /home | 113579 / 80828 |
| ls /home/ben | 65 / 1828 |
| glob **/s3/f0.md | 58 / 1401 |
| grep needle | 944499 / 1529087 |
| search needle | 1878186 / 1531847 |
| search needle lantern | 4243687 / 6481526 |
| write own home | 114168 / 82511 |

## One rights change

| N | grant ms | next stat ms (compile ms) | revoke ms | next stat ms (compile ms) | cache weight bytes |
|---|---|---|---|---|---|
| 5000 | 7.06 | 58.27 (53.91) | 7.03 | 74.68 (67.83) | 5905586 |
