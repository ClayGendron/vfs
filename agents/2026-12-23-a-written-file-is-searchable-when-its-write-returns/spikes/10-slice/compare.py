"""Set two files of `equality.py` side by side: `compare.py <dev.jsonl> <slice.jsonl> <summary.json>`."""

import json
import pathlib
import sys

dev, spike = ([json.loads(line) for line in pathlib.Path(p).read_text().splitlines()] for p in sys.argv[1:3])
assert [d["call"] for d in dev] == [s["call"] for s in spike]
different = [
    {"call": str(d["call"])[:300], "dev": [d["rows"], str(d["errors"])[:300]], "slice": [s["rows"], str(s["errors"])[:300]]}
    for d, s in zip(dev, spike, strict=True)
    if d["sha"] != s["sha"]
]
out = {
    "comparisons": len(dev),
    "different": len(different),
    "answers_with_rows": sum(d["rows"] > 0 for d in dev),
    "refused_or_warned": sum(bool(d["errors"]) for d in dev),
    "bodies_dev": sum(d["bodies"] for d in dev),
    "bodies_slice": sum(s["bodies"] for s in spike),
    "samples": different[:10],
}
pathlib.Path(sys.argv[3]).write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
