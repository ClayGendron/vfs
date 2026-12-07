"""What a shell line that prints 1,000 lines and refuses one read renders today."""
import asyncio

from vfs.base import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal

async def main() -> None:
    fs = AsyncVirtualFileSystem()
    ada = Authority.of(Principal("ada"))
    r = await fs.cli('for ((i=1;i<=1000;i++)); do echo "line $i"; done; cat /nope', authority=ada)
    text = r.to_str()
    print(type(r).__name__, r.success, r.exit_code, len(r.stdout.splitlines()), len(text))
    print(repr(text[-260:]))

asyncio.run(main())
