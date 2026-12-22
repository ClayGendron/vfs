"""What a program sees differ from one run to the next, with wasiverse's defaults and with a seeded `DeterminismConfig`.

Asks: part 14 starts a stopped program again from its first line and finds the asked call again by its
verb, its paths and a count. A program that names a file from the clock, a random number or a
uuid, or branches on one, takes another path the second time. Which of these differ between two
runs of the same program, with no `determinism` and with a seeded one?

Run from /home/user/wasi-python against the built wheel:
    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache timeout 300 uv run --no-sync python \
      /home/user/vfs/agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-14-review/review_what_a_program_sees_differ_from_one_run_to_the_next.py
"""

from __future__ import annotations

import asyncio

import wasiverse
from wasiverse import DeterminismConfig

CODE = """
import os, random, time, uuid
print("time.time", int(time.time()))
print("time.monotonic_ns", time.monotonic_ns() // 1_000_000)
print("random.random", random.random())
print("os.urandom", os.urandom(8).hex())
print("uuid4", uuid.uuid4())
print("hash(str)", hash("abc"))
print("set order", ",".join(sorted({"alpha", "beta", "gamma"}, key=lambda s: 0)))
"""


async def once(**kw) -> dict[str, str]:
    completed = await wasiverse.run_async(["-c", CODE], deadline_s=120, **kw)
    out = completed.stdout.decode()
    return dict(line.split(" ", 1) for line in out.splitlines() if " " in line)


async def main() -> None:
    for label, kw in (("default", {}), ("seeded", {"determinism": DeterminismConfig(seed=b"\x01" * 32)})):
        a = await once(**kw)
        await asyncio.sleep(1.2)
        b = await once(**kw)
        for key in a:
            print(f"{label:8} {key:18} same in two runs: {a[key] == b.get(key)!s:5}  first: {a[key][:40]}")


asyncio.run(main())
