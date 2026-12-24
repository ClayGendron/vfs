"""List ordinary files as ``grammar<TAB>path``: the *top* largest and *cap* others of each grammar, picked by hash.

``corpus.py CAP TOP ROOT...`` reads git's own index in each root, so no build output is listed. Bodies past the
indexable limit, bodies that are not UTF-8 text, and bodies of one chunk or less never reach a grammar and are left out.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from vfs.models.chunking import STRUCTURE_FALLBACK_GRAMMARS, grammar_for_extension

LIMIT = 2 * 1024 * 1024

if __name__ == "__main__":
    cap, top, roots = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3:]
    found: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for root in roots:
        listed = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, timeout=60).stdout
        for name in listed.decode("utf-8", "replace").split("\0"):
            grammar = grammar_for_extension(Path(name).suffix.lstrip(".").lower())
            path = Path(root, name)
            if grammar is None or grammar in STRUCTURE_FALLBACK_GRAMMARS or path.is_symlink() or not path.is_file():
                continue
            size = path.stat().st_size
            if 2048 < size <= LIMIT and "\n" not in name and "\t" not in name:
                found[grammar].append((size, str(path)))
    for grammar, files in sorted(found.items()):
        largest = sorted(files, reverse=True)[:top]
        sampled = sorted(files, key=lambda item: hashlib.sha256(item[1].encode()).digest())[:cap]
        for _size, path in dict.fromkeys(largest + sampled):
            try:
                Path(path).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            print(f"{grammar}\t{path}")
        print(f"{grammar}: {len(files)} files, {len(largest)} largest, {len(sampled)} by hash", file=sys.stderr)
