"""Whether a search that needs several statements answers from one state while partial passes land: 40 passes, each in one transaction.

    a_pass_beside_a_search.py CORPUS

Only `kernel` makes several trips. Its base is built, and the passes go in one by one. The first time through, the answer to every ask is kept after each
pass. The second time through, searches run without pause beside the writer, and each answer must be one of the kept ones, never of an older state than the last.
"""
import json, sys, threading, time
import contest
corpus = sys.argv[1]; S = f"kernel_live__{corpus}"; d = contest.load("kernel")("kernel_live", corpus); tables = {"segments": "segment=0", "ranges": "range_no<={l}", "heavy": "range_no<={l}", "dead": "false", "light": "segment=0", "files": "base"}
last = d.run(f"select last_range from {corpus}.segments where segment = 0")[0][0]; segments = [r[0] for r in d.run(f"select segment from {corpus}.segments where segment > 0 order by 1")]; m = len(segments)
def base_alone() -> None:
    d.run(f'drop schema "{S}" cascade; create schema "{S}"')
    for t, w in tables.items(): d.run(f'create view "{S}".{t} as select * from {corpus}.{t} where {w.format(l=last)}')
    d.build(); d.run("; ".join(f'drop view "{S}".{t}' for t in tables))
    for i in range(m): d.run(f'create view "{S}".dead_{i} as select * from {corpus}.dead where range_no % {m} <= {i}')
def land(i: int) -> None: d.index_pass(segments[i], [r[0] for r in d.run(f"select range_no from {corpus}.dead where range_no % {m} = {i}")], f"dead_{i}")
asks = [(contest.QUERIES[w], k, *contest.callers(d, c), False) for c in ("whole", "1000", "folder") for w in ("three common", "seven", "one common") for k in (10, 1000)]
base_alone(); states = [[tuple(d.search(*a)) for a in asks]]
for i in range(m): land(i); states.append([tuple(d.search(*a)) for a in asks])
different = sum(states[i] != states[i + 1] for i in range(m))
base_alone(); stop = threading.Event(); tally = {"searches": 0, "from one state": 0, "went back": 0, "failed": 0, "a pass landed during it": 0}; landed = [0]; seen: set[int] = set()
def searching(no: int) -> None:
    s = contest.load("kernel")("kernel_live", corpus); newest = [0] * len(asks); j = no
    while not stop.is_set():
        j = (j + 1) % len(asks); before = landed[0]
        try: got = tuple(s.search(*asks[j]))
        except Exception as e: tally["failed"] += 1; tally["why"] = repr(e)[:200]; s = contest.load("kernel")("kernel_live", corpus); continue
        fits = [i for i, st in enumerate(states) if st[j] == got]; tally["searches"] += 1; tally["from one state"] += bool(fits); tally["a pass landed during it"] += landed[0] != before
        if fits: tally["went back"] += max(fits) < newest[j]; newest[j] = max(newest[j], min(fits)); seen.add(min(fits))
threads = [threading.Thread(target=searching, args=(i * 5,)) for i in range(3)]; [t.start() for t in threads]; time.sleep(0.5)
for i in range(m): land(i); landed[0] += 1; time.sleep(0.15)
time.sleep(0.5); stop.set(); [t.join() for t in threads]
print(json.dumps({"corpus": corpus, "passes": m, "passes that changed an answer": different, **tally, "states seen": len(seen)}))
