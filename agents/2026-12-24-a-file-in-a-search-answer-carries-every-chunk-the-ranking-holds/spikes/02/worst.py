"""The worst answers by construction: files whose every chunk holds the query's one word."""
import asyncio, sys
import functools; print = functools.partial(print, flush=True)
from common import *
from vfs.embedding import HashEmbeddingProvider
from vfs.results.cut import RENDER_CHARACTER_BUDGET
from vfs.storage.backends.database import DatabaseStorage

TWO_MIB = 2 * 1024 * 1024

def body(seed: int, size: int, width: int) -> str:
    """Paragraphs of about *width* characters, each holding the word, *size* bytes in all."""
    parts, used, i = [], 0, 0
    while True:
        line = f"lantern entry {seed}-{i} " + " ".join(f"w{(seed * 7919 + i * 31 + k) % 997}" for k in range(width // 5))
        para = line[:width - 2] + "\n\n"
        if used + len(para) > size: return "".join(parts)
        parts.append(para); used += len(para); i += 1

async def case(name, files, *, embedder=None, limit=10, query="lantern", url=None):
    db = HERE / "worst.sqlite"
    for f in HERE.glob("worst.sqlite*"): f.unlink()
    storage = DatabaseStorage(url=url or f"sqlite+aiosqlite:///{db}", embedder=embedder)
    done = await storage.write(entries=entries(files), parents=True); assert done.success, done.errors
    built = await storage.rebuild(); assert built.success, built.errors
    from sqlalchemy import text
    async with storage._host.engine.connect() as conn:
        n = (await conn.execute(text("select count(*) from vfs_chunks"))).scalar()
    meter = Meter(storage)
    print(f"\n== {name}: {len(files)} files, {n} chunks, limit {limit}, {'lexical and vector' if embedder else 'lexical'}, membership budget {storage._host.membership_budget}")
    for label, cap in (("cap 3", 3), ("no cap", NO_CAP)):
        with arm(storage, cap):
            await storage.search(query=query, limit=limit)  # warm: the first call reads the store's stamps
            meter.reset()
            answer = await storage.search(query=query, limit=limit)
            m = measured(answer, meter)
            m["per_file"] = m["per_file"][:8]
            print(label, m)
            await_shape = answer.to_str(budget=RENDER_CHARACTER_BUDGET)
            print("   to_str(budget=32768):", len(await_shape), "chars, regions shown", await_shape.count("\n/"), "| last line:", await_shape.splitlines()[-1][:110])
            if not m["mcp_rows"]:
                reply = to_call_tool_result(answer, revision=REVISION)
                print("   THE WHOLE MCP TEXT:", repr(reply.content[0].text[:600]))
    await storage.close()

async def main():
    one = {"/big.md": body(1, TWO_MIB - 100, 2000), **{f"/small{i}.md": f"a lantern in note {i} beside other words\n" for i in range(9)}}
    await case("one 2 MiB file and nine small ones", one)
    await case("five 2 MiB files", {f"/big{s}.md": body(s, TWO_MIB - 100, 2000) for s in range(5)})
    await case("one 2 MiB file, both legs", one, embedder=HashEmbeddingProvider(64))
    await case("five 2 MiB files, both legs, limit 1000", {f"/big{s}.md": body(s, TWO_MIB - 100, 2000) for s in range(5)}, embedder=HashEmbeddingProvider(64), limit=1000)
    # The smallest first file whose block no longer fits the reply's text budget.
    for size in (100_000, 140_000, 200_000):
        await case(f"one file of {size} bytes", {"/mid.md": body(1, size, 2000), "/other.md": "a lantern\n"})
if __name__ == "__main__":
    asyncio.run(main())
