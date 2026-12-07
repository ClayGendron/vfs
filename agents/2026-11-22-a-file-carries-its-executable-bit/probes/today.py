"""What a line and the verbs answer about an executable bit before the bit exists.

Run from a checkout with its environment built:

    uv run python agents/2026-11-22-a-file-carries-its-executable-bit/probes/today.py
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.shell import run_line

ADA = Authority.of(Principal("ada"))
LINES = (
    "printf 'echo hi\\n' > /s.sh; chmod +x /s.sh; echo status=$?",
    "test -x /s.sh; echo file=$?; mkdir -p /d; test -x /d; echo dir=$?",
    "ls -F /; ls -l /s.sh",
    "./s.sh; echo status=$?",
)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    for line in LINES:
        result = await run_line(fs, line, ADA)
        print(repr(line), "->", repr(result.stdout), repr(result.stderr), result.exit_code, result.errors[:1])
    row = (await fs.stat("/s.sh")).observations[0]
    print("stat fields populated:", sorted(row.populated))
    print("Observation has executable:", "executable" in type(row).model_fields)
    print("router has chmod:", hasattr(fs, "chmod"))
    await fs.close()


asyncio.run(main())
