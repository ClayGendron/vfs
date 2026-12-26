"""Per-test seconds of a recorded run: ``python durations.py <run>`` writes <run>/durations.tsv (id, setup, call, teardown, cpu)."""
import collections, pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
def read(run):
    out = collections.defaultdict(lambda: collections.defaultdict(float))
    for f in (HERE/run/"phases").glob("*.tsv"):
        for line in f.read_text().splitlines():
            c = line.split("\t")
            if len(c) >= 7 and c[0] == "phase":
                try: out[c[1]][c[2]] += float(c[4]); out[c[1]]["cpu"] += float(c[5]) + float(c[6])
                except ValueError: pass
    return out
def total(d): return sum(d.get(p, 0) for p in ("setup", "call", "teardown"))
if __name__ == "__main__":
    r = read(sys.argv[1])
    rows = sorted(r.items(), key=lambda kv: -total(kv[1]))
    (HERE/sys.argv[1]/"durations.tsv").write_text("".join(f"{i}\t{d['setup']:.4f}\t{d['call']:.4f}\t{d['teardown']:.4f}\t{d['cpu']:.4f}\n" for i, d in rows))
    print(len(r), round(sum(total(d) for d in r.values()), 1), "worker seconds")
    for i, d in rows[:30]: print(f"{total(d):.1f}\t{d['cpu']:.1f}\t{i}")
