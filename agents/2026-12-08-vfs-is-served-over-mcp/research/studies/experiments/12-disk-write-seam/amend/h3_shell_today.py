"""Probe H3: what a shell line prints today for a changing verb that answers a warning, and for a conflict refusal.

Run from the repository: uv run python <this file> <an empty directory>

A SQLiteStorage subclass answers `write` as the storage does, then, for a path under /warn, adds one warning of the
shape a failed file write carries; for a path under /conflict it answers a classified conflict refusal with the
words a changed file carries. `edit` is wrapped the same way. Each line is run through fs.cli as a named caller,
and the line's stdout, stderr, exit status and kept facts are printed. The posture refusal of the tutorial is run
on a path whose posture is `read`.
"""

from __future__ import annotations

import asyncio
import os
import sys

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.results import ErrorKind, Severity, classified
from vfs.storage.backends import SQLiteStorage

WARNING = "the change is in the database, and the file on the disk was not written: no space left on the device"
CONFLICT = "the file on the disk changed since VFS last read it; it has been read in, so read it and try again"


class Probed(SQLiteStorage):
    async def write(self, *args, **kwargs):  # type: ignore[override]
        result = await super().write(*args, **kwargs)
        return _shaped(result, kwargs)

    async def edit(self, *args, **kwargs):  # type: ignore[override]
        result = await super().edit(*args, **kwargs)
        return _shaped(result, kwargs, args)


ARMED = False


def _shaped(result, kwargs, args=()):
    if not ARMED:
        return result
    paths = [str(r.path) for r in (result.rows or ())] or [str(kwargs.get("path", args[0] if args else ""))]
    path = paths[0]
    if path.startswith("/warn") and result.success:
        warning = classified(ErrorKind.unavailable, path, severity=Severity.warning, retryable=True, detail=WARNING,
                             data={"reason": "no_space"})
        return result.model_copy(update={"errors": [*result.errors, warning]})
    if path.startswith("/conflict"):
        refusal = classified(ErrorKind.conflict, path, detail=CONFLICT, data={"reason": "disk_changed"})
        return type(result)(ops=result.ops, errors=[refusal])
    return result


async def main(folder: str) -> None:
    storage = Probed(path=os.path.join(folder, "probe.db"))
    fs = AsyncVirtualFileSystem(storage=storage)
    system = Authority.system()
    for path in ("/warn/a.md", "/conflict/a.md", "/locked/a.md"):
        made = await fs.write(path=path, content="x\n", parents=True, authority=system)
        assert made.success, made.errors
    global ARMED
    ARMED = True
    await fs.set_posture("/locked", "read", authority=system)
    who = Authority.of(Principal("local_mcp"))
    for line in (
        "echo y > /warn/a.md",
        "echo y > /conflict/a.md",
        "edit /warn/a.md y z",
        "edit /conflict/a.md x z",
        "echo y >> /locked/a.md",
    ):
        run = await fs.cli(line, authority=who)
        kept = [(str(e.kind), e.severity, (e.data or {}).get("reason")) for e in run.errors]
        print(f"$ {line}\n  stdout={run.stdout!r}\n  stderr={run.stderr!r}\n  exit={run.exit_code} kept={kept}")
    await storage.close()


if __name__ == "__main__":
    asyncio.run(main(os.path.realpath(sys.argv[1])))
