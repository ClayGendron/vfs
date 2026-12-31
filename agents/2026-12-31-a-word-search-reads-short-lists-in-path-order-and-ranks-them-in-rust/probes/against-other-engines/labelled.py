"""A labelled collection in the layout of BEIR, made ready for the same engines: a chunk a passage, a file a chunk, in 1,000 folders.

    labelled.py FROM OUT [SEARCHES]     FROM holds corpus.jsonl, queries.jsonl and qrels/test.tsv. SEARCHES of them are drawn when there are more.

OUT gets `chunks.tsv` (number, path, title and text, as COPY text, in path order) and `queries.jsonl`.
"""
import json, random, sys, zlib
from pathlib import Path
def copied(s: str) -> str: return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r").replace("\0", "")
def path(i: str) -> str: return f"/{zlib.crc32(i.encode()) % 1000:03d}/{i.replace('/', '-')}"
if __name__ == "__main__":
    at, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True); want: dict[str, dict[str, int]] = {}
    with open(at / "qrels/test.tsv") as f:
        next(f)
        for line in f: q, d, g = line.split("\t"); int(g) > 0 and want.setdefault(q, {}).__setitem__(path(d), int(g))
    texts = {q["_id"]: q["text"] for q in map(json.loads, open(at / "queries.jsonl")) if q["_id"] in want}; ids = sorted(texts)
    if len(sys.argv) > 3 and len(ids) > int(sys.argv[3]): ids = sorted(random.Random(3).sample(ids, int(sys.argv[3])))
    # A passage that is itself the search, as in ArguAna, is taken out of the results.
    (out / "queries.jsonl").write_text("".join(json.dumps({"id": f"q{i}", "set": at.name, "text": texts[i], "want": want[i], "drop": path(i)}, ensure_ascii=False) + "\n" for i in ids))
    rows = []
    with open(at / "corpus.jsonl", "rb") as f:
        for line in f: d = json.loads(line); rows.append((path(d["_id"]), copied(f"{d.get('title', '')} {d['text']}".strip())))
    rows.sort()
    with open(out / "chunks.tsv", "w") as o: o.writelines(f"{n}\t{p}\t{t}\n" for n, (p, t) in enumerate(rows, 1))
    print(json.dumps({"collection": at.name, "passages": len(rows), "searches": len(ids), "labelled searches": len(texts)}))
