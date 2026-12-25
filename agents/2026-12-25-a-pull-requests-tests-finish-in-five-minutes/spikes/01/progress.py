"""How long a job's log took to build the extension, to start pytest, and to each share of its tests.

``python progress.py <log>...``
"""

import re, sys, glob
from datetime import datetime as D

for f in sys.argv[1:]:
    L = open(f, errors="replace").read().split("\n")
    name = next((l.split("Complete job name: ")[1] for l in L if "Complete job name" in l), "?")
    ts = lambda l: D.fromisoformat(l[:19]).timestamp()
    pts = [(ts(l), int(m.group(1))) for l in L if (m := re.search(r"\[ *(\d+)%\]", l)) and l[:2] == "20"]
    if len(pts) < 5:
        continue
    start = next((ts(l) for l in L if "Run uv run pytest" in l), None)
    sess = next((ts(l) for l in L if "test session starts" in l), None)
    end = next((ts(l) for l in L if re.search(r"=+ [\d]+ passed.* in ", l)), pts[-1][0])
    built = next((ts(l) for l in L if " Built vfs-py" in l), 0)
    b0 = next((ts(l) for l in L if "Building vfs-py" in l), 0)
    marks = {q: next((t for t, p in pts if p >= q), None) for q in (10, 25, 50, 75, 90, 95, 99, 100)}
    print(
        name,
        "build %d" % (built - b0),
        "start->session %d" % (sess - start),
        {q: round(t - sess) for q, t in marks.items() if t},
        "summary-end %d" % (end - sess),
    )
