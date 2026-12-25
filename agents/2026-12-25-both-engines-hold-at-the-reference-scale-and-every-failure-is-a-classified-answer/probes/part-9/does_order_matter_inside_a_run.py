"""Whether the pairs of one run answer the same in any order, which is what one set of statements for a run needs.

    timeout 580 uv run python does_order_matter_inside_a_run.py

A batch of pairs over a small tree, a quarter of them wild and the rest chained so that most land, is cut into runs, and each run is shuffled within itself. Today's code answers
the batch and the shuffled batch on two equal stores. The answers (as a multiset) and the stored rows must be equal. The
rule under test cuts where a pair's source meets an earlier destination of the run, or its destination meets an earlier
source or destination: two paths meet when one equals, holds or lies beneath the other. The two controls shuffle with a
looser rule, and must show differences, or the probe could not see one.
"""

from __future__ import annotations

import asyncio
import random
from collections import Counter

from sqlalchemy import select

from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.protocol import ResolvedPair

SYSTEM, ANN = Authority.system(), Authority.of(Principal("ann"))
FILES = ["/a/f", "/a/g", "/a/b/f", "/a/b/g", "/c/f", "/c/d/f", "/e/f", "/e/g", "/h"]
SOURCES = [*FILES, "/a", "/a/b", "/c", "/c/d", "/e", "/no", "/a/no/x"]
DESTS = [*SOURCES, "/n1", "/n2", "/n3", "/a/n", "/c/n", "/e/n", "/n1/f", "/n1/x", "/n2/f", "/a/b/n", "/c/d/n", "/"]
BATCHES = 240


def meet(a, b):
    return a == b or a.startswith(b.rstrip("/") + "/") or b.startswith(a.rstrip("/") + "/")


def the_rule(run, pair):
    return any(meet(pair.src, p.dest) or meet(pair.dest, p.src) or meet(pair.dest, p.dest) for p in run if "/" not in (p.src, p.dest))


def no_source_look(run, pair):
    return any(meet(pair.dest, p.src) or meet(pair.dest, p.dest) for p in run)


def equal_only(run, pair):
    return any(pair.src == p.dest or pair.dest in (p.src, p.dest) for p in run)


def cut(pairs, meets):
    runs = [[]]
    for pair in pairs:
        if "/" not in (pair.src, pair.dest) and meets(runs[-1], pair):
            runs.append([])
        runs[-1].append(pair)
    return runs


def batch(rng):
    pairs = []
    for _ in range(rng.randint(3, 6)):
        dest = rng.choice(DESTS if rng.random() < 0.6 else DESTS[-12:-1])
        pairs.append(ResolvedPair(src=Path(rng.choice(SOURCES if rng.random() < 0.5 else FILES)), dest=Path(dest)))
    return pairs


def lawful(rng, op, replace):
    """A chained batch most of whose pairs land: each is chosen on the tree the pairs before it leave."""
    tree = {f: "file" for f in FILES} | dict.fromkeys(["/a", "/a/b", "/c", "/c/d", "/e"], "directory")
    pairs, moved, names = [], [], iter("pqrstuvwxyz")
    for _ in range(rng.randint(4, 8)):
        sources = [p for p in tree if op == "copy" or not any(meet(p, m) for m in moved)]
        if not sources:
            break
        src = rng.choice(sorted(sources))
        holders = ["", *(p for p, kind in tree.items() if kind == "directory" and not (p + "/").startswith(src + "/"))]
        dest = f"{rng.choice(sorted(holders))}/{next(names)}"
        files = [p for p, kind in tree.items() if kind == "file" and p != src]
        if replace and tree[src] == "file" and files and rng.random() < 0.5:
            dest = rng.choice(sorted(files))
        beneath = {p: kind for p, kind in tree.items() if p == src or p.startswith(src + "/")}
        if op == "move":
            tree = {p: kind for p, kind in tree.items() if p not in beneath}
            moved.append(src)
        tree |= {dest + p[len(src) :]: kind for p, kind in beneath.items()}
        pairs.append(ResolvedPair(src=Path(src), dest=Path(dest)))
    return pairs


