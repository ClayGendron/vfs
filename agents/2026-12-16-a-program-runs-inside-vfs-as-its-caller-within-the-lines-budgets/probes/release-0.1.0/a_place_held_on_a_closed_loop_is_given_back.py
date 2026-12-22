"""Is a run's place given back where its event loop was closed by hand with the run unfinished?

One place, and a run past its deadline whose file call takes 2 s to settle its cancel. The loop is closed with
``loop.close()`` meanwhile, so no done callback runs. First the place is given back by a done callback alone,
then by ``ToolPlaces`` keeping the task and sweeping the tasks of closed loops at each acquire and release.
``asyncio.run``, which ends its tasks before it closes its loop, is tried for both.

Run from the repository: uv run --no-sync --with wasiverse==0.1.0 python <this file>
"""

from __future__ import annotations

import asyncio
import warnings

import wasiverse
from wasiverse import Errno, Mount, Stat

from vfs.deadline import Deadline
from vfs.offload import ToolPlaces

warnings.simplefilter("ignore")
RELEASES: list[str] = []


class ByCallbackAlone(ToolPlaces):
    def release_when_done(self, task):
        task.add_done_callback(lambda _: self.release())


class BySweepToo(ToolPlaces):
    """The proposed addition: the set is what makes a release happen once."""

    def __init__(self, limit):
        super().__init__(limit)
        self._running = set()

    def release_when_done(self, task):
        with self.lock:
            self._running.add(task)
        task.add_done_callback(self._ended)

    def _ended(self, task):
        with self.lock:
            if task not in self._running:
                return
            self._running.remove(task)
        RELEASES.append("callback")
        self.release()

    def _reclaim_stranded(self):
        super()._reclaim_stranded()
        with self.lock:
            stranded = [task for task in self._running if task.get_loop().is_closed()]
            self._running.difference_update(stranded)
        for _ in stranded:
            RELEASES.append("sweep")
            self._hand_on()


class SlowToSettle:
    async def stat(self, path):
        return Stat("dir") if path == "/" else Stat("file", size=2)

    async def list(self, path):
        return [("a", "file")]

    async def read(self, path):
        try:
            await asyncio.sleep(self.wait)
        except asyncio.CancelledError:
            await asyncio.sleep(2)
            raise
        return b"x\n"

    def __init__(self, wait):
        self.wait = wait


async def within(places, wait, seconds):
    deadline = Deadline.after(seconds)
    if await places.acquire(deadline) is None:
        return "not started"
    task = asyncio.ensure_future(wasiverse.run_async("awk", ["{print}", "/a"], mounts=[Mount(SlowToSettle(wait), "/")]))
    places.release_when_done(task)
    await asyncio.wait({task}, timeout=deadline.remaining())
    if task.done():
        return f"exit {task.result().exit_code}"
    task.cancel()
    return "deadline"


for kind in (ByCallbackAlone, BySweepToo):
    places = kind(1)
    loop = asyncio.new_event_loop()
    first = loop.run_until_complete(within(places, 9, 0.3))
    loop.close()
    held = places.held_count
    second = asyncio.run(within(places, 0, 1.5))
    print(
        f"{kind.__name__}, loop.close(): {first}, held {held}; next run on a new loop: {second}, held {places.held_count}, {RELEASES}"
    )
    RELEASES.clear()
    places = kind(1)
    first = asyncio.run(within(places, 9, 0.3))
    print(f"{kind.__name__}, asyncio.run: {first}, held {places.held_count}, {RELEASES}")
    RELEASES.clear()
