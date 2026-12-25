"""Write the state sentence of each row of ``heads.json`` at the head of its file, or check that each one stands.

A draft of ``data/mark_the_heads.py``. ``mark_the_heads.py AGENTS LIST`` writes and ``--check`` reads alone. AGENTS is
the ``agents`` directory and LIST the JSON list. A row holds ``file`` and ``state``, and the fields its state asks for.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

NAMES = ("spec.md", "plan.md", "part-*.md", "overview.md", "[0-9][0-9]-*.md")
NO_SENTENCE = ("left alone", "not built", "not settled")
FORM = re.compile(
    r"(Built|Built in part) on 20\d\d-\d\d-\d\d, by pull request \d+"
    r"|Built (in part )?before 2026-12-08, as \[|Closed on 20\d\d-\d\d-\d\d without being built:|Checked on 20\d\d-\d\d-\d\d\. "
)
SURVEY = "2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/data/inventory.json"
STALE = "2026-12-11-specs-that-still-describe-mcp-resources-are-brought-up-to-date/spec.md"
RESOURCES = (
    "vfs serves no MCP resource, sends no resource link and has no `vfs://` address: these were built and removed "
    "within pull request 130. [The list of stale lines]({link}) names each place where this page says otherwise."
)
REACH = (
    "Where this page says `step.paths` for every path a step acts on, the code says `step.reach`; `paths` is the "
    "caller's own argument."
)


def covered(agents: Path) -> set[str]:
    return {str(path.relative_to(agents)) for name in NAMES for path in agents.glob(f"2026-*/{name}")}


def link(row: dict[str, Any], target: str) -> str:
    return os.path.relpath(target, Path(row["file"]).parent)


def sentence(row: dict[str, Any]) -> str:
    """The one paragraph *row* puts under its title."""
    state = row["state"]
    built = ", and ".join(f"on {day}, by pull request {number}" for day, number in row.get("built", ()))
    through = " and ".join(f"[{title}]({link(row, target)})" for title, target in row.get("successors", ()))
    survey = f"[the inventory of that day]({link(row, SURVEY)})"
    text = {
        "built": lambda: f"Built {built}. What follows was written before that and is not changed.",
        "in part": lambda: f"Built in part {built}: {row['what']}. Not built: {row['left']}.",
        "as another page": lambda: f"Built {built}, as {through}, which holds where the two differ.",
        "in part as another page": lambda: (
            f"Built in part {built}, as {through}, which holds where the two differ. Not built: {row['left']}."
        ),
        "closed": lambda: f"Closed on {row['day']} without being built: {row['why']}.",
        "early": lambda: f"Built before 2026-12-08, as {survey} records.",
        "early in part": lambda: (
            f"Built in part before 2026-12-08, as {survey} records: {row['what']}. Not built: {row['left']}."
        ),
        "stale alone": lambda: f"Checked on {row['day']}.",
    }[state]()
    stale = {"resources": RESOURCES.format(link=link(row, STALE)), "reach": REACH}
    return " ".join([text, *(stale[kind] for kind in row.get("stale", ()))])


def under_title(path: Path) -> str:
    return path.read_text(encoding="utf-8").split("\n")[2]


def faults(agents: Path, rows: list[dict[str, Any]]) -> list[str]:
    """Every way in which the files and the list disagree."""
    listed = Counter(row["file"] for row in rows)
    found = [f"listed twice: {name}" for name, number in listed.items() if number > 1]
    found += [f"not in the list: {name}" for name in sorted(covered(agents) - set(listed))]
    found += [f"in the list and no file: {name}" for name in sorted(set(listed) - covered(agents))]
    for row in rows:
        path = agents / row["file"]
        if not path.exists():
            continue
        if row["state"] in NO_SENTENCE:
            if not row.get("reason"):
                found.append(f"{row['state']} with no reason: {row['file']}")
            if row["state"] != "left alone" and FORM.match(under_title(path)):
                found.append(f"a sentence that the list does not give: {row['file']}")
        elif under_title(path) != sentence(row):
            found.append(f"not the sentence of the list: {row['file']}")
    return found


def broken_links(agents: Path, row: dict[str, Any]) -> list[str]:
    home = (agents / row["file"]).parent
    targets = re.findall(r"\]\(([^)#]+)[^)]*\)", sentence(row))
    return [target for target in targets if "://" not in target and not (home / target).exists()]


def write(agents: Path, rows: list[dict[str, Any]]) -> None:
    marked = [row for row in rows if row["state"] not in NO_SENTENCE]
    for row in marked:
        if FORM.match(under_title(agents / row["file"])):
            raise SystemExit(f"nothing written: a state sentence stands already in {row['file']}")
        if missing := broken_links(agents, row):
            raise SystemExit(f"nothing written: {row['file']} would link to {missing}")
    for row in marked:
        path = agents / row["file"]
        title, rest = path.read_text(encoding="utf-8").split("\n", 1)
        path.write_text(f"{title}\n\n{sentence(row)}\n{rest}", encoding="utf-8")


def main() -> None:
    check = "--check" in sys.argv
    agents, listed = (Path(word) for word in sys.argv[1:] if word != "--check")
    rows = json.loads(listed.read_text(encoding="utf-8"))
    if not check:
        write(agents, rows)
    found = faults(agents, rows)
    print("\n".join(found[:10]))
    print(f"files covered: {len(covered(agents))}; faults: {len(found)}")
    for state, number in sorted(Counter(row["state"] for row in rows).items()):
        print(f"{state}: {number}")
    raise SystemExit(bool(found))


if __name__ == "__main__":
    main()
