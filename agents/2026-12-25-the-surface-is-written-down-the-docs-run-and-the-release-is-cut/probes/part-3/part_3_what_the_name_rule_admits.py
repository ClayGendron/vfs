"""What the rule for a display name admits, tried with the tree's own checks, and what each check adds."""

from __future__ import annotations

import sys
import unicodedata

from vfs.authority import AUDIENCE_NAME_PREFIX, EVERYONE_NAME, GROUP_NAME_PREFIX, lawful_name
from vfs.paths import MAX_SEGMENT_LENGTH, normalize_path, validate_path

RESERVED = ("system", "anon", EVERYONE_NAME)
PREFIXES = (GROUP_NAME_PREFIX, AUDIENCE_NAME_PREFIX)


def segment(text: str) -> bool:
    whole = "/" + text
    return "/" not in text and validate_path(whole)[0] and normalize_path(whole) == whole


def why_not(value: object) -> str | None:
    if not isinstance(value, str):
        return "is not a str"
    text = str.__str__(value)
    if not text:
        return "is empty"
    if len(text) > MAX_SEGMENT_LENGTH or len(text.encode("utf-8", "surrogatepass")) > MAX_SEGMENT_LENGTH:
        return "is longer than 255 bytes in UTF-8"
    if " " in text:
        return "holds a space"
    if not lawful_name(text) or not segment(text):
        return "is not one segment a path keeps as written"
    folded = text.casefold()
    if folded in RESERVED or folded.startswith(PREFIXES):
        return "is reserved"
    return None


CASES: tuple[object, ...] = (
    "ada.lovelace",
    "ada",
    "ada@example.com",
    "Ada",
    "Zoë",
    unicodedata.normalize("NFD", "Zoë"),
    "山田太郎",
    "O'Brien",
    "auth0|5f7c",
    "ada(u-1)",
    ".vfs",
    "Ada Lovelace",
    " ada",
    "ada/ops",
    "CORP\\ada",
    ".",
    "..",
    "",
    "   ",
    "a\tb",
    "a\u00a0b",
    "a\u200db",
    "a\u202eb",
    "x" * 255,
    "x" * 256,
    "山" * 85,
    "山" * 86,
    "system",
    "System",
    "anon",
    "*",
    "group:eng",
    "Group:eng",
    "audience:1",
    "systems",
    "a*",
    None,
    7,
    ["ada"],
)

print("## The cases\n")
for case in CASES:
    shown = ascii(case) if not isinstance(case, str) or len(case) < 20 else f"{ascii(case[0])} x {len(case)}"
    print(f"- {shown}: {why_not(case) or 'admitted'}")

every = [chr(cp) for cp in range(sys.maxunicode + 1)]
spaces = [c for c in every if c.isspace()]
left = [c for c in spaces if lawful_name(f"a{c}b")]
print("\n## One character inside a name, over every code point\n")
print(f"- white space by `str.isspace`: {len(spaces)}; of them kept by `lawful_name`: {[ascii(c) for c in left]}")
path_only = [c for c in every if segment(f"a{c}b") and not lawful_name(f"a{c}b")]
name_only = [c for c in every if lawful_name(f"a{c}b") and not segment(f"a{c}b")]
print(f"- a path segment keeps it and `lawful_name` refuses it: {len(path_only)}")
moved = [c for c in name_only if unicodedata.normalize("NFC", f"a{c}b") != f"a{c}b"]
print(
    f"- `lawful_name` keeps it and a path segment does not: {len(name_only)}, of which not in NFC: {len(moved)}, others: {[ascii(c) for c in name_only if c not in set(moved)]}"
)
