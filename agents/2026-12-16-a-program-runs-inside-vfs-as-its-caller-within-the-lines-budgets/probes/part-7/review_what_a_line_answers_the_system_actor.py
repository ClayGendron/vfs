"""What `cli` answers the system actor for a line that names a host's tool, and what a direct `exec` of its `--help` answers.

Run: cd /home/user/vfs && timeout 60 uv run --no-sync python <this file>. It times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, tool


@tool
def hello(name: str) -> str:
    """Say hello."""
    return name


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    fs.add_tool(hello)
    system = Authority.system()
    for line in ("hello --help", "which hello"):
        run = await fs.cli(line, authority=system)
        print(f"cli {line!r} as the system actor ->", run.exit_code, [e.kind.value for e in run.errors], repr(run.stderr.strip()[:90]))
    run = await fs.exec("/bin/hello", ["--help"], authority=system)
    print("exec /bin/hello --help as the system actor ->", run.exit_code, [e.kind.value for e in run.errors], repr(run.stdout[:20]))
    await fs.close()


asyncio.run(main())
