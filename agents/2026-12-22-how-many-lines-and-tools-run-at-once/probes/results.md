# What a shell slot and a tool slot cost, and when they run out

Measured on 2026-12-22 on the branch `a-tool-is-a-file-a-grant-names-and-exec-runs` at `803d767c`, with Postgres 16 on the same machine of four cores, 2,000 files of 2 KB, and each script run ahead of the machine's other work. The scripts are beside this page. The seconds are this machine's; the shapes are the finding. A shell slot is one of `lines` (16 here, four a core); a tool slot is one of `TOOL_WORKERS` (32).

## One line alone (`one.py`)

| Line | Wall, median | Processor time |
|---|---|---|
| `echo hi` | 5.5 ms | 5.6 ms |
| `cat f \| head` | 16 ms | 13.6 ms |
| `grep -rl` over 50 files | 42 ms | 37 ms |
| a loop over 11 files, sorted | 127 ms | 100 ms |

## 64 callers that never pause (`sweep.py`)

| Shell slots | Lines a second | Median | p95 | Cores used |
|---|---|---|---|---|
| 1 | 28.6 | 2.1 s | 2.8 s | 0.91 |
| 4 | 26.9 | 2.0 s | 3.1 s | 1.12 |
| 16 | 32.2 | 1.6 s | 2.8 s | 1.11 |
| 64 | 36.5 | 0.8 s | 5.3 s | 1.12 |

With 16 slots, one process did 31 lines a second, two did 58 together, and three did 78, Postgres sharing the four cores.

## Agents that call, then think 5 s on average (`agents.py`, 16 shell slots)

| Agents | Calls a second | Shell slots in use, mean | Most in use | Shell line, median / p95 | Cores used |
|---|---|---|---|---|---|
| 16 | 3.6 | 0.06 | 2 | 20 ms / 167 ms | 0.08 |
| 160 | 37.9 | 2.8 | 16 | 71 ms / 824 ms | 0.81 |
| 320 | 44.4 | 15.6 | 16, with 121 waiting | 4.2 s / 6.6 s | 1.09 |

## Agents that start a tool of 2 s, then think 4 s (`slow.py`)

| How | Agents | Shell / tool slots | Wait added, median | Wait added, p95 |
|---|---|---|---|---|
| shell line | 16 | 16 / 32 | 0.02 s | 0.07 s |
| shell line | 64 | 16 / 32 | 1.8 s | 2.6 s |
| shell line | 160 | 16 / 32 | 10.3 s | 15.1 s |
| shell line | 160 | 128 / 128 | 0.03 s | 0.09 s |
| `exec`, plain tool | 160 | 16 / 32 | 3.5 s | 4.7 s |
| `exec`, `async` tool | 160 | 16 / 32 | 0.01 s | 0.02 s |

## Tools that run lines beside lines that run tools (`freeze.py`, think 1 s, deadline 8 s)

| Agents | As built | With a slot of its own for each tool (a draft) | As built, 128 / 128 slots |
|---|---|---|---|
| 32 | 0% timed out | | |
| 96 | 0%, both limits full 15% of the time | | |
| 128 | 47% timed out | 0% | |
| 192 | 95% timed out | 0% | 0% |

The same script on the finished change, on the same day at `a3aaa73a`, with 16 shell slots, 32 tool slots and a think time of 1 s:

| Agents | Timed out | Median | p95 | Both limits full |
|---|---|---|---|---|
| 128 | 0 of 674 | 0.79 s | 1.99 s | 5% of the time |
| 192 | 0 of 742 | 1.68 s | 3.81 s | 8% of the time |

## What the shell limit protects (`heavy.py`, 64 callers that never pause)

| Shell slots | Memory added, each line holding 14 MB | A plain read beside short lines, p95 |
|---|---|---|
| 4 | 148 MB | 74 ms |
| 16 | 628 MB | 132 ms |
| 32 | | 399 ms |
| 64 | 1,864 MB | 929 ms |
| 128 | | 835 ms; 641 ms with 60 database connections in place of 15 |

## Not measured

A database on another machine, an engine other than Postgres, a corpus of the reference deployment's size, and `lines` in a container whose processor limit is below its machine's cores.
