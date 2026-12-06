"""Probe: who judges a caller's right to `run` when a storage that serves `run` is mounted.

Run from the root of the checkout, so that the test doubles under ``tests/`` import:
``uv run python agents/<this directory>/research/probes/who-judges-run-on-a-mounted-storage.py``.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from tests.support.base_doubles import RunnerStorage  # noqa: E402

from vfs import AsyncVirtualFileSystem, Authority, Principal  # noqa: E402


def brief(result: object) -> str:
    errors = [(e.kind.value, e.message[:90]) for e in getattr(result, "errors", [])]
    return f"success={getattr(result, 'success', None)} errors={errors}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    system = Authority.system()
    runner = RunnerStorage()
    await fs.add_mount(runner, "/tools")
    ada = Authority.of(Principal("ada"))

    print("open root:        ada run", brief(await fs.run("/tools/paint", arguments={"x": 1}, authority=ada)))
    posture = await fs.set_posture("/", "none", authority=system)
    print("set_posture / none:", brief(posture))
    print("root none:        ada run", brief(await fs.run("/tools/paint", arguments={"x": 1}, authority=ada)))
    print("root none:        anon run", brief(await fs.run("/tools/paint", arguments={"x": 1})))
    mount_posture = await fs.set_posture("/tools", "none", authority=system)
    print("set_posture /tools none:", brief(mount_posture))
    print("mount none:       ada run", brief(await fs.run("/tools/paint", arguments={"x": 1}, authority=ada)))
    print("calls the storage saw:", [c for c in runner.calls if c[0] == "run"])
    print("storage capabilities:", sorted(runner.capabilities()) if hasattr(runner, "capabilities") else "n/a")
    await fs.close()


asyncio.run(main())
