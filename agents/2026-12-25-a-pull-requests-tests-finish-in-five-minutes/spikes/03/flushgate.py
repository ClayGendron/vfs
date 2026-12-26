"""Hold each flush of the write-behind task until the test's own code listens to an engine, or HOLD seconds pass, or
someone waits for it; then the flush runs beside what the test counts."""

import asyncio, os, sys, time
import sqlalchemy.event.api as api
from sqlalchemy.engine import Engine
from vfs.kernel_store.store import KernelStore
from vfs.kernel_store.behind import BehindWriter

HOLD = float(os.environ.get("HOLD", "0.3"))
heard = 0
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


_key = api._event_key


def key(target, identifier, fn):
    global heard
    if isinstance(target, Engine) and by_a_test():
        heard += 1
    return _key(target, identifier, fn)


api._event_key = key
_let = BehindWriter.let_one_flush


async def let(self):
    self._asked = True
    return await _let(self)


BehindWriter.let_one_flush = let
_flush = KernelStore._flush


async def flush(self, groups, at_close):
    w = self._writer
    if at_close is None:
        was = heard
        end = time.monotonic() + HOLD
        while (
            heard == was
            and time.monotonic() < end
            and not w._drains
            and not w._closed
            and not getattr(w, "_asked", False)
        ):
            await _sleep(0.001)
        w._asked = False
    return await _flush(self, groups, at_close)


KernelStore._flush = flush
