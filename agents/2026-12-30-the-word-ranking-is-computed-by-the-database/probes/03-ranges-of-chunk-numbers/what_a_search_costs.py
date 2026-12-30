"""What one search costs inside the server at 1, 10 and 100 million chunk numbers, and whether it answers as the shipped kernel does.

    what_a_search_costs.py VERSION SCHEMA [K ...]
"""
import json, sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common import SCRATCH, connect, counts, memory, plan
from vfs.models.lexical import ScoreBlock, score_blocks, idf as rust_idf

version, schema, ks = int(sys.argv[1]), sys.argv[2], [int(x) for x in sys.argv[3:]] or [10, 1000]
QUERIES = {"one rare word": ["fixed"], "one common word": ["common_a"], "a rare and two common": ["fixed", "common_a", "common_b"],
           "one in 1,000 and two common": ["scarce", "common_a", "common_b"], "one in 100 and two common": ["mid", "common_a", "common_b"], "three common words": ["common_a", "common_b", "common_c"]}
IDS = {w: i + 1 for i, w in enumerate(("common_a", "common_b", "common_c", "mid", "scarce", "rare", "fixed"))}
conn = connect(version, schema, work_mem="4MB")
conn.execute((Path(__file__).parent / "rank_ranges.sql").read_text())
n, total = map(int, conn.execute("select sum(n), sum(total_dl) from ranges").fetchone())
idfs = {t: rust_idf(d, n) for t, d in conn.execute("select term, df from df")}

def referee(words, k):
    """The shipped kernel over every block of today's index, kept on disk because it takes seconds."""
    path = SCRATCH / f"ref_{schema}_{'-'.join(words)}.json"
    if not path.exists():
        blocks = [ScoreBlock(words.index(t), 1e9, bytes(a), bytes(b), bytes(c)) for t, a, b, c in
                  conn.execute("select term, doc_ids, tfs, dls from blocks where term = any(%s) order by term, block_no", (words,), binary=True)]
        path.write_text(json.dumps(score_blocks(blocks, [idfs[w] for w in words], total / n, 1000)))
    return json.loads(path.read_text())[:k]

class Peak(threading.Thread):
    """The greatest anonymous memory the backend held, read every few milliseconds."""
    def __init__(self): super().__init__(daemon=True); self.most, self.go = 0, True; self.start()
    def run(self):
        while self.go: self.most = max(self.most, memory(version, conn)["RssAnon"]); time.sleep(0.002)

for name, words in QUERIES.items():
    for k in ks:
        want = referee(words, k)
        args = ([IDS[w] for w in words], [idfs[w] for w in words], total / n, k)
        got = conn.execute("select * from rank_ranges(%s, %s, %s, %s)", args).fetchall()
        inner = json.loads(conn.execute("select current_setting('probe.counts')").fetchone()[0])
        base, peak = memory(version, conn)["RssAnon"], Peak()
        p = counts(plan(conn, "select * from rank_ranges(%s, %s, %s, %s)", args)); peak.go = False; peak.join()
        same = [c for c, _ in got] == [c for c, _ in want]
        near = all(abs(s / 2**32 - w) < 1e-8 for (_, s), (_, w) in zip(got, want))
        postings = conn.execute("select sum(df) from df where term = any(%s)", (words,)).fetchone()[0]
        print(json.dumps({"pg": version, "chunks": n, "query": name, "k": k, "ids_as_the_kernel": same, "scores_to_1e-8": near, "postings": postings, "rows_to_host": len(got),
            "ms": p["ms"], "pages": p["pages"], "temp_mb": p["temp_mb"], "backend_peak_mb": round(max(peak.most, base) / 1024, 1), **inner}), flush=True)
