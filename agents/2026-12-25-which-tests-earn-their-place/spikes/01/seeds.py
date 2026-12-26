"""The seeds of the 188 that fail under each fault only they catch, and a smallest addition that catches all."""
import itertools, json, re, pathlib
H = pathlib.Path(__file__).resolve().parent
need = {}
for line in (H/"mutants.jsonl").read_text().splitlines():
    r = json.loads(line)
    if r["key"].startswith("TR") and r.get("with", {}).get("rc") == 1:
        need[r["key"]] = {int(m[1]) for f in r["with"]["failed"] if (m := re.search(r"oracles\[(\d+)\]", f))}
print({k: sorted(v) for k, v in need.items()})
every = sorted(set().union(*need.values()))
for n in range(1, 5):
    got = [c for c in itertools.combinations(every, n) if all(set(c) & v for v in need.values())]
    if got: print(n, got[:10]); break
