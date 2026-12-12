"""Check recorded evidence, local source links and agreement across the experiments.

Invoke inside the project's locked Python environment. No server, model or network needed.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent


def run(*args):
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [str(HERE / "reads"), str(HERE / "passes"), str(HERE.parent.parent), env.get("PYTHONPATH", "")]
    )
    subprocess.run([sys.executable, *map(str, args)], check=True, timeout=90, env=env)


def local_link(file, link):
    target, _, anchor = unquote(link).partition("#")
    dest = file.parent / target if target else file
    assert not target.startswith("/") and dest.exists(), (file, link)
    if not anchor:
        return
    lines = dest.read_text().splitlines()
    if re.fullmatch(r"L[1-9][0-9]*", anchor):
        assert int(anchor[1:]) <= len(lines), (file, link)
    else:
        headings = [
            re.sub(r"[^\w -]", "", line.lstrip("# ").strip().lower()).replace(" ", "-")
            for line in lines
            if line.startswith("#")
        ]
        assert anchor in headings, (file, link)


def artifacts():
    counts = {}
    for file in sorted(HERE.rglob("*")):
        if file.suffix == ".jsonl":
            records = [json.loads(row) for row in file.read_text().splitlines()]
            assert records, file
            counts[file] = len(records)
        elif file.suffix == ".json":
            assert json.loads(file.read_text()), file
        elif file.suffix == ".md":
            for link in re.findall(r"\]\(([^)\n]+)\)", file.read_text()):
                if link.startswith(("http://", "https://")):
                    continue
                local_link(file, link)
    assert counts
    sys.stdout.write(f"{len(counts)} JSONL files, {sum(counts.values())} observations. Local link targets present.\n")


def checks():
    artifacts()
    run(HERE / "index/counts.py")
    run(HERE / "carries/check.py")
    run(HERE / "carries/replay.py", "--check")
    run(HERE / "passes/check.py")
    run(HERE / "passes/membership.py", "--check")
    run(HERE / "reads/checks.py")
    run(HERE / "side/endpoint.py", "--check")
    run(HERE / "side/endpoint_race.py", "--check")
    run(HERE / "side/membership.py", "--check")
    run(HERE / "vector/counts.py")
    run(HERE / "load/verify.py")
    run(HERE / "locks/check.py", HERE / "locks")
    run(HERE / "landing/check.py")
    run(HERE / "landing/mix/check.py")
    run("-m", "pytest", "--noconftest", "-o", "addopts=", "-q", HERE / "embedding/test_counts.py")


if __name__ == "__main__":
    checks()
