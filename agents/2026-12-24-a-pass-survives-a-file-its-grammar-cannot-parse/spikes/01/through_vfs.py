"""The installed vfs itself against the bodies that abort, and the link extractor's two Markdown grammars.

Each call runs in its own child: ``through_vfs.py`` starts ``through_vfs.py child KIND NAME SIZE``.
"""

from __future__ import annotations

import resource
import subprocess
import sys
import time

from hostile import KINDS, SIZES, TARGETED, body
from vfs.models.chunking import split_code
from vfs.native import markdown_refs

LIMIT = 4 * 1024**3

if __name__ == "__main__":
    if sys.argv[1:2] == ["child"]:
        resource.setrlimit(resource.RLIMIT_AS, (LIMIT, LIMIT))
        kind, name, size = sys.argv[2:]
        start = time.perf_counter()
        if kind == "split":
            grammar, data = TARGETED[name]
            print(len(split_code(data.decode(), language=grammar)), "chunks", end=" ")
        else:
            print(len(markdown_refs([body(name, SIZES[size])])[0]), "references", end=" ")
        print(f"{time.perf_counter() - start:.2f} s")
        raise SystemExit(0)
    calls = [("split", name, "2k") for name in TARGETED] + [
        ("refs", kind, size) for kind in KINDS for size in ("32k", "256k")
    ]
    for call in calls:
        try:
            done = subprocess.run(
                [sys.executable, "-B", __file__, "child", *call], capture_output=True, text=True, timeout=20
            )
        except subprocess.TimeoutExpired:
            print(*call, "over 20 s", flush=True)
            continue
        said = done.stdout.strip() or done.stderr.strip().splitlines()[-1][-90:]
        print(*call, "exit", done.returncode, said, flush=True)
