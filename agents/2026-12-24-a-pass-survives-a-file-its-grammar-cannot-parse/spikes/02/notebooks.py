"""List ordinary notebooks' cells for ``bounded cells``. ``notebooks.py WORK ROOT..`` writes ``WORK/notebooks.tsv``.

The code cells of a notebook are one file and its Markdown cells another, the cells of a file parted by a zero byte.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

if __name__ == "__main__":
    work = Path(sys.argv[1]).resolve()
    into = work / "notebooks"
    into.mkdir(exist_ok=True)
    kernels: Counter[str] = Counter()
    lines: list[str] = []
    found = sorted({path for root in sys.argv[2:] for path in Path(root).rglob("*.ipynb")})
    for number, path in enumerate(found):
        try:
            notebook = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        kernel = notebook.get("metadata", {}).get("kernelspec") or {}
        kernels[kernel.get("language", "python")] += 1
        for grammar, kind in (("python", "code"), ("markdown", "markdown")):
            cells = ["".join(c.get("source", "")) for c in notebook.get("cells") or [] if c.get("cell_type") == kind]
            if cells := [cell for cell in cells if cell]:
                target = into / f"{number}-{kind}"
                target.write_text("\0".join(cells), encoding="utf-8", errors="replace")
                lines.append(f"{grammar}\t{target}\n")
    (work / "notebooks.tsv").write_text("".join(lines))
    print("notebooks", sum(kernels.values()), dict(kernels), "sets of cells", len(lines))
