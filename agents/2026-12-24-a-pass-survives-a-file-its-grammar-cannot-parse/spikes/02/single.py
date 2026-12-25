"""One 2 MiB (or other) body under chosen options. ``single.py WORK CASE``; the cases are listed in ``CASES``."""

from __future__ import annotations

import json
import resource
import subprocess
import sys
from pathlib import Path

from final import options
from hostile import TARGETED, body

MIB2 = 2 << 20
# The study's limits, checked at the callback alone, with blocks that end on a character.
STUDY = ["budget=256,192,65536", "bad=4096,0,4096", "reads=1024,160,32768", "memory=268435456,0,268435456"]
STUDY += ["chunk=1024", "aligned"]
CASES = {
    "rust-study": ("rust", body("quote", MIB2), STUDY),
    "rust-final": ("rust", body("quote", MIB2), None),
    "svelte-reads-at-the-callback": ("svelte", body("a-less", MIB2), STUDY),
    "svelte-reads-exact": ("svelte", body("a-less", MIB2), None),
    "xml-study": ("xml", body("minified", MIB2), [*STUDY, "state=65536,20480,16777216"]),
    "xml-final": ("xml", body("minified", MIB2), None),
    "rst-general": ("rst", body("a-less", MIB2), [*STUDY, "hard"]),
    "rst-final": ("rst", body("a-less", MIB2), None),
    "swift-heap": ("swift", body("a-less", 256_000), None),
    "yaml-scanner": (*TARGETED["yaml-dash"], ["chunk=1024", "aligned"]),
    "python-scanner": (*TARGETED["python-stairs"], ["chunk=1024", "aligned"]),
    "ruby-scanner": (*TARGETED["ruby-heredoc"], ["chunk=1024", "aligned"]),
}


def _bound() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (6 << 30, 6 << 30))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


if __name__ == "__main__":
    work = Path(sys.argv[1])
    for case in sys.argv[2:] or CASES:
        grammar, text, chosen = CASES[case]
        path = work / "single-body"
        path.write_bytes(text)
        command = [str(work / "probe/target/release/grammar-probe"), "one", grammar, str(path)]
        try:
            command += options(grammar) if chosen is None else chosen
            done = subprocess.run(command, capture_output=True, text=True, timeout=60, preexec_fn=_bound)
        except subprocess.TimeoutExpired:
            print(case, "over 60 s", flush=True)
            continue
        row = json.loads(done.stdout) if done.returncode == 0 else {"exit": done.returncode}
        fields = ("exit", "parsed", "calls", "reads", "state", "bad", "recover", "heap", "total_s")
        print(case, {name: row[name] for name in fields if name in row}, flush=True)
