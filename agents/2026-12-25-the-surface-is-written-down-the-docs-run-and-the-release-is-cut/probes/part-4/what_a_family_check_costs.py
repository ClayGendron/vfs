"""Count the Python calls an `isinstance` check against a storage family makes, first and later, per storage class."""

from __future__ import annotations

import sys

import vfs.storage as seam
from vfs import InMemoryStorage

NAMES = ("SupportsMutation", "SupportsFileWrite", "SupportsTree", "SupportsPatternSearch")


def calls_of(check) -> int:
    made = 0

    def hook(_frame, event, _arg) -> None:
        nonlocal made
        made += event == "call"

    sys.setprofile(hook)
    try:
        assert check()
    finally:
        sys.setprofile(None)
    return made


print("# What a family check costs: Python calls made by one isinstance\n")
for name in NAMES:
    if (family := getattr(seam, name, None)) is None:
        continue
    fresh = type("Fresh", (InMemoryStorage,), {})()
    counts = [calls_of(lambda fresh=fresh, family=family: isinstance(fresh, family)) - 1 for _ in range(3)]
    members = len(family.__protocol_attrs__)
    print(f"- {name}: {members} methods; first check of a class {counts[0]}, second {counts[1]}, third {counts[2]}")
