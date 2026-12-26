"""The study's two tables in Markdown: ``python table.py verdicts | cheaper``."""
import sys
import cheaper, durations, final, rows
VERB = {"remove": "Remove", "merge": "Merge", "thin": "Thin", "fold": "Fold"}
def names(key):
    ids = sorted({i.split("[")[0] for b in rows.BOOKS for i in final.ids(key, b)})
    order = {n: k for k, n in enumerate(dict.fromkeys(i.split("[")[0] for b in rows.BOOKS for i in final.ids(key, b)))}
    ids = sorted(ids, key=order.get)
    if key == "03-memory": return "`tests/storage/test_conformance.py::TestMemoryConformance`, all but the 16 of reading 03"
    if key == "03q-psycopg": return "`tests/storage/test_conformance.py::TestPostgresPsycopgConformance`, the 273 of reading 03"
    if key == "06-inverse": return "`tests/mcp/test_inverse.py`, `tests/mcp/test_inverse_hostile.py`"
    shown = [f"`{ids[0]}`"] + [f"`{i.rsplit('::', 1)[1]}`" for i in ids[1:2]]
    return ", ".join(shown) + (f" and {len(ids)-2} more" if len(ids) > 2 else "")
def verdicts():
    d = final.recorded()
    out = {"yes": [], "no": []}
    for key, r in rows.ROWS.items():
        st, words = final.status(key)
        n = [len(final.ids(key, b)) for b in final.RUNS]; s = [final.seconds(key, b, d[b]) for b in final.RUNS]
        if not any(n): continue
        words = words.replace("|", "\\|")
        name = {"verified": "Verified", "conditional": "Verified with a condition", "refuted": "Refuted", "open": "Not checked"}[st]
        text = name + (f": {words}" if words else "")
        cell = lambda k: f"{n[k]}" if n[k] else "-"
        sec = lambda k: f"{s[k]:.1f}" if n[k] else "-"
        tag = (r["conf"] + ", ") if r["conf"] in ("low", "unsure") else ""
        out["no" if st in ("refuted", "open") else "yes"].append((-(s[0]+s[1]+s[2]), f"| `{key}` | {names(key)} | {VERB[r['kind']]} | {cell(0)} | {cell(1)} | {cell(2)} | {sec(0)} | {sec(1)} | {sec(2)} | {len(final.TRIED.get(key, "").split()) or "-"} | {text} | {tag}{final.SOURCE[key[:2]]} |"))
    return out
HEAD = "| Row | Tests | Verdict | SQLite ids | Postgres ids | psycopg ids | Python leg, s | Postgres leg, s | psycopg leg, s | Faults tried | Status | Reading |\n|---|---|---|---|---|---|---|---|---|---|---|---|"
if __name__ == "__main__":
    if sys.argv[1] == "cheaper":
        d = durations.read("sq-base"); out = []
        for what, spots, how, covered, reading in cheaper.CHEAPER:
            n, s = cheaper.spent(d, spots); more = f" and {len(spots)-1} more" if len(spots) > 1 else ""
            out.append((-s, f"| {what} | `{rows.named(spots[0])}`{more} | {n} | {s:.1f} | {how} | {covered[0].upper()+covered[1:]} | {reading} |"))
        print("| What | Tests | Ids | Python leg today, s | The cheaper form | Covered by a trial patch of the cheaper-tests study | Reading |\n|---|---|---|---|---|---|---|")
        print("\n".join(l for _, l in sorted(out)))
    else:
        out = verdicts()
        print(HEAD); print("\n".join(l for _, l in sorted(out[sys.argv[2]])))
