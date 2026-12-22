"""Which `max_tool_calls` lets a program's door call numbered N+1 reach the host's tool, for a run of N verb calls.

Part 5 decision 7 stops a run 137 when a charge is refused, that is at the verb-making call numbered
N+1 for `verb_calls` N. That stop is met only if the call reaches vfs's tool; a frame past wasiverse's
`max_tool_calls` is answered `budget_exceeded` without reaching it. This probe counts, for N = 3, which
door calls reach a counting tool under `max_tool_calls` of N, N+1 and N+2, for Python (whose
`from host import tools` sends one `list` frame), for Perl sending only `call` frames, and for Perl
sending a `list` frame first.

Run in wasiverse's own environment (it makes a store of hard links under the scratch directory):

    cd /home/user/wasi-python && timeout 300 uv run --no-sync python <this file>

It counts frames and tool calls; it times nothing.
"""

import asyncio
import os
import pathlib
import shutil

BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p13store-m1")
shutil.rmtree(STORE, ignore_errors=True)
STORE.mkdir(parents=True)
for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
    os.link(BUILD / "artifacts" / name, STORE / name)
(STORE / "perl").mkdir()
for name in ("perl.wasm", "perl-reactor.wasm", "perl-lib.zip"):
    os.link(BUILD / "guests" / name, STORE / "perl" / name)
os.environ["WASIVERSE_ARTIFACTS"] = str(STORE)
os.environ["WASIVERSE_CACHE"] = str(BUILD / "wasiverse-test-cache")

import wasiverse  # noqa: E402
from wasiverse.tools import tool  # noqa: E402

N = 3
CALLS = N + 2
REACHED: list[int] = []


@tool
async def count(i: int) -> int:
    """Record that call i reached the host."""
    REACHED.append(i)
    return i


PY = (
    "from host import tools\nimport host\n"
    f"for i in range(1, {CALLS + 1}):\n"
    "    try:\n        tools.count(i=i); print('call', i, 'reached')\n"
    "    except host.ToolError as e:\n        print('call', i, e.kind)\n"
)


def perl(with_list):
    head = 'Host::Door::call(q({"v":1,"id":0,"op":"list"}));\n' if with_list else ""
    return head + (
        f"for my $i (1..{CALLS}) {{\n"
        '  my $a = Host::Door::call(qq({"v":1,"id":$i,"op":"call","tool":"count","args":{"i":$i}}));\n'
        '  my ($k) = $a =~ /"kind":"(\\w+)"/; print "call $i ", ($k // "reached"), "\\n";\n'
        "}\n"
    )


async def main():
    print(f"N (verb_calls) = {N}; each program makes {CALLS} door calls")
    for label, run in (
        ("python", lambda m: wasiverse.run_async(["-c", PY], program="python3", tools=[count], max_tool_calls=m)),
        ("perl, call frames only", lambda m: wasiverse.run_async(["-e", perl(False)], program="perl", tools=[count], max_tool_calls=m)),
        ("perl, a list frame first", lambda m: wasiverse.run_async(["-e", perl(True)], program="perl", tools=[count], max_tool_calls=m)),
    ):
        for m in (N, N + 1, N + 2):
            REACHED.clear()
            done = await run(m)
            frames = done.tools.frames if done.tools is not None else None
            print(f"{label}, max_tool_calls={m}: calls reaching the tool={REACHED} call N+1 reaches={N + 1 in REACHED} frames={frames} exit={done.exit_code}")
            print("   ", done.stdout.decode(errors="replace").strip().replace("\n", " | "))


asyncio.run(main())
