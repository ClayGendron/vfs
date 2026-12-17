"""Ancestor-prefix predicate probe: star graph from a granted seed to tricky sibling names; print what each caller sees.

usage: uv run --no-sync python prefix.py sqlite|pg OUT.json
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(__file__))
import fuzz  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402
from vfs.models import Edge, Entry  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.storage.backends.memory import InMemoryStorage  # noqa: E402

SYS = Authority.system()
NAMES = ["a", "a-b", "ab", "a.b", "a0", "a b", "a_b", "aa", "a%", "a~", "é", "aé", "b", "a-", "a+", "A"]


async def main():
    engine, out = sys.argv[1], sys.argv[2]
    rng = random.Random(7)
    files = ["/seed.md"]
    for n in NAMES:
        files += [f"/{n}/f.md", f"/{n}/sub/g.md", f"/{n}.md", f"/x/{n}/h.md"]
    nodes = sorted(set(files)) + sorted({str(p) for f in files for p in [f.rsplit("/", 1)[0]] if p})
    nodes = [n for n in dict.fromkeys(nodes) if n]
    schema = None
    if engine == "pg":
        storage, schema = await fuzz.pg_storage()
    else:
        storage = InMemoryStorage()
    results = {}
    try:
        await fuzz.must(storage.write(entries=[Entry(path=Path(f), content="x") for f in files], parents=True, authority=SYS), "w")
        targets = [n for n in nodes if n != "/seed.md"]
        await fuzz.must(storage.mkedge(edges=[Edge(source=Path("/seed.md"), target=Path(t), edge_type="e") for t in targets], authority=SYS), "e")
        await fuzz.must(storage.set_posture(path=Path("/"), posture="none", authority=SYS), "p")
        grants = {}
        for who in range(12):
            k = rng.choice([3, 9, 12, 20, 40])
            chosen = rng.sample([f"/{n}" for n in NAMES] + [f"/x/{n}" for n in NAMES] + [f"/{n}.md" for n in NAMES], min(k, 48))
            grants[f"u{who}"] = chosen
            await fuzz.must(storage.grant(path=Path("/seed.md"), principal=f"u{who}", level="read", authority=SYS), "g")
            for p in chosen:
                await fuzz.must(storage.grant(path=Path(p), principal=f"u{who}", level=rng.choice(["list", "read"]), authority=SYS), "g")
        settle = getattr(storage._host, "settle_rights_materialization", None)
        for who in grants:
            await storage.stat(path=Path("/seed.md"), authority=Authority.of(Principal(who)))
        if settle:
            await settle()
        for who in grants:
            a = Authority.of(Principal(who))
            for method in ("outbound", "neighborhood"):
                for depth in (1, 2):
                    r = await storage.traverse(method=method, path=Path("/seed.md"), depth=depth, limit=None, authority=a)
                    results[f"{who}/{method}/{depth}"] = fuzz.summarize(r)
            # oracle: stat each target
            seen = []
            for t in targets:
                st = await storage.stat(path=Path(t), authority=a)
                if st.success and st.rows:
                    seen.append(t)
            results[f"{who}/stat"] = sorted(seen)
    finally:
        await storage.close()
        if schema:
            await fuzz.drop_schema(schema)
    json.dump(results, open(out, "w"), sort_keys=True)
    # self-check: depth-1 outbound node set (minus seed) must equal stat-visible set
    bad = 0
    for who in grants:
        got = sorted(n[0] for n in results[f"{who}/outbound/1"]["nodes"] if n[0] != "/seed.md")
        if got != results[f"{who}/stat"]:
            bad += 1
            print("MISMATCH", who, "traverse-only", sorted(set(got) - set(results[f"{who}/stat"])), "stat-only", sorted(set(results[f"{who}/stat"]) - set(got)))
    print("callers", len(grants), "traverse-vs-stat mismatches", bad)


asyncio.run(main())
