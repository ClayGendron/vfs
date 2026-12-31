"""The rubric's sums, and whether the order holds when the weights move.

    rubric.py

Marks are 0 to 5. `which-design-to-run-at-enterprise-scale.md` says what each mark means and gives the figure behind it.
"""
import itertools, json
MEASURES = {"load on the shared database": 25, "speed for every caller": 20, "the worst search": 20, "daily upkeep": 15, "code to own, and what a fault takes down": 20}
MARKS = {"kernel": (4, 4, 3, 4, 4), "compiled": (5, 5, 4, 4, 1), "joined": (2, 3, 1, 2, 2), "ranges": (1, 1, 1, 3, 3), "today's code": (1, 0, 0, 4, 4)}
def total(marks: tuple[int, ...], weights: tuple[float, ...]) -> float: return sum(m * w for m, w in zip(marks, weights)) / sum(weights) * 20
if __name__ == "__main__":
    base = tuple(MEASURES.values()); print(json.dumps({"weights": MEASURES, "of 100": {n: round(total(m, base)) for n, m in sorted(MARKS.items(), key=lambda x: -total(x[1], base))}}))
    first: dict[str, int] = {}; without: dict[str, int] = {}; sets = list(itertools.product((5, 10, 20, 30, 40), repeat=5))
    for w in sets:
        order = sorted(MARKS, key=lambda n: -total(MARKS[n], w)); first[order[0]] = first.get(order[0], 0) + 1; m = next(n for n in order if n != "compiled"); without[m] = without.get(m, 0) + 1
    print(json.dumps({"sets of weights tried": len(sets), "first, where a library may be installed": first, "first, where it may not": without}))
