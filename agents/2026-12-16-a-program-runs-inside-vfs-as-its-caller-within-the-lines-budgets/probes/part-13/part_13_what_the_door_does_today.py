"""What wasiverse's door does today: how a program calls a host tool, what it gets back, and what bounds a call.

Asks, of the wheel built from `wasiverse-build` at b79f2eb, through `run_async` with async tools:
A. which loop and thread a tool runs on, and whether a call is synchronous for the program;
B. what a tool's exception becomes in the program (ToolError, ToolDenied, any other exception);
C. a slow tool under `deadline_s`; D. large arguments and answers; E. `max_tool_calls` and the
discovery frame; F. whether a door call is a file call or burns fuel while the tool waits;
G. a cancel of the run during a tool call; H. Perl's `Host::Door::call` with a raw frame;
I. arguments that are not JSON-shaped; J. `tools=` handed to a program with no door.

Run in wasiverse's own environment (it makes a store of hard links under the scratch directory):

    cd /home/user/wasi-python && timeout 300 uv run --no-sync python <this file>

Clock readings printed are research only; nothing here is a test.
"""

import asyncio
import os
import pathlib
import shutil
import threading
import time
import typing

BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p13store")
shutil.rmtree(STORE, ignore_errors=True)
STORE.mkdir(parents=True)
for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
    os.link(BUILD / "artifacts" / name, STORE / name)
(STORE / "perl").mkdir()
for name in ("perl.wasm", "perl-reactor.wasm", "perl-lib.zip"):
    os.link(BUILD / "guests" / name, STORE / "perl" / name)
(STORE / "jq").mkdir()
os.link(BUILD / "guests" / "jq.wasm", STORE / "jq" / "jq.wasm")
os.environ["WASIVERSE_ARTIFACTS"] = str(STORE)
os.environ["WASIVERSE_CACHE"] = str(BUILD / "wasiverse-test-cache")

import wasiverse  # noqa: E402
from wasiverse import Mount, Stat  # noqa: E402
from wasiverse.tools import ToolDenied, ToolError, tool  # noqa: E402


class Empty:
    """A path provider at /w holding one file, counting calls."""

    def __init__(self):
        self.calls = 0

    def stat(self, path):
        self.calls += 1
        if path == "/":
            return Stat("dir")
        if path == "/a.txt":
            return Stat("file", 2)
        raise FileNotFoundError(2, "no", path)

    def list(self, path):
        self.calls += 1
        return ["a.txt"]

    def read(self, path):
        self.calls += 1
        return b"a\n"


SEEN = {}


@tool
async def echo(text: str) -> dict:
    """Echo the text and say where the tool ran."""
    SEEN["thread"] = threading.current_thread().name
    SEEN["loop"] = id(asyncio.get_running_loop())
    return {"text": text, "n": len(text)}


@tool
async def fails(how: str) -> str:
    """Fail in one of three ways."""
    if how == "tool_error":
        raise ToolError("no such path /secret/x")
    if how == "denied":
        raise ToolDenied("refused at /secret/x")
    raise RuntimeError("/srv/store/secret broke")


@tool
async def slow(seconds: float) -> str:
    """Sleep, then answer."""
    try:
        await asyncio.sleep(seconds)
    except asyncio.CancelledError:
        SEEN["slow_cancelled"] = True
        raise
    return "done"


@tool
async def big(n: int) -> str:
    """Answer n bytes."""
    return "x" * n


@tool
async def takes(value: list[typing.Any]) -> int:
    """Count a list."""
    return len(value)


TOOLS = [echo, fails, slow, big, takes]


async def py(code, **kw):
    kw.setdefault("tools", TOOLS)
    kw.setdefault("mounts", [Mount(Empty(), "/w")])
    return await wasiverse.run_async(["-c", code], program="python3", **kw)


def show(label, done, t0=None):
    extra = f" wall={time.monotonic() - t0:.2f}s" if t0 is not None else ""
    print(f"--- {label}: exit={done.exit_code} trapped={done.trapped}{extra}")
    if done.stdout:
        print("stdout:", done.stdout.decode(errors="replace").rstrip()[:600])
    if done.stderr:
        print("stderr:", done.stderr.decode(errors="replace").rstrip()[-600:])
    rec = done.tools
    if rec is not None:
        print(f"tools record: frames={rec.frames} unlisted={rec.unlisted} abandoned={rec.abandoned}")
        for o in rec.outcomes[:8]:
            print("  ", o.seq, o.op, o.tool, o.outcome, (o.message or "")[:120], o.request_bytes, o.response_bytes, o.fault)
    print("files.calls:", done.files.calls if done.files is not None else None, "fuel_used:", done.fuel_used)


