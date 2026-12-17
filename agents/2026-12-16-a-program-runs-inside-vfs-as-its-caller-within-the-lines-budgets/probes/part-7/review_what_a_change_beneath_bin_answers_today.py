"""What a write, a delete and a mkdir beneath /bin answer today, at a host tool's path and at a name nothing serves.

Run: cd /home/user/vfs && timeout 60 uv run --no-sync python <this file>. It times nothing.
"""
import asyncio
from vfs import AsyncVirtualFileSystem, Authority, Principal, tool
A = Authority.of(Principal("alice"))
@tool
def hello(name: str) -> str:
    """Say hello."""
    return name
async def main():
    fs = AsyncVirtualFileSystem(); fs.add_tool(hello)
    await fs.grant("/", "alice", "read_write", authority=Authority.system())
    for label, c in (("write tool", lambda: fs.write("/bin/hello", content="x", authority=A)), ("write absent", lambda: fs.write("/bin/jq", content="x", authority=A)),
                     ("delete tool", lambda: fs.delete("/bin/hello", authority=A)), ("mkdir", lambda: fs.mkdir("/bin/jq", authority=A))):
        r = await c(); print(label, [(e.kind.value) for e in r.errors])
    await fs.close()
asyncio.run(main())
