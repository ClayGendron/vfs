"""Trace, in process, the statistics pass and the dispose around the cut-short close test."""
import asyncio, os, sys, time
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database import closing

T0 = time.monotonic()
def say(*a): print(f"[{(time.monotonic()-T0)*1000:8.1f}ms]", *a, file=sys.stderr, flush=True)

_tx = EngineHost._analysis_transaction
async def tx(self, state):
    d = float(os.environ.get("LATE", "0"))
    say("pass: transaction task starts; sleeping", d)
    if d: await asyncio.sleep(d)
    try:
        await _tx(self, state)
    finally:
        say("pass: transaction task ends")
EngineHost._analysis_transaction = tx

_req = EngineHost.request_analysis
def req(self):
    say("request_analysis")
    return _req(self)
EngineHost.request_analysis = req

_pass = EngineHost._analysis_pass
async def apass(self):
    try:
        await _pass(self)
    finally:
        say("pass: outer ends (pool disposed if it was replaced)")
EngineHost._analysis_pass = apass

_dispose = closing.SessionGate.dispose_once_empty
async def dispose(self, fn):
    say("dispose_once_empty: in hand =", self._in_hand)
    await _dispose(self, fn)
closing.SessionGate.dispose_once_empty = dispose

_leave = closing.SessionGate.leave
async def leave(self):
    if self._in_hand == 1 and self._at_last is not None: say("last session leaves: disposing")
    await _leave(self)
closing.SessionGate.leave = leave
