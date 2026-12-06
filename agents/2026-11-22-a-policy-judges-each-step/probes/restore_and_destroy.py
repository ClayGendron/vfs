"""Compare what restore and destroy answer with what their gates alone answer, for four callers.

Run from a checkout with its environment: uv run python <this file>. It makes a SQLite file under posture
``none``, deletes a file as the system authority, and asks restore and destroy as a caller with no grant, a
caller holding ``read`` on the folder, a caller holding ``read_write`` on it, and the anonymous caller. Beside
each verb's answer it prints the answer of the verb's gate run alone in a read session, as ``admits`` would
run it if it ran the gate and nothing else.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path as FilePath
from typing import TYPE_CHECKING

from vfs import AsyncVirtualFileSystem, Authority, Principal, Result
from vfs.ops import VERB_RUNGS
from vfs.paths import Path
from vfs.storage.backends.database.backend import TRASH_ROOT
from vfs.storage.backends.database.trash import address_of
from vfs.storage.backends.sqlite import SQLiteStorage

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def kinds(result: Result) -> list[str]:
    return [str(error.kind) for error in result.errors]


async def gate_alone(storage: SQLiteStorage, op: str, who: Authority, target: str) -> Result:
    async def run(session: AsyncSession) -> Result:
        checks = await storage._gate(session, who, VERB_RUNGS[op])
        if not hasattr(checks, "anonymous"):
            return Result(ops=(op,), errors=[checks])  # type: ignore[list-item]
        stored = Path._brand(address_of(target).stored)
        skip = op == "destroy" and Path(target) == TRASH_ROOT
        refused = [] if skip else await checks.anonymous(session, [stored])
        return Result(ops=(op,), errors=list(refused))

    return await storage._execute(op, run)


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        storage = SQLiteStorage(path=FilePath(folder) / "probe.db", posture="none")
        fs = AsyncVirtualFileSystem(storage=storage)
        system = Authority.system()
        assert (await fs.mkdir("/work", authority=system)).success
        assert (await fs.grant("/work", "reader", "read", authority=system)).success
        assert (await fs.grant("/work", "writer", "read_write", authority=system)).success
        callers = {
            "no grant": Authority.of(Principal("scout")),
            "read": Authority.of(Principal("reader")),
            "read_write": Authority.of(Principal("writer")),
            "anonymous": Authority.anonymous(),
        }
        for label, who in callers.items():
            assert (await fs.write(path="/work/a.md", content="x", authority=system)).success
            assert (await fs.delete("/work/a.md", authority=system)).success
            for op, target in (("restore", "/work/a.md"), ("destroy", "/.vfs/trash/work/a.md"), ("destroy", "/.vfs/trash")):
                alone = await gate_alone(storage, op, who, target)
                verb = await (fs.restore(target, authority=who) if op == "restore" else fs.destroy(target, authority=who))
                print(f"{label:>10} {op:<7} {target:<22} verb {kinds(verb) or 'success'}; gate alone {kinds(alone) or 'success'}")
            await fs.destroy("/.vfs/trash/work/a.md", authority=system)
            await fs.delete("/work/a.md", authority=system)
        await fs.close()


asyncio.run(main())
