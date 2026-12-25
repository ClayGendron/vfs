"""Which modules the published pages import from, and which exported names the Python API index leaves out.

    uv run python <this file>
"""

from __future__ import annotations

import re
from pathlib import Path

import vfs

ROOT = Path(__file__).resolve().parents[4]
IMPORT = re.compile(r"^\s*(?:from|import) (vfs[\w.]*)", re.M)
FENCE = re.compile(r"^```python\n(.*?)^```", re.M | re.S)
found: dict[str, set[str]] = {}
for page in [ROOT / "README.md", *sorted((ROOT / "documentation").rglob("*.md"))]:
    for block in FENCE.findall(page.read_text(encoding="utf-8")):
        for module in IMPORT.findall(block):
            found.setdefault(module, set()).add(page.relative_to(ROOT).as_posix())
for module, pages in sorted(found.items()):
    print(f"{module}: {len(pages)} pages{'' if len(pages) > 4 else ' ' + ', '.join(sorted(pages))}")
index = (ROOT / "documentation/reference/python-api/index.md").read_text(encoding="utf-8")
lacking = [name for name in vfs.__all__ if f"#vfs.{name})" not in index]
print(f"\nthe index links {len(vfs.__all__) - len(lacking)} of {len(vfs.__all__)} exported names and lacks {len(lacking)}:")
print(", ".join(lacking))
