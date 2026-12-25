"""What a relabel leaves when one of its steps loses its transaction and is run again, on SQLite in memory.

    timeout 200 uv run python what_a_redriven_relabel_step_skips.py

The public ``set_posture`` runs over 20 files with the chunk cut to 7 rows. One chosen step raises the refusal of a
lost race after its update, so its transaction rolls back and the step is run again. The second run makes a step
forget its plan when it begins. Prints counts, never seconds.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace

from sqlalchemy import func, select

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends import InMemoryStorage
from vfs.storage.backends.database import labels
from vfs.storage.backends.database.dialects import StaleSnapshot

SYSTEM = Authority.system()
INIT, STEP, SPANS = labels.Relabeller.__init__, labels.Relabeller.step, labels.relabel_spans


async def run(label: str, lose_at: int | None) -> None:
    calls = 0

    async def spans(*args):
        nonlocal calls
        calls += 1
        done = await SPANS(*args)
        if calls == lose_at:
            raise StaleSnapshot("a rival won")
        return done

    labels.relabel_spans = spans
    storage = InMemoryStorage()
    try:
        files = [Entry(path=Path(f"/d/{n:02}.md"), content="x") for n in range(20)]
        assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success
        answer = await storage.set_posture(path=Path("/d"), posture="none", authority=SYSTEM)
        entry, relabels = storage._host.tables.entry, storage._host.tables.relabels
        async with storage._host.session_factory() as session:
            stale = select(func.count()).where(entry.c.path.like("/d%"), entry.c.everyone_level != 0)
            print(f"- {label}, {'no step lost' if lose_at is None else f'step {lose_at} lost once'}: "
                  f"success={answer.success}, steps that wrote {calls}, rows left at the old level "
                  f"{(await session.execute(stale)).scalar_one()}, marks left "
                  f"{(await session.execute(select(func.count()).select_from(relabels))).scalar_one()}")
    finally:
        labels.relabel_spans = SPANS
        await storage.close()


def small(self, tables, profile, budget) -> None:
    INIT(self, tables, replace(profile, relabel_rows=7), budget)


async def forgets(self, session):
    kept = self._plan
    self._plan = kept if kept is None else kept._replace(batches=list(kept.batches))
    try:
        return await STEP(self, session)
    except BaseException:
        self._plan = None
        raise


async def main() -> None:
    labels.Relabeller.__init__ = small
    for label, step in (("today's step", STEP), ("a step that forgets its plan when it is lost", forgets)):
        labels.Relabeller.step = step
        for lose_at in (None, 1, 2):
            await run(label, lose_at)


asyncio.run(main())
