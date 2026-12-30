"""What the same search costs in each engine: time on one core, pages, backend memory, and how much of the right answer it gives.

    what_a_search_costs.py CORPUS ENGINE:SCHEMA,... [callers=whole,folder,one,1000,10000] [k=10,100,1000] [runs=5] [words=...] [parallel=1] [postfilter=1] [limit=1000]

The engine `18` is the ranges shape on Postgres 18, and it is the right answer: its scores are the shipped scorer's over
what the caller may read. A folder is 100 chunks. The caller `folder` reads one run of 1% of them, `one` reads a single
folder, and a number reads that many folders picked at random. `parallel` lets an engine use up to 4 more processes. `postfilter` leaves the newest
VectorChord's prefilter off, as it is unless asked for, and `limit` sets how many rows its index gives before the filter. Every search runs once unmeasured, then `runs` times, and the
middle time is given.
"""
import json, random, statistics, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from engines import opened, query, settle
from common import ASK, Peak, asked, connect, counts, plan, walk
corpus = sys.argv[1]; engines = [x.split(":") for x in sys.argv[2].split(",")]; opt = dict(a.split("=", 1) for a in sys.argv[3:])
KS, RUNS = [int(x) for x in opt.get("k", "10,1000").split(",")], int(opt.get("runs", 5))
QUERIES = {"one rare word": ["fixed"], "one common word": ["common_a"], "a rare and two common": ["fixed", "common_a", "common_b"], "three common words": ["common_a", "common_b", "common_c"], "seven words": ["common_a", "common_b", "common_c", "mid", "scarce", "rare", "fixed"]}
if "words" in opt: QUERIES = {q: w for q, w in QUERIES.items() if q in opt["words"].split(",")}
ours = connect(18, next(s for e, s in engines if e == "18"), work_mem="4MB")
ours.execute((Path(__file__).parent.parent / "07-the-whole-design/rank_words.sql").read_text())
folders = int(ours.execute("select sum(n) / 100 from ranges").fetchone()[0])
def reads(caller: str) -> tuple[str, list[str] | None, list[str] | None]:
    """A caller as a condition on `folder` and as the path ranges of the ranges shape."""
    if caller == "whole": return "", None, None
    if caller in ("folder", "one"):
        a = folders // 2; b = a if caller == "one" else a + folders // 100 - 1
        return f"folder between {a} and {b}", [f"/d{a:07d}"], [f"/d{b + 1:07d}"]
    some = sorted(random.Random(7).sample(range(folders), min(int(caller), folders)))
    return f"folder = any('{{{','.join(map(str, some))}}}')", [f"/d{d:07d}/" for d in some], [f"/d{d:07d}0" for d in some]
for caller in opt.get("callers", "whole").split(","):
    where, lo, hi = reads(caller)
    for name, words in QUERIES.items():
        for k in KS:
            right = [c for c, _, _ in ours.execute(ASK, asked(words, k, lo, hi)).fetchall()[1:]]
            for engine, schema in engines:
                if engine == "18": conn, sql, args = ours, ASK, asked(words, k, lo, hi)
                else: conn, sql, args = opened(engine, schema), query(engine, schema, words, k, where), None; settle(conn, engine, k, "parallel" not in opt, "postfilter" not in opt, int(opt.get("limit", 0)))
                out = {"corpus": corpus, "engine": "ranges" if engine == "18" else engine + (", by folder" if schema.endswith("_by_folder") else ""), "caller": caller, "words": name, "k": k, **({"processes": "up to 5"} if "parallel" in opt else {}), **({"filter": "after the scan"} if "postfilter" in opt else {}), **({"limit": int(opt["limit"])} if "limit" in opt else {})}
                conn.execute("set statement_timeout = '30s'"); ms = []
                try:
                    with Peak(engine if engine != "18" else 18, conn) as peak: got = conn.execute(sql, args).fetchall()
                    for _ in range(RUNS): t = time.perf_counter(); conn.execute(sql, args).fetchall(); ms.append((time.perf_counter() - t) * 1000)
                except Exception as e: print(json.dumps({**out, "stopped": str(e).splitlines()[0][:80]}), flush=True); continue
                ids = [r[0] for r in (got[1:] if engine == "18" else got)]; found = plan(conn, sql, args); p = counts(found)
                used = sorted({n.get("Index Name") or n["Node Type"] for n in walk(found["Plan"])} - {"Limit", "Result", "Sort"})
                print(json.dumps({**out, "ms": round(statistics.median(ms), 1), "pages": p["pages"], "temp_mb": p["temp_mb"], "backend_peak_mb": peak.mb, "plan": used, "rows": len(ids), "right_rows": len(right), "of_the_right": len(set(ids) & set(right)), "same_order": ids == right}), flush=True)
