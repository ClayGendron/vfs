"""What a process forked (os.fork) after a call of its parent answers, by the storage and by what the parent did.

Each case is a fresh interpreter. The child has 20 seconds for its line; when that passes it prints every task and
every thread, and is ended.
"""
import subprocess, sys

CASE = '''
import asyncio, contextlib, faulthandler, os, signal, sys, tempfile, threading
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal
from vfs.storage.backends.database import DatabaseStorage
kind, before, end, line = sys.argv[1:]
ANN = Authority.of(Principal("ann"))
url = "sqlite+aiosqlite:///" + tempfile.mkdtemp() + "/vfs.sqlite"
extra = {}
if kind == "nullpool":
    from sqlalchemy.pool import NullPool
    extra = {"engine_arguments": {"poolclass": NullPool}}
fs = AsyncVirtualFileSystem(storage=InMemoryStorage() if kind == "memory" else DatabaseStorage(url=url, **extra), log=kind != "nolog")
async def call():
    if before == "line": r = await fs.cli("ls /bin | grep -c .", authority=ANN)
    elif before == "read": r = await fs.ls("/", authority=ANN)
    elif before == "write": r = await fs.write(path="/a.md", content="a", authority=Authority.system())
    elif before == "jq": r = await fs.cli("echo 1 | jq .", authority=ANN)
    else: return
    print("  parent", r.success, end="; ")
    if end == "closed": await fs.close()
    if end == "settled": await fs._kernel_store.drain(); await asyncio.sleep(0.5)
asyncio.run(call())
print("threads at the fork:", sorted(t.name for t in threading.enumerate()), flush=True)
def pools():
    from vfs.storage.backends.database.core import EngineCore
    import gc
    found = []
    for c in gc.get_objects():
        if isinstance(c, EngineCore) and hasattr(q := getattr(getattr(c.engine.sync_engine.pool, "_pool", None), "_queue", None), "_queue"):
            found.append((type(c).__name__, "idle records", len(q._queue), "holding a connection", sum(r.dbapi_connection is not None for r in q._queue)))
    return found
print("  pools at the fork:", pools(), flush=True)

async def first():
    global fs
    if end == "fresh": fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=url))
    task = asyncio.ensure_future(fs.ls("/", authority=ANN) if line == "ls-verb" else fs.cli(line, authority=ANN))
    done, _ = await asyncio.wait({task}, timeout=20)
    if done:
        r = task.result()
        print("  child answered", getattr(r, "exit_code", None), repr(getattr(r, "stdout", ""))[:60], [str(e)[:140] for e in r.errors], flush=True)
        os._exit(0)
    print("  child HUNG; threads", [(t.name, t.is_alive()) for t in threading.enumerate()], flush=True)
    for t in asyncio.all_tasks(): t.print_stack(file=sys.stdout)
    sys.stdout.flush()
    faulthandler.dump_traceback(file=sys.stdout, all_threads=True)
    os._exit(1)
if (pid := os.fork()) == 0:
    signal.alarm(40)
    try: asyncio.run(first())
    except BaseException as e: print("  child raised", repr(e)[:300], flush=True)
    os._exit(2)
print("  child ended with", os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), flush=True)
os._exit(0)
'''
L = "ls /bin | grep -c ."
CASES = [tuple(c.split("/")) + (L,) for c in (sys.argv[1:] or [
    "file/none/open", "file/line/open", "file/read/open", "file/write/open", "file/jq/open", "file/line/closed",
    "memory/none/open", "memory/line/open", "nullpool/line/open", "nolog/line/open"])]
for case in CASES:
    print("|".join(case), flush=True)
    r = subprocess.run([sys.executable, "-W", "ignore::DeprecationWarning", "-c", CASE, *case], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=70)
    print(r.stdout, flush=True)
