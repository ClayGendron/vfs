"""P6: what provenance does the shell's mkedge record for each kind of caller, beside the verb called directly?"""

from __future__ import annotations

import asyncio

from _kit import ALICE, SERVICE, SYSTEM
from sqlalchemy import select

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import Authority


async def main() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        for name in "abcdefgh":
            assert (await fs.write(path=f"/{name}.md", content=name, authority=SYSTEM)).success
        callers = {"system": SYSTEM, "user": ALICE, "service": SERVICE, "anonymous": Authority.anonymous()}
        for index, (label, who) in enumerate(callers.items()):
            ran = await fs.cli(f"mkedge -t shell_{label} /a.md /{'bcde'[index]}.md", authority=who)
            if ran.exit_code:
                print(f"shell as {label}: exit={ran.exit_code} {ran.stderr.strip()}")
        direct = await fs.mkedge(source="/a.md", target="/f.md", edge_type="verb_system", authority=SYSTEM)
        assert direct.success
        edges = storage._host.tables.edges
        async with storage._host.session_factory() as session:
            rows = (await session.execute(select(edges.c.edge_type, edges.c.provenance).order_by(edges.c.id))).all()
        for edge_type, provenance in rows:
            if edge_type != "fs":
                print(f"{edge_type}: provenance={provenance}")
    finally:
        await fs.close()


asyncio.run(main())
