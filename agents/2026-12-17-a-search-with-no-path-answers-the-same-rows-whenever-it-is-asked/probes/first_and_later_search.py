import asyncio, os, sys
sys.path.insert(0, os.getcwd())
from vfs import AsyncVirtualFileSystem, Authority, Principal
SYSTEM = Authority.system(); AGENT = Authority.of(Principal("agent"))
async def main():
    fs = AsyncVirtualFileSystem()
    bodies = {"/d/a.md": "refund policy\n30 days\n", "/d/b.md": "refund token\n", "/d/sub/c.md": "token expiry\nrefund\n", "/e/z.md": "refund zeta\n", "/e/y.txt": "nothing here\n"}
    for path, body in bodies.items():
        await fs.write(path=path, content=body, parents=True, authority=SYSTEM)
    await fs.mkedge(source="/d/a.md", target="/d/b.md", edge_type="cites", authority=SYSTEM)
    await fs.mkedge(source="/d/sub/c.md", target="/d/b.md", edge_type="cites", authority=SYSTEM)
    await fs.grant("/", "agent", "read_write", authority=SYSTEM)
    for line in ("search -n 3 policy", "search -n 3 expiry", "search -n 3 policy; search -n 3 policy", "{ search -n 3 policy; search -n 3 expiry; } | traverse meet --files-from=-",
                 "traverse meet /d/a.md /d/sub/c.md", "traverse meet /bin/stat /d/a.md /d/sub/c.md", "search -n 3 refund", "search -n 5 token"):
        r = await fs.cli(line, authority=AGENT)
        print(repr(line), "->", repr(r.stdout), repr(r.stderr), r.exit_code)
    await fs.close()
asyncio.run(main())
