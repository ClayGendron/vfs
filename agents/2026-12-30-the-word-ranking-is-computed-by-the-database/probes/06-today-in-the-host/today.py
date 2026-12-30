"""Today's search over today's blocks: the two rounds of `chunk_ranking`, the shipped kernel, and what the host holds.

    today.py VERSION SCHEMA K WORDS [every]      `every` fetches each block of each word, the referee of the other probes
"""
import json, resource, sys, threading, time
from array import array
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common import SCRATCH, connect
from vfs.models.lexical import ScoreBlock, decode_summary, score_blocks, select_blocks

version, schema, k, words, every = int(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4].split(","), "every" in sys.argv
conn = connect(version, schema)
n, total = map(int, conn.execute("select sum(n), sum(total_dl) from ranges").fetchone())
rss = lambda: int(next(l for l in open("/proc/self/status") if l.startswith("VmRSS")).split()[1])
before, t0 = rss(), time.time()
rows = {t: (d, i, decode_summary(bytes(b))) for t, d, i, b in conn.execute("select term, df, idf, blocks from df where term = any(%s)", (words,), binary=True)}
idfs = [rows[w][1] for w in words]
fetched = size = 0
def as_blocks(sql, args):
    global fetched, size
    out = []
    for term, no, ids, tfs, dls in conn.execute("select term, block_no, doc_ids, tfs, dls from blocks where epoch = 1 and " + sql, args, binary=True):
        fetched += 1; size += len(ids) + len(tfs) + len(dls)
        out.append(ScoreBlock(words.index(term), rows[term][2].max_weights[no], bytes(ids), bytes(tfs), bytes(dls)))
    return out
if every:
    blocks = as_blocks("term = any(%s)", (words,)); held = 0
else:
    blocks = as_blocks("term = any(%s) and block_no < 8", (words,))
    scored = score_blocks(blocks, idfs, total / n, 10**9); held = len(scored)
    theta = scored[k - 1][1] if len(scored) >= k else 0.0
    of = dict(scored); candidates = sorted(of); tail = [of[c] for c in candidates]
    over = [w for w in words if len(rows[w][2].first_ids) > 8]
    chosen = select_blocks([rows[w][2] for w in over], candidates, tail, theta)
    for w, nos in zip(over, chosen):
        nos = [x for x in nos if x >= 8]
        for i in range(0, len(nos), 10_889):
            blocks += as_blocks("term = %s and block_no = any(%s)", (w, nos[i:i + 10_889]))
fetch_s, after_fetch = time.time() - t0, rss()
t = time.time(); top = score_blocks(blocks, idfs, total / n, k); score_s = time.time() - t
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps({"schema": schema, "k": k, "words": words, "rule": "every block" if every else "two rounds", "blocks_of_the_words": sum(len(rows[w][2].first_ids) for w in words), "blocks_fetched": fetched, "blob_mb": round(size / 1e6, 1),
    "host_mb_before": before // 1024, "host_mb_with_the_blocks": after_fetch // 1024, "host_mb_peak": peak // 1024, "fetch_s": round(fetch_s, 2), "score_s": round(score_s, 2)}))
if every:
    (SCRATCH / f"top_{schema}_{'-'.join(words)}_{k}.json").write_text(json.dumps(top))
