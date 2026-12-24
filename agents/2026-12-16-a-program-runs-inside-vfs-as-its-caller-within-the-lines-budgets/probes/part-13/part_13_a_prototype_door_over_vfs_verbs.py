"""A throwaway prototype of the door: wasiverse tools, made once in the process, whose every call is one vfs verb as the run's caller.

Asks:
A. whether a tool made once at import finds its run's caller through a context variable set before
   `run_async`, with two runs of two callers alive at once on two threads;
B. which thread a tool runs on and which a verb runs on, when the run is on a thread's own loop and
   each verb is sent to the file system's loop;
C. what a Python program gets back from `search`, `glob`, `grep`, a batch `read`, a guarded `write`,
   a stale guard, a policy's refusal, and a batch mixing allowed and hidden paths;
D. what a door `stat` of 10,000 paths costs in door calls, charges and statements;
E. what happens when the program holds a file open to write through a file, the door writes the same
   path, and the program then closes the file (part 4's prototype provider from part 9's probes).

Not vfs code. Run from the vfs checkout with the built wasiverse on the path through a scratch link:

    mkdir -p <scratch>/wv && ln -sfn /home/user/wasi-python/.venv/lib/python3.13/site-packages/wasiverse <scratch>/wv/
    cd /home/user/vfs && PYTHONPATH=<scratch>/wv:<probes>/part-9 WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache timeout 600 uv run --no-sync python <this file>

It counts and prints; it times nothing.
"""

import asyncio
import contextvars
import threading
from collections import Counter

import wasiverse
from part_9_prototype_caller_files import CallerFiles
from sqlalchemy import event
from wasiverse import HandleMount
from wasiverse.tools import tool

from vfs import AsyncVirtualFileSystem, Authority, Decision, Entry, Principal, Step, policy

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
CAROL = Authority.of(Principal("carol"))
_DOOR: contextvars.ContextVar["Door"] = contextvars.ContextVar("door")
THREADS: Counter = Counter()


class Door:
    def __init__(self, fs, who, cwd, fs_loop):
        self.fs, self.who, self.cwd, self.fs_loop = fs, who, cwd, fs_loop
        self.charges = 0

    async def call(self, verb, *args, **kw):
        THREADS[("tool", threading.current_thread().name)] += 1

        async def on_loop():
            THREADS[("verb", threading.current_thread().name)] += 1
            self.charges += 1
            return await getattr(self.fs, verb)(*args, **kw, authority=self.who)

        res = await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(on_loop(), self.fs_loop))
        return res.to_payload(include_bytes=False, max_errors=100)


@tool
async def search(query: str, limit: int = 10, paths: list[str] | None = None) -> dict:
    """Ranked search."""
    d = _DOOR.get()
    return await d.call("search", query, limit=limit, paths=paths or [d.cwd])


@tool
async def glob(pattern: str, paths: list[str] | None = None, limit: int = 1000) -> dict:
    """Paths matching a pattern."""
    d = _DOOR.get()
    return await d.call("glob", pattern, paths=paths or [d.cwd], limit=limit)


@tool
async def grep(pattern: str, paths: list[str] | None = None) -> dict:
    """Lines matching a pattern."""
    d = _DOOR.get()
    return await d.call("grep", pattern, paths=paths or [d.cwd])


@tool
async def read(path: str | None = None, paths: list[str] | None = None, length: int = 1 << 20) -> dict:
    """Bodies."""
    return await _DOOR.get().call("read", path, paths, range=(0, length))


@tool
async def stat(path: str | None = None, paths: list[str] | None = None) -> dict:
    """Rows."""
    return await _DOOR.get().call("stat", path, paths, columns=frozenset({"path", "kind", "size_bytes", "vid"}))


@tool
async def write(path: str | None = None, content: str | None = None, entries: dict[str, str] | None = None, if_vid: str | None = None) -> dict:
    """Write."""
    batch = None if entries is None else [Entry(path=p, content=c) for p, c in entries.items()]
    return await _DOOR.get().call("write", batch, path=path, content=content, if_vid=if_vid)


TOOLS = [search, glob, grep, read, stat, write]


def run_on_thread(coro_factory, name):
    """Run a coroutine on a new thread's own event loop, as part 6's run loops do; return a concurrent future."""
    loop = asyncio.new_event_loop()
    t = threading.Thread(target=loop.run_forever, name=name, daemon=True)
    t.start()
    return asyncio.run_coroutine_threadsafe(coro_factory(), loop), loop


async def run_as(fs, who, code, name, mounts=()):
    fs_loop = asyncio.get_running_loop()
    door = Door(fs, who, "/work", fs_loop)

    async def body():
        _DOOR.set(door)
        return await wasiverse.run_async(["-c", code], program="python3", tools=TOOLS, mounts=list(mounts))

    fut, loop = run_on_thread(body, name)
    done = await asyncio.wrap_future(fut)
    loop.call_soon_threadsafe(loop.stop)
    return done, door


def show(label, done, door):
    print(f"--- {label}: exit={done.exit_code} trapped={done.trapped} door charges={door.charges} frames={done.tools.frames if done.tools else None}")
    print(done.stdout.decode(errors="replace").rstrip())
    if done.stderr:
        print("stderr:", done.stderr.decode(errors="replace").rstrip()[-500:])


@policy(name="deny-writes-under-deny")
async def deny(step: Step) -> Decision:
    if step.verb == "write" and any(str(p).startswith("/work/deny") for p in step.reach):
        return Decision.deny("writes under /work/deny are refused by policy")
    return Decision.allow()


