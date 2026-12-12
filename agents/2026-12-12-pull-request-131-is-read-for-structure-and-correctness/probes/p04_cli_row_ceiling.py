"""P4: what does a shell line see when the ambient row ceiling cuts a listing inside the cli tool?

call_cli runs the whole line under row_ceiling(WIRE_LIST_ROWS). The probe runs lines under a ceiling of 3
and prints the exit code, the count of stdout lines and stderr, beside the same line with no ceiling.
"""

from __future__ import annotations

import asyncio

from _kit import ALICE, SYSTEM

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.deadline import row_ceiling

LINES = [
    "ls /many /more",
    "find /many -name '*.txt'",
    "find /many -name '*.txt' | wc -l",
    "ls /many /more | wc -l",
    "grep -l needle /many/*.txt | wc -l",
]


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        for folder in ("many", "more"):
            for i in range(8):
                path = f"/{folder}/f{i}.txt"
                assert (await fs.write(path=path, content="needle", parents=True, authority=SYSTEM)).success
        for line in LINES:
            free = await fs.cli(line, authority=ALICE)
            with row_ceiling(3):
                capped = await fs.cli(line, authority=ALICE)
            print(f"$ {line}")
            print(f"   no ceiling: exit={free.exit_code} stdout_lines={len(free.stdout.splitlines())} stderr={free.stderr!r}")
            print(f"   ceiling 3 : exit={capped.exit_code} stdout_lines={len(capped.stdout.splitlines())} stderr={capped.stderr!r}")
            if "wc" in line:
                print(f"   counts: no ceiling {free.stdout.strip()!r}, ceiling 3 {capped.stdout.strip()!r}")
    finally:
        await fs.close()


asyncio.run(main())