async def store():
    s = InMemoryStorage()
    made = [Entry(path=Path(p), content=f"body of {p}") for p in FILES]
    assert (await s.write(entries=made, parents=True, authority=SYSTEM)).success
    assert (await s.mkedge(edges=[Edge(source=Path("/a/f"), target=Path("/c/f"), edge_type="r")], authority=SYSTEM)).success
    assert (await s.set_posture(path=Path("/c/n/f"), posture="none", authority=SYSTEM)).success
    return s


async def image(s):
    t = s._host.tables
    async with s._host.engine.connect() as conn:
        rows = (await conn.execute(select(t.entry))).mappings().all()
        name = {r["entry_id"]: (r["path"], r["deleted_at"] is not None) for r in rows}
        found = [Counter((r["path"], r["kind"], r["version"], r["body_version"], r["content_hash"], r["size_bytes"], r["everyone_level"], r["deleted_at"] is None, name.get(r["parent_id"])) for r in rows)]
        found.append(Counter((r.segment, name.get(r.entry_id)) for r in await conn.execute(select(t.segments))))
        found.append(Counter((name.get(r.source_id), name.get(r.target_id), r.edge_type) for r in await conn.execute(select(t.edges))))
        found.append(Counter((name.get(r.entry_id), r.version_number, r.content_hash) for r in await conn.execute(select(t.versions))))
    return found


def told(answer):
    errors = Counter((str(e.kind), str(e.path), e.message, str((e.data or {}).get("vfs.target")), "dest" in (e.data or {})) for e in answer.errors)
    return errors, Counter((str(r.path), r.status, r.kind, r.version) for r in answer.rows)


async def ask(pairs, op, replace, who, conditions):
    s = await store()
    try:
        vids = {}
        if conditions:
            seen = await s.stat(paths=[Path("/a"), Path("/a/f"), Path("/c/d")], authority=SYSTEM)
            vids = {"if_vids": {Path(str(r.path)): r.vid for r in seen.rows}}
            if replace:
                vids["if_dest_vids"] = {**vids["if_vids"], Path("/n1"): "absent"}
        answer = await getattr(s, op)(operations=pairs, replace=replace, authority=who, **vids)
        return told(answer), await image(s), answer.success
    finally:
        await s.close()


async def main():
    print("| Rule the runs were cut by | batches shuffled | landed whole | refused | answers or rows that differ |\n|---|---|---|---|---|")
    for title, meets in (("the rule", the_rule), ("control: the source is not compared", no_source_look), ("control: equal paths only", equal_only)):
        rng, tally, first = random.Random(9), Counter(), None
        while tally["shuffled"] < (BATCHES if meets is the_rule else BATCHES // 2):
            op, replace, who, conditions = rng.choice(["move", "copy"]), rng.random() < 0.5, rng.choice([SYSTEM, ANN]), rng.random() < 0.2
            pairs = batch(rng) if rng.random() < 0.25 else lawful(rng, op, replace)
            runs = cut(pairs, meets)
            shuffled = [pair for run in runs for pair in rng.sample(run, len(run))]
            if shuffled == pairs:
                continue
            one, two = await ask(pairs, op, replace, who, conditions), await ask(shuffled, op, replace, who, conditions)
            tally["shuffled"] += 1
            tally["landed" if one[2] else "refused"] += 1
            if one != two:
                tally["differ"] += 1
                first = first or (op, replace, who is SYSTEM, conditions, [(str(p.src), str(p.dest)) for p in pairs], [(str(p.src), str(p.dest)) for p in shuffled], one[0], two[0])
        print(f"| {title} | {tally['shuffled']} | {tally['landed']} | {tally['refused']} | {tally['differ']} |", flush=True)
        if meets is the_rule and first:
            print(first)


asyncio.run(main())
