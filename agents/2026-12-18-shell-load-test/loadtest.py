"""Closed-loop load test of bash lines run through ``AsyncVirtualFileSystem.cli``.

Each line runs the way an agent's does: a fresh WebAssembly instance of the shell, every file it
touches one call of a public verb, judged as a named caller, against a file-backed SQLite store
with the call log on. ``--concurrency`` workers each run lines back to back for ``--seconds``;
the result is one JSON object: lines a second, latency percentiles, and CPU milliseconds a line.

Pin the CPUs from outside, and tell Python and rayon the same count:

    PYTHON_CPU_COUNT=1 RAYON_NUM_THREADS=1 taskset -c 0 uv run python loadtest.py --workload mixed
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import resource
import statistics
import tempfile
import time
from pathlib import Path

from vfs import AsyncVirtualFileSystem, Entry, SQLiteStorage
from vfs.authority import Authority, Principal

SYSTEM = Authority.system()
AGENT = Authority.of(Principal("agent"))
DIRS = 50
FILES_PER_DIR = 20
WRITE_SLOTS = 500
WORDS = ("alpha", "beta", "gamma", "delta", "TODO", "error", "config", "request", "user", "value")

# Each workload builds one line from a random source; "mixed" draws from the others by weight.
WORKLOADS = {
    "noop": lambda r: "true",
    "echo": lambda r: "echo hello world | tr a-z A-Z | wc -c",
    "cat": lambda r: f"cat /data/d{r.randrange(DIRS)}/f{r.randrange(FILES_PER_DIR)}.md",
    "grep": lambda r: f"grep -n TODO /data/d{r.randrange(DIRS)}/f{r.randrange(FILES_PER_DIR)}.md | head -5",
    "ls": lambda r: f"ls -la /data/d{r.randrange(DIRS)}",
    "write": lambda r: f"echo 'note {r.randrange(10**6)}' > /scratch/w{r.randrange(WRITE_SLOTS)}.txt",
    "grep_r": lambda r: f"grep -rl TODO /data/d{r.randrange(DIRS)}",
    "find": lambda r: f"find /data/d{r.randrange(DIRS)} -name '*.md' | wc -l",
}
# About three reads, lists, globs and greps per write, as the reference deployment's agent mix.
MIX = {"cat": 30, "grep": 15, "ls": 15, "grep_r": 5, "find": 5, "echo": 10, "write": 20}


def build_line(workload: str, rng: random.Random) -> tuple[str, str]:
    """One line of ``workload``, and the workload it was drawn from."""
    if workload == "mixed":
        workload = rng.choices(list(MIX), weights=list(MIX.values()))[0]
    return workload, WORKLOADS[workload](rng)


def body(rng: random.Random) -> str:
    """About 4 KB of text, the median file size of the reference deployment."""
    lines = [" ".join(rng.choice(WORDS) for _ in range(10)) for _ in range(64)]
    return "\n".join(lines) + "\n"


async def seed(fs: AsyncVirtualFileSystem) -> None:
    rng = random.Random(7)
    entries = [Entry(path=f"/data/d{d}/f{f}.md", content=body(rng)) for d in range(DIRS) for f in range(FILES_PER_DIR)]
    entries += [Entry(path=f"/scratch/w{i}.txt", content="seed\n") for i in range(WRITE_SLOTS)]
    written = await fs.write(entries, parents=True, authority=SYSTEM)
    assert written.success, written
    assert (await fs.grant("/", "agent", "read_write", authority=SYSTEM)).success


async def worker(
    fs: AsyncVirtualFileSystem,
    workload: str,
    deadline: float,
    rng: random.Random,
    samples: list[tuple[str, float]],
    failures: list[tuple],
) -> None:
    while time.perf_counter() < deadline:
        kind, line = build_line(workload, rng)
        start = time.perf_counter()
        run = await fs.cli(line, authority=AGENT)
        elapsed = time.perf_counter() - start
        samples.append((kind, elapsed))
        if not run.success or run.exit_code not in (0, 1):
            failures.append((line, run.exit_code, [e.message for e in run.errors][:2], run.stderr[:200]))


def cpu_seconds() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return usage.ru_utime + usage.ru_stime


async def main(args: argparse.Namespace) -> dict:
    with tempfile.TemporaryDirectory(dir=args.workdir) as tmp:
        budgets = {"lines": args.lines} if args.lines else None
        fs = AsyncVirtualFileSystem(
            storage=SQLiteStorage(path=str(Path(tmp) / "load.db"), posture="read_write"), shell_budgets=budgets
        )
        try:
            await seed(fs)
            rng = random.Random(args.seed)
            for _ in range(args.warmup):
                await fs.cli(build_line(args.workload, rng)[1], authority=AGENT)
            samples: list[tuple[str, float]] = []
            failures: list[tuple] = []
            cpu0, wall0 = cpu_seconds(), time.perf_counter()
            deadline = wall0 + args.seconds
            await asyncio.gather(
                *(
                    worker(fs, args.workload, deadline, random.Random(args.seed * 1000 + i), samples, failures)
                    for i in range(args.concurrency)
                )
            )
            wall, cpu = time.perf_counter() - wall0, cpu_seconds() - cpu0
        finally:
            await fs.close()
    latencies = sorted(s for _, s in samples)
    count = len(latencies)

    def pct(p: float) -> float:
        return round(1000 * latencies[min(count - 1, int(p * count))], 1)

    per_kind = {}
    for kind in sorted({k for k, _ in samples}):
        ks = [s for k, s in samples if k == kind]
        per_kind[kind] = {"n": len(ks), "p50_ms": round(1000 * statistics.median(ks), 1)}
    return {
        "workload": args.workload,
        "cpus": os.cpu_count(),
        "affinity": len(os.sched_getaffinity(0)),
        "concurrency": args.concurrency,
        "lines_budget": args.lines,
        "lines": count,
        "wall_s": round(wall, 2),
        "lines_per_s": round(count / wall, 1),
        "cpu_ms_per_line": round(1000 * cpu / max(count, 1), 2),
        "cpu_utilisation": round(cpu / wall, 2),
        "p50_ms": pct(0.50),
        "p95_ms": pct(0.95),
        "p99_ms": pct(0.99),
        "failures": len(failures),
        "failure_sample": failures[:2],
        "per_kind": per_kind,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workload", default="mixed", choices=[*WORKLOADS, "mixed"])
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--seconds", type=float, default=20.0)
    parser.add_argument("--warmup", type=int, default=30)
    parser.add_argument("--lines", type=int, default=0, help="router lines budget; 0 keeps the default")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--workdir", default=None)
    print(json.dumps(asyncio.run(main(parser.parse_args()))))  # noqa: T201
