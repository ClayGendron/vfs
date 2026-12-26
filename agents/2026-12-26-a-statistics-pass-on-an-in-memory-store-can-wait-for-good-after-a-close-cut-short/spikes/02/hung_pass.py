"""Count the closes after which an in-memory store's statistics pass never ends, through public verbs alone.

Each round makes a new store, sends three writes of 100 files at once, and closes the file system once the first
ends. ``close_timeout`` is 0.02 s and stands for a write that outlasts the default of 10 s. No work is delayed.

    timeout 300 uv run --no-sync python spikes/02/hung_pass.py VARIANT RUNS ROUNDS

A run stops at its first hang, since the hung store holds tasks that never end. VARIANT is ``as-built``; ``before``,
where a pass that finds the gate shut opens no session; or ``after``, where the gate is read once the pass has its turn.
"""

import asyncio
import sys

from vfs import AsyncVirtualFileSystem, Entry, InMemoryStorage
from vfs.authority import Authority
from vfs.storage.backends.database.engine import EngineHost

SYSTEM = Authority.system()
WAIT = 2.0


class CheckedSession:
    """A pass's session that is left at once when the storage was closed while it waited for its turn."""

    def __init__(self, session, gate):
        self._session, self._gate = session, gate

    async def __aenter__(self):
        session = await self._session.__aenter__()
        if self._gate.is_shut:
            await self._session.__aexit__(None, None, None)
            raise OSError("the storage was closed")
        return session

    async def __aexit__(self, *exc_info):
        return await self._session.__aexit__(*exc_info)


def plant(variant):
    own = EngineHost._analysis_transaction

    async def before(self, state):
        if not self._gate.is_shut:
            await own(self, state)

    async def after(self, state):
        sessions = self._pass_sessions
        if not hasattr(self, "_checked"):
            self._checked = True
            self._pass_sessions = lambda: CheckedSession(sessions(), self._gate)
        await own(self, state)

    if variant != "as-built":
        EngineHost._analysis_transaction = {"before": before, "after": after}[variant]


async def one_close(number, tally):
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=SYSTEM, close_timeout=0.02)
    writes = [
        asyncio.create_task(fs.write(entries=[Entry(path=f"/{w}-{i}.txt", content="x") for i in range(100)]))
        for w in range(3)
    ]
    await asyncio.wait(writes, return_when=asyncio.FIRST_COMPLETED)
    try:
        await fs.close()
    except Exception as exc:
        tally["cut short"] += "TimeoutError" in repr(exc) or isinstance(exc, TimeoutError)
    await asyncio.wait(writes)
    task = storage._host._analysis
    if task is None:
        return False
    await asyncio.wait({task}, timeout=WAIT)
    if task.done():
        return False
    print(f"  close {number}: the pass had not ended {WAIT:g} s after the writes had")
    for each in asyncio.all_tasks():
        frames = [f"{f.f_code.co_name}:{f.f_lineno}" for f in each.get_stack()]
        if each.get_name().startswith("vfs-") or "statistic" in each.get_name():
            coro, chain = each.get_coro(), []
            while coro is not None and hasattr(coro, "cr_frame") and coro.cr_frame:
                chain.append(f"{coro.cr_code.co_filename.rsplit('/', 1)[-1]}:{coro.cr_frame.f_lineno}")
                coro = coro.cr_await
            print(f"    {each.get_name()}: {' > '.join(chain) or frames}")
    closing = asyncio.create_task(storage.close())
    done, _ = await asyncio.wait({closing}, timeout=WAIT)
    print(f"    storage.close() {'returned' if done else 'had not returned'} within {WAIT:g} s")
    return True


async def run(rounds, tally):
    for number in range(1, rounds + 1):
        tally["closes"] += 1
        if await one_close(number, tally):
            tally["hung"] += 1
            return


if __name__ == "__main__":
    variant, runs, rounds = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    plant(variant)
    tally = {"closes": 0, "cut short": 0, "hung": 0}
    for _ in range(runs):
        asyncio.run(run(rounds, tally))
        print("  asyncio.run returned", flush=True)
    print(variant, tally)
