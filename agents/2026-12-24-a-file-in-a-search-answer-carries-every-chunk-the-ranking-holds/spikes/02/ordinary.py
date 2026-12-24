"""100 queries over the repository's files, at a cap of 3 and at no cap: sizes, order, scores, neighbours."""
import functools; print = functools.partial(print, flush=True)
import asyncio, json, time
from collections import Counter
from common import *
from sqlalchemy import text
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import DatabaseStorage

def touching(rows, ordinals):
    """Neighbour pairs, spans after merging, regions, by line range and by the chunk's place in its file."""
    line_pairs = ord_pairs = line_spans = ord_spans = total = dup = 0
    for row in rows:
        spans = sorted((r.start, r.end) for r in row.regions)
        total += len(spans); line_spans += 1; ord_spans += 1
        for a, b in zip(spans, spans[1:]):
            if b[0] <= a[1] + 1: line_pairs += 1
            else: line_spans += 1
        places = {span: list(held) for span, held in ordinals[str(row.path)].items()}
        at = sorted(places[s].pop(0) if len(places[s]) > 1 else places[s][0] for s in spans)
        for a, b in zip(at, at[1:]):
            if b <= a + 1: ord_pairs += 1
            else: ord_spans += 1
    return line_pairs, line_spans, ord_pairs, ord_spans, total

async def run(name, embedder, limit, qs):
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{HERE}/repo.sqlite", embedder=embedder)
    meter = Meter(storage)
    async with storage._host.engine.connect() as conn:
        found = (await conn.execute(text("select e.path, c.line_start, c.line_end from vfs_chunks c join vfs_entries e on e.entry_id=c.entry_id order by e.path, c.id"))).all()
    base, last, n = {}, None, 0
    for path, a, b in found:
        n = n + 1 if path == last else 0
        last = path
        base.setdefault(path, {}).setdefault((a, b), []).append(n)
    got = {}
    for label, cap in (("cap 3", 3), ("no cap", NO_CAP)):
        with arm(storage, cap):
            rows = {}
            t = time.perf_counter()
            answers = {}
            for qid, q in qs.items():
                meter.reset()
                answer = await storage.search(query=q, limit=limit)
                assert answer.success, answer.errors
                answers[qid] = answer
                rows[qid] = measured(answer, meter)
            took = time.perf_counter() - t
            got[label] = (rows, answers)
        r = list(rows.values())
        print(f"\n== {name}, limit {limit}, {label}: {len(r)} queries (indicative: {took / len(r) * 1000:.0f} ms a query with rendering)")
        print("regions a file   ", spread([n for m in r for n in m["per_file"]]))
        for key in ("regions", "content_bytes", "preview_chars", "to_str", "row_json", "wanted", "fetched_bytes", "statements", "chunk_reads", "mcp_text", "mcp_json", "mcp_rows", "mcp_text_only_len"):
            print(f"{key:17}", spread([m[key] for m in r]))
        print("answers whose reply was cut", sum(1 for m in r if m["mcp_cut"]), " rows left out", sum((m["mcp_cut"] or {}).get("rows", 0) for m in r), " replies with no row", sum(1 for m in r if m["files"] and not m["mcp_rows"]))
        print("files over 3 regions", sum(1 for m in r for n in m["per_file"] if n > 3), "of", sum(m["files"] for m in r))
        tot = [0] * 5
        for a in answers.values():
            tot = [x + y for x, y in zip(tot, touching(a.rows, base))]
        print(f"neighbours: line-touching pairs {tot[0]}, spans if merged {tot[1]}; next-chunk pairs {tot[2]}, spans if merged {tot[3]}; regions {tot[4]}")
    a, b = got["cap 3"][1], got["no cap"][1]
    order = sum([str(r.path) for r in a[q].rows] == [str(r.path) for r in b[q].rows] for q in qs)
    score = sum([r.score for r in a[q].rows] == [r.score for r in b[q].rows] for q in qs)
    pairs = [(x, y) for q in qs for x, y in zip(a[q].rows, b[q].rows)]
    first3 = sum([(r.start, r.end, r.score) for r in x.regions] == [(r.start, r.end, r.score) for r in y.regions[:3]] for x, y in pairs)
    top = sum(y.regions[0].score == y.score for _, y in pairs); top3 = sum(x.regions[0].score == x.score for x, _ in pairs)
    zero = sum(r.score == 0 for _, y in pairs for r in y.regions); allr = sum(len(y.regions) for _, y in pairs)
    desc = sum(all(p.score >= n.score for p, n in zip(y.regions, y.regions[1:])) for _, y in pairs)
    print(f"\norder of files same {order}/{len(qs)}; file scores same {score}/{len(qs)}; first three regions same {first3}/{len(pairs)} files")
    print(f"best region carries the file's score: capped {top3}, uncapped {top} of {len(pairs)}; regions best first {desc}/{len(pairs)}; regions with score 0: {zero}/{allr}")
    tied = sum(len(y.regions) > 3 and y.regions[2].score == y.regions[3].score for _, y in pairs)
    print("files whose 3rd and 4th regions tie", tied)
    worst = sorted(qs, key=lambda q: -got["no cap"][0][q]["regions"])[:6]
    for q in worst: print(" most regions:", q, repr(qs[q]), {k: got["no cap"][0][q][k] for k in ("regions", "per_file", "content_bytes", "to_str", "mcp_rows", "mcp_cut", "mcp_text")})
    empties = [q for q in qs if got["no cap"][0][q]["files"] and not got["no cap"][0][q]["mcp_rows"]]
    print(" no-row replies:", [(q, qs[q], got["no cap"][0][q]["per_file"][0]) for q in empties])
    json.dump({k: v[0] for k, v in got.items()}, open(HERE / f"ordinary-{name}-{limit}.json", "w"))
    await storage.close()

async def main():
    qs = queries()
    await run("lexical", None, 10, qs)
    await run("hybrid", HashEmbeddingProvider(64), 10, qs)
    await run("lexical", None, 50, qs)
asyncio.run(main())
