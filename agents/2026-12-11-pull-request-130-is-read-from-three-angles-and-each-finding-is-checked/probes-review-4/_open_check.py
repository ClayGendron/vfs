"""The open-mount refusal of http_app and serve(stdio) on several mount tables; prints one line per case."""
import asyncio, os, sys
sys.path.insert(0, os.getcwd())
from tests.support.tokens import verifier
from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import Authority, Principal
from vfs.mcp import HttpTransport, StdioTransport, http_app, serve
from vfs.storage.backends import DatabaseStorage
SYSTEM = Authority.system()

class NoGrants(InMemoryStorage):
    def capabilities(self):
        return frozenset(c for c in super().capabilities() if c != "grants")

async def build(case, tmp):
    if case == "closed root":
        fs = AsyncVirtualFileSystem(storage=InMemoryStorage()); await fs.set_posture("/", "none", authority=SYSTEM); return fs
    if case == "open root":
        fs = AsyncVirtualFileSystem(storage=InMemoryStorage()); await fs.set_posture("/", "read_write", authority=SYSTEM); return fs
    if case == "nested open prefixes":
        fs = AsyncVirtualFileSystem(storage=InMemoryStorage()); await fs.set_posture("/", "read", authority=SYSTEM)
        m = InMemoryStorage(); await fs.add_mount(m, "/team", authority=SYSTEM)
        await fs.set_posture("/team", "none", authority=SYSTEM); await fs.mkdir("/team/drop", authority=SYSTEM)
        await fs.set_posture("/team/drop", "add", authority=SYSTEM)
        m2 = InMemoryStorage(); await fs.add_mount(m2, "/team/deep", authority=SYSTEM); await fs.set_posture("/team/deep", "contribute", authority=SYSTEM)
        await fs.mkdir("/x", authority=SYSTEM); await fs.set_posture("/x", "read_write", authority=SYSTEM)
        return fs
    if case == "database mounts":
        fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp}/r.db"))
        await fs.set_posture("/", "none", authority=SYSTEM)
        await fs.add_mount(DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp}/m.db"), "/m", authority=SYSTEM)
        await fs.set_posture("/m", "read_write", authority=SYSTEM)
        return fs
    if case == "mount without grants":
        fs = AsyncVirtualFileSystem(storage=InMemoryStorage()); await fs.set_posture("/", "none", authority=SYSTEM)
        try:
            await fs.add_mount(NoGrants(), "/ng", authority=SYSTEM)
        except Exception as exc:
            print("   (add_mount refused:", type(exc).__name__, str(exc)[:80], ")")
        return fs
    if case == "closed kernel":
        fs = AsyncVirtualFileSystem(storage=InMemoryStorage()); await fs.close(); return fs

async def main(tmp):
    os.makedirs(tmp, exist_ok=True)
    for case in ("closed root", "open root", "nested open prefixes", "database mounts", "mount without grants", "closed kernel"):
        for f in os.listdir(tmp): os.remove(os.path.join(tmp, f))
        fs = await build(case, tmp)
        for label, run in (("http_app", lambda: http_app(fs, HttpTransport(token_verifier=verifier()))),
                           ("http_app allow_open", lambda: http_app(fs, HttpTransport(token_verifier=verifier(), allow_open=True)))):
            try:
                await run(); got = "served"
            except Exception as exc:
                got = f"{type(exc).__name__}: {exc}"
            print(f"{case} | {label} | {got}")
        await fs.close()

asyncio.run(main(sys.argv[1]))
