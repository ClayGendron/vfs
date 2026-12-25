"""Print what stands behind three sentences of the README that the first review found untrue, and one false mark."""

from __future__ import annotations

import asyncio
from typing import Any

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.mcp.schemas import verb_tools
from vfs.ops import AGENT_OPS, ALL_OPS, DEVELOPER_OPS

PATTERNS = ("a{99999999999999999999}", "(" * 500 + "a" + ")" * 500, "a{" + "9" * 5000 + "}", "(?u)(?a)a", "a(")


def told(answer: Any) -> str:
    return f"success={answer.success}; errors={[e.kind.value for e in answer.errors]}"


async def tried(name: str, call: Any) -> None:
    try:
        print(f"- {name}: {told(await call)}")
    except Exception as error:  # the probe's question is what escapes
        print(f"- {name}: raises {type(error).__name__}")


async def main() -> None:
    offered = {tool.name for tool in verb_tools(ALL_OPS, revision="2025-11-25")}
    print("- ops:", len(ALL_OPS), "; tools offered for a file system that serves them all:", len(offered))
    print("- never offered:", sorted(ALL_OPS - offered), "; the developer's ops:", sorted(DEVELOPER_OPS))
    print("- offered equals AGENT_OPS:", offered == set(AGENT_OPS))
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.write(path="/a.md", content="aaa\n")
    for pattern in PATTERNS:
        await tried(f"`grep` of `{pattern[:24]}` ({len(pattern)} characters)", fs.grep(pattern))
    bad: Any = 3
    await tried("`ls(3)`", fs.ls(bad))
    await tried("`read(path='relative')`", fs.read("relative"))
    await tried("`grep(3)`", fs.grep(bad))
    await tried("`glob(3)`", fs.glob(bad))
    await fs.write(path="/upper.wasm", data=b"\x00asm\x01\x00\x00\x00")
    await fs.chmod("/upper.wasm", executable=True)
    run = await fs.exec("/upper.wasm")
    print("- `exec` of a stored WebAssembly module:", run.exit_code, run.stderr.strip(), told(run))
    await fs.close()


asyncio.run(main())
