"""Show a connection a cell leaves open, with and without ``close``, and each link that dies with the older tree."""

from __future__ import annotations

import gc
import os
import re
import sys
import tempfile
import warnings
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO))

from tests.lint import shapes
from tests.support.pages import fences

GONE = ("docs", "mkdocs.yml", ".github/workflows/deploy-docs.yml")


def left_open(source: str) -> list[str]:
    heard: list[str] = []
    before = sys.unraisablehook
    sys.unraisablehook = lambda fault: heard.append(f"{type(fault.exc_value).__name__}: {re.sub('<.*>', 'a connection', str(fault.exc_value))}")
    with warnings.catch_warnings():
        warnings.simplefilter("error", ResourceWarning)
        names: dict[str, object] = {}
        exec(source, names)
        names.clear()
        gc.collect()
    sys.unraisablehook = before
    return heard


def main() -> None:
    page = (REPO / "documentation/reference/programs.md").read_text(encoding="utf-8")
    [cell] = [b.body for b in fences(page) if b.language == "python" and "sqlite3.connect" in b.body]
    corrected = "import sqlite3\n" + "\n".join(line for line in cell.splitlines() if "to_sql" not in line) + "\n"
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        print(f"- Python {sys.version.split()[0]}; the cell with its last line gone, collected later: {left_open(corrected)}")
        print(f"- the same cell ending in `db.close()`: {left_open(corrected + 'db.close()' + chr(10))}")
        os.chdir(REPO)
    exists = Path.exists
    gone = [REPO / name for name in GONE]
    today = [e for p in shapes.new_documents() for e in shapes.link_errors(p)]
    Path.exists = lambda self, **k: False if any(g == self or g in self.parents for g in gone) else exists(self, **k)
    after = [e for p in shapes.new_documents() for e in shapes.link_errors(p)]
    print(f"- dead links `test_links_resolve` reports today: {len(today)}; with the three paths gone: {after}")


main()
