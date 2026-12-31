"""How long the texts of the chunks a search found take to come, from memory and from the disk.

    cold.py SCHEMA ROUNDS     needs the right to empty the machine's file cache
"""
import json, random, statistics, sys, time
import psycopg

PORT = 15418  # the server of the harness beside this directory
schema, rounds = sys.argv[1], int(sys.argv[2]); rng = random.Random(8)
c = psycopg.connect(f"postgresql://vfs:vfs@127.0.0.1:{PORT}/vfs", autocommit=True); c.execute(f"create extension if not exists pg_buffercache; set search_path = {schema}, public"); n = c.execute("select max(chunk) from chunk_text").fetchone()[0]
WAYS = {"one after the other": ("set enable_nestloop = on; set enable_bitmapscan = off", "select t.chunk, t.content from unnest(%b::int[]) c join chunk_text t on t.chunk = c"), "read ahead": ("set enable_bitmapscan = on; set enable_indexscan = off; set enable_seqscan = off; set effective_io_concurrency = 64", "select chunk, content from chunk_text where chunk = any(%b::int[])")}
def cold() -> None:
    c.execute("checkpoint; select pg_buffercache_evict_relation('chunk_text'), pg_buffercache_evict_relation('chunk_text_pkey')")
    with open("/proc/sys/vm/drop_caches", "w") as f: f.write("3")
for way, (how, ask) in WAYS.items():
    c.execute("reset all; " + f"set search_path = {schema}, public; " + how)
    for many in (300, 1000):
        for kind in ("disk", "memory"):
            ms = []
            for _ in range(rounds):
                some = rng.sample(range(1, n + 1), many)
                if kind == "disk": cold()
                else: c.execute(ask, (some,)).fetchall()
                t = time.perf_counter(); got = c.execute(ask, (some,)).fetchall(); ms.append((time.perf_counter() - t) * 1e3); assert len(got) == many
            print(json.dumps({"way": way, "texts": many, "from": kind, "ms": round(statistics.median(ms), 1), "slowest ms": round(max(ms), 1)}), flush=True)
