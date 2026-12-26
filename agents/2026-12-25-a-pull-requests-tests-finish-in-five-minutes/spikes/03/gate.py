"""Hold each statistics pass at its start until the test's own code opens a connection past the host or listens to the
engine, then let it run beside that: 30 ms of its write transaction pass before its first statement."""

import asyncio, os, sys, weakref

ON = os.environ.get("RELEASE", "connect,listen").split(",")
import sqlalchemy.event as event
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.engine import Engine
from vfs.storage.backends.database.engine import EngineHost

GATES = weakref.WeakKeyDictionary()
_sleep = asyncio.sleep


def by_a_test():
    f = sys._getframe(2)
    while f:
        n = f.f_code.co_filename
        if "/tests/" in n:
            return True
        if "/src/vfs/" in n:
            return False
        f = f.f_back
    return False


_pass = EngineHost._analysis_transaction


async def held(self, *a, **k):
    g = GATES.setdefault(self.engine.sync_engine, asyncio.Event())
    if g.is_set():
        g = GATES[self.engine.sync_engine] = asyncio.Event()
    outer = self._analysis
    while not g.is_set() and not (outer is not None and (outer.done() or outer.cancelling())):
        try:
            await asyncio.wait_for(g.wait(), 0.05)
        except TimeoutError:
            pass
    return await _pass(self, *a, **k)


EngineHost._analysis_transaction = held
_reload = EngineHost._reload_if_moved


async def reload(self, *a, **k):
    await _sleep(0.03)
    return await _reload(self, *a, **k)


EngineHost._reload_if_moved = reload
_settle = EngineHost.settle_statistics


async def settle(self):
    await _sleep(0)
    while self._analysis is not None and not self._analysis.done():
        g = GATES.get(self.engine.sync_engine)
        g and g.set()
        await _sleep(0.001)
    return await _settle(self)


EngineHost.settle_statistics = settle
_start = AsyncConnection.start


async def start(self, *a, **k):
    g = GATES.get(self.engine.sync_engine)
    if "connect" in ON and by_a_test_async():
        await _sleep(0)
        g = GATES.get(self.engine.sync_engine)
        if g is not None and not g.is_set():
            g.set()
            await _sleep(0.01)
    return await _start(self, *a, **k)


def by_a_test_async():
    t = asyncio.current_task()
    f = sys._getframe(2)
    while f:
        n = f.f_code.co_filename
        if "/tests/" in n:
            return True
        if "/src/vfs/" in n:
            return False
        f = f.f_back
    return False


AsyncConnection.start = start
import sqlalchemy.event.api as api

_key = api._event_key


def key(target, identifier, fn):
    if "listen" in ON and isinstance(target, Engine) and by_a_test():
        g = GATES.get(target)
        if g is not None:
            g.set()
    return _key(target, identifier, fn)


api._event_key = key
