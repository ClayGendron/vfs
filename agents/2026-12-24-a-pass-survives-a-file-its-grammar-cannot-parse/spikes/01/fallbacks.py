"""How many ordinary files the counted limits stop. ``fallbacks.py PROBE CORPUS_TSV``; one ``probe many`` a grammar."""

from __future__ import annotations

import json
import subprocess
import sys
from collections import defaultdict

from child import limits, stopped_by

if __name__ == "__main__":
    probe, corpus = sys.argv[1:]
    listed = defaultdict(list)
    for line in open(corpus, encoding="utf-8"):
        listed[line.split("\t")[0]].append(line)
    files, stopped, spent, parsed = 0, [], 0.0, 0.0
    for grammar, lines in sorted(listed.items()):
        options = [f"{name}={','.join(map(str, triple))}" for name, triple in limits(grammar).items()]
        command = [probe, "many", *options, "chunk=1024", "shim"]
        done = subprocess.run(command, input="".join(lines), capture_output=True, text=True, timeout=300, check=True)
        for line in done.stdout.splitlines():
            text, path = line.split("\t", 1)
            row = json.loads(text)
            files += 1
            if row["parsed"]:
                parsed += row["total_s"]
                continue
            spent += row["total_s"]
            stopped.append((grammar, row["bytes"], stopped_by(row), row["overflow"], round(row["total_s"], 3), path))
    print(
        f"files {files}, stopped {len(stopped)}, seconds in stopped parses {spent:.1f}, in finished parses {parsed:.1f}"
    )
    for row in stopped:
        print("  ", *row)
