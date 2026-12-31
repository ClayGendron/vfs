"""Files changed since the last pass, cut out by number: their places are read in one statement and the rest is worked out in the host.
    A stand-in for the record of displaced files: the places come from `files` by path, and the cut is asked as spans of chunk numbers."""
import json, random, struct, sys, time
from pathlib import Path
sys.path[:0] = [str(Path.cwd()), __import__("os").environ["PLAIN"]]
import plain, contest
class Cut(plain.Pg):
    def spans(self, holes):
        # holes: sorted (first, last, words_before, words); answers the spans that are left, with their sums
        total = self.q("stat")[0]; out, at, before = [], 1, 0
        for f, l, w, n in holes:
            if f > at: out.append((at, f - 1, before, w - before))
            at, before = l + 1, w + n
        if at <= total[0]: out.append((at, total[0], before, total[1] - before))
        return out
    def open(self, s, terms, everything, *_):
        self.feed(s, 0, struct.pack(">qq", *map(int, self.q("stat")[0])) + b"".join(struct.pack(">q", dict(self.q("df", terms)).get(t, 0)) for t in terms)); self.feed(s, 1, bytes(self.q("info")[0][0]))
        at = {t: i for i, t in enumerate(terms, 1)}; heads = sorted(self.q("heads", terms), key=lambda r: (at[r[0]], r[1]))
        self.feed(s, 2, b"".join(struct.pack(">iiii", at[r[0]], r[1], len(r[2]), 0) + bytes(r[2]) for r in heads))
        got = self.cut; self.feed(s, 4, plain.bigs([r[0] << 32 | r[1] for r in got])); self.feed(s, 5, plain.bigs([r[2] for r in got])); self.feed(s, 6, plain.bigs([r[3] for r in got]))
d = Cut("kernel", "c100m"); ref = plain.K("kernel", "c100m"); folders = ref.run("select count(*) / 10 from files where base")[0][0]
base = ref.run("select min(first_chunk), max(last_chunk) from files where base")[0]; print(json.dumps({"base": base, "stat": [int(x) for x in d.q("stat")[0]]}))
for n in (2500, 42000):
    picked = sorted(random.Random(4).sample(range(folders * 10), n)); paths = [f"/d{f // 10:07d}/f{f % 10}" for f in picked]
    lo, hi, at = [], [], "/"
    for p in paths: lo.append(at); hi.append(p); at = p + "\x01"
    lo.append(at); hi.append("0")
    for w in ("one common", "a rare and two common", "three common", "seven"):
        t = time.perf_counter(); holes = sorted(d.q("files", paths)); d.cut = d.spans(holes); t1 = time.perf_counter(); got = d.search(contest.QUERIES[w], 1000, ["/"], ["0"]); t2 = time.perf_counter(); want = ref.search(contest.QUERIES[w], 1000, lo, hi, False); t3 = time.perf_counter()
        print(json.dumps({"files changed": n, "words": w, "read places and cut ms": round((t1 - t) * 1e3), "search ms": round((t2 - t1) * 1e3), "as path ranges ms": round((t3 - t2) * 1e3), "mb": round(d.bytes / 1e6, 1), "same": got == want}), flush=True)
