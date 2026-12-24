"""Whether wasiverse's `deadline_s` bounds a run whose async provider call is slow, and what the call sees.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 120 uv run --no-sync python <this file>

Written for the review of part 1. The clock readings are research only; no test of vfs asserts on time.
"""

import asyncio
import time

import wasiverse
from wasiverse import Mount, Stat

SLOW_S = 3.0
DEADLINE_S = 1.0


class Slow:
    """An async path provider whose read of /d.txt sleeps before it answers, recording how the call ended."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    async def stat(self, path: str) -> Stat:
        self.seen.append(f"stat {path}")
        if path == "/d.txt":
            return Stat("file", 2)
        if path == "/":
            return Stat("dir")
        raise FileNotFoundError(path)

    async def list(self, path: str) -> list[str]:
        self.seen.append(f"list {path}")
        return ["d.txt"]

    async def read(self, path: str) -> bytes:
        self.seen.append(f"read {path} started")
        try:
            await asyncio.sleep(SLOW_S)
        except asyncio.CancelledError:
            self.seen.append(f"read {path} cancelled")
            raise
        self.seen.append(f"read {path} finished")
        return b"ok"


async def main() -> None:
    for label, timeout in (("wasiverse deadline only", None), ("an outer asyncio timeout as well", DEADLINE_S + 0.5)):
        rec = Slow()
        t0 = time.perf_counter()
        outcome: object
        try:
            run = wasiverse.run_async(
                ["-c", "print(open('/w/d.txt').read())"],
                program="python3",
                mounts=[Mount(rec, "/w")],
                deadline_s=DEADLINE_S,
            )
            done = await (run if timeout is None else asyncio.wait_for(run, timeout))
            outcome = f"exit {done.exit_code} trapped {done.trapped} stdout {done.stdout!r}"
        except BaseException as exc:  # noqa: BLE001 - the probe reports whatever ended the run
            outcome = f"raised {type(exc).__name__}"
        took = time.perf_counter() - t0
        print(f"--- {label}: deadline_s={DEADLINE_S}, provider read sleeps {SLOW_S}s")
        print(f"outcome: {outcome}; wall {took:.2f}s (research only)")
        print(f"provider saw: {rec.seen}")


asyncio.run(main())
