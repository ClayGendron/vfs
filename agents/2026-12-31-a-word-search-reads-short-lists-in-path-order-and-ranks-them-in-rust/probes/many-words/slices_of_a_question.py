"""How many slices and bytes the greatest question of a search asks for, k = 1,000, on the corpus `w20`. Run beside `contest.py`."""
import json, re, contest
K = contest.load("kernel"); d = K("kernel", "w20")
for c in ("whole", "1000", "10000"):
    lo, hi = contest.callers(d, c)
    for n in (1, 3, 8, 16):
        d.search([f"w{i * 20 // n:02d}" for i in range(n)], 1000, lo, hi, False); got = [(a, int(b), int(s)) for a, b, s in re.findall(r"(\w+): (\d+) bytes in \d+ pieces, (\d+) slices", d.said)]
        most = max(got, key=lambda g: g[2]); print(json.dumps({"caller": c, "words": n, "slices in one question": most[2], "its kb": most[1] // 1000, "questions": len(got), "kb in all": sum(g[1] for g in got) // 1000}), flush=True)
