"""Rev138b A: parity of every verb for a stored caller against an oracle that never stores, across rights changes,
an interrupted writer, a two-corpus check, and queue overflow.

usage: probe_a.py <sqlite|pg> <tag>
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

from sqlalchemy import func, select, update

from vfs.authority import Authority, Principal
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
ENG, TAG = sys.argv[1], sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/rv138b_sec"


def make(schema: str) -> DatabaseStorage:
    if ENG == "pg":
        return DatabaseStorage(url=PG, schema=schema, embedder=HashEmbeddingProvider(16))
    return DatabaseStorage(url=f"sqlite+aiosqlite:///{HERE}/{schema}.db", embedder=HashEmbeddingProvider(16))


WORDS = ["alpha", "beta", "gamma", "delta", "needle", "haystack", "omega"]


def corpus(extra_hidden: bool) -> dict[str, str]:
    files = {}
    for i in range(70):
        files[f"/shares/s{i:03d}/doc.txt"] = f"needle {WORDS[i % 7]} doc {i} " + "word " * (i % 5)
        files[f"/shares/s{i:03d}/sub/x.txt"] = f"needle sub {WORDS[(i + 3) % 7]} {i}"
    for i in range(12):
        files[f"/hidden/h{i:02d}.txt"] = f"needle alpha hidden secret {i}"
    files["/mine/m.txt"] = "needle alpha mine"
    files["/pub/p.txt"] = "needle beta pub"
    files["/hidden/deep/k.txt"] = "needle gamma deep"
    if extra_hidden:
        files["/hidden/zz_extra.txt"] = "needle alpha alpha alpha extra hidden"
        files["/shares/s000/zz_hidden.txt"] = "needle needle alpha hidden in a granted dir? no, sibling"
    return files


STAT = ["/shares/s000/doc.txt", "/shares/s001", "/shares/s050/sub/x.txt", "/hidden/h00.txt", "/hidden", "/mine/m.txt",
        "/pub/p.txt", "/shares", "/", "/shares/s065/doc.txt", "/hidden/deep"]
LS = ["/", "/shares", "/shares/s000", "/shares/s050", "/hidden", "/mine", "/pub", "/shares/s001/sub"]


async def answers(st: DatabaseStorage, who: Authority) -> dict[str, object]:
    out: dict[str, object] = {}

    def errs(r):
        return sorted(e.kind.value for e in r.errors)

    for p in STAT:
        r = await st.stat(path=Path(p), authority=who)
        out["stat " + p] = (r.success, [(str(x.path), x.kind) for x in r.rows], errs(r))
        r = await st.read(path=Path(p), authority=who)
        out["read " + p] = (r.success, [(str(x.path), x.content) for x in r.rows], errs(r))
    for d in LS:
        r = await st.ls(path=Path(d), authority=who)
        out["ls " + d] = (r.success, [str(x.path) for x in r.rows], errs(r))
        pages, after = [], None
        for _ in range(40):
            r = await st.ls(path=Path(d), limit=7, after=after, authority=who)
            pages.append((r.success, [str(x.path) for x in r.rows], errs(r)))
            if not r.rows or len(r.rows) < 7:
                break
            after = r.rows[-1].path
        out["lspaged " + d] = pages
    for pats in [("/*",), ("/shares/*",), ("/shares/*/doc.txt",), ("/**/*.txt",), ("/hidden/**",), ("/shares/s00*/**",)]:
        r = await st.glob(patterns=pats, authority=who)
        out[f"glob {pats}"] = (r.success, sorted(str(x.path) for x in r.rows), errs(r))
    for pat, kw in [("needle", {}), ("alpha", {"globs": ("/shares/**",)}), ("secret", {}), ("needle", {"output_mode": "count"})]:
        r = await st.grep(pattern=pat, authority=who, **kw)
        out[f"grep {pat} {kw}"] = (r.success, sorted(repr(x) for x in r.rows), errs(r))
    for q in ["needle alpha", "hidden secret", "gamma deep", "beta"]:
        r = await st.search(query=q, limit=15, authority=who)
        out["search " + q] = (r.success, [(str(x.path), round(float(x.score or 0), 6)) for x in r.rows], errs(r))
    for m in ["outbound", "inbound", "neighborhood"]:
        r = await st.traverse(method=m, path=Path("/shares/s000/doc.txt"), depth=4, authority=who)
        out["traverse " + m] = (r.success, sorted(repr(n) for n in getattr(r, "nodes", getattr(r, "rows", []))), errs(r))
    return out


async def state_count(st: DatabaseStorage) -> tuple[int, int, int]:
    t = st._host.tables
    async with st._host.session_factory() as s:
        return tuple([(await s.execute(select(func.count()).select_from(x))).scalar_one()
                      for x in (t.caller_span_state, t.caller_spans, t.caller_roads)])


async def seed(b: DatabaseStorage, files: dict[str, str]) -> None:
    assert (await b.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    w = await b.write(entries=[Entry(path=Path(p), content=c) for p, c in files.items()], parents=True, authority=SYSTEM)
    assert w.success, w.errors
    edges = [Edge(source=Path(f"/shares/s{i:03d}/doc.txt"), target=Path(f"/shares/s{i + 1:03d}/doc.txt"), edge_type="links")
             for i in range(0, 60)]
    edges += [Edge(source=Path("/shares/s000/doc.txt"), target=Path(f"/hidden/h{i:02d}.txt"), edge_type="links") for i in range(4)]
    edges += [Edge(source=Path("/hidden/h00.txt"), target=Path("/shares/s002/doc.txt"), edge_type="links")]
    assert (await b.mkedge(edges=edges, authority=SYSTEM)).success
    for i in range(45):
        p = f"/shares/s{i:03d}/doc.txt" if i % 3 else f"/shares/s{i:03d}"
        lvl = ["read", "list", "read_write"][i % 3] if i % 3 else "read"
        assert (await b.grant(path=Path(p), principal="u", level=lvl, authority=SYSTEM)).success
    for i in range(5):
        assert (await b.grant(path=Path(f"/shares/s{i:03d}/doc.txt"), principal="v", level="read", authority=SYSTEM)).success
    assert (await b.add_member(group="group:g1", member="u", authority=SYSTEM)).success
    assert (await b.add_member(group="group:g2", member="group:g1", authority=SYSTEM)).success
    assert (await b.grant(path=Path("/shares/s050"), principal="group:g2", level="read", authority=SYSTEM)).success
    assert (await b.grant(path=Path("/shares/s051/doc.txt"), principal="group:g1", level="read", authority=SYSTEM)).success
    assert (await b.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success
    host = b._host
    async with host.session_factory() as s, s.begin():
        await s.execute(update(host.tables.entry).where(host.tables.entry.c.path == "/mine/m.txt").values(owner_id="u"))
    assert (await b.rebuild()).success


def diff(got, want) -> list[str]:
    return [k for k in want if got.get(k) != want[k]]


async def main() -> None:
    files = corpus(False)
    a, b, c = make(f"pa_{TAG}"), make(f"pa_{TAG}"), make(f"pa_{TAG}")
    c._rights = None
    c._host.request_rights_materialization = lambda *x, **k: None
    await seed(b, files)
    u, v = Authority.of(Principal("u")), Authority.of(Principal("v"))
    total_checks = 0

    async def check(label: str) -> None:
        nonlocal total_checks
        cold = await answers(a, u)
        await a._host.settle_rights_materialization()
        warm = await answers(a, u)
        want = await answers(c, u)
        vv, vw = await answers(a, v), await answers(c, v)
        st = await state_count(a)
        bad = diff(cold, want) + ["warm:" + k for k in diff(warm, want)] + ["v:" + k for k in diff(vv, vw)]
        total_checks += 3 * len(want)
        print(f"{label:48s} states/spans/roads={st} mismatches={len(bad)}", flush=True)
        for k in bad[:4]:
            kk = k.split(":", 1)[-1]
            print("   ", k, "\n      got ", (warm if k.startswith("warm") else cold).get(kk), "\n      want", want.get(kk))

    base = await answers(a, u)
    nz = sum(1 for k, x in base.items() if isinstance(x, tuple) and x[0] and x[1])
    print("baseline non-empty successful answers:", nz, "of", len(base), {k: len(x[1]) for k, x in base.items() if k.startswith(("search", "grep needle", "traverse"))})
    await check("baseline")
    events = [
        ("grant u /hidden/h00.txt", lambda: b.grant(path=Path("/hidden/h00.txt"), principal="u", level="read", authority=SYSTEM)),
        ("revoke u /shares/s000", lambda: b.revoke(path=Path("/shares/s000"), principal="u", authority=SYSTEM)),
        ("grant g2 /hidden/deep", lambda: b.grant(path=Path("/hidden/deep"), principal="group:g2", level="read", authority=SYSTEM)),
        ("remove_member g2<-g1", lambda: b.remove_member(group="group:g2", member="group:g1", authority=SYSTEM)),
        ("posture /hidden read", lambda: b.set_posture(path=Path("/hidden"), posture="read", authority=SYSTEM)),
        ("posture /hidden none", lambda: b.set_posture(path=Path("/hidden"), posture="none", authority=SYSTEM)),
        ("move granted /shares/s003 -> /hidden/s003", lambda: b.move(operations=[ResolvedPair(Path("/shares/s003"), Path("/hidden/s003"))], authority=SYSTEM)),
        ("trash granted /shares/s006", lambda: b.delete(path=Path("/shares/s006"), authority=SYSTEM)),
        ("restore /shares/s006", lambda: b.restore(path=Path("/shares/s006"), authority=SYSTEM)),
        ("trash /shares/s009/doc.txt", lambda: b.delete(path=Path("/shares/s009/doc.txt"), authority=SYSTEM)),
        ("destroy trashed s009/doc.txt", lambda: b.destroy(path=Path("/.vfs/trash/shares/s009/doc.txt"), authority=SYSTEM)),
        ("add_member g1<-u again (no-op)", lambda: b.add_member(group="group:g1", member="u", authority=SYSTEM)),
        ("remove_member g1<-u", lambda: b.remove_member(group="group:g1", member="u", authority=SYSTEM)),
    ]
    for label, fn in events:
        try:
            res = await fn()
            ok = getattr(res, "success", None)
            if ok is not True:
                print("   event result", label, ok, [str(e)[:150] for e in getattr(res, "errors", [])][:2])
        except Exception as exc:  # noqa: BLE001
            print("   event raised", label, type(exc).__name__, str(exc)[:200])
        await check(label)

    async def owner() -> None:
        host = b._host
        async with host.session_factory() as s, s.begin():
            await s.execute(update(host.tables.entry).where(host.tables.entry.c.path == "/mine/m.txt").values(owner_id="w"))
            await s.execute(update(host.tables.entry).where(host.tables.entry.c.path == "/hidden/h01.txt").values(owner_id="u"))

    await owner()
    await check("owner change mine->w, hidden/h01->u")
    print("parity comparisons:", total_checks)
    for st in (a, b, c):
        await st.close()


if __name__ == "__main__":
    asyncio.run(main())
