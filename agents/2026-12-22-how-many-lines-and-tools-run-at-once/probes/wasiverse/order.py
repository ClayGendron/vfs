"""Which of two WebAssembly engines in one process may start first."""
import asyncio, sys; sys.path[:0] = [sys.argv[1]]
import wasiverse
from vfs import AsyncVirtualFileSystem, Authority, Principal
who = Authority.of(Principal("a"))
def wv(when):
    try: print("  wasiverse", when, wasiverse.run("js", ["-e", "console.log(1)"]).stdout)
    except Exception as e: print("  wasiverse", when, "FAILED", type(e).__name__, str(e)[:90])
async def line(fs, when):
    r = await fs.cli("echo hi", authority=who); print("  vfs line", when, r.exit_code, r.stdout.strip(), r.stderr[:90])
async def main():
    fs = AsyncVirtualFileSystem(log=False); print(sys.argv[2], "first")
    if sys.argv[2] == "wasiverse": wv("first"); await line(fs, "second"); wv("third")
    else: await line(fs, "first"); wv("second"); await line(fs, "third"); wv("fourth")
asyncio.run(main())
