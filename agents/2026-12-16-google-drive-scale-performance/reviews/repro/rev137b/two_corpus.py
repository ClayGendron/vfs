"""Two corpora differing only in hidden files: a partial caller's answers (rows, scores, counts, errors) must match.

usage: two_corpus.py sqlite <dir> | postgres <url_a> <url_b>
"""
import asyncio
import hashlib
import json
import sys

from vfs import Authority, Edge, Entry, Path, Principal
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
WHO = Authority.of(Principal("carol"))
VISIBLE = [Entry(path=Path(f"/team/d{i % 7}/f{i:03d}.md"), content=f"alpha beta note {i}\nzephyr quartz {i % 5}\n") for i in range(120)]
HIDDEN = [Entry(path=Path(f"/secret/h{i:03d}.md"), content=("zephyr " * 40) + f"quartz alpha secret {i}\n") for i in range(60)]
HIDDEN += [Entry(path=Path(f"/secret/d{i % 7}/zz_{i}.md"), content=("zephyr alpha " * 30)) for i in range(20)]


async def build(s, with_hidden):
    entries = VISIBLE + (HIDDEN if with_hidden else [])
    assert (await s.write(entries=entries, parents=True, authority=SYSTEM)).success
    edges = [Edge(source=Path("/team/d0/f000.md"), target=Path(f"/team/d1/f{1 + 7 * k:03d}.md"), edge_type="imports") for k in range(5)]
    if with_hidden:
        edges += [Edge(source=Path("/team/d0/f000.md"), target=Path(f"/secret/h{k:03d}.md"), edge_type="imports") for k in range(5)]
        edges += [Edge(source=Path(f"/secret/h{k:03d}.md"), target=Path(f"/team/d2/f{2 + 7 * k:03d}.md"), edge_type="imports") for k in range(5)]
    assert (await s.mkedge(edges=edges, authority=SYSTEM)).success
    assert (await s.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    for d in range(7):
        assert (await s.grant(path=Path(f"/team/d{d}"), principal="carol", level="read", authority=SYSTEM)).success
    # Hidden files inside granted dirs: revoke them by a deny is not modelled; instead hide via posture on the file.
    r = await s.rebuild()
    assert r.success, r.errors


def digest(out):
    rows = []
    for r in getattr(out, "rows", ()) or ():
        d = {"path": str(getattr(r, "path", ""))}
        for f in ("score", "lines", "size_bytes"):
            v = getattr(r, f, None)
            if v is not None:
                d[f] = round(v, 9) if isinstance(v, float) else str(v)[:200]
        rows.append(d)
    extra = {k: str(getattr(out, k, None))[:200] for k in ("next_after", "total", "count")}
    errs = sorted(str(getattr(e, "kind", e)) + ":" + str(getattr(e, "detail", ""))[:120] for e in (getattr(out, "errors", ()) or ()))
    warns = sorted(str(getattr(e, "kind", e)) for e in (getattr(out, "warnings", ()) or ()))
    nodes = sorted(str(getattr(n, "path", n)) for n in (getattr(out, "nodes", ()) or ()))
    return {"rows": rows, "extra": extra, "errors": errs, "warnings": warns, "nodes": nodes}


async def answers(s):
    calls = {
        "search": lambda: s.search(query="zephyr quartz alpha", limit=10, authority=WHO),
        "search_scoped": lambda: s.search(query="zephyr alpha", limit=50, globs=("/team/**",), authority=WHO),
        "grep": lambda: s.grep(pattern="zephyr", authority=WHO),
        "grep_dir": lambda: s.grep(pattern="alpha", globs=("/team/d0/**",), authority=WHO),
        "glob": lambda: s.glob(patterns=("/team/*/*",), limit=500, authority=WHO),
        "glob_page": lambda: s.glob(patterns=("/team/d0/*",), limit=3, authority=WHO),
        "glob_all": lambda: s.glob(patterns=("/**",), limit=5, authority=WHO),
        "ls": lambda: s.ls(path=Path("/team/d0"), limit=500, authority=WHO),
        "ls_root": lambda: s.ls(path=Path("/"), limit=500, authority=WHO),
        "traverse": lambda: s.traverse(method="outbound", path=Path("/team/d0/f000.md"), depth=2, limit=50, authority=WHO),
        "stat_hidden": lambda: s.stat(path=Path("/secret/h000.md"), authority=WHO),
    }
    out = {}
    for name, call in calls.items():
        out[name] = digest(await call())
    return out


def open_store(kind, where, emb):
    return SQLiteStorage(path=where, embedder=emb, posture="none") if kind == "sqlite" else PostgresStorage(url=where, embedder=emb, posture="none")


async def main():
    kind = sys.argv[1]
    wheres = [f"{sys.argv[2]}/a.sqlite", f"{sys.argv[2]}/b.sqlite"] if kind == "sqlite" else sys.argv[2:4]
    results = []
    for emb_on in (True, False):
        per = []
        for idx, where in enumerate(wheres):
            s = open_store(kind, where, HashEmbeddingProvider(dimension=64) if emb_on else None)
            if emb_on:
                await build(s, with_hidden=idx == 1)
            per.append(await answers(s))
            await s.close()
        results.append(per)
    diffs = 0
    for emb_on, (a, b) in zip((True, False), results):
        for k in a:
            if a[k] != b[k]:
                diffs += 1
                print("DIFF", "hybrid" if emb_on else "lexical", k)
                print("  A", json.dumps(a[k])[:600])
                print("  B", json.dumps(b[k])[:600])
            else:
                print("same", "hybrid" if emb_on else "lexical", k, len(a[k]["rows"]) or len(a[k]["nodes"]), hashlib.sha256(json.dumps(a[k]).encode()).hexdigest()[:8], a[k]["errors"][:1])
    print("DIFFS", diffs)


asyncio.run(main())
