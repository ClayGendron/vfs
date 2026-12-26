"""Price one round trip and one connection by the road to the server: docker's published port, its bridge address, a socket."""
import asyncio, sys, time, statistics
import asyncpg
async def main():
    for dsn in sys.argv[1:]:
        c = await asyncpg.connect(dsn); st = await c.prepare("SELECT 1")
        for _ in range(500): await st.fetch()
        t = time.perf_counter()
        for _ in range(5000): await st.fetch()
        rt = (time.perf_counter() - t) / 5000 * 1000
        await c.close()
        took = []
        for _ in range(60):
            t = time.perf_counter(); c = await asyncpg.connect(dsn); took.append((time.perf_counter() - t) * 1000); await c.close()
        print(f"{dsn:<70} round trip {rt:.3f} ms   connect {statistics.median(took):.2f} ms")
asyncio.run(main())
