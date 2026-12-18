# Bash lines a second through the WebAssembly shell, on 1 and 2 vCPUs

Measured 2026-12-18 on `dev` at 29591618, built with `uv sync --all-extras --group dev` (release extension).

## Setup

- Machine: KVM guest, Intel Xeon @ 2.10 GHz, 4 vCPUs, 15 GB. One vCPU or two are taken with `taskset`, and `PYTHON_CPU_COUNT` and `RAYON_NUM_THREADS` are set to the same count, so the shell pool, the offload pool and the router's `lines` budget are sized as on a machine of that size.
- Path measured: `AsyncVirtualFileSystem.cli(line, authority=agent)`, the path an agent's line takes: a fresh WebAssembly instance a line, every file touched a public verb judged as a named caller, call log on, default budgets.
- Store: one file-backed `SQLiteStorage`, 1,000 files of about 4 KB in 50 directories of 20, plus 500 files the write lines overwrite.
- Load: closed loop. `--concurrency` callers each run lines back to back for 20 s, after 30 warm-up lines. Throughput is lines finished over wall time; CPU is the process's user plus system time over the same window.
- The `mixed` workload: 30% `cat`, 15% `grep -n … | head`, 15% `ls -la`, 5% `grep -rl` over a directory, 5% `find … | wc -l`, 10% `echo | tr | wc`, 20% `echo > file`; about three reads, lists and greps per write.
- Every line was checked once by hand for real output (a 3.9 KB body, grep hits, a listing, a write read back, 20 files found). No line failed in any run: about 33,000 lines in all.
- Harness: `loadtest.py`; matrix: `run_matrix.sh`; raw results: `results.jsonl`, and `results-repeat.jsonl` for the repeat runs.

## Results

Lines a second, at saturation (16 callers), one process:

| Workload | 1 vCPU | CPU ms a line | 2 vCPUs | CPU ms a line |
|---|---|---|---|---|
| `true` | 1,021 | 0.97 | 1,024 | 1.34 |
| `echo … \| tr … \| wc -c` | 868 | 1.14 | 975 | 1.45 |
| `cat file` | 112 | 8.9 | 81 | 14.7 |
| `grep -n TODO file \| head -5` | 101 | 9.9 | 78 | 15.5 |
| `find dir -name '*.md' \| wc -l` | 76 | 13.2 | 48 | 24.9 |
| `ls -la dir` | 69 | 14.4 | 49 | 23.8 |
| `echo … > file` | 57 | 16.8 | 41 | 24.0 |
| `grep -rl TODO dir` (20 files) | 49 | 20.4 | 34 | 35.4 |
| **mixed** | **91** | **11.0** | **67** | **17.2** |

Mixed workload by concurrency, one process:

| Callers | 1 vCPU lines/s | p50 ms | p95 ms | p99 ms | 2 vCPUs lines/s | p50 ms | p99 ms |
|---|---|---|---|---|---|---|---|
| 1 | 59 | 17 | 29 | 33 | 42 | 24 | 40 |
| 4 | 90 | 29 | 108 | 461 | 62 | 45 | 500 |
| 16 | 91 | 166 | 238 | 405 | 67 | 176 | 1,749 |
| 64 | 89 | 702 | 826 | 1,012 | 67 | 890 | 2,395 |

Two processes on 2 vCPUs, one pinned to each, each with its own store, mixed at 16 callers each: 88.5 and 84.1 lines/s, **173 lines/s together**, 11.2 and 11.8 CPU ms a line.

Repeat runs (15 s each) agree within 3%: 1 vCPU mixed 87.6/s at 16 callers and 59.0/s at 1; 2 vCPUs 65.3/s; 2 vCPUs with every pool sized for one 63.5/s.

## What the numbers show

- **One vCPU runs about 90 mixed lines a second, 5,400 a minute.** The CPU is saturated from 4 callers on; more callers add queueing latency and no throughput.
- **The WebAssembly machine is about a tenth of the cost.** A line that touches no file (`true`, an `echo` pipeline) costs about 1 ms of CPU, instance, start-up and slices included, and runs about 1,000 a second. A line that touches a file costs 9 to 20 ms. The other nine tenths are the verbs: the router, the rights judgement, SQLAlchemy and SQLite, and the call log.
- **One process does not use a second vCPU; it gets slower on one.** On 2 vCPUs a single process reaches 1.15 cores of CPU and its CPU per line rises by about 55%, so its throughput falls from 91 to 67 a second. Sizing every pool for one on two cores gives the same 63.5 a second, so the cause is not the width of vfs's pools: it is the process's threads (the event loop, the SQLite driver's thread, the shell's slice threads) handing one interpreter lock between two cores.
- **Two vCPUs scale by running two processes.** One process a vCPU gives 173 lines a second, 1.9 times one vCPU. Each process held its own SQLite file here; two processes writing one SQLite file serialize on its single writer, and that case was not measured.
- **One caller alone sees about 17 ms a line** (p50) and 59 lines a second; the CPU spent per line is higher than under load (16.4 against 11.0 ms), so some per-line work is amortised when lines overlap. Not investigated further.

## Against the reference deployment

At peak the reference deployment sees about 20 verb calls a second, most of them reads. One vCPU running about 90 mixed lines a second would carry that peak four times over, on this corpus of 1,500 files. The corpus is four orders of magnitude below the reference's 10,000,000 files, and per-line cost on a large store, on Postgres, and with a shared store across processes is not measured here.

## Not measured

- Postgres, which the reference deployment runs, and a store shared by several processes.
- A corpus near the reference size, or a `grep -r` and `find` over a large directory.
- Lines run through a session (`session.cli`), which also remembers what each line showed.
- The cause of the higher CPU a line at one caller.
