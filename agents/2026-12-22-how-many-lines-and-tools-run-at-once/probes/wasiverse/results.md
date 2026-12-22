# What a slot costs when its line runs Python, JavaScript or Perl from a snapshot

Measured on 2026-12-22 with wasiverse 0.1.0 and the branch `a-tool-is-a-file-a-grant-names-and-exec-runs`, on a machine of four cores with Postgres 16 beside it, by real-time round robin ahead of the machine's other work. Every call opens a new session from a snapshot, runs one short program and closes, unless the row says kept. The scripts are beside this page; `vfsload.py` uses `lib.py` of the folder above. `make.py` makes the snapshots; the one with every library needs `root=True`, since matplotlib asks for a writable folder.

## One call alone (`one.py`, `mem.py`, `cold.py`)

| Snapshot | Open | Run a print | Open with no snapshot | Memory a session holds |
|---|---|---|---|---|
| JavaScript | 15 ms | 0.7 ms | 12 ms for a whole run | 11 MB |
| Perl, five modules | 44 ms | 0.6 ms | 38 ms for a whole run | 40 MB |
| Python, standard library | 290 to 320 ms | 2 ms | 201 ms for a whole run | 48 MB |
| Python, 90 libraries | 620 to 680 ms | 3 ms, a pandas `groupby` 11 ms | 1,311 ms for a whole run that imports pandas | 237 MB |

Two steps make the open. Each open reads and hashes the program's file and its library whole, 203 MB for Python (`Store::open_verified`, `read_verified`). Each then copies the whole snapshot into the session (`restore_memory_image`); by the count of page faults, three times its size is written.

## 16 callers that never pause, no vfs (`load.py`, `kept.py`)

| Snapshot | New session a call | p50 / p95 | One session kept a caller | Memory, 16 kept |
|---|---|---|---|---|
| JavaScript | 223 a second | 32 / 217 ms | 2,409 a second | 185 MB |
| Perl | 62 | 75 / 754 ms | 1,907 | 648 MB |
| Python, standard library | 12 | 568 / 1,831 ms | 1,303 | 940 MB |
| Python, 90 libraries | 4.9 | 1,912 / 3,983 ms | 2,925 | 3,915 MB |

Four callers reach the same rate as sixteen: the cores are the limit.

## 16 agents through vfs, a shell line that starts a tool, 16 shell slots (`vfsload.py`)

The reads are plain reads by four other callers.

| Snapshot | Agents | Calls a second | Line p50 / p95 | Slots, mean / top | Read p50 / p95 |
|---|---|---|---|---|---|
| JavaScript | think 5 s | 3.3 | 47 / 75 ms | 0.16 / 3 | 16 / 23 ms |
| Perl | think 5 s | 3.6 | 103 / 147 ms | 0.37 / 3 | 17 / 23 ms |
| Python, standard library | think 5 s | 3.5 | 347 / 416 ms | 1.09 / 6 | 16 / 26 ms |
| Python, 90 libraries | think 5 s | 3.0 | 759 / 1,393 ms | 1.81 / 9 | 15 / 76 ms |
| JavaScript | never pause | 42.6 | 352 / 513 ms | 15.7 / 16 | 74 / 174 ms |
| Perl | never pause | 33.0 | 457 / 725 ms | 15.6 / 16 | 81 / 223 ms |
| Python, standard library | never pause | 10.4 | 1,435 / 1,965 ms | 13.7 / 16 | 191 / 589 ms |
| Python, 90 libraries | never pause | 4.1 | 3,483 / 5,762 ms | 9.5 / 16 | 626 / 1,962 ms |
| Python, standard library, 3 at once | never pause | 9.6 | 1,524 / 1,827 ms | 13.9 / 16 | 11 / 124 ms |
| Python, 90 libraries, 3 at once | never pause | 4.0 | 3,578 / 4,310 ms | 11.4 / 16 | 44 / 350 ms |
| Python, standard library, kept | never pause | 51.2 | 296 / 434 ms | 15.7 / 16 | 65 / 146 ms |
| Python, 90 libraries, kept | never pause | 42.5 | 360 / 523 ms | 15.8 / 16 | 80 / 216 ms |

## Two engines in one process (`order.py`)

vfs and wasiverse each start a WebAssembly engine, and each engine takes the process's handler for SIGSEGV. Where wasiverse's starts first and vfs's after it, every later run of wasiverse in that process raises `RuntimeError` and says the handler was replaced. Where vfs's starts first, both run.

## Not measured

Calls that touch vfs's files from inside the program, programs that compute for seconds, and another machine. One run of `one.py` over all four snapshots printed nothing in 100 seconds and was stopped. Each snapshot was then run alone, with fewer calls or as many, and none stalled; the cause is not known.
