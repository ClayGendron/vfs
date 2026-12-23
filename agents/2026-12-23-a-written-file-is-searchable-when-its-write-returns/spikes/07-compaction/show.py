"""Print the raw JSON as one line a cell: ``uv run --no-sync python show.py exp1``."""

import json
import sys
from pathlib import Path

for name in sorted(Path(__file__).parent.glob(f"raw/{sys.argv[1]}*.json")):
    data = json.loads(name.read_text())
    print("##", name.name)
    rows = data if isinstance(data, list) else data.items()
    for row in rows:
        if isinstance(row, tuple) and isinstance(row[1], list):
            print(row[0])
            for cell in row[1]:
                print("   ", cell)
        else:
            print("  ", row)
