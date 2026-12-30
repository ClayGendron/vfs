"""Whether `small_stores.py` would catch each fault again: the function with one fix undone, asked the same questions.

    undo_the_fixes.py VERSION
"""
import json, os, subprocess, sys
from pathlib import Path
HERE = Path(__file__).parent; DESIGN = HERE.parent / "07-the-whole-design"; sys.path.insert(0, str(HERE.parent))
from common import SCRATCH, connect
FIXES = {
    "path ranges are joined": [('case when lo collate "C" <= reach then 0 else 1 end', "1")],
    "the cut leaves room for rounding": [("(greatest(v_theta - v_words, 0) /", "(v_theta /"), ("r.bound + v_words < v_theta", "r.bound < v_theta")],
    "long lengths are added half a range at a time": [("(values (u.f, least(u.t, 8000)), (greatest(u.f, 8001), u.t))", "(values (u.f, u.t))")],
    "a weight is never 0": [("greatest(1, round(ln(", "greatest(0, round(ln(")],
    "a missing list is refused": [("p_lo is null or p_hi is null or ", "")],
}
whole = (DESIGN / "rank_words.sql").read_text()
for i, (name, undone) in enumerate(FIXES.items()):
    text = whole
    for a, b in undone: assert a in text, a; text = text.replace(a, b)
    f = SCRATCH / f"undone_{i}.sql"; f.write_text(text)
    out = subprocess.run([sys.executable, str(HERE / "small_stores.py"), sys.argv[1]], env={**os.environ, "RANK_WORDS": str(f), "SMALL": f"undone_{i}"}, capture_output=True, text=True, timeout=100)
    lines = [json.loads(x) for x in out.stdout.splitlines()]; wrong = [x["store"] for x in lines if "asked" in x and x["right"] != x["asked"]] + ["refusals" for x in lines if any(k.startswith("refused") and v != 5 for k, v in x.items())]
    print(json.dumps({"pg": int(sys.argv[1]), "undone": name, "stores_answered_wrong": wrong, "stopped_with": (out.stderr.strip().splitlines() or [""])[-1][:80] if out.returncode else None}), flush=True)
    connect(int(sys.argv[1])).execute(f"drop schema if exists undone_{i} cascade"); f.unlink()
