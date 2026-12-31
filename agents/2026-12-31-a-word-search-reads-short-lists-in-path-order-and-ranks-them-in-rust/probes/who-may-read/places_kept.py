"""An employee who reads all but 10,000 private folders, with 2,500 files changed since the last pass. The places of the folders are kept in the host
    between searches; the places of the changed files are read by each search. The kernel is the one whose best list serves a caller of part."""
import json, os, random, struct, sys, time
from pathlib import Path
sys.path[:0] = [str(Path.cwd()), __import__("os").environ["PLAIN"]]
import plain, contest, types
F = contest.load("faster"); plain.M = types.SimpleNamespace(**F.search.__globals__)
class Kept(F):
    """The design as it is, but its opening statement is sent no path: the spans are fed from the host."""
    def ask(self, what, params, s):
        if what != 1: return super().ask(what, params, s)
        none = struct.pack(">iii", 0, 0, 25); super().ask(1, [params[0], params[1], none, none, none, none], s)
        for i, x in ((4, [r[0] << 32 | r[1] for r in self.cut]), (5, [r[2] for r in self.cut]), (6, [r[3] for r in self.cut])): b = plain.bigs(x); plain.M.sure(plain.M.feed(s, i, b, len(b)))
def spans(total, words, holes):
    out, at, before = [], 1, 0
    for f, l, w, n in holes:
        if f > at: out.append((at, f - 1, before, w - before))
        at, before = l + 1, w + n
    if at <= total: out.append((at, total, before, words - before))
    return out
ref = contest.load("kernel")("kernel", "c100m"); d = Kept("kernel", "c100m"); wire = contest.Wire(d.port); far = Kept("kernel", "c100m", wire.port); total, words = map(int, d.run("select chunks::bigint, words::bigint from corpus_statistics")[0]); folders = total // 100 if False else d.run("select count(*) / 10 from files where base")[0][0]
place = "select first_chunk, last_chunk, words_before::bigint, words::bigint from files where path = any(%s)"
pid = contest.host_pid(d.server, d.run("select pg_backend_pid()")[0][0])
for private, changed in ((0, 2500), (1000, 2500), (10000, 0), (10000, 2500), (10000, 42000)):
    homes = sorted(random.Random(3).sample(range(folders), private)); picked = sorted(set(random.Random(4).sample(range(folders * 10), changed)) - {h * 10 + i for h in homes for i in range(10)})
    kept = []
    for i in range(0, len(homes), 2000):
        kept += d.conn.execute(place, ([f"/d{h:07d}/f{i}" for h in homes[i:i + 2000] for i in range(10)],)).fetchall()
    names = [f"/d{f // 10:07d}/f{f % 10}" for f in picked]; lo, hi, at = [], [], "/"
    for a, b in sorted([(f"/d{h:07d}/", f"/d{h:07d}0") for h in homes] + [(p, p + "\x01") for p in names]):
        if at < a: lo.append(at); hi.append(a)
        at = b
    lo.append(at); hi.append("0")
    for w in ("one common", "a rare and two common", "three common", "seven"):
        q = contest.QUERIES[w]; best = []
        for _ in range(3): t = time.perf_counter(); d.cut = spans(total, words, sorted(kept + (d.conn.execute(place, (names,)).fetchall() if names else []))); t1 = time.perf_counter(); got = d.search(q, 1000, None if False else ["/"], ["0"], False); best.append((time.perf_counter() - t, t1 - t))
        with contest.Peak(pid) as p: d.search(q, 1000, ["/"], ["0"], False)
        far.cut = d.cut; far.search(q, 1000, ["/"], ["0"], False); wire.bytes = 0; far.search(q, 1000, ["/"], ["0"], False)
        want = ref.search(q, 1000, lo, hi, False); m = sorted(best)[1]
        print(json.dumps({"private folders": private, "files changed": changed, "words": w, "ms": round(m[0] * 1e3), "of it reading changed files' places": round(m[1] * 1e3), "mb": round(wire.bytes / 1e6, 1), "host_mb": round(p.host_mb), "same": got == want}), flush=True)
