"""What a shell line says of a mount that never answers, when the line's deadline comes before the mount's timeout.

Run from the repository root, on the tree as it is, and then on a copy that carries the trial patch:
    timeout 200 uv run python <this file>
    PYTHONPATH=<copy>/src timeout 200 uv run python <this file> trial
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any

sys.path.insert(0, os.getcwd())

from tests.support.base_doubles import BindableStorage  # noqa: E402
from vfs import AsyncVirtualFileSystem, InMemoryStorage  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
TRIAL = len(sys.argv) > 1


class Stuck(BindableStorage):
    async def _never(self, **_kw: Any) -> Any:
        await asyncio.Event().wait()

    stat = grep = glob = tree = search = _never  # type: ignore[assignment]


async def main() -> None:
    print(f"# What a line says of a stuck mount, {'on the trial' if TRIAL else 'at `0b0dbfda`'}\n")
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(InMemoryStorage(), "/fast", authority=SYSTEM)
    await fs.add_mount(Stuck(), "/dead", authority=SYSTEM)
    assert (await fs.write(path="/fast/a.md", content="hay\n", authority=SYSTEM)).success
    assert (await fs.write(path="/a.md", content="hay\n", authority=SYSTEM)).success
    warm = await fs.cli("echo warm; ls /fast; grep hay /fast/a.md", limits={"deadline_ms": 30_000}, authority=ADA)
    print(f"- `echo warm`, so that the shell has started: exit={warm.exit_code}")
    for line in ("grep -r hay /fast /dead", "grep -r hay /", "ls /", "grep -r hay / ; echo after"):
        run = await fs.cli(line, limits={"deadline_ms": 10_000}, authority=ADA)
        out = run.stdout if isinstance(run.stdout, bytes) else str(run.stdout).encode()
        err = run.stderr if isinstance(run.stderr, bytes) else str(run.stderr).encode()
        print(f"- `{line}` with 10 s: exit={run.exit_code} errors={[e.kind.value for e in run.errors]}")
        print(f"  - names /fast: {b'fast' in out}, says after: {b'after' in out}")
        print(f"  - stderr: {err.decode()[:400]!r}")
    await asyncio.wait_for(fs.close(), 20)


asyncio.run(main())
