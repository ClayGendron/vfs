"""What vfs answers today, on this branch, for the four JavaScript words: exec, stat, read, a line, input, a first line, add_tool.

Run in the vfs project environment, which has no wasiverse:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It prints what each call answers; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal, tool
from vfs.shell.unavailable import UNKNOWN_PROGRAMS

JS_WORDS = ("js", "node", "bun", "qjs")
NEAR = ("npm", "npx", "deno", "tsc", "ts-node", "yarn", "pnpm")


def show(run) -> str:
    errs = [(e.kind.value, e.message) for e in run.errors]
    return f"{run.exit_code} errors={errs} stdout={run.stdout.strip()!r} stderr={run.stderr.strip()!r}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    alice = Authority.of(Principal("alice"))
    system = Authority.system()
    print("A. in the hint table:", {w: w in UNKNOWN_PROGRAMS for w in JS_WORDS + NEAR})
    await fs.write(path="/work/x.js", content="console.log(42)\n", parents=True, authority=system)
    await fs.write(path="/work/helper.mjs", content="export const f = () => 41;\n", authority=system)
    assert (await fs.set_posture("/", "none", authority=system)).success
    assert (await fs.grant("/work", "alice", "read_write", authority=system)).success
    for w in JS_WORDS:
        run = await fs.exec(f"/bin/{w}", ["x.js"], cwd="/work", authority=alice)
        st = await fs.stat(f"/bin/{w}", authority=alice)
        rd = await fs.read(f"/bin/{w}", authority=alice)
        takes = await fs.exec_takes_input(f"/bin/{w}", ["x.js"], authority=alice)
        print(f"B. {w}: exec", show(run), "| stat", [e.kind.value for e in st.errors],
              "| read", [e.kind.value for e in rd.errors], "| takes input", takes)
    for line in ("node x.js", "bun run x.js", "qjs x.js", "js x.js", "echo 'console.log(1)' | node",
                 "node -e 'console.log(1)'", "node --help", "npm install", "which node; echo which=$?"):
        run = await fs.cli(f"cd /work; {line}", authority=alice)
        print("C. line", repr(line), "->", run.exit_code, repr(run.stderr.strip()), repr(run.stdout.strip()))
    for first in ("#!/usr/bin/env node", "#!/usr/bin/node", "#!/usr/bin/env bun", "#!/usr/bin/qjs"):
        wrote = await fs.write(path="/work/s.mjs", content=f"{first}\nconsole.log(1)\n", executable=True, authority=alice)
        assert wrote.success, wrote
        print(f"D. {first!r}: exec", show(await fs.exec("/work/s.mjs", ["a"], cwd="/work", authority=alice)))
        run = await fs.cli("cd /work; ./s.mjs a", authority=alice)
        print(f"D. {first!r}: line ./s.mjs ->", run.exit_code, repr(run.stderr.strip()))

    @tool
    def node(text: str) -> str:
        """A host's tool named as a JavaScript word."""
        return text

    try:
        fs.add_tool(node)
        print("E. add_tool named node: taken; tools", [t.name for t in fs.tools()])
    except ValueError as exc:
        print("E. add_tool named node:", exc)
    await fs.close()


asyncio.run(main())
