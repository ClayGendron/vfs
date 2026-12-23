"""Remote-Postgres driver: build a small corpus, then meter each verb through a latency proxy.

Run from inside a checkout:  uv run --no-sync python drive.py build <direct-url>
                             uv run --no-sync python drive.py measure <proxy-url> <stats-port> <out.jsonl> [verbs]
"""

from __future__ import annotations

import asyncio
import json
import random
import socket
import sys
import time

from sqlalchemy import event
from sqlalchemy.engine import Engine

from vfs import Authority, Edge, EditOperation, Entry, Path, Principal
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.postgres import PostgresStorage

TEAMS, DIRS, FILES = 20, 10, 10
USERS = 50
SQL = {"n": 0}


@event.listens_for(Engine, "before_cursor_execute")
def _count(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001, ARG001
    SQL["n"] += 1


def body(t: int, d: int, f: int) -> str:
    words = " ".join(f"widget_{(t * 131 + d * 17 + f * 7 + k) % 97} handler_{k % 13}" for k in range(40))
    return f"/* team {t} dir {d} file {f} */\nstruct widget_{t}_{d}_{f} {{ int x; }};\n{words}\nreturn 0;\n"


def storage(url: str) -> PostgresStorage:
    return PostgresStorage(url=url, embedder=HashEmbeddingProvider(dimension=64), posture="none")


SYS = Authority.system()
C50 = Authority.of(Principal("c50"))
C1000 = Authority.of(Principal("c1000"))
CALLERS = {"system": SYS, "c50": C50, "c1000": C1000}


async def build(url: str) -> None:
    st = storage(url)
    r = await st.first_touch()
    assert r.success, r.errors
    ents = [
        Entry(path=Path(f"/teams/t{t:02d}/d{d:02d}/f{f:02d}.c"), content=body(t, d, f))
        for t in range(TEAMS)
        for d in range(DIRS)
        for f in range(FILES)
    ]
    ents += [Entry(path=Path(f"/users/u{u:04d}/n{k}.txt"), content=body(u, 0, k)) for u in range(USERS) for k in range(10)]
    ents += [Entry(path=Path(f"/users/{c}/h{k}.txt"), content=body(1, 1, k)) for c in ("c50", "c1000") for k in range(10)]
    for i in range(0, len(ents), 2000):
        r = await st.write(entries=ents[i : i + 2000], parents=True, authority=SYS)
        assert r.success, r.errors[:3]
    rng = random.Random(7)
    dirs = [f"/teams/t{t:02d}/d{d:02d}" for t in range(TEAMS) for d in range(DIRS)]
    rest = dirs[1:]
    rng.shuffle(rest)
    for c, ndirs, nfiles in (("c50", 49, 0), ("c1000", 150, 849)):
        await st.grant(path=Path(f"/users/{c}"), principal=c, level="read_write", authority=SYS)
        chosen = [dirs[0], *rest[: ndirs - 1]]
        for dp in chosen:
            r = await st.grant(path=Path(dp), principal=c, level="read", authority=SYS)
            assert r.success, r.errors
        others = [d for d in rest[ndirs - 1 :]]
        files = [f"{d}/f{f:02d}.c" for d in others for f in range(FILES)]
        rng.shuffle(files)
        for fp in files[:nfiles]:
            r = await st.grant(path=Path(fp), principal=c, level="read", authority=SYS)
            assert r.success, r.errors
    r = await st.add_member(group="group:eng", member="c50", authority=SYS)
    assert r.success, r.errors
    edges = []
    for t in range(TEAMS):
        for d in range(DIRS):
            for f in range(FILES - 1):
                edges.append(Edge(source=Path(f"/teams/t{t:02d}/d{d:02d}/f{f:02d}.c"), target=Path(f"/teams/t{t:02d}/d{d:02d}/f{f + 1:02d}.c"), edge_type="imports"))
            edges.append(Edge(source=Path(f"/teams/t{t:02d}/d{d:02d}/f00.c"), target=Path(f"/teams/t{(t + 1) % TEAMS:02d}/d{(d + 3) % DIRS:02d}/f00.c"), edge_type="references"))
    for i in range(0, len(edges), 1000):
        r = await st.mkedge(edges=edges[i : i + 1000], authority=SYS)
        assert r.success, r.errors[:3]
    r = await st.rebuild()
    assert r.success, r.errors[:3]
    await st.close()
    print("built", len(ents), "files", len(edges), "edges")


def stats(port: int, reset: bool = True) -> dict:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(b"reset\n" if reset else b"get\n")
        return json.loads(sock.makefile().readline())


COUNTER = {"w": 0}


def verbs(caller: str):
    a = CALLERS[caller]
    home = "/users/c1000" if caller == "system" else f"/users/{caller}"

    def nxt() -> int:
        COUNTER["w"] += 1
        return COUNTER["w"]

    def edit_ops():
        n = nxt()
        return [EditOperation(old="int x;", new=f"int x{n};")] if n % 2 else [EditOperation(old=f"int x{n - 1};", new="int x;")]

    def batch(size: int):
        n = nxt()
        return [Entry(path=Path(f"{home}/b{n}/d{i // 500}/e{i}.txt"), content=f"batch {n} entry {i} widget_{i % 97}") for i in range(size)]

    return {
        "stat": lambda st: st.stat(path=Path("/teams/t00/d00/f01.c"), authority=a),
        "read": lambda st: st.read(path=Path("/teams/t00/d00/f02.c"), authority=a),
        "ls": lambda st: st.ls(path=Path("/teams/t00"), authority=a),
        "tree": lambda st: st.tree(path=Path("/teams"), limit=200, authority=a),
        "glob": lambda st: st.glob(patterns=("/teams/**/*.c",), limit=100, authority=a),
        "grep": lambda st: st.grep(pattern="widget_7 ", fixed_strings=True, max_count=50, authority=a),
        "search": lambda st: st.search(query="widget handler struct", limit=10, authority=a),
        "traverse": lambda st: st.traverse(method="outbound", path=Path("/teams/t00/d00/f00.c"), depth=6, limit=200, authority=a),
        "write1": lambda st: st.write(entries=[Entry(path=Path(f"{home}/w{nxt()}.txt"), content="hello widget")], authority=a),
        "edit": lambda st: st.edit(path=Path(f"{home}/h0.txt"), edits=edit_ops(), authority=a),
        "batch1k": lambda st: st.write(entries=batch(1000), parents=True, authority=a),
        "batch10k": lambda st: st.write(entries=batch(10000), parents=True, authority=a),
        "grant": lambda st: st.grant(path=Path("/teams/t19/d09"), principal="c50", level="read", authority=SYS),
        "revoke": lambda st: st.revoke(path=Path("/teams/t19/d09"), principal="c50", authority=SYS),
        "add_member": lambda st: st.add_member(group="group:g1", member="c1000", authority=SYS),
        "remove_member": lambda st: st.remove_member(group="group:g1", member="c1000", authority=SYS),
        "refresh": lambda st: st.refresh(),
    }


READS = ["stat", "read", "ls", "tree", "glob", "grep", "search", "traverse"]
WRITES = ["write1", "edit", "batch1k"]
ADMIN = ["grant", "revoke", "add_member", "remove_member", "refresh"]


def ok(res) -> bool:  # noqa: ANN001
    return bool(getattr(res, "success", True))


async def settle(st) -> None:  # noqa: ANN001
    host = st._host
    fn = getattr(host, "settle_rights_materialization", None)
    if fn is not None:
        await fn()


async def one(st, fn, port):  # noqa: ANN001
    SQL["n"] = 0
    stats(port)
    t0 = time.perf_counter()
    res = await fn(st)
    el = (time.perf_counter() - t0) * 1000
    call = stats(port)
    sqln = SQL["n"]
    SQL["n"] = 0
    await settle(st)
    bg = stats(port)
    errs = [str(e)[:160] for e in getattr(res, "errors", [])][:2]
    return {"ok": ok(res), "ms": round(el, 1), "rt": call["round_trips"], "c2s": call["c2s_bytes"], "s2c": call["s2c_bytes"],
            "conns": call["connections"], "sql": sqln, "bg_rt": bg["round_trips"], "bg_c2s": bg["c2s_bytes"], "bg_sql": SQL["n"], "errs": errs}


async def measure(url: str, port: int, out: str, which: list[str], callers: list[str]) -> None:
    with open(out, "a") as fh:
        for caller in callers:
            vs = verbs(caller)
            for v in which:
                if v not in vs:
                    continue
                if v in ADMIN and caller != "system":
                    continue
                st = storage(url)
                try:
                    cold = await one(st, vs[v], port)
                    w1 = await one(st, vs[v], port)
                    w2 = await one(st, vs[v], port)
                finally:
                    await st.close()
                stats(port)
                rec = {"verb": v, "caller": caller, "cold": cold, "warm1": w1, "warm": w2}
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                print(f"{v:14} {caller:7} cold rt={cold['rt']:4} sql={cold['sql']:3} ms={cold['ms']:8.1f} bg_rt={cold['bg_rt']:4} | "
                      f"warm rt={w2['rt']:4} sql={w2['sql']:3} ms={w2['ms']:8.1f} c2s={w2['c2s']:8} s2c={w2['s2c']:8} bg_rt={w2['bg_rt']} ok={w2['ok']} {w2['errs']}", flush=True)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "build":
        asyncio.run(build(sys.argv[2]))
    else:
        which = sys.argv[5].split(",") if len(sys.argv) > 5 else READS + WRITES + ADMIN
        callers = sys.argv[6].split(",") if len(sys.argv) > 6 else list(CALLERS)
        asyncio.run(measure(sys.argv[2], int(sys.argv[3]), sys.argv[4], which, callers))
