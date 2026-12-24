"""The recommended mechanism: a bounded, coalescing owner of the vectors that writes left for later.

It holds entry ids and never text, so a file edited while it waits is embedded once, as it stands when its turn comes. It runs
no timer: a task exists only while there is work, or while one pause after a failure runs out. What it drops, for want of room
or at ``close``, is still ``embedding IS NULL`` in the database, which is what a refresh looks for.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import NamedTuple


class Closed(NamedTuple):
    left: int  # entries still waiting when it closed, all left to the next refresh
    seconds: float


class Settler:
    def __init__(
        self,
        settle: Callable[[list[str]], Awaitable[object]],
        *,
        lanes: int = 4,
        room: int = 10_000,
        page: int = 32,
        first_pause: float = 1.0,
        longest_pause: float = 15.0,
    ) -> None:
        self._settle, self._lanes, self._room, self._page = settle, lanes, room, page
        self._first, self._longest = first_pause, longest_pause
        self._waiting: dict[str, None] = {}
        self._busy: set[str] = set()
        self._tasks: set[asyncio.Task] = set()
        self._pause = 0.0
        self._until = 0.0
        self._closed = False
        self.dropped = self.failures = self.passes = self.most_waiting = 0
        self.last_failure: BaseException | None = None

    def note(self, entry_ids: list[str]) -> None:
        """Take over *entry_ids*; never waits, never raises. Called after the commit."""
        if self._closed:
            self.dropped += len(entry_ids)
            return
        for entry_id in entry_ids:
            if entry_id in self._waiting or len(self._waiting) < self._room:
                self._waiting[entry_id] = None
            else:
                self.dropped += 1
        self.most_waiting = max(self.most_waiting, len(self._waiting))
        self._start()

    def _start(self) -> None:
        # One lane while the provider is failing, so an outage costs one probe at a time.
        lanes = 1 if self._pause else self._lanes
        ready = any(entry_id not in self._busy for entry_id in self._waiting)
        if ready and len(self._tasks) < lanes and not self._closed:
            task = asyncio.create_task(self._lane(), name="study11-settle")
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    def _take(self) -> list[str]:
        """The oldest waiting entries that no lane holds: one entry is never in two requests at once."""
        page = []
        for entry_id in self._waiting:
            if entry_id not in self._busy:
                page.append(entry_id)
                if len(page) == self._page:
                    break
        for entry_id in page:
            del self._waiting[entry_id]
        return page

    async def _lane(self) -> None:
        loop = asyncio.get_running_loop()
        while not self._closed:
            if (left := self._until - loop.time()) > 0:
                await asyncio.sleep(left)
            page = self._take()
            if not page:
                return
            self._busy.update(page)
            failure: BaseException | None = None
            try:
                failure = getattr(await self._settle(page), "failure", None)
            except asyncio.CancelledError:
                self._waiting = dict.fromkeys(page) | self._waiting
                raise
            except Exception as exc:  # noqa: BLE001  the owner of a detached task is the last to see its error
                failure = exc
            finally:
                self._busy.difference_update(page)
            self.passes += 1
            if failure is None:
                self._pause = self._until = 0.0
                self._start()
                continue
            self.failures += 1
            self.last_failure = failure
            self._waiting = dict.fromkeys(page) | self._waiting
            self._pause = min(self._longest, self._pause * 2 or self._first)
            self._until = loop.time() + self._pause
            if len(self._tasks) > 1:
                return

    @property
    def idle(self) -> bool:
        return not self._waiting and not self._busy

    async def close(self) -> Closed:
        """Cancel what is in flight and forget what waits. Waits for no provider."""
        loop = asyncio.get_running_loop()
        began, self._closed = loop.time(), True
        held = list(self._tasks)
        for task in held:
            task.cancel()
        await asyncio.gather(*held, return_exceptions=True)
        return Closed(len(self._waiting), loop.time() - began)
