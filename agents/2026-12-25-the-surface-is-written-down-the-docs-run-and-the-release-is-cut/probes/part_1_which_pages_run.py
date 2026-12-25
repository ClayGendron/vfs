"""Run the Python fences of every page under documentation/ and of the README, each page as one notebook.

A page's fences run in order in one namespace, in a folder of its own, through the reader the test suite uses.
For each page it prints how many fences it holds, how many faults the run gave, and the first line of the first three.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from tests.documentation.test_page_fences import PAGES
from tests.support.pages import fences, run_python_fences

HELD = {"documentation/" + name for name in PAGES}
SERVES = {"documentation/how-to/expose-over-mcp.md", "documentation/how-to/connect-an-mcp-server.md"}


def main() -> None:
    pages = [REPO / "README.md", *sorted((REPO / "documentation").rglob("*.md"))]
    clean = faulty = 0
    for page in pages:
        name = page.relative_to(REPO).as_posix()
        text = page.read_text(encoding="utf-8")
        count = sum(1 for fence in fences(text) if fence.language == "python")
        if not count:
            continue
        if name in SERVES:
            print(f"- {name}: {count} fences, not run here (it opens a server); held by a test")
            continue
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                said = run_python_fences(text)
            except BaseException as fault:
                said = [f"the page's run RAISED {type(fault).__name__}: {str(fault)[:200]}"]
            finally:
                os.chdir(REPO)
        clean += not said
        faulty += bool(said)
        held = "held by a test" if name in HELD else "held by no test"
        print(f"- {name}: {count} fences, {len(said)} faults, {held}", flush=True)
        for line in said[:3]:
            print(f"    - {line.splitlines()[0][:230]}")
    print(f"- pages with no fault: {clean}; pages with a fault: {faulty}", flush=True)
    os._exit(0)


main()
