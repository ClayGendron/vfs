"""Per-search wire round trips and bytes through the latency proxy.  usage: remote.py URL STATSPORT"""
import asyncio, json, socket, sys, time
from vfs.storage.backends.database import DatabaseStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.authority import Authority, Principal

URL, PORT = sys.argv[1], int(sys.argv[2])
CALLERS = {"system": Authority.system(), "bob": Authority.of(Principal("bob")),
           "carol": Authority.of(Principal("carol")), "dave": Authority.of(Principal("dave"))}


def stats(reset=True):
    s = socket.create_connection(("127.0.0.1", PORT))
    s.sendall(b"reset\n" if reset else b"read\n")
    data = b""
    while not data.endswith(b"\n"):
        data += s.recv(65536)
    s.close()
    return json.loads(data)


async def main():
    st = DatabaseStorage(url=URL, embedder=HashEmbeddingProvider(64))
    await st.search(query="warm", authority=CALLERS["system"])
    for c, who in CALLERS.items():
        for q in ["w0000", "lantern quartz"]:
            await st.search(query=q, authority=who)  # warm caches for this caller
            stats()
            t = time.time()
            r = await st.search(query=q, limit=10, authority=who)
            el = time.time() - t
            s = stats()
            print(f"{c:7} {q:15} ok={r.success} rt={s['round_trips']} c2s={s['c2s_bytes']} s2c={s['s2c_bytes']} wall={el:.2f}s", flush=True)
    await st.close()


asyncio.run(main())
