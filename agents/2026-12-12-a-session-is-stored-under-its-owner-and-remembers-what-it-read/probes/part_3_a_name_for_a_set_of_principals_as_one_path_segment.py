"""A candidate name for "acting for these principals at once", checked as one segment of a vfs path.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_3_a_name_for_a_set_of_principals_as_one_path_segment.py

It tries one encoding and prints what it gives for names chosen to break it. It is not a test: it
asserts nothing and is in no gate. The prefix ``party:`` stands for whatever noun is ruled.
"""

from __future__ import annotations

import hashlib
import itertools
import unicodedata

from vfs.paths import MAX_SEGMENT_LENGTH, normalize_path, validate_segment
from vfs.session_ids import check_session_id

PREFIX = "party:"
KEPT_ASCII = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._@:")
RESERVED_SEGMENTS = frozenset({".", "..", ".vfs", ".agents"})


def lawful_segment(text: str) -> bool:
    """Whether *text* is one path segment that a vfs path keeps exactly as written."""
    try:
        validate_segment(text, "a segment")
    except ValueError:
        return False
    return normalize_path("/" + text)[1:] == text and len(text.encode()) <= MAX_SEGMENT_LENGTH


def escaped(name: str) -> str:
    """*name* with every character a segment cannot keep, and every ``%`` and ``+``, written as ``%XX`` bytes."""
    stable = unicodedata.normalize("NFC", name) == name
    out: list[str] = []
    for index, char in enumerate(name):
        leading_dot = char == "." and index == 0
        if char in KEPT_ASCII and not leading_dot:
            out.append(char)
        elif ord(char) > 127 and stable and lawful_segment("a" + char + "a"):
            out.append(char)
        else:
            out.extend(f"%{byte:02X}" for byte in char.encode("utf-8", "surrogatepass"))
    return "".join(out)


def owner_id(names: list[str]) -> str:
    """One principal's escaped name, or the prefix and the sorted escaped names joined by ``+``; a hash when too long."""
    distinct = sorted(set(names))
    joined = escaped(distinct[0]) if len(distinct) == 1 else PREFIX + "+".join(escaped(name) for name in distinct)
    if len(joined.encode()) <= MAX_SEGMENT_LENGTH:
        return joined
    digest = hashlib.sha256(joined.encode()).hexdigest()[:32]
    return ("" if len(distinct) == 1 else PREFIX) + "=" + digest


def show(what: str, names: list[str]) -> str:
    made = owner_id(names)
    try:
        check_session_id(made)
        verdict = "a lawful segment"
    except Exception as refusal:
        verdict = f"REFUSED: {refusal}"
    given = repr(names) if len(repr(names)) <= 60 else f"{len(names)} names, the first of {len(names[0])} characters"
    shown = made if len(made) <= 60 else made[:57] + "..."
    print(f"- **{what}:** `{given}` gives `{shown}` ({len(made.encode())} bytes), {verdict}")
    return made


if __name__ == "__main__":
    print("# A name for a set of principals, as one path segment\n")
    show("one person", ["ada"])
    show("two people", ["bob", "ann"])
    show("two people and a group", ["ann", "bob", "group:eng"])
    show("an e-mail address", ["ada@example.com"])
    show("a plus in one name", ["ann+bob@x.com"])
    show("the same characters as two names", ["ann", "bob@x.com"])
    show("a slash in a name", ["auth0/ada"])
    show("a percent in a name", ["ann%2Bbob"])
    show("a space inside and at the end", ["ada lovelace "])
    show("a name that is a reserved segment", [".vfs"])
    show("a name of two dots", [".."])
    show("a name in NFC", [unicodedata.normalize("NFC", "josé")])
    show("the same name in NFD", [unicodedata.normalize("NFD", "josé")])
    show("a right-to-left override in a name", ["ada‮gnp.exe"])
    show("a control character in a name", ["ada\x07"])
    show("a pipe, as some identity providers send", ["auth0|5f7c8ec7"])
    show("one name of 255 characters", ["a" * 255])
    show("one name of 255 characters that all escape", ["/" * 255])
    show("64 people with short names", [f"user{n:02d}" for n in range(64)])
    show("64 people with e-mail addresses", [f"person{n:02d}@example.com" for n in range(64)])

    # Injectivity: every different set of names drawn from a hostile alphabet gets a different id.
    alphabet = ["a", "b", "a+b", "a%2Bb", "+", "%", "a/b", ".", "..", "party:a+b", "=", " a", "a ", "A"]
    seen: dict[str, tuple[str, ...]] = {}
    clashes = 0
    sets = 0
    for size in (1, 2, 3):
        for chosen in itertools.combinations(alphabet, size):
            sets += 1
            made = owner_id(list(chosen))
            clashes += made in seen
            seen[made] = chosen
    print(
        f"- **{sets} sets of one to three names from 14 hostile names:** {len(seen)} different ids, {clashes} clashes"
    )
    unlawful = [made for made in seen if not lawful_segment(made)]
    print(f"- **Of those ids, not a lawful segment:** {len(unlawful)}")
