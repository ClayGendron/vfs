"""What a caller learns about files that are hidden from them, from the scores of their own files alone.

    what_a_score_tells.py [WORDS] [SEED]

The caller reads two folders, knows their own files, and makes one-word searches. The score of a chunk is
idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length / average)), and the caller knows tf and length. Two of their chunks with one word give the average.
A word that only they use, which they can plant, gives the number of chunks. After that one search gives the count of any word they hold.
"""
import json, math, random, sys
import contest
from referee import Referee, granted
words, seed = int(sys.argv[1]) if len(sys.argv) > 1 else 300, int(sys.argv[2]) if len(sys.argv) > 2 else 3
ref, rng = Referee(contest.SCRATCH / "w/passes/shape.db"), random.Random(seed); d = contest.load("ranges")("ranges", "passes"); live = ref.visible(None)
while True:
    mine = granted(ref, rng, 2, True); own = ref.visible(mine)
    if 100 <= len(own) <= 2000: break
terms = [t for t, in ref.db.execute("select distinct term from words order by term")]; rng.shuffle(terms); held = {}
for t in terms:
    h = {c: p for c, p in ref.postings(t).items() if c in own}
    if h: held[t] = h
    if len(held) >= words * 3: break
def score(t: str, corpus: bool) -> dict[int, float]: return {c: s / 2**32 for c, s in d.search([t], 1000, [a for a, _ in mine], [b for _, b in mine], corpus)}
for corpus in (True, False):
    searches = 0
    # 1. The average length, from one word in two chunks of different length: the root of a line.
    t, (a, b) = next((t, (x, y)) for t, h in held.items() for x in h for y in h if h[x][1] > 1.5 * h[y][1]); s = score(t, corpus); searches += 1
    (ta, la), (tb, lb) = held[t][a], held[t][b]; q = s[a] * tb / (s[b] * ta)      # q = (tb + 0.3 + 0.9 lb/x) / (ta + 0.3 + 0.9 la/x)
    average = 0.9 * (lb - q * la) / (q * (ta + 0.3) - tb - 0.3)
    idf = lambda t, s: (lambda c, tf, dl: s[c] * (tf + 0.3 + 0.9 * dl / average) / (tf * 2.2))(*next((c, *p) for c, p in held[t].items()))
    # 2. The number of chunks counted, from a word nobody else has.
    alone = next(t for t in held if len(ref.postings(t).keys() & live) == len(held[t])); m = len(held[alone]); s = score(alone, corpus); searches += 1; n = (m + 0.5) * (math.exp(idf(alone, s)) - 1) + m - 0.5
    # 3. The count of each word, and so how many hidden chunks hold it.
    right = told = 0; shown = []
    for t in [t for t in held if t != alone][:words]:
        s = score(t, corpus); searches += 1; hidden = round((n + 1) / math.exp(idf(t, s)) - 0.5) - len(held[t]); truth = len(ref.postings(t).keys() & live) - len(held[t])
        right += hidden == truth; told += hidden != 0; shown.append((t, len(held[t]), hidden, truth))
    print(json.dumps({"count": "corpus" if corpus else "visible", "chunks the caller reads": len(own), "live chunks": len(live), "chunks worked out": round(n, 1), "words asked": len(shown), "hidden count exactly right": right, "words said to be in hidden chunks": told, "searches": searches,
                      "examples: word, own chunks, hidden worked out, hidden in truth": [x for x in sorted(shown, key=lambda x: x[3]) if x[3] in range(0, 60)][::max(1, len(shown) // 6)][:6]}))