async def main():
    outer_loop = id(asyncio.get_running_loop())
    print("== A. where a tool runs; the call is synchronous for the program")
    done = await py(
        "from host import tools\n"
        "r = tools.echo(text='hi')\n"
        "print(type(r).__name__, r)\n"
        "print(tools.echo.__doc__.splitlines()[0]); import inspect; print(inspect.signature(tools.echo))\n"
    )
    show("echo", done)
    print("tool ran on thread", SEEN.get("thread"), "| same loop as the one awaiting run_async:", SEEN.get("loop") == outer_loop, "| main thread:", threading.main_thread().name)

    print("== B. a tool's exception in the program")
    done = await py(
        "from host import tools\n"
        "import host\n"
        "for how in ('tool_error', 'denied', 'other'):\n"
        "    try:\n"
        "        tools.fails(how=how)\n"
        "    except host.ToolError as e:\n"
        "        print(how, type(e).__name__, e.kind, isinstance(e, PermissionError), repr(str(e)))\n"
    )
    show("fails", done)

    print("== C. a slow tool under deadline_s=1 (tool sleeps 3 s)")
    t0 = time.monotonic()
    done = await py(
        "from host import tools\nimport host\n"
        "try:\n    print(tools.slow(seconds=3))\nexcept host.ToolError as e:\n    print('raised', type(e).__name__, e.kind, str(e))\n"
        "print('after')\n",
        deadline_s=1,
    )
    show("slow under deadline", done, t0)
    print("slow cancelled:", SEEN.pop("slow_cancelled", False))

    print("== D. a large argument and a large answer")
    done = await py(
        "from host import tools\nimport host\n"
        "for n in (1_000_000, 1_100_000):\n"
        "    try:\n        print('arg', n, tools.echo(text='y'*n)['n'])\n"
        "    except host.ToolError as e:\n        print('arg', n, type(e).__name__, e.kind, str(e)[:100])\n"
        "for n in (15_000_000, 17_000_000):\n"
        "    try:\n        print('answer', n, len(tools.big(n=n)))\n"
        "    except host.ToolError as e:\n        print('answer', n, type(e).__name__, e.kind, str(e)[:100])\n"
    )
    show("large", done)

    print("== E. max_tool_calls=5: the discovery frame counts")
    done = await py(
        "from host import tools\nimport host\n"
        "for i in range(6):\n"
        "    try:\n        tools.echo(text=str(i)); print('call', i, 'ok')\n"
        "    except host.ToolError as e:\n        print('call', i, type(e).__name__, e.kind, str(e))\n"
        "print('program goes on')\n",
        max_tool_calls=5,
    )
    show("budget", done)
    done = await py(
        "import host\ntry:\n    from host import tools\nexcept ImportError as e:\n    print('ImportError', e)\n",
        max_tool_calls=0,
    )
    show("no frames at all", done)
    done = await py(
        "from host import tools\nimport host\n"
        "try:\n    tools.echo(text='z'*600_000)\n    tools.echo(text='z'*600_000)\nexcept host.ToolError as e:\n    print(type(e).__name__, e.kind, str(e))\n",
        max_tool_request_bytes=1_000_000,
    )
    show("request bytes", done)

    print("== F. door calls against max_file_calls and fuel")
    done = await py("from host import tools\nfor i in range(50): tools.echo(text='a')\nprint('fifty')\n", max_file_calls=40)
    show("50 tool calls under max_file_calls=40", done)
    d1 = await py("from host import tools\nimport asyncio\ntools.slow(seconds=0.0)\n")
    d2 = await py("from host import tools\ntools.slow(seconds=1.0)\n")
    print("fuel with a tool of 0 s:", d1.fuel_used, "| with a tool of 1 s:", d2.fuel_used)
    d3 = await py("from host import tools\nfor i in range(100): tools.echo(text='a')\n")
    d4 = await py("from host import tools\nfor i in range(200): tools.echo(text='a')\n")
    print("fuel for 100 calls:", d3.fuel_used, "| for 200:", d4.fuel_used, "| per call about:", (d4.fuel_used - d3.fuel_used) // 100)

    print("== G. a cancel of the run while a tool waits")
    task = asyncio.ensure_future(py("from host import tools\ntools.slow(seconds=5)\n"))
    await asyncio.sleep(1.0)
    t0 = time.monotonic()
    task.cancel()
    try:
        await task
        print("not cancelled")
    except asyncio.CancelledError:
        print(f"run raised CancelledError {time.monotonic() - t0:.2f}s after the cancel; tool saw cancel:", SEEN.pop("slow_cancelled", False))

    print("== H. Perl: Host::Door::call with raw frames")
    perl = (
        'my $l = Host::Door::call(q({"v":1,"id":1,"op":"list"}));\n'
        'print "list: ", substr($l, 0, 90), "\\n";\n'
        'my $c = Host::Door::call(q({"v":1,"id":2,"op":"call","tool":"echo","args":{"text":"perl"}}));\n'
        'print "call: $c\\n";\n'
        'my $b = Host::Door::call(q({"v":1,"id":3,"op":"call","tool":"echo","args":{"text":NaN}}));\n'
        'print "nan: $b\\n";\n'
        'my $u = Host::Door::call(q({"v":1,"id":4,"op":"call","tool":"echo","args":{"text":"a","authority":"root"}}));\n'
        'print "extra key: $u\\n";\n'
    )
    done = await wasiverse.run_async(["-e", perl], program="perl", tools=TOOLS)
    show("perl", done)
    done = await wasiverse.run_async(["-e", 'eval { Host::Door::call("x") }; print "no tools: $@";'], program="perl")
    show("perl with no tools", done)

    print("== I. arguments that are not JSON-shaped, from Python")
    done = await py(
        "from host import tools\nimport host\n"
        "for v in ({1,2}, [float('nan')], [b'ab'], [[[[1]]]]):\n"
        "    try:\n        print(repr(v)[:20], tools.takes(value=v))\n"
        "    except host.ToolError as e:\n        print(repr(v)[:20], type(e).__name__, e.kind, str(e)[:100])\n"
        "try:\n    tools.takes(value=[1], authority='root')\nexcept host.ToolError as e:\n    print('extra kw', type(e).__name__, e.kind, str(e)[:100])\n"
        "try:\n    tools.nope()\nexcept AttributeError as e:\n    print('unknown', str(e)[:120])\n"
    )
    show("shapes", done)

    print("== J. tools= handed to a program with no door")
    try:
        done = await wasiverse.run_async([".a"], program="jq", stdin=b'{"a":1}', tools=TOOLS)
        show("jq with tools", done)
    except Exception as e:  # noqa: BLE001
        print("jq with tools raised", type(e).__name__, str(e)[:200])


asyncio.run(main())
