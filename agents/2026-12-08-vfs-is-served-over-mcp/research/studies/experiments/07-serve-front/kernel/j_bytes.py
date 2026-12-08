"""What a line that prints a file of bytes replies with on dev."""
import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.mcp.adapter import to_call_tool_result

ADA = Authority.on_behalf_of({Principal("ada")}, actor=Principal("local_mcp", kind="service"))
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489") + b"\x00\xff\xfe" * 10


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    r = await fs.write(path="/pixel.png", data=PNG, authority=Authority.system())
    print("write:", r.success, [e.message for e in r.errors])
    for line in ["cat /pixel.png", "cat /pixel.png | wc -c", "head -c 8 /pixel.png"]:
        run = await fs.cli(line, authority=ADA)
        reply = to_call_tool_result(run, revision="2025-11-25")
        print(repr(line), "->", reply.is_error, repr(reply.content[0].text[:200]), [e.kind for e in run.errors])
    await fs.close()


asyncio.run(main())
