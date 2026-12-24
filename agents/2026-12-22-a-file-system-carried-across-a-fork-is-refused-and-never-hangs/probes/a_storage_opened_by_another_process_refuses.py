"""The refusal tried without a change of the tree: an engine core that opened a session in another process refuses.

Four names are replaced here and none in `src/`. Each case is a fresh interpreter; a child still waiting after 20
seconds is ended and said to hang.
"""
import subprocess, sys

CASE = '''
import asyncio, os, signal, sys, tempfile, time
from sqlalchemy.exc import InvalidRequestError
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import core as module, engine as host
from vfs.storage.backends.database.closing import StorageClosed

class OpenedElsewhere(StorageClosed):
    def __init__(self):
        InvalidRequestError.__init__(self, "the storage was opened by the process this one was forked from")

def elsewhere(core):
    return core._opened_in is not None and core._opened_in != os.getpid()
made, closed, ready = module.EngineCore.__init__, module.EngineCore.close, host.EngineHost.ensure_ready
def init(self, **given):
    self._opened_in = None
    made(self, **given)
    inner = self.session_factory
    def sessions():
        if elsewhere(self): raise OpenedElsewhere
        self._opened_in = os.getpid()
        return inner()
    self.session_factory = sessions
async def close(self):
    if not elsewhere(self): await closed(self)
async def ensure_ready(self):
    if elsewhere(self): return self.classify_failure(OpenedElsewhere(), context="First touch")
    return await ready(self)
module.EngineCore.__init__, module.EngineCore.close, host.EngineHost.ensure_ready = init, close, ensure_ready

kind, before = sys.argv[1:]
ANN, SYSTEM = Authority.of(Principal("ann")), Authority.system()
LINE = "ls /bin | grep -c ."
url = "sqlite+aiosqlite:///" + tempfile.mkdtemp() + "/vfs.sqlite"
fs = AsyncVirtualFileSystem(storage=InMemoryStorage() if kind == "memory" else DatabaseStorage(url=url))
async def parent():
    if before == "line": print("  parent", (await fs.cli(LINE, authority=ANN)).stdout.strip(), flush=True)
async def child():
    for name, call in (("line", lambda: fs.cli(LINE, authority=ANN)), ("ls", lambda: fs.ls("/", authority=ANN)),
                       ("write", lambda: fs.write(path="/c.md", content="c", authority=SYSTEM)), ("echo", lambda: fs.cli("echo hi", authority=ANN))):
        r = await call()
        print("  child", name, getattr(r, "exit_code", ""), repr(getattr(r, "stdout", ""))[:20], [(str(e.kind), e.retryable, e.message) for e in r.errors], flush=True)
    await fs.close()
    print("  child closed", flush=True)
asyncio.run(parent())
if (pid := os.fork()) == 0:
    signal.alarm(20)
    asyncio.run(child())
    sys.stdout.flush()
    os._exit(0)
code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
print("  child ended with", code, "(hung)" if code == -signal.SIGALRM else "", flush=True)
async def after():
    print("  parent after", (await fs.cli(LINE, authority=ANN)).stdout.strip(), flush=True)
    await fs.close()
asyncio.run(after())
'''
for case in (("file", "none"), ("file", "line"), ("memory", "line")):
    print("|".join(case), flush=True)
    r = subprocess.run([sys.executable, "-c", CASE, *case], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=70)
    print(r.stdout, flush=True)
