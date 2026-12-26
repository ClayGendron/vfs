"""What a leg would take with the set gone, alone and beside the cheaper tests: worker seconds of recorded runs, and CI by share."""
import durations, final, rows
F = "../faster-tests/"  # the recordings of the cheaper-tests study, beside this directory
def left(run, book):
    d = durations.read(run)
    whole = sum(durations.total(x) for x in d.values())
    got = {}
    for st in ("verified", "conditional"):
        got[st] = 0
        seen = set()
        for key, r in rows.ROWS.items():
            if final.status(key)[0] == st:
                parts = ("setup", "teardown") if r["kind"] == "fold" else ("setup", "call", "teardown")
                for i in final.ids(key, book):
                    if i not in seen and i in d:
                        seen.add(i); got[st] += sum(d[i].get(p, 0) for p in parts)
    return whole, got["verified"], got["conditional"]
for book, ci, before, after in (("sqlite", 1300, F+"sq-base2", F+"sq-six"), ("sqlite", 1300, "sq-base", None), ("postgres", 1000, F+"pg-base2", F+"pg-six-road"), ("postgres", 1000, "pg-base", None), ("psycopg", 469, F+"psycopg-base", F+"psycopg-six-road")):
    w, v, c = left(before, book)
    print(book, before[-14:], f"whole {w:.0f} verified {v:.1f} ({v/w:.1%}) conditional {c:.1f} ({c/w:.1%}) -> CI {ci} : {ci*(1-v/w):.0f} / {ci*(1-(v+c)/w):.0f}")
    if after:
        W, V, C = left(after, book)
        print("   levers:", f"whole {W:.0f} ({W/w:.1%}) set there {V:.1f}+{C:.1f} -> CI {ci*W/w:.0f} alone, with verified {ci*(W-V)/w:.0f}, with both {ci*(W-V-C)/w:.0f}")
