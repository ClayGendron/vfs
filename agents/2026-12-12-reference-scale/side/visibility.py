"""Does a hidden Markdown source change a visible ranking through a global prior?"""

from __future__ import annotations

import asyncio
import json
from functools import partial
from unittest.mock import patch

import stores
from stores import CALLER, grant, must, store, write

from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.ranking import InDegree, Katz, PageRank, PathShape, Ranker, Signal


async def answer(mount):
    value = await must(mount.search(query="marker", limit=5, authority=CALLER))
    return value.model_dump(), [(str(row.path), row.score) for row in value.rows]


async def compare(engine, measure):
    active = () if measure is None else (Signal("prior", weight=0.5, measure=measure),)
    with patch.object(stores, "DatabaseStorage", partial(DatabaseStorage, ranker=Ranker(signals=active))):
        async with store(engine) as mount:
            await write(mount, {"/shown/a.md": "marker", "/shown/b.md": "marker", "/shown/c.md": "marker"})
            await grant(mount, "/shown")
            await must(mount.rebuild())
            first, one = await answer(mount)
            await must(mount.rebuild())
            control, two = await answer(mount)
            assert one == two
            await write(mount, {"/hidden/deep/d.md": "[see](/shown/c.md)"})
            await must(mount.rebuild())
            second, three = await answer(mount)
            assert {p for p, s in three} == {p for p, s in one}
            if measure is None:
                assert first == control == second
            print(
                json.dumps(
                    dict(
                        engine=engine,
                        measure=type(measure).__name__,
                        before=one,
                        after=three,
                        noop_diff=[k for k, v in first.items() if v != control[k]],
                        hidden_diff=[k for k, v in control.items() if v != second[k]],
                    )
                ),
                flush=True,
            )


async def main():
    for engine in ("sqlite", "postgres"):
        for measure in (None, InDegree(), PageRank(), Katz(), PathShape()):
            await compare(engine, measure)


if __name__ == "__main__":
    asyncio.run(main())
