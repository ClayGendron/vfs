"""Meter a refresh (and optionally a rebuild) through the latency proxy, before and after PR 137.

uv run --no-sync python refresh_probe.py build   <direct-url> <dim> <nfiles>
uv run --no-sync python refresh_probe.py refresh <direct-url> <proxy-url> <stats-port> <dim> <nnew> <tag>
uv run --no-sync python refresh_probe.py rebuild <proxy-url> <stats-port> <dim>
"""

from __future__ import annotations

import asyncio
import json
import socket
import sys
import time

from sqlalchemy import event
from sqlalchemy.engine import Engine

from vfs import Authority, Entry, Path
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.postgres import PostgresStorage

SYS = Authority.system()
M = {"n": 0, "max_bytes": 0, "max_sql": "", "max_rows": 0, "total_bytes": 0}


def _size(obj: object) -> int:
    if isinstance(obj, (bytes, bytearray, memoryview, str)):
        return len(obj)
    if isinstance(obj, dict):
        return sum(_size(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return sum(_size(v) for v in obj)
    return 8


@event.listens_for(Engine, "before_cursor_execute")
def _count(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001, ARG001
    M["n"] += 1
    size = _size(parameters) + len(statement)
    M["total_bytes"] += size
    if size > M["max_bytes"]:
        M["max_bytes"] = size
        M["max_sql"] = statement[:90].replace("\n", " ")
        M["max_rows"] = len(parameters) if executemany and isinstance(parameters, (list, tuple)) else 1


def body(i: int) -> str:
    words = " ".join(f"widget_{(i * 131 + k) % 997} handler{k % 13} Value{i % 50}" for k in range(120))
    return f"/* file {i} */\nstruct widget_{i} {{ int x; }};\n{words}\nreturn 0;\n"


def stats(port: int, reset: bool) -> dict:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(b"reset\n" if reset else b"get\n")
        return json.loads(sock.makefile().readline())


def storage(url: str, dim: int) -> PostgresStorage:
    return PostgresStorage(url=url, embedder=HashEmbeddingProvider(dimension=dim), posture="none")


async def build(url: str, dim: int, n: int) -> None:
    st = storage(url, dim)
    r = await st.first_touch()
    assert r.success, r.errors
    for i in range(0, n, 2000):
        ents = [Entry(path=Path(f"/c/d{j // 100}/f{j}.c"), content=body(j)) for j in range(i, min(n, i + 2000))]
        r = await st.write(entries=ents, parents=True, authority=SYS)
        assert r.success, r.errors[:3]
    t = time.perf_counter()
    r = await st.rebuild()
    assert r.success, r.errors[:3]
    print(f"built {n} files, rebuild {time.perf_counter() - t:.1f}s statements={M['n']}")
    await st.close()


async def refresh(direct: str, proxy: str, port: int, dim: int, nnew: int, tag: str) -> None:
    st = storage(direct, dim)
    ents = [Entry(path=Path(f"/new/{tag}/f{j}.c"), content=body(100_000 + j)) for j in range(nnew)]
    r = await st.write(entries=ents, parents=True, authority=SYS)
    assert r.success, r.errors[:3]
    await st.close()
    sp = storage(proxy, dim)
    await sp.stat(path=Path("/c"), authority=SYS)  # warm the pool and first touch outside the meter
    stats(port, True)
    M.update(n=0, max_bytes=0, max_sql="", max_rows=0, total_bytes=0)
    t = time.perf_counter()
    r = await sp.refresh()
    took = time.perf_counter() - t
    s = stats(port, False)
    assert r.success, r.errors[:3]
    print(json.dumps({"op": "refresh", "files": nnew, "dim": dim, "seconds": round(took, 2), "statements": M["n"],
                      "round_trips": s["round_trips"], "c2s_bytes": s["c2s_bytes"], "s2c_bytes": s["s2c_bytes"],
                      "largest_execute_bytes": M["max_bytes"], "largest_rows": M["max_rows"], "largest_sql": M["max_sql"]}))
    await sp.close()


async def rebuild(proxy: str, port: int, dim: int) -> None:
    sp = storage(proxy, dim)
    await sp.stat(path=Path("/c"), authority=SYS)
    stats(port, True)
    M.update(n=0, max_bytes=0, max_sql="", max_rows=0, total_bytes=0)
    t = time.perf_counter()
    r = await sp.rebuild()
    took = time.perf_counter() - t
    s = stats(port, False)
    assert r.success, r.errors[:3]
    print(json.dumps({"op": "rebuild", "dim": dim, "seconds": round(took, 2), "statements": M["n"],
                      "round_trips": s["round_trips"], "c2s_bytes": s["c2s_bytes"], "s2c_bytes": s["s2c_bytes"],
                      "largest_execute_bytes": M["max_bytes"], "largest_rows": M["max_rows"], "largest_sql": M["max_sql"]}))
    await sp.close()


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "build":
        asyncio.run(build(sys.argv[2], int(sys.argv[3]), int(sys.argv[4])))
    elif cmd == "refresh":
        a = sys.argv
        asyncio.run(refresh(a[2], a[3], int(a[4]), int(a[5]), int(a[6]), a[7]))
    else:
        asyncio.run(rebuild(sys.argv[2], int(sys.argv[3]), int(sys.argv[4])))