async def main():
    fs = AsyncVirtualFileSystem()
    for p, c in (("/work/notes.md", "the budget for the quarter\n"), ("/work/plan.md", "a plan names the budget\n"),
                 ("/work/secret/budget.md", "secret budget\n"), ("/work/deny/x.md", "x\n"), ("/work/out/a.txt", "a\n")):
        await fs.write(path=p, content=c, parents=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    for p in ("/work/notes.md", "/work/plan.md"):
        assert (await fs.grant(p, "ann", "read", authority=SYSTEM)).success
    for p in ("/work/out", "/work/deny"):
        assert (await fs.grant(p, "ann", "read_write", authority=SYSTEM)).success
    assert (await fs.grant("/work", "carol", "read", authority=SYSTEM)).success
    fs.add_policy(deny)

    print("== A. one Tool per verb for the process; two callers' runs at once on two threads")
    code = "from host import tools\nr = tools.glob(pattern='**/*.md')\nprint(sorted(x['path'] for x in r['rows']))\n"
    (da, door_a), (dc, door_c) = await asyncio.gather(run_as(fs, ANN, code, "vfs-programs-0"), run_as(fs, CAROL, code, "vfs-programs-1"))
    show("ann", da, door_a)
    show("carol", dc, door_c)

    print("\n== B. threads")
    print(dict(THREADS), "| the file system's loop runs on", threading.current_thread().name)

    print("\n== C. what a program gets back")
    code = r'''
from host import tools
r = tools.search(query="budget")
print("search", r["success"], [x["path"] for x in r["rows"]], sorted(r)[:6])
r = tools.grep(pattern="budget")
print("grep", [(x["path"], [l["content"] for l in x["lines"]]) for x in r["rows"]])
r = tools.read(paths=["/work/notes.md", "/work/secret/budget.md", "/work/none.md"], length=64)
print("read", r["success"], [(x["path"], x.get("content")) for x in r["rows"]], [(e["kind"], e.get("path")) for e in r["errors"]])
v = tools.stat(path="/work/out/a.txt")["rows"][0]["vid"]
r = tools.write(path="/work/out/a.txt", content="b\n", if_vid=v)
print("guarded write", r["success"], r["rows"][0]["status"])
r = tools.write(path="/work/out/a.txt", content="c\n", if_vid=v)
print("stale guard", r["success"], [(e["kind"], e["message"]) for e in r["errors"]])
r = tools.write(path="/work/deny/x.md", content="y\n")
print("policy", r["success"], [(e["kind"], e["message"]) for e in r["errors"]])
r = tools.write(entries={"/work/out/b.txt": "b\n", "/work/secret/budget.md": "x\n"})
print("mixed batch", r["success"], [(e["kind"], e.get("path"), e.get("data")) for e in r["errors"]])
print("b.txt after the batch:", tools.stat(path="/work/out/b.txt")["success"])
'''
    done, door = await run_as(fs, ANN, code, "vfs-programs-2")
    show("ann's program", done, door)

    print("\n== D. one door call of 10,000 paths")
    await fs.write([Entry(path=f"/work/many/f{i:05d}.txt", content="x" * 100) for i in range(10_000)], parents=True, authority=SYSTEM)
    assert (await fs.grant("/work/many", "ann", "read", authority=SYSTEM)).success
    engine = fs.mounts()[0].storage.engine.sync_engine
    n = {"s": 0}
    event.listen(engine, "before_cursor_execute", lambda *a, **k: n.__setitem__("s", n["s"] + 1))
    code = "from host import tools\nr = tools.stat(paths=[f'/work/many/f{i:05d}.txt' for i in range(10_000)])\nprint(r['success'], len(r['rows']))\n"
    done, door = await run_as(fs, ANN, code, "vfs-programs-3")
    show("stat of 10,000 paths", done, door)
    print("statements:", n["s"], "| request bytes of the frame:", done.tools.outcomes[1].request_bytes, "| answer bytes:", done.tools.outcomes[1].response_bytes)
    n["s"] = 0
    code = "from host import tools\nr = tools.read(paths=[f'/work/many/f{i:05d}.txt' for i in range(10_000)], length=100)\nprint(r['success'], len(r['rows']))\n"
    done, door = await run_as(fs, ANN, code, "vfs-programs-4")
    show("read of 10,000 paths", done, door)
    print("statements:", n["s"], "| answer bytes:", done.tools.outcomes[1].response_bytes)

    print("\n== E. a file held open to write, the door writes the same path, then the file is closed")
    files = CallerFiles(fs, ANN)
    code = r'''
from host import tools
f = open("/work/out/c.txt", "w")
f.write("from the file\n")
r = tools.write(path="/work/out/c.txt", content="from the door\n")
print("door write", r["success"])
try:
    f.close()
    print("close ok")
except OSError as e:
    print("close", e.errno)
print("now:", repr(open("/work/out/c.txt").read()))
g = open("/work/out/a.txt")
first = g.read(1)
r = tools.write(path="/work/out/a.txt", content="changed by the door\n")
print("door write under an open read handle", r["success"])
print("rest of the open read:", repr(g.read()))
'''
    fs_loop = asyncio.get_running_loop()
    door = Door(fs, ANN, "/work", fs_loop)

    async def body():
        _DOOR.set(door)
        return await wasiverse.run_async(["-c", code], program="python3", tools=TOOLS, mounts=[HandleMount(files, "/", writable=True)])

    done = await body()
    show("open, door write, close", done, door)
    print("provider verbs:", files.verbs[-6:])


asyncio.run(main())
