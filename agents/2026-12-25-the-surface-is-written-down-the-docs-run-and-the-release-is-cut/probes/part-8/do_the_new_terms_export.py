"""Add the part's terms to a scratch copy of ``documentation/`` and run the real export over it.

The descriptions here are one sentence each, since the export checks the two files against each other and the summary
rules, and not the prose. The copy is made in a temporary directory and removed. Nothing in the tree is written.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "scripts"))

import docs_export  # noqa: E402

TERMS: dict[str, tuple[str, list[str]]] = {
    "Access level": (
        "What a caller may do at a path and everything below it, one of six in order from none to read_write.",
        ["GrantLevel", "Rung"],
    ),
    "Authority": (
        "Who a call acts for and who makes it, given to each call and never kept as a login.",
        ["Authority"],
    ),
    "Capability": ("One operation that a storage says it can answer, such as read or search.", []),
    "Chunk": ("One piece of the text of a file, cut so that search can score it and return it alone.", []),
    "Grant": ("A stored right that gives one principal one access level at a path and everything below it.", ["Grant"]),
    "Index pass": ("One run that brings the index of a mount up to its files, either rebuild or refresh.", []),
    "Leg": ("One of the ways a search looks for its query, by words or by meaning, before the results are fused.", []),
    "Permission map": (
        "The part of a mount that says which paths may be written at all, whoever the caller is.",
        ["PermissionMap"],
    ),
    "Posture": ("The access level that everyone holds at a path and everything below it.", ["Posture"]),
    "Principal": ("One identity that VFS knows by its id: a user, a service, the system or nobody.", ["Principal"]),
    "Render status": (
        "Where the rendering of a bytes body stands, such as waiting, made in full, cut short, empty or refused.",
        ["RenderStatus"],
    ),
    "Rendering": (
        "The Markdown text VFS makes from a bytes body, which read, grep and search use in place of the bytes.",
        ["rendering.Rendering"],
    ),
    "Source": (
        "What the body of a file was written as, text or bytes, which decides whether it is rendered.",
        ["Source"],
    ),
    "Unit marker": (
        "A comment line in a rendering that marks where one page, slide or sheet begins, numbered from 1.",
        [],
    ),
}

with tempfile.TemporaryDirectory() as scratch:
    pages = Path(scratch) / "documentation"
    shutil.copytree(REPO / "documentation", pages)
    listing = pages / "reference/glossary.json"
    held = json.loads(listing.read_text(encoding="utf-8"))
    new = [{"term": term, "summary": summary, "types": types} for term, (summary, types) in TERMS.items()]
    merged = sorted([*held, *new], key=lambda term: term["term"].casefold())
    listing.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    page = pages / "reference/glossary.md"
    head, *sections = re.split(r"(?m)^(?=## )", page.read_text(encoding="utf-8"))
    named = {section.splitlines()[0][3:]: section for section in sections}
    for term in TERMS:
        named[term] = f"## {term}\n\n{'An' if term[0] in 'AEIOU' else 'A'} {term.lower()} is defined here.\n\n"
    page.write_text(head + "".join(named[key].rstrip() + "\n\n" for key in sorted(named, key=str.casefold)), encoding="utf-8")
    exported = docs_export.export(REPO / "src", pages)
    print(f"terms before {len(held)}, after {len(exported['glossary'])}\n")
    print(", ".join(exported["glossary"]))
    print("\n| Term | Words in the summary | Types, as the site names them |\n|---|---|---|")
    for term, (summary, _) in TERMS.items():
        types = [cited["name"] for cited in exported["glossary"][term]["types"]]
        print(f"| {term} | {len(summary.split())} | {', '.join(types) or 'None'} |")
