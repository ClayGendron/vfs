"""Finding 1 through Postgres, with the design as shipped: pieces of 390 to 400 words, one word of a few hundred postings, three common ones, a caller of everything."""
import random, sys, contest, pt_corpus
rng = random.Random(1); r = rng.random; files = []
for f in range(8000):
    ks = []
    for _ in range(10):
        w = {t: 1 + int(r() ** 4 * 8) for t in ("the", "and", "for") if r() < 0.5}
        for i in range(8):
            if r() < 0.004 * (1 + i % 4): w[f"rare{i}"] = 1
        ks.append((rng.randint(390, 400), w))
    files.append((f"/d{f // 10:04d}/f{f % 10}", ks))
pt_corpus.write("pt_fixed", files); d = contest.load("kernel")("kernel", "pt_fixed"); b = contest.load("ranges")("ranges", "pt_fixed"); n = bad = 0
for i in range(8):
    for k in (1, 10, 100):
        ask = ([f"rare{i}", "the", "and", "for"], k, None, None, False); got = [(int(x), int(y)) for x, y in d.search(*ask)]; want = [(int(x), int(y)) for x, y in b.search(*ask)]; n += 1
        if got != want: bad += 1; j = next((j for j, (x, y) in enumerate(zip(got, want)) if x != y), len(got)); missing = len(set(want) - set(got)); print(f"WRONG {ask[0]} k {k}: {missing} of the right {len(want)} rows missing; at place {j} chunk {got[j:j+1]}, right {want[j:j+1]}", flush=True)
print(f"{n} searches, {bad} wrong")
