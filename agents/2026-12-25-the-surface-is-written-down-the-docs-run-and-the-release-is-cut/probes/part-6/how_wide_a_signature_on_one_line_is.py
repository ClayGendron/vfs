"""The widest signatures of the two faces, each on one line as the docs export writes it.

    uv run python <this file>
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location("docs_export", ROOT / "scripts" / "docs_export.py")
docs_export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(docs_export)
objects = docs_export.export(ROOT / "src", ROOT / "documentation")["objects"]
wide = [
    (len(f"{face}.{m['name']}{m['signature']}"), f"{face}.{m['name']}")
    for face in ("AsyncVirtualFileSystem", "VirtualFileSystem")
    for m in objects[face]["members"]
    if m["signature"]
]
for width, name in sorted(wide, reverse=True)[:6]:
    print(width, name)
