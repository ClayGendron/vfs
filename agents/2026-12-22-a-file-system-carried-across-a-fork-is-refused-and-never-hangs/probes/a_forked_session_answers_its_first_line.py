"""Whether a session's fork (Session.fork) over SQLite hangs on its first line. Prints one line a case."""
import asyncio, itertools, os, sqlite3, sys, tempfile, threading, faulthandler
from vfs import AsyncVirtualFileSystem, VirtualFileSystem, Authority, InMemoryStorage
from vfs.storage.backends.database import DatabaseStorage

faulthandler.dump_traceback_later(170, exit=True)
SYSTEM = Authority.system()
LINE = "ls /bin | grep -c ."
FIRST = {
    "shell": lambda s: s.cli("echo hi > /tmp/x; cat /a.md"),
    "listing": lambda s: s.cli(LINE),
    "read": lambda s: s.read("/a.md"),
    "write": lambda s: s.write(path="/b.md", content="b\n"),
    "jq": lambda s: s.cli("echo '{\"a\":1}' | jq -c ."),
}

def storage(kind):
    if kind == "memory":
        return InMemoryStorage(), None
    file = tempfile.mkdtemp() + "/vfs.sqlite"
    return DatabaseStorage(url=f"sqlite+aiosqlite:///{file}"), file

def show(*what): print(*what, flush=True)
def said(run): return (getattr(run, "exit_code", None), getattr(run, "stdout", "").strip(), *(str(e)[:200] for e in run.errors), getattr(run,"stderr","")[:200])

async def one(kind, first, order, held):
    store, file = storage(kind)
    fs = AsyncVirtualFileSystem(storage=store)
    W = lambda c: asyncio.wait_for(c, 20)
    await W(fs.write(path="/a.md", content="a\n", authority=SYSTEM))
    parent = await W(fs.session("p", principal="ann", actor="bot"))
    await W(parent.start_turn("m1"))
    ran = await W(FIRST[first](parent))
    child = await W(parent.fork("c"))
    lock = None
    if held:
        lock = sqlite3.connect(file, isolation_level=None); lock.execute("BEGIN IMMEDIATE")
        asyncio.get_running_loop().call_later(1, lock.execute, "ROLLBACK")
    if order == "child": out = [await W(child.cli(LINE)), await W(parent.cli(LINE))]
    elif order == "parent": out = [await W(parent.cli(LINE)), await W(child.cli(LINE))]
    else: out = await W(asyncio.gather(child.cli(LINE), parent.cli(LINE), parent.write(path="/z.md", content="z")))
    if order == "both": out = out[:2]
    await W(fs.close())
    show("async", kind, first, order, "writer held" if held else "", ran.success, [said(r) for r in out])

def sync_one(kind, first, order):
    store, _ = storage(kind)
    with VirtualFileSystem(storage=store) as fs:
        fs.write(path="/a.md", content="a\n", authority=SYSTEM)
        parent = fs.session("p", principal="ann", actor="bot")
        parent.start_turn("m1")
        ran = FIRST[first](parent)
        child = parent.fork("c")
        out = [s.cli(LINE) for s in ((child, parent) if order == "child" else (parent, child))]
    show("sync", kind, first, order, ran.success, [said(r) for r in out])

for kind, first in itertools.product(("file", "memory"), FIRST):
    for order in ("child", "parent", "both"):
        try: asyncio.run(one(kind, first, order, False))
        except BaseException as e: show("async", kind, first, order, "RAISED", type(e).__name__, e)
    for order in ("child", "parent"):
        t = threading.Thread(target=sync_one, args=(kind, first, order), daemon=True); t.start(); t.join(20)
        if t.is_alive(): show("sync", kind, first, order, "HUNG"); faulthandler.dump_traceback(all_threads=True)
for first in FIRST:
    try: asyncio.run(one("file", first, "child", True))
    except BaseException as e: show("async file", first, "held RAISED", type(e).__name__, e)
show("end"); os._exit(0)
