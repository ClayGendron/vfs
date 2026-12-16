# The road by strategy, sqlite, many_grants_1m


## N = 1000

| candidates | variant | ms | statements | binds | bind bytes | doors named | agrees |
|---|---|---|---|---|---|---|---|
| children of /home | shipped | 1763.59 | 63 | 6753 | 145299 | 291 | True |
| children of /home | owner prefixes | 18.88 | 3 | 1028 | 22931 | 291 | True |
| children of /home | owner prefixes + paged roots | 91.95 | 293 | 1027 | 22922 | 291 | True |
| children of /home | owner prefixes + grants join | 14.43 | 3 | 328 | 3203 | 291 | True |
| subdirectories of /home/u065/p4 | shipped | 155.24 | 63 | 6753 | 148647 | 1 | True |
| subdirectories of /home/u065/p4 | owner prefixes | 6.05 | 3 | 1028 | 23039 | 1 | True |
| subdirectories of /home/u065/p4 | owner prefixes + paged roots | 2.26 | 3 | 28 | 329 | 1 | True |
| subdirectories of /home/u065/p4 | owner prefixes + grants join | 2.22 | 3 | 38 | 471 | 1 | True |
| /home alone | shipped | 3.66 | 1 | 1001 | 22733 | 1 | True |
| /home alone | owner prefixes | 3.73 | 1 | 1001 | 22733 | 1 | True |
| /home alone | owner prefixes + paged roots | 0.5 | 1 | 64 | 1443 | 1 | True |
| /home alone | owner prefixes + grants join | 0.25 | 1 | 2 | 10 | 1 | True |

## N = 10000

| candidates | variant | ms | statements | binds | bind bytes | doors named | agrees |
|---|---|---|---|---|---|---|---|
| children of /home | shipped | 37.08 | 1 | 10001 | 227013 | 300 | True |
| children of /home | owner prefixes | 36.46 | 1 | 10001 | 227013 | 300 | True |
| children of /home | owner prefixes + paged roots | 103.27 | 300 | 10000 | 227004 | 300 | True |
| children of /home | owner prefixes + grants join | 1.55 | 1 | 301 | 3006 | 300 | True |
| subdirectories of /home/u065/p4 | shipped | 1526.33 | 603 | 64825 | 1443259 | 5 | True |
| subdirectories of /home/u065/p4 | owner prefixes | 38.79 | 3 | 10020 | 227191 | 5 | True |
| subdirectories of /home/u065/p4 | owner prefixes + paged roots | 4.2 | 7 | 24 | 290 | 5 | True |
| subdirectories of /home/u065/p4 | owner prefixes + grants join | 2.19 | 3 | 30 | 344 | 5 | True |
| /home alone | shipped | 37.59 | 1 | 10001 | 227013 | 1 | True |
| /home alone | owner prefixes | 37.14 | 1 | 10001 | 227013 | 1 | True |
| /home alone | owner prefixes + paged roots | 1.02 | 1 | 64 | 1441 | 1 | True |
| /home alone | owner prefixes + grants join | 0.25 | 1 | 2 | 11 | 1 | True |

## N = 50000

| candidates | variant | ms | statements | binds | bind bytes | doors named | agrees |
|---|---|---|---|---|---|---|---|
| children of /home | shipped | 192.25 | 2 | 50001 | 1134950 | 300 | True |
| children of /home | owner prefixes | 195.71 | 2 | 50001 | 1134950 | 300 | True |
| children of /home | owner prefixes + paged roots | 127.64 | 300 | 19200 | 435851 | 300 | True |
| children of /home | owner prefixes + grants join | 1.61 | 1 | 301 | 3006 | 300 | True |
| subdirectories of /home/u065/p4 | shipped | 7630.34 | 3004 | 312017 | 7022753 | 9 | True |
| subdirectories of /home/u065/p4 | owner prefixes | 184.08 | 4 | 50012 | 1135000 | 9 | True |
| subdirectories of /home/u065/p4 | owner prefixes + paged roots | 9.36 | 11 | 27 | 410 | 9 | True |
| subdirectories of /home/u065/p4 | owner prefixes + grants join | 2.13 | 3 | 22 | 216 | 9 | True |
| /home alone | shipped | 197.46 | 2 | 50001 | 1134950 | 1 | True |
| /home alone | owner prefixes | 202.61 | 2 | 50001 | 1134950 | 1 | True |
| /home alone | owner prefixes + paged roots | 5.0 | 1 | 64 | 1444 | 1 | True |
| /home alone | owner prefixes + grants join | 0.28 | 1 | 2 | 11 | 1 | True |
