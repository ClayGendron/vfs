"""For each row the first sort marks "through", print where the successor's pages link to the older spec."""

from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENTS = HERE.parents[2]
ROW = re.compile(r"^\| `([^`]+)` \| through \| [^|]+ \| `([^`]+)` \|$", re.M)
SHOWN = 160


def pages(home: Path) -> list[Path]:
    names = ("plan.md", "overview.md", "spec.md", "part-*.md", "[0-9][0-9]-*.md")
    return [path for name in names for path in sorted(home.glob(name))]


rows = ROW.findall((HERE / "the_first_sort_of_the_heads_output.md").read_text(encoding="utf-8"))
named = 0
for older, successor in rows:
    found: list[str] = []
    for page in pages(AGENTS / successor):
        for number, line in enumerate(page.read_text(encoding="utf-8").splitlines(), 1):
            at = line.find(f"../{older}/")
            if at >= 0:
                words = line[max(0, at - SHOWN) : at + len(older) + 60].replace("|", "/")
                found.append(f"  - `{page.name[:40]}` line {number}: ...{words}...")
    named += bool(found)
    print(f"- `{older}`: {len(found)} lines name it")
    print("\n".join(found[:3]))
print(f"\n- rows: {len(rows)}; older specs that their successor names: {named}")
