"""How long after its deadline the SQLite kernel stops, for three common words over the largest store.

    stops_at_its_deadline.py SHAPE.db MILLISECONDS...
"""
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common import SCRATCH
for ms in map(int, sys.argv[2:]):
    asked = {"terms": ["common_a", "common_b", "common_c"], "k": 1000, "everything": True, "timeout_ms": ms}
    out = subprocess.run([str(SCRATCH / "cargo2/release/a-range-at-a-time"), str(SCRATCH / sys.argv[1])], input=json.dumps(asked), capture_output=True, text=True, check=True, timeout=60).stdout
    print(json.dumps({"store": sys.argv[1], "deadline_ms": ms, **json.loads(out)}))
