"""Review probe for part 4: the Python memory one `write` of a large body allocates inside vfs, beyond the body handed in.

Run from the repository root:

    timeout 300 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-4/review_what_one_commit_of_a_large_body_holds_in_memory.py

On SQLite in memory, as a named caller. It reads tracemalloc's peak of Python allocations made during the call, which
leaves out memory the SQLite library allocates itself, so each figure is a floor. It times nothing.
"""

import asyncio
import tracemalloc

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
MIB = 1 << 20


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/seed.txt", content="s", parents=True, authority=SYSTEM)
    assert (await fs.grant("/work", "ann", "read_write", authority=SYSTEM)).success
    for size in (16 * MIB, 64 * MIB):
        pending = bytearray(b"a" * size)
        for label in ("content", "data"):
            tracemalloc.start()
            sent = pending.decode() if label == "content" else bytes(pending)
            base = tracemalloc.get_traced_memory()[0]
            tracemalloc.reset_peak()
            r = await fs.write(path=f"/work/big-{label}-{size}.txt", authority=ANN, if_vid="absent", **{label: sent})
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            del sent
            ok = "ok" if r.success else f"FAIL {r.failures[0].kind}"
            print(f"{size // MIB} MiB as {label}: {ok}; peak during write beyond the body sent: "
                  f"{(peak - base) / MIB:.0f} MiB, {(peak - base) / size:.1f} times the body")


asyncio.run(main())
