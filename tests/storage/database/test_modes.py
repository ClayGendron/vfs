"""The executable bit's guards on the database storage, staged on the verb's own session.

SQLite's one writer keeps a real rival out of these windows, so each test
stages the rival's effect on the session the statement runs on: a row
that leaves the live side before ``chmod``'s update, and a rival's row
that a create's arbitration insert lands on.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlalchemy import insert, select
from ulid import ULID

from tests.support.database_helpers import _url, begin_as_writer
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.dialects import StaleSnapshot
from vfs.storage.backends.database.modes import _set_bits
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.database.writes import write_rows

if TYPE_CHECKING:
    from pathlib import Path as FsPath


async def test_set_bits_raises_stale_snapshot_for_a_row_that_left_the_live_side(tmp_path: FsPath) -> None:
    """The lock keeps this from a real rival on both engines; the guard still redrives rather than misreport."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.write(entries=[Entry(path=Path("/live.sh"), content="x"), Entry(path=Path("/gone.sh"), content="y")])
    host = storage._host
    entry = host.tables.entry
    async with host.session_factory() as session:
        ids = dict((await session.execute(select(entry.c.path, entry.c.entry_id))).tuples().all())
    assert (await storage.delete(path=Path("/gone.sh"))).success is True
    async with host.session_factory() as session:
        await begin_as_writer(session)
        targets = [ids["/live.sh"], ids["/gone.sh"]]
        with pytest.raises(StaleSnapshot, match="1 locked row"):
            await _set_bits(session, entry, host.profile, host.membership_budget, targets, True)
        never = [ids["/live.sh"], str(ULID())]
        with pytest.raises(StaleSnapshot, match="1 locked row"):
            await _set_bits(session, entry, host.profile, host.membership_budget, never, True)
        assert await _set_bits(session, entry, host.profile, host.membership_budget, [ids["/live.sh"]], False)
        await session.rollback()
    await storage.close()


@pytest.mark.parametrize(("stated", "after"), [(False, False), (True, True), (None, True)])
async def test_a_create_that_lands_on_a_rivals_row_sets_the_bit_it_states_or_keeps_the_rivals(
    tmp_path: FsPath, stated: bool | None, after: bool
) -> None:
    """A rival file landing before apply redrives via StaleSnapshot; the retry's overwrite sets or keeps the bit."""
    storage = DatabaseStorage(url=_url(tmp_path))
    await storage.write(entries=[Entry(path=Path("/model.sh"), content="rival", executable=True)])
    host = storage._host
    entry = host.tables.entry
    async with host.session_factory() as session:
        await begin_as_writer(session)
        model = (await session.execute(select(entry).where(entry.c.path == "/model.sh"))).mappings().one()

        async def rival() -> None:
            made = {key: value for key, value in model.items() if key != "id"}
            made |= {"entry_id": str(ULID()), "path": "/f.sh", "name": "f.sh"}
            await session.execute(insert(entry).values(made))

        with installed("write:before-apply", rival), pytest.raises(StaleSnapshot, match="rival created"):
            await write_rows(
                session,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                entries=[Entry(path=Path("/f.sh"), content="mine", executable=stated)],
                overwrite=True,
                parents=False,
                authority=None,
                mint=host.mint,
            )
        await session.rollback()

    # Once the rival's row is committed, the redriven overwrite sees it and applies stated bit (or keeps rival's).
    assert (await storage.write(entries=[Entry(path=Path("/f.sh"), content="rival", executable=True)])).success is True
    result = await storage.write(entries=[Entry(path=Path("/f.sh"), content="mine", executable=stated)])
    assert result.success is True, result.errors
    async with host.session_factory() as session:
        landed = (await session.execute(select(entry.c.executable).where(entry.c.path == "/f.sh"))).scalar_one()
    assert landed is after
    await storage.close()
