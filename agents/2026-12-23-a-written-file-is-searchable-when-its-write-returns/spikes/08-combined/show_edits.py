"""Prints the edit results: one line a (size, edit, rule), then WAL without images and milliseconds by shape.

    uv run python show_edits.py postgres|sqlite
"""

from __future__ import annotations

import json
import sys

from data import RESULTS

SHOWN = ("none", "B", "Bk16", "C-col", "C-tab", "C-file", "merged")


def main() -> None:
    report = json.loads((RESULTS / f"edits-{sys.argv[1]}.json").read_text())
    print("chunks: held, inserted, deleted, moved | statements (C-tab) | per shape: fresh rows, WAL KB, ms")
    for key in report["none"]:
        c = report["C-tab"][key]
        head = f"{c['chunks']:5.1f} {c['inserted']:5.1f} {c['deleted']:5.1f} {c['moved']:5.1f} | {c['statements']:4.1f}"
        cells = []
        for name in SHOWN:
            v = report[name][key]
            cells.append(f"{name} {v['lexical']:.0f} {(v['wal'] - v['images']) / 1e3:.0f} {v['ms_p50']:.1f}")
        print(f"{key:42} {head} | " + " | ".join(cells))


if __name__ == "__main__":
    main()
