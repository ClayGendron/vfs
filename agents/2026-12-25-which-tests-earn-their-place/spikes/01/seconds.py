"""Seconds each row of the readings takes off a leg: ``python seconds.py <book> <run>``. A fold saves set-up and teardown alone."""
import sys, rows, durations
def row_seconds(book, d):
    out = {}
    for key, r in rows.ROWS.items():
        ids = rows.ids_of(r, book)
        if ids:
            parts = ("setup", "teardown") if r["kind"] == "fold" else ("setup", "call", "teardown")
            out[key] = (len(ids), sum(d[i].get(p, 0) for i in ids if i in d for p in parts), sum(i not in d for i in ids))
    return out
if __name__ == "__main__":
    book, run = sys.argv[1:]
    d = durations.read(run)
    got = row_seconds(book, d)
    for k, (n, s, miss) in sorted(got.items(), key=lambda kv: -kv[1][1]):
        print(f"{s:8.1f} {n:5d} {k} {rows.ROWS[k]['conf']} {rows.ROWS[k]['kind']}" + (f" missing={miss}" if miss else ""))
    print("total", sum(n for n, _, _ in got.values()), round(sum(s for _, s, _ in got.values()), 1))
