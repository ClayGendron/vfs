"""What a search with no path answers once the manuals hold vectors; with --rebuild the files hold theirs too."""
import asyncio, os, sys
sys.path.insert(0, os.getcwd())
from vfs import AsyncVirtualFileSystem, Authority, Principal
SYSTEM = Authority.system(); ANN = Authority.of(Principal("ann"))
NO_TOOLS = ("/bin/**", "/mcp/**")
def show(label, r):
    rows = [(str(h.path), h.score) for h in r.rows]
    errs = [(str(e.kind), e.message[:80]) for e in r.errors]
    legs = r.legs or {}
    brief = {k: (v.get("hits") if isinstance(v, dict) else v) for k, v in legs.items() if k in ("lexical", "vector")}
    print(f"{label}: n={len(rows)} rows={rows} errors={errs} legs={brief or list(legs)}")
async def main():
    fs = AsyncVirtualFileSystem()
    await fs.mkdir("/docs", parents=True, authority=SYSTEM)
    topics = ["sailing", "cooking", "gardening", "astronomy", "cycling", "painting", "chess", "pottery", "hiking", "music", "weaving", "birds"]
    for i, t in enumerate(topics):
        await fs.write(path=f"/docs/{t}.md", content=f"notes about {t} and the weekend plans for it\n", authority=SYSTEM)
    await fs.write(path="/docs/ledger.md", content="how to reconcile the quarterly ledger\n", authority=SYSTEM)
    if "--rebuild" in sys.argv:  # give the files their vectors too
        r = await fs.mounts()[0].storage.rebuild()
        print("rebuild", r.success, [str(e.kind) for e in r.errors])
    await fs.search("warm up", paths=["/bin"], authority=ANN)  # let the manuals' vectors be made
    await asyncio.sleep(0.5)
    for q in ("ledger", "zzzqqq"):
        show(f"{q!r} files only", await fs.search(q, globs_not=NO_TOOLS, authority=ANN))
        show(f"{q!r} no path   ", await fs.search(q, authority=ANN))
        show(f"{q!r} /docs     ", await fs.search(q, paths=["/docs"], authority=ANN))
    await fs.close()
asyncio.run(main())
