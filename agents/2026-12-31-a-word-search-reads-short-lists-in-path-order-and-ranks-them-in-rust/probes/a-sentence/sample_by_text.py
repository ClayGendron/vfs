"""What a sample of 1,024 chunks costs when their text is read and counted once: the words asked grow from 4 to 64. 200,000 rows of real source text, 2,048 characters each; the server is the research's, warm.

    sample_by_text.py FOLDER     FOLDER holds any .py, .md and .rs files to cut the rows from
"""
import json, statistics, sys, time, psycopg
from pathlib import Path
from vfs.models.lexical import tokenize
from vfs.native import extension
count = extension().overlay_postings; text = "\n".join(p.read_text(errors="ignore") for p in sorted(Path(sys.argv[1]).rglob("*")) if p.suffix in (".py", ".md", ".rs") and p.is_file()).replace("\0", ""); cuts = [text[i:i + 2048] for i in range(0, len(text), 2048)]
c = psycopg.connect("postgresql://vfs:vfs@127.0.0.1:15418/vfs", autocommit=True); c.execute("drop table if exists text_sample; create unlogged table text_sample (id bigint primary key, content text)")
with c.cursor().copy("copy text_sample from stdin") as o:
    for i in range(200_000): o.write_row((i, cuts[i % len(cuts)]))
c.execute("vacuum analyze text_sample"); ids = [i * 195 % 200_000 for i in range(1024)]; words = list(dict.fromkeys(w for x in cuts[:400] for w in tokenize(x)))
for n in (4, 12, 64):
    read, counted = [], []
    for _ in range(9):
        t = time.perf_counter(); rows = c.execute("select id, content from text_sample where id = any(%s)", (ids,), prepare=True, binary=True).fetchall(); read.append((time.perf_counter() - t) * 1e3)
        t = time.perf_counter(); count(rows, words[:n], budget=None); counted.append((time.perf_counter() - t) * 1e3)
    print(json.dumps({"words": n, "chunks": len(rows), "mb": round(sum(len(x) for _, x in rows) / 1e6, 1), "read ms": round(statistics.median(read), 1), "count ms": round(statistics.median(counted), 1)}))
c.execute("drop table text_sample")
